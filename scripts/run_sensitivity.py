# -*- coding: utf-8 -*-
r"""附录 E 关键参数敏感性分析（低 / 中 / 高三档，共 5 组）。

对应申报书附录 E：
    1. 碳价：低(50) / 中(80) / 高(150) 元/t
    2. 新能源渗透率：低(scale=0.15) / 中(0.25) / 高(0.35)
    3. 线路容量：宽松(smax_scale=0.50) / 正常(0.35) / 受限(0.28)
    4. 预测误差：小(0.5×) / 中(1.0×) / 大(2.0×) — 对比确定性与均值鲁棒的降本与 CVaR95
    5. 储能与需求响应能力：低(0.5×) / 中(1.0×) / 高(1.5×)

运行：
    .\.venv\Scripts\python.exe scripts/run_sensitivity.py
输出：
    outputs/sensitivity/sensitivity_results.csv
    outputs/sensitivity/sensitivity_results.json
    outputs/sensitivity/fig_sensitivity.png
"""
import argparse
import copy
import csv
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from baselines.ablations import RETAIL_PRICE                         # noqa: E402
from day_ahead.clearing import clear_market                          # noqa: E402
from day_ahead.robust_bid import day_ahead_bid                       # noqa: E402
from envs import config as C                                         # noqa: E402
from envs.carbon_market import carbon_adjusted_price                # noqa: E402
from envs.distflow import VMAX, VMIN                                 # noqa: E402
from envs.ieee33 import load_network                                 # noqa: E402
from envs.market_env import MarketEnv, build_scenario                # noqa: E402
from policies.registry import get as get_policy                      # noqa: E402
from scripts.compare_methods import C_DEV_LOW, cvar95                # noqa: E402
from scripts.run_day_ahead import make_error_samples                 # noqa: E402


def _run_intraday(scenario, cfg_net, cfg_vpp, cfg_carbon, cfg_scn,
                  seed=42, policy='rule'):
    env = MarketEnv(cfg_net=cfg_net, cfg_vpp=cfg_vpp,
                    cfg_carbon=cfg_carbon, cfg_scn=cfg_scn,
                    scenario=scenario, seed=seed)
    env.reset(seed=seed)
    pol_fn = get_policy(policy)

    retail = 0.0
    v_viol = 0
    vmin, vmax = 10.0, 0.0
    curtail_mwh = 0.0
    mt_mwh = 0.0
    for step in range(env.T):
        acts = pol_fn(env)
        _, _, term, _, info = env.step(acts)
        retail += (
            sum(env._avail_load[i, step] for i in range(env.n_agents))
            * 1000.0 * RETAIL_PRICE * env.dt
        )
        vmin = min(vmin, float(info['Vmin']))
        vmax = max(vmax, float(info['Vmax']))
        if float(info['Vmin']) < VMIN or float(info['Vmax']) > VMAX:
            v_viol += 1
        if term:
            break
    # 累计燃气/弃电从各 VPP 历史估算（如未单独记录则以排放与持仓衡量）
    emission = float(sum(v.emission_cum for v in env.vpps))
    shortfall = float(env._carbon_shortfall.sum())
    net_profit = retail + float(env.profit.sum())
    return dict(
        net_profit_yuan=round(net_profit, 1),
        carbon_price_final=round(float(env.carbon.price), 2),
        carbon_cash_yuan=round(float(env._carbon_cash_cum), 2),
        carbon_penalty_yuan=round(float(env._carbon_penalty), 2),
        carbon_shortfall_t=round(shortfall, 4),
        emission_t=round(emission, 4),
        vmin=round(vmin, 4),
        vmax=round(vmax, 4),
        v_viol_hours=round(v_viol * env.dt, 2),
    )


