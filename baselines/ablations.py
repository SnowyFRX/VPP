# -*- coding: utf-8 -*-
"""机制消融与对比基线（对应申报书 2.10 / HANDOVER 第 7.2 节）。

设计原则：
1. 与主流程共享同一套 AR(1) 误差采样（scripts.run_day_ahead.make_error_samples）
   与同一套零售电价口径（RETAIL_PRICE = 0.60 元/kWh）。
2. 无网络约束（no_network）在出清决策时关闭线路/变压器/电压约束（铜板市场，
   统一电价 c_grid），但事后仍按真实网架容量与 AC 潮流核验物理过载与电压越限，
   从而量化「忽略网络约束」的真实安全风险。
3. 无碳耦合（no_carbon）关闭碳窗口撮合与碳缺额惩罚，但事后仍统计实际排放与
   未履约缺额，从而量化「电碳割裂」的履约风险。
4. 不改动默认 MarketEnv / clear_market 行为，不影响 43/139/32/40 基线。
"""
import copy
import csv
import json
import time

import numpy as np

from day_ahead.clearing import clear_market
from day_ahead.robust_bid import day_ahead_bid
from envs import config as C
from envs.carbon_market import CarbonMarket, carbon_adjusted_price
from envs.distflow import VMAX, VMIN
from envs.ieee33 import load_network
from envs.market_env import MarketEnv, build_scenario
from policies.registry import get as get_policy
from scripts.run_day_ahead import make_error_samples

RETAIL_PRICE = 0.60  # 与 app/streamlit_app.py 保持同一内部零售电价口径

ABLATION_MODES = ['full', 'no_network', 'no_carbon', 'det', 'box']
MODE_CN = {
    'full': '完整框架（均值鲁棒+电碳+网络）',
    'no_network': '无网络约束（铜板出清）',
    'no_carbon': '无碳耦合（关闭碳市场）',
    'det': '确定性申报基线',
    'box': '传统鲁棒申报基线',
}
SCN_CN = {
    'normal': '正常日',
    'pv_high': '光伏大发日',
    'load_peak': '负荷高峰日',
    'carbon_volatile': '碳价波动日',
    'extreme_dev': '极端偏差日',
}


def _mode_flags(mode):
    if mode == 'full':
        return dict(da_method='mean_robust', enable_network=True, enable_carbon=True)
    if mode == 'no_network':
        return dict(da_method='mean_robust', enable_network=False, enable_carbon=True)
    if mode == 'no_carbon':
        return dict(da_method='mean_robust', enable_network=True, enable_carbon=False)
    if mode == 'det':
        return dict(da_method='det', enable_network=True, enable_carbon=True)
    if mode == 'box':
        return dict(da_method='box', enable_network=True, enable_carbon=True)
    raise ValueError('未知基线模式: %s（可选：%s）' % (mode, ', '.join(ABLATION_MODES)))


