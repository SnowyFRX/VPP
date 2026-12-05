# -*- coding: utf-8 -*-
"""日前全流程：场景生成 -> 均值鲁棒申报 -> 上层出清 -> 节点电价 -> 碳市场反馈。

输出：outputs/day_ahead_results.csv、outputs/day_ahead_summary.json
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from day_ahead.clearing import clear_market                       # noqa: E402
from day_ahead.robust_bid import day_ahead_bid                    # noqa: E402
from envs import config as C                                      # noqa: E402
from envs.carbon_market import CarbonMarket, carbon_adjusted_price  # noqa: E402
from envs.ieee33 import load_network                              # noqa: E402
from envs.market_env import build_scenario, to_96                 # noqa: E402


def make_error_samples(rng, n, T, sigma, corr=0.5):
    """生成带时间相关性的相对误差样本（AR(1)）。"""
    out = np.zeros((n, T))
    for i in range(n):
        e = np.zeros(T)
        e[0] = rng.standard_normal()
        for t in range(1, T):
            e[t] = corr * e[t - 1] + np.sqrt(1 - corr ** 2) * rng.standard_normal()
        out[i] = e * sigma
    return out


def run(scenario='normal', method='mean_robust', radius=1.0, seed=42, verbose=True):
    rng = np.random.default_rng(seed)
    cfg_net = C.load_network_cfg()
    cfg_vpp = C.load_vpp_cfg()
    cfg_carbon = C.load_carbon_cfg()
    cfg_scn = C.load_scenario_cfg()
    net = load_network(C.ROOT)

    scn = build_scenario(scenario, cfg_scn, rng)
    T = int(cfg_net['T_da'])
    h = np.arange(T)

    # 各 VPP 的 24 点可用量（MW）
    nA = len(cfg_vpp['vpps'])
    nodes = [v['node'] - 1 for v in cfg_vpp['vpps']]
    total_load = net.p_load.sum() / 1000.0
    vpp_load_base = np.array([(v['pv'] + v['wt']) * cfg_vpp['scale'] * cfg_vpp['load_ratio']
                              for v in cfg_vpp['vpps']])
    load_share = vpp_load_base / vpp_load_base.sum()

    bids = np.zeros((nA, T))
    pv_rob = np.zeros((nA, T))
    ld_rob = np.zeros((nA, T))
    sigma = cfg_scn['err_sigma']
    n_s = int(cfg_scn['n_train'])

    for i, v in enumerate(cfg_vpp['vpps']):
        pv_fc = v['pv'] * cfg_vpp['scale'] * scn['pv']
        wt_fc = v['wt'] * cfg_vpp['scale'] * scn['wt']
        ld_fc = vpp_load_base[i] * scn['load'] / max(np.mean(scn['load']), 1e-9) * 0.6
        r_pv = make_error_samples(rng, n_s, T, sigma['pv'])
        r_wt = make_error_samples(rng, n_s, T, sigma['wt'])
        r_ld = make_error_samples(rng, n_s, T, sigma['load'])
        res = day_ahead_bid(v, pv_fc, wt_fc, ld_fc, r_pv, r_wt, r_ld,
                            cfg_vpp, radius=radius, method=method)
        bids[i] = res['p_bid']
        pv_rob[i] = res['pv_rob']
        ld_rob[i] = res['load_rob']

    # 24 时段逐时出清
    carbon = CarbonMarket(cfg_carbon, emission_baseline_t=1.0)
    carbon.total_allowance = 0.0
    rows, lmps, cps, v2s, relax = [], [], [], [], []
    for t in range(T):
        # 直接用场景曲线作为乘子（不做归一化，否则各场景被抹平）
        scale = float(scn['load'][t])
        pl = net.p_load * scale
        ql = net.q_load * scale
        ub = np.maximum(bids[:, t] * 1000.0, 10.0)
        lb = np.minimum(bids[:, t] * 1000.0, -10.0)
        # 含碳边际成本：上级电网购电本身也带隐含排放（eta_grid），
        # 因此 c_grid 与 VPP 报价统一按「燃料成本 + 碳成本」计算，
        # 避免出现「VPP 报价含碳、电网报价不含碳」的模型不一致。
        cfg_t = dict(cfg_net)
        cfg_t['c_grid'] = carbon_adjusted_price(
            cfg_net.get('c_grid', 0.45), cfg_carbon['eta_grid'], carbon.price)
        lam = cfg_t['c_grid']
        r = clear_market(net, nodes, np.full(nA, lam), lb, ub, pl, ql, cfg_t)
        if not r['ok']:
            if verbose:
                print('  t=%02d 出清不可行，跳过该时段' % t)
            continue
        lmps.append(r['lmp'])
        v2s.append(r['v2'])
        relax.append((r['relax_v'], r['relax_l']))
        # 碳价只在 8/16/22 时三个窗口更新，其余时段沿用上一成交价。
        buy = np.maximum(-r['pnet_kw'], 0) / 1000.0
        em = cfg_carbon['eta_grid'] * buy * 1.0
        cp = carbon.price
        traded = 0.0
        if t in (8, 16, 22):
            cm = float(scn['carbon_mult'])
            cp, traded, _, _ = carbon.clear(np.array([em.sum() * 0.12 * cm]),
                                            np.array([em.sum() * 0.06]), w_idx=t)
        cps.append(cp)
        rows.append(dict(t=t, pgrid_kw=r['pgrid_kw'],
                         pnet=[float(x) for x in r['pnet_kw']],
                         lmp_root=float(r['lmp'][0]),
                         lmp_mean=float(r['lmp'].mean()),
                         lmp_spread=float(r['lmp'].max() - r['lmp'].min()),
                         v2_min=float(r['v2'].min()), v2_max=float(r['v2'].max()),
                         carbon_price=cp, carbon_volume=traded))

    summary = dict(
        scenario=scenario, method=method, radius=radius, seed=seed,
        n_periods_solved=len(rows),
        lmp_mean=float(np.mean([x['lmp_mean'] for x in rows])) if rows else None,
        lmp_spread_max=float(max([x['lmp_spread'] for x in rows])) if rows else None,
        carbon_price_final=float(cps[-1]) if cps else None,
        relax_total=float(sum(a + b for a, b in relax)),
        pgrid_total_kwh=float(sum(x['pgrid_kw'] for x in rows)),
        bid_total_mwh=float(bids.sum()),
        v2_min=float(min(x['v2_min'] for x in rows)) if rows else None,
        v2_max=float(max(x['v2_max'] for x in rows)) if rows else None,
    )

    out_csv = C.out_path('day_ahead_results_%s_%s.csv' % (scenario, method))
    with open(out_csv, 'w', encoding='utf-8') as f:
        f.write('t,pgrid_kw,lmp_root,lmp_mean,lmp_spread,v2_min,v2_max,carbon_price,carbon_volume\n')
        for x in rows:
            f.write('%d,%.3f,%.6f,%.6f,%.6f,%.6f,%.6f,%.3f,%.6f\n'
                    % (x['t'], x['pgrid_kw'], x['lmp_root'], x['lmp_mean'],
                       x['lmp_spread'], x['v2_min'], x['v2_max'], x['carbon_price'],
                       x.get('carbon_volume', 0.0)))
    out_json = C.out_path('day_ahead_summary_%s_%s.json' % (scenario, method))
    with open(out_json, 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    if verbose:
        print('[%s/%s] 时段=%d  LMP均值=%.4f 元/kWh  LMP最大价差=%.4f  碳价终值=%.2f  松弛总量=%.2e'
              % (scenario, method, summary['n_periods_solved'], summary['lmp_mean'] or 0,
                 summary['lmp_spread_max'] or 0, summary['carbon_price_final'] or 0,
                 summary['relax_total']))
    return summary, rows


if __name__ == '__main__':
    print('=' * 70)
    print('日前全流程（24 时段）')
    print('=' * 70)
    for scn in ['normal', 'pv_high', 'load_peak', 'carbon_volatile', 'extreme_dev']:
        run(scn, 'mean_robust', radius=1.0)
    print('-' * 70)
    print('基线对比（normal 场景）')
    for m in ['det', 'box', 'mean_robust']:
        run('normal', m)