def _run_da_clearing(scenario, cfg_net, cfg_vpp, cfg_scn, seed=42, radius=1.0):
    rng = np.random.default_rng(seed)
    net = load_network(C.ROOT)
    scn = build_scenario(scenario, cfg_scn, rng)
    T = int(cfg_net['T_da'])
    nA = len(cfg_vpp['vpps'])
    nodes = [v['node'] - 1 for v in cfg_vpp['vpps']]
    vpp_load_base = np.array([
        (v['pv'] + v['wt']) * cfg_vpp['scale'] * cfg_vpp['load_ratio']
        for v in cfg_vpp['vpps']
    ])
    sigma = cfg_scn['err_sigma']
    n_s = int(cfg_scn['n_train'])

    bids = np.zeros((nA, T))
    for i, v in enumerate(cfg_vpp['vpps']):
        pv_fc = v['pv'] * cfg_vpp['scale'] * scn['pv']
        wt_fc = v['wt'] * cfg_vpp['scale'] * scn['wt']
        ld_fc = vpp_load_base[i] * scn['load'] / max(np.mean(scn['load']), 1e-9) * 0.6
        r_pv = make_error_samples(rng, n_s, T, sigma['pv'])
        r_wt = make_error_samples(rng, n_s, T, sigma['wt'])
        r_ld = make_error_samples(rng, n_s, T, sigma['load'])
        res = day_ahead_bid(v, pv_fc, wt_fc, ld_fc, r_pv, r_wt, r_ld,
                            cfg_vpp, radius=radius, method='mean_robust')
        bids[i] = res['p_bid']

    # 含碳边际成本作为统一日前出清基准（与主流程一致）
    cfg_carbon = C.load_carbon_cfg()
    c_grid = carbon_adjusted_price(
        cfg_net.get('c_grid', 0.45), cfg_carbon['eta_grid'], cfg_carbon['price_init'])
    # cfg 内的 c_grid 必须与 bid_price 一致：否则「VPP 报价含碳、电网成本不含碳」，
    # clearing 的 pgrid 成本与 LMP 保护会用回 0.45，出清行为变形。
    cfg_t = dict(cfg_net)
    cfg_t['c_grid'] = c_grid
    lmp_mat = np.full((T, net.n_bus), np.nan)
    v2_min = np.full(T, np.nan)
    relax = 0.0
    blocking_hours = 0
    for t in range(T):
        scale = float(scn['load'][t])
        ub = np.maximum(bids[:, t] * 1000.0, 10.0)
        lb = np.minimum(bids[:, t] * 1000.0, -10.0)
        r = clear_market(net, nodes, np.full(nA, c_grid), lb, ub,
                         net.p_load * scale, net.q_load * scale, cfg_t)
        if not r['ok']:
            continue
        lmp_mat[t] = r['lmp']
        v2_min[t] = float(r['v2'].min())
        relax += float(r['relax_v'] + r['relax_l'])
        if float(r['lmp'].max() - r['lmp'].min()) > 1e-3:
            blocking_hours += 1
    spreads = np.nanmax(lmp_mat, axis=1) - np.nanmin(lmp_mat, axis=1)
    return dict(
        lmp_mean=round(float(np.nanmean(lmp_mat)), 4),
        lmp_spread_max=round(float(np.nanmax(spreads)), 4),
        blocking_hours=blocking_hours,
        relax_total=float(relax),
        da_vmin=round(float(np.sqrt(max(np.nanmin(v2_min), 1e-9))), 4),
    )