def run_day_ahead_ablation(scenario='load_peak', mode='full', seed=42, radius=1.0):
    """运行 24 时段日前消融实验，返回汇总指标 dict。"""
    t0 = time.perf_counter()
    flags = _mode_flags(mode)
    rng = np.random.default_rng(seed)

    cfg_net = C.load_network_cfg()
    cfg_vpp = C.load_vpp_cfg()
    cfg_carbon = C.load_carbon_cfg()
    cfg_scn = C.load_scenario_cfg()
    net = load_network(C.ROOT)

    scn = build_scenario(scenario, cfg_scn, rng)
    T = int(cfg_net['T_da'])
    nA = len(cfg_vpp['vpps'])
    nodes = [v['node'] - 1 for v in cfg_vpp['vpps']]
    vpp_load_base = np.array([
        (v['pv'] + v['wt']) * cfg_vpp['scale'] * cfg_vpp['load_ratio']
        for v in cfg_vpp['vpps']
    ])

    bids = np.zeros((nA, T))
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
                            cfg_vpp, radius=radius, method=flags['da_method'])
        bids[i] = res['p_bid']

    # 出清配置：无网络约束时放开支路与变压器限值（铜板），再按真实限额核验物理过载
    cfg_clear = copy.deepcopy(cfg_net)
    if not flags['enable_network']:
        cfg_clear['smax_scale'] = 100.0
        cfg_clear['pgrid_max_kw'] = 1e9
        cfg_clear['il_segments'] = []

    real_smax_pu = net.smax * float(cfg_net.get('smax_scale', 1.0))
    real_pgrid_max = float(cfg_net.get('pgrid_max_kw', 1e9))

    carbon = CarbonMarket(cfg_carbon, emission_baseline_t=1.0)
    carbon.total_allowance = 0.0

    # 预分配按位写入（HANDOVER 坑 5：禁止 append 导致时间轴左移）
    lmp_mat = np.full((T, net.n_bus), np.nan)
    v2_min_arr = np.full(T, np.nan)
    v2_max_arr = np.full(T, np.nan)
    pgrid_arr = np.full(T, np.nan)
    max_loading_arr = np.full(T, np.nan)
    relax_total = 0.0
    n_solved = 0
    da_overload_hours = 0
    da_blocking_hours = 0
    cp_final = float(carbon.price)
    # 含碳边际成本作为统一日前出清基准；无碳耦合基线（enable_carbon=False）
    # 使用裸购电基准 c_grid（0.45），不叠加碳成本，确保电碳消融彻底。
    if flags['enable_carbon']:
        c_grid = carbon_adjusted_price(
            cfg_net.get('c_grid', 0.45), cfg_carbon['eta_grid'], cfg_carbon['price_init'])
    else:
        c_grid = float(cfg_net.get('c_grid', 0.45))
    # cfg 内的 c_grid 必须与 bid_price 一致，否则「VPP 报价含碳、电网成本不含碳」，
    # clearing 的 LMP 保护会把价格压回 0.45，出清行为变形。
    cfg_clear['c_grid'] = c_grid

    for t in range(T):
        scale = float(scn['load'][t])
        pl = net.p_load * scale
        ql = net.q_load * scale
        ub = np.maximum(bids[:, t] * 1000.0, 10.0)
        lb = np.minimum(bids[:, t] * 1000.0, -10.0)
        r = clear_market(net, nodes, np.full(nA, c_grid), lb, ub, pl, ql, cfg_clear)
        if not r['ok']:
            continue
        n_solved += 1
        lmp_mat[t] = r['lmp']
        v2_min_arr[t] = float(r['v2'].min())
        v2_max_arr[t] = float(r['v2'].max())
        pgrid_arr[t] = float(r['pgrid_kw'])
        relax_total += float(r['relax_v'] + r['relax_l'])

        # 始终按真实馈线/变压器容量核验物理过载
        br_loading = np.abs(r['pbr_pu']) / np.maximum(real_smax_pu, 1e-9)
        max_load_t = float(br_loading.max())
        max_loading_arr[t] = max_load_t
        if max_load_t > 1.0 + 1e-4 or float(r['pgrid_kw']) > real_pgrid_max + 1e-3:
            da_overload_hours += 1
        if float(r['lmp'].max() - r['lmp'].min()) > 1e-3:
            da_blocking_hours += 1

        if flags['enable_carbon'] and t in (8, 16, 22):
            buy = np.maximum(-r['pnet_kw'], 0.0) / 1000.0
            em = cfg_carbon['eta_grid'] * buy * 1.0
            cm = float(scn['carbon_mult'])
            cp_final, _, _, _ = carbon.clear(
                np.array([em.sum() * 0.12 * cm]),
                np.array([em.sum() * 0.06]),
                w_idx=t,
            )

    valid = ~np.isnan(lmp_mat[:, 0])
    lmp_mean = float(np.nanmean(lmp_mat)) if np.any(valid) else None
    spreads = np.nanmax(lmp_mat, axis=1) - np.nanmin(lmp_mat, axis=1) if np.any(valid) else np.array([0.0])
    lmp_spread_max = float(np.nanmax(spreads)) if np.any(valid) else None
    vmin = float(np.sqrt(max(np.nanmin(v2_min_arr), 1e-9))) if np.any(valid) else None
    vmax = float(np.sqrt(max(np.nanmax(v2_max_arr), 1e-9))) if np.any(valid) else None

    return dict(
        scenario=scenario,
        scenario_cn=SCN_CN.get(scenario, scenario),
        mode=mode,
        mode_cn=MODE_CN[mode],
        da_method=flags['da_method'],
        enable_network=flags['enable_network'],
        enable_carbon=flags['enable_carbon'],
        n_periods_solved=n_solved,
        da_lmp_mean=round(lmp_mean, 4) if lmp_mean is not None else None,
        da_lmp_spread_max=round(lmp_spread_max, 4) if lmp_spread_max is not None else None,
        da_blocking_hours=da_blocking_hours,
        da_physical_overload_hours=da_overload_hours,
        da_max_branch_loading=round(float(np.nanmax(max_loading_arr)), 4) if np.any(valid) else None,
        da_vmin=round(vmin, 4) if vmin is not None else None,
        da_vmax=round(vmax, 4) if vmax is not None else None,
        da_relax_total=float(relax_total),
        da_carbon_price_final=round(cp_final, 2),
        da_bid_total_mwh=round(float(bids.sum()), 3),
        da_runtime_s=round(time.perf_counter() - t0, 3),
    )