def _eval_error_mc(err_mult, n_days=10, radius=0.75):
    """不同预测误差倍数下，确定性 vs 均值鲁棒的蒙特卡洛成本与 CVaR95。"""
    cfg_net = C.load_network_cfg()
    cfg_vpp = C.load_vpp_cfg()
    cfg_scn = C.load_scenario_cfg()
    net = load_network(C.ROOT)
    T = int(cfg_net['T_da'])
    nA = len(cfg_vpp['vpps'])
    nodes = [v['node'] - 1 for v in cfg_vpp['vpps']]
    sigma = cfg_scn['err_sigma']
    n_s = int(cfg_scn['n_train'])
    # 含碳边际成本作为统一日前出清基准（与主流程一致）
    cfg_carbon = C.load_carbon_cfg()
    c_grid = carbon_adjusted_price(
        cfg_net.get('c_grid', 0.45), cfg_carbon['eta_grid'], cfg_carbon['price_init'])
    c_imb = float(cfg_net['c_imb'])
    vpp_load_base = np.array([
        (v['pv'] + v['wt']) * cfg_vpp['scale'] * cfg_vpp['load_ratio']
        for v in cfg_vpp['vpps']
    ])

    totals = {'det': [], 'mean_robust': []}
    for method in ('det', 'mean_robust'):
        for seed in range(n_days):
            rng = np.random.default_rng(seed)
            scn = build_scenario('extreme_dev', cfg_scn, rng)
            bids = np.zeros((nA, T))
            fc_pv, fc_wt, fc_ld = np.zeros((nA, T)), np.zeros((nA, T)), np.zeros((nA, T))
            for i, v in enumerate(cfg_vpp['vpps']):
                fc_pv[i] = v['pv'] * cfg_vpp['scale'] * scn['pv']
                fc_wt[i] = v['wt'] * cfg_vpp['scale'] * scn['wt']
                fc_ld[i] = vpp_load_base[i] * scn['load'] / max(np.mean(scn['load']), 1e-9) * 0.6
                r_pv = make_error_samples(rng, n_s, T, sigma['pv'])
                r_wt = make_error_samples(rng, n_s, T, sigma['wt'])
                r_ld = make_error_samples(rng, n_s, T, sigma['load'])
                res = day_ahead_bid(v, fc_pv[i], fc_wt[i], fc_ld[i], r_pv, r_wt, r_ld,
                                    cfg_vpp, radius=radius, method=method)
                bids[i] = res['p_bid']
            da_cost = 0.0
            for t in range(T):
                scale_t = float(scn['load'][t])
                ub = np.maximum(bids[:, t] * 1000.0, 10.0)
                lb = np.minimum(bids[:, t] * 1000.0, -10.0)
                r = clear_market(net, nodes, np.full(nA, c_grid), lb, ub,
                                 net.p_load * scale_t, net.q_load * scale_t,
                                 dict(cfg_net, c_grid=c_grid))
                if r['ok']:
                    for i in range(nA):
                        da_cost -= r['lmp'][nodes[i]] * bids[i, t] * 1000.0
            imb_cost = 0.0
            for i in range(nA):
                e_pv = rng.standard_normal(T) * sigma['pv'] * err_mult
                e_wt = rng.standard_normal(T) * sigma['wt'] * err_mult
                e_ld = rng.standard_normal(T) * sigma['load'] * err_mult
                real_net = fc_pv[i] * (1 + e_pv) + fc_wt[i] * (1 + e_wt) - fc_ld[i] * (1 + e_ld)
                imb = real_net - bids[i]
                for t in range(T):
                    if imb[t] < 0:
                        imb_cost += c_imb * abs(imb[t]) * 1000.0
                    else:
                        imb_cost -= C_DEV_LOW * imb[t] * 1000.0
            totals[method].append(da_cost + imb_cost)

    det_mean = float(np.mean(totals['det']))
    rob_mean = float(np.mean(totals['mean_robust']))
    saving_pct = (det_mean - rob_mean) / max(abs(det_mean), 1e-9) * 100.0
    return dict(
        det_cost_mean=round(det_mean, 1),
        rob_cost_mean=round(rob_mean, 1),
        saving_pct=round(saving_pct, 2),
        det_cvar95=round(cvar95(totals['det']), 1),
        rob_cvar95=round(cvar95(totals['mean_robust']), 1),
    )


def run_all_sensitivity(seed=42, n_days_mc=10, make_plot=True, verbose=True):
    """执行附录 E 全部 5 组敏感性分析，写入 outputs/sensitivity/。"""
    base_net = C.load_network_cfg()
    base_vpp = C.load_vpp_cfg()
    base_carbon = C.load_carbon_cfg()
    base_scn = C.load_scenario_cfg()

    rows = []

    # 1) 碳价敏感性（低/中/高）
    for level, p_init, p_cap in [('低(50元/t)', 50.0, 120.0),
                                 ('中(80元/t)', 80.0, 150.0),
                                 ('高(150元/t)', 150.0, 300.0)]:
        cc = copy.deepcopy(base_carbon)
        cc['price_init'] = p_init
        cc['price_cap'] = p_cap
        m = _run_intraday('carbon_volatile', base_net, base_vpp, cc, base_scn, seed=seed)
        rows.append(dict(
            group='碳价水平', scenario='carbon_volatile', level=level, param=p_init,
            primary_metric_name='日内净收益(元)', primary_metric=m['net_profit_yuan'],
            secondary_metric_name='碳价终值(元/t)', secondary_metric=m['carbon_price_final'],
            detail=m,
        ))

    # 2) 新能源渗透率敏感性（低/中/高）
    for level, sc in [('低(scale=0.15)', 0.15),
                      ('中(scale=0.25)', 0.25),
                      ('高(scale=0.35)', 0.35)]:
        cv = copy.deepcopy(base_vpp)
        cv['scale'] = sc
        m = _run_intraday('pv_high', base_net, cv, base_carbon, base_scn, seed=seed)
        rows.append(dict(
            group='新能源渗透率', scenario='pv_high', level=level, param=sc,
            primary_metric_name='日内净收益(元)', primary_metric=m['net_profit_yuan'],
            secondary_metric_name='最低电压(p.u.)', secondary_metric=m['vmin'],
            detail=m,
        ))

    # 3) 线路容量敏感性（宽松/正常/受限）
    for level, sm in [('宽松(0.50)', 0.50),
                      ('正常(0.35)', 0.35),
                      ('受限(0.28)', 0.28)]:
        cn = copy.deepcopy(base_net)
        cn['smax_scale'] = sm
        m = _run_da_clearing('load_peak', cn, base_vpp, base_scn, seed=seed)
        rows.append(dict(
            group='线路容量', scenario='load_peak', level=level, param=sm,
            primary_metric_name='阻塞时段数(h)', primary_metric=m['blocking_hours'],
            secondary_metric_name='最大节点价差(元/kWh)', secondary_metric=m['lmp_spread_max'],
            detail=m,
        ))

    # 4) 预测误差敏感性（小/中/大）
    for level, em in [('小(0.8×)', 0.8),
                      ('中(1.5×)', 1.5),
                      ('大(2.2×)', 2.2)]:
        m = _eval_error_mc(em, n_days=n_days_mc)
        rows.append(dict(
            group='预测误差幅度', scenario='extreme_dev', level=level, param=em,
            primary_metric_name='均值鲁棒相对降本(%)', primary_metric=m['saving_pct'],
            secondary_metric_name='均值鲁棒CVaR95(元)', secondary_metric=m['rob_cvar95'],
            detail=m,
        ))

    # 5) 储能与需求响应能力敏感性（低/中/高）
    for level, flex in [('低(0.5×)', 0.5),
                        ('中(1.0×)', 1.0),
                        ('高(1.5×)', 1.5)]:
        cv = copy.deepcopy(base_vpp)
        for v in cv['vpps']:
            v['ess_p'] = round(v['ess_p'] * flex, 4)
            v['ess_e'] = round(v['ess_e'] * flex, 4)
            v['dr'] = round(v['dr'] * flex, 4)
        m = _run_intraday('load_peak', base_net, cv, base_carbon, base_scn, seed=seed)
        rows.append(dict(
            group='储能与DR容量', scenario='load_peak', level=level, param=flex,
            primary_metric_name='日内净收益(元)', primary_metric=m['net_profit_yuan'],
            secondary_metric_name='碳缺额(t)', secondary_metric=m['carbon_shortfall_t'],
            detail=m,
        ))

    csv_path = C.out_path('sensitivity', 'sensitivity_results.csv')
    with open(csv_path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=[
            'group', 'scenario', 'level', 'param',
            'primary_metric_name', 'primary_metric',
            'secondary_metric_name', 'secondary_metric',
        ])
        w.writeheader()
        for r in rows:
            w.writerow({k: r[k] for k in w.fieldnames})

    json_path = C.out_path('sensitivity', 'sensitivity_results.json')
    with open(json_path, 'w', encoding='utf-8') as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)

    if verbose:
        print('=' * 86)
        print('附录 E 关键参数敏感性分析结果')
        print('=' * 86)
        for r in rows:
            print('[%-8s | %-12s] %s = %s | %s = %s'
                  % (r['group'], r['level'],
                     r['primary_metric_name'], r['primary_metric'],
                     r['secondary_metric_name'], r['secondary_metric']))
        print('-' * 86)
        print('已写入：%s' % csv_path)

    if make_plot:
        _plot_sensitivity(rows, C.out_path('sensitivity', 'fig_sensitivity.png'))

    return rows