def run_intraday_ablation(scenario='load_peak', mode='full', policy='rule', seed=42):
    """运行 96 步日内消融实验，返回统一口径指标 dict。"""
    t0 = time.perf_counter()
    flags = _mode_flags(mode)
    env = MarketEnv(
        scenario=scenario,
        seed=seed,
        enable_network=flags['enable_network'],
        enable_carbon=flags['enable_carbon'],
    )
    env.reset(seed=seed)
    pol_fn = get_policy(policy)

    retail_total = 0.0
    v_viol_steps = 0
    vmin_all, vmax_all = 10.0, 0.0
    max_loading = 0.0
    overload_steps = 0
    last_info = {}

    for step in range(env.T):
        acts = pol_fn(env)
        _, _, term, _, info = env.step(acts)
        last_info = info
        retail_total += (
            sum(env._avail_load[i, step] for i in range(env.n_agents))
            * 1000.0 * RETAIL_PRICE * env.dt
        )
        vmin_all = min(vmin_all, float(info['Vmin']))
        vmax_all = max(vmax_all, float(info['Vmax']))
        if float(info['Vmin']) < VMIN or float(info['Vmax']) > VMAX:
            v_viol_steps += 1
        ld = env.loading_series[-1]
        step_max = float(np.max(ld)) if len(ld) else 0.0
        max_loading = max(max_loading, step_max)
        if step_max > 1.0 + 1e-4:
            overload_steps += 1
        if term:
            break

    market_profit = float(env.profit.sum())
    net_profit = retail_total + market_profit
    emission_total = float(sum(v.emission_cum for v in env.vpps))
    shortfall_total = float(env._carbon_shortfall.sum())
    # 无碳耦合时计算「如果按 300 元/t 履约本应承担的隐性缺额成本」，便于对比
    implied_carbon_penalty = float(sum(env.carbon.settle(float(x)) for x in env._carbon_shortfall))

    return dict(
        id_policy=policy,
        id_net_profit_yuan=round(net_profit, 1),
        id_market_profit_yuan=round(market_profit, 1),
        id_retail_revenue_yuan=round(retail_total, 1),
        id_carbon_cash_yuan=round(float(env._carbon_cash_cum), 2),
        id_carbon_penalty_yuan=round(float(env._carbon_penalty), 2),
        id_implied_carbon_penalty_yuan=round(implied_carbon_penalty, 2),
        id_carbon_shortfall_t=round(shortfall_total, 4),
        id_emission_t=round(emission_total, 4),
        id_carbon_price_final=round(float(last_info.get('carbon_price', env.carbon.price)), 2),
        id_vmin=round(vmin_all, 4),
        id_vmax=round(vmax_all, 4),
        id_v_viol_hours=round(v_viol_steps * env.dt, 2),
        id_max_loading=round(max_loading, 4),
        id_overload_steps=overload_steps,
        id_runtime_s=round(time.perf_counter() - t0, 3),
    )


def run_all_ablations(scenarios=None, modes=None, seed=42, radius=1.0,
                      policy='rule', save=True, verbose=True):
    """在多场景下运行全部机制消融基线，可选写入 outputs/ablation_compare.*。"""
    scenarios = scenarios or ['normal', 'load_peak', 'carbon_volatile', 'extreme_dev']
    modes = modes or list(ABLATION_MODES)
    rows = []
    for scn in scenarios:
        for mode in modes:
            da = run_day_ahead_ablation(scn, mode, seed=seed, radius=radius)
            id_ = run_intraday_ablation(scn, mode, policy=policy, seed=seed)
            row = {**da, **id_}
            rows.append(row)
            if verbose:
                print('[%-15s | %-10s] DA_LMP=%.4f(价差%.4f,物理过载%dh) | '
                      'ID净收益=%.1f元 碳价=%.2f 碳缺额=%.3ft Vmin=%.4f'
                      % (scn, mode,
                         row['da_lmp_mean'] or 0.0,
                         row['da_lmp_spread_max'] or 0.0,
                         row['da_physical_overload_hours'],
                         row['id_net_profit_yuan'],
                         row['id_carbon_price_final'],
                         row['id_carbon_shortfall_t'],
                         row['id_vmin']))

    if save and rows:
        out_csv = C.out_path('ablation_compare.csv')
        fields = list(rows[0].keys())
        with open(out_csv, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
        out_json = C.out_path('ablation_compare.json')
        with open(out_json, 'w', encoding='utf-8') as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)
    return rows