def _plot_sensitivity(rows, out_png):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    # 与平台 Lovable 暖奶油主题统一，同时按系统选择中文字体避免 Linux 日志刷屏
    cream, charcoal, muted, line = '#f7f4ed', '#1c1c1c', '#5f5f5d', '#eceae4'
    plt.rcParams['font.sans-serif'] = (
        ['Microsoft YaHei', 'SimHei', 'DejaVu Sans']
        if sys.platform.startswith('win')
        else ['WenQuanYi Zen Hei', 'Noto Sans CJK SC', 'DejaVu Sans']
    )
    plt.rcParams['font.family'] = 'sans-serif'
    plt.rcParams['axes.unicode_minus'] = False
    plt.rcParams['figure.facecolor'] = cream
    plt.rcParams['axes.facecolor'] = cream
    plt.rcParams['text.color'] = charcoal
    plt.rcParams['axes.labelcolor'] = muted
    plt.rcParams['xtick.color'] = muted
    plt.rcParams['ytick.color'] = muted

    groups = []
    for r in rows:
        if r['group'] not in groups:
            groups.append(r['group'])

    fig, axes = plt.subplots(1, len(groups), figsize=(3.4 * len(groups), 3.7), dpi=150)
    if len(groups) == 1:
        axes = [axes]
    # 暖石 → 赭金 → 砖红：低/中/高三档递进，与全站图表色板一致
    colors = ['#8c877c', '#a8743f', '#b4553f']
    for ax, g in zip(axes, groups):
        sub = [r for r in rows if r['group'] == g]
        labels = [r['level'] for r in sub]
        vals = [float(r['primary_metric']) for r in sub]
        bars = ax.bar(range(len(vals)), vals, color=colors[:len(vals)], width=0.52, alpha=0.92)
        ax.set_xticks(range(len(vals)))
        ax.set_xticklabels(labels, fontsize=7.8, rotation=10)
        ax.set_title(g, fontsize=10, fontweight='semibold', color=charcoal, pad=10)
        ax.set_ylabel(sub[0]['primary_metric_name'], fontsize=8.2)
        ax.grid(axis='y', linestyle='-', lw=0.7, alpha=0.65, color=line)
        ax.set_axisbelow(True)
        for s in ('top', 'right'):
            ax.spines[s].set_visible(False)
        ax.spines['left'].set_color(line)
        ax.spines['bottom'].set_color(line)
        # 给顶部数值留出充足留白，避免压住子图标题
        lo, hi = min(vals + [0.0]), max(vals + [0.0])
        span = max(hi - lo, 1.0)
        ax.set_ylim(lo - (span * 0.14 if lo < 0 else 0.0), hi + span * 0.22)
        if lo < 0:
            ax.axhline(0, color=muted, lw=0.8, alpha=0.6)
        for b, v in zip(bars, vals):
            fmt = '%d' if abs(v - round(v)) < 1e-6 and abs(v) >= 1 else '%.2f'
            va = 'bottom' if v >= 0 else 'top'
            dy = span * 0.03 if v >= 0 else -span * 0.03
            ax.text(b.get_x() + b.get_width() / 2, v + dy, fmt % v,
                    ha='center', va=va, fontsize=8, color=charcoal)
    fig.suptitle('关键参数敏感性分析（申报书附录 E）',
                 fontsize=11.5, fontweight='semibold', color=charcoal, y=1.01)
    fig.tight_layout()
    fig.savefig(out_png, bbox_inches='tight', facecolor=cream)
    plt.close(fig)


def main():
    p = argparse.ArgumentParser(description='运行申报书附录 E 五组敏感性分析')
    p.add_argument('--seed', type=int, default=42)
    p.add_argument('--n-days', type=int, default=10, help='预测误差组的蒙特卡洛天数')
    p.add_argument('--no-plot', action='store_true', help='仅导出 CSV/JSON，不绘图')
    args = p.parse_args()
    run_all_sensitivity(seed=args.seed, n_days_mc=args.n_days,
                        make_plot=not args.no_plot, verbose=True)


if __name__ == '__main__':
    main()
