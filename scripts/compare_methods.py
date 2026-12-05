# -*- coding: utf-8 -*-
"""方法对比：确定性 / 传统鲁棒 / 均值鲁棒，在五个场景下的真实成本。

结算规则（按真实市场两结算制，修掉了上一版的两个漏洞）：

    日前合同：按申报量 P_da 与出清价结算
        卖出（P_da>0）→ 收入；买入（P_da<0）→ 支出
        【修复1】上一版符号写反，把购电支出显示成了负成本

    实时偏差 imb = 实际净出力 - 申报量
        少报（imb<0）→ 缺额按偏差价 c_imb=1.20 元/kWh 补购（罚）
        多发（imb>0）→ 多余电量按 0.10 元/kWh 低价回收
        【修复2】上一版多发按上网价 0.32 结算，等于奖励"故意往低报"，
                传统鲁棒靠这个漏洞白赚 600%，那不是鲁棒性，是赌预测偏低

    实际偏差幅度按场景区分：正常日实际比预期准（0.8σ），
    极端偏差日实际比预期差（2.0σ）——鲁棒的价值只能在后者体现。

公平性：同一场景下三种方法用同一批随机数实现偏差，
        面对的"老天爷"完全相同，差别只在申报策略。

运行：python scripts/compare_methods.py
输出：outputs/method_compare.csv、outputs/method_compare.json
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from day_ahead.clearing import clear_market                        # noqa: E402
from day_ahead.robust_bid import day_ahead_bid                     # noqa: E402
from envs import config as C                                       # noqa: E402
from envs.carbon_market import carbon_adjusted_price               # noqa: E402
from envs.ieee33 import load_network                               # noqa: E402
from envs.market_env import build_scenario                         # noqa: E402
from scripts.run_day_ahead import make_error_samples               # noqa: E402

METHODS = ['det', 'box', 'mean_robust']
METHOD_CN = {'det': '确定性', 'box': '传统鲁棒', 'mean_robust': '均值鲁棒',
             'regret': '遗憾鲁棒'}
SCN_CN = {'normal': '正常日', 'pv_high': '光伏大发日', 'load_peak': '负荷高峰日',
          'carbon_volatile': '碳价波动日', 'extreme_dev': '极端偏差日'}

# 实际偏差相对训练样本的放大倍数：正常日更准，极端日更差
ACTUAL_ERR_SCALE = {'normal': 0.8, 'pv_high': 1.0, 'load_peak': 1.2,
                    'carbon_volatile': 1.0, 'extreme_dev': 2.0}

C_DEV_LOW = 0.10        # 多发电量回收价 元/kWh（远低于合同价，堵"故意低报"漏洞）


def run_one(scenario, method, seed=42, radius=1.0, gamma=None):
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
    sigma = cfg_scn['err_sigma']
    n_s = int(cfg_scn['n_train'])
    c_imb = float(cfg_net['c_imb'])

    vpp_load_base = np.array([(v['pv'] + v['wt']) * cfg_vpp['scale']
                              * cfg_vpp['load_ratio'] for v in cfg_vpp['vpps']])

    bids = np.zeros((nA, T))
    fc_pv = np.zeros((nA, T))
    fc_wt = np.zeros((nA, T))
    fc_ld = np.zeros((nA, T))
    for i, v in enumerate(cfg_vpp['vpps']):
        fc_pv[i] = v['pv'] * cfg_vpp['scale'] * scn['pv']
        fc_wt[i] = v['wt'] * cfg_vpp['scale'] * scn['wt']
        fc_ld[i] = vpp_load_base[i] * scn['load'] / max(np.mean(scn['load']), 1e-9) * 0.6
        r_pv = make_error_samples(rng, n_s, T, sigma['pv'])
        r_wt = make_error_samples(rng, n_s, T, sigma['wt'])
        r_ld = make_error_samples(rng, n_s, T, sigma['load'])
        res = day_ahead_bid(v, fc_pv[i], fc_wt[i], fc_ld[i], r_pv, r_wt, r_ld,
                            cfg_vpp, radius=radius, method=method, gamma=gamma)
        bids[i] = res['p_bid']

    # ---- 日前出清与合同结算 ----
    da_cost = 0.0
    pgrid_total = 0.0
    lmp_node = np.zeros((nA, T))
    for t in range(T):
        scale_t = float(scn['load'][t])
        # 含碳边际成本（与 run_day_ahead / run_pipeline 同口径）。
        # 对比脚本关注「方法差异」，碳价统一取初值 price_init，保证各方法同一基准；
        # 必须同步写入 cfg_t['c_grid']，避免 VPP 含碳报价与电网裸电价口径错位。
        lam = carbon_adjusted_price(cfg_net.get('c_grid', 0.45),
                                    cfg_carbon['eta_grid'],
                                    cfg_carbon['price_init'])
        cfg_t = dict(cfg_net)
        cfg_t['c_grid'] = lam
        ub = np.maximum(bids[:, t] * 1000.0, 10.0)
        lb = np.minimum(bids[:, t] * 1000.0, -10.0)
        r = clear_market(net, nodes, np.full(nA, lam), lb, ub,
                         net.p_load * scale_t, net.q_load * scale_t, cfg_t)
        if r['ok']:
            pgrid_total += r['pgrid_kw']
            for i in range(nA):
                lmp_node[i, t] = r['lmp'][nodes[i]]
                # 合同结算：卖出为收入（负成本），买入为支出
                da_cost -= r['lmp'][nodes[i]] * bids[i, t] * 1000.0

    # ---- 实现偏差并结算（同一批随机数）----
    err_scale = ACTUAL_ERR_SCALE[scenario]
    imb_cost = 0.0
    short_mwh = 0.0
    excess_mwh = 0.0
    for i, v in enumerate(cfg_vpp['vpps']):
        e_pv = rng.standard_normal(T) * sigma['pv'] * err_scale
        e_wt = rng.standard_normal(T) * sigma['wt'] * err_scale
        e_ld = rng.standard_normal(T) * sigma['load'] * err_scale
        real_net = (fc_pv[i] * (1 + e_pv) + fc_wt[i] * (1 + e_wt)
                    - fc_ld[i] * (1 + e_ld))
        imb = real_net - bids[i]
        for t in range(T):
            if imb[t] < 0:
                imb_cost += c_imb * abs(imb[t]) * 1000.0
                short_mwh += abs(imb[t])
            else:
                imb_cost -= C_DEV_LOW * imb[t] * 1000.0
                excess_mwh += imb[t]

    total = da_cost + imb_cost
    return dict(
        scenario=scenario, scenario_cn=SCN_CN[scenario], method=method,
        method_cn=METHOD_CN[method],
        da_cost=round(da_cost, 1),
        imb_cost=round(imb_cost, 1),
        total_cost=round(total, 1),
        short_mwh=round(short_mwh, 2),
        excess_mwh=round(excess_mwh, 2),
        pgrid_kwh=round(pgrid_total, 0),
    )


def cvar95(x):
    x = np.sort(np.asarray(x, dtype=float))[::-1]
    k = max(1, int(np.ceil(0.05 * len(x))))
    return float(np.mean(x[:k]))


def monte_carlo(scenario='extreme_dev', n_days=20, radius=0.75):
    """多随机日评估：平均成本、波动、尾部风险（CVaR95）。

    申报书的量化承诺应对应这里的口径：
        「预测偏差场景下运行成本降低 X%」→ 平均成本对比
        「尾部风险（CVaR）有改善」→ CVaR95 对比
    """
    print('\n' + '=' * 84)
    print('蒙特卡洛评估：%s · %d 个随机日 · 均值鲁棒半径 %.2f'
          % (SCN_CN[scenario], n_days, radius))
    print('=' * 84)
    print('%-10s %10s %10s %10s %10s %10s'
          % ('方法', '平均成本', '标准差', '最差日', 'CVaR95', '少报MWh'))
    res = {}
    for name, m, rad in [('确定性', 'det', 1.0),
                         ('均值鲁棒', 'mean_robust', radius),
                         ('传统鲁棒', 'box', 1.0)]:
        tot, short = [], []
        for seed in range(n_days):
            r = run_one(scenario, m, seed=seed, radius=rad)
            tot.append(r['total_cost'])
            short.append(r['short_mwh'])
        tot = np.array(tot)
        res[name] = tot
        print('%-10s %+10.0f %10.0f %+10.0f %+10.0f %10.2f'
              % (name, tot.mean(), tot.std(), tot.max(), cvar95(tot),
                 float(np.mean(short))))

    d, r_ = res['确定性'], res['均值鲁棒']
    print('\n均值鲁棒 vs 确定性：')
    print('  平均成本: %+.0f 元（%+.1f%%）'
          % (r_.mean() - d.mean(), (r_.mean() - d.mean()) / abs(d.mean()) * 100))
    print('  CVaR95:   %+.0f 元（%+.1f%%）'
          % (cvar95(r_) - cvar95(d),
             (cvar95(r_) - cvar95(d)) / abs(cvar95(d)) * 100))
    print('  最差日:   %+.0f 元' % (r_.max() - d.max()))
    print('  跑赢天数: %d / %d' % (int(np.sum(r_ < d)), n_days))
    return res


def main():
    print('=' * 84)
    print('方法对比（修复结算规则后）：日前合同 + 实时偏差，同一批随机实现')
    print('  少报按 1.20 元/kWh 补购；多发按 0.10 元/kWh 回收')
    print('=' * 84)
    rows = []
    for scn in SCN_CN:
        for m in METHODS:
            r = run_one(scn, m)
            rows.append(r)
            print('%-8s %-5s 合同 %+10.0f  偏差 %+9.0f  合计 %+10.0f 元'
                  '  (少报 %.2f / 多发 %.2f MWh)'
                  % (r['scenario_cn'], r['method_cn'], r['da_cost'],
                     r['imb_cost'], r['total_cost'], r['short_mwh'], r['excess_mwh']))
        print('-' * 84)

    print('\n【单次实现】仅供查看明细，不足以下结论——换一天结果可能反转。')

    out_csv = C.out_path('method_compare.csv')
    with open(out_csv, 'w', encoding='utf-8') as f:
        f.write('场景,方法,合同电费_元,偏差电费_元,合计_元,少报_MWh,多发_MWh,上级购电_kWh\n')
        for r in rows:
            f.write('%s,%s,%.1f,%.1f,%.1f,%.2f,%.2f,%.0f\n'
                    % (r['scenario_cn'], r['method_cn'], r['da_cost'], r['imb_cost'],
                       r['total_cost'], r['short_mwh'], r['excess_mwh'], r['pgrid_kwh']))
    print('\n已保存（单次）：%s' % out_csv)

    # ---- 多天蒙特卡洛：这才是可以写进申报书的结论 ----
    # 与 monte_carlo() 及 scripts/run_sensitivity.py 统一使用校准半径 radius=0.75
    # （在含碳基准价 0.4929 下，r=0.75 在极端偏差日均值与 CVaR95 均优于 r=1.0，
    # 且正常日保险费减半）。
    print('\n' + '=' * 84)
    print('蒙特卡洛：每个 (场景, 方法) 跑 10 个随机日，取平均与尾部风险（均值鲁棒 radius=0.75）')
    print('=' * 84)
    n_days = 10
    mc = []
    for scn in SCN_CN:
        for m in METHODS:
            tot = []
            rad = 0.75 if m == 'mean_robust' else 1.0
            seeds = [42, 1, 2, 3, 4, 5, 6, 7, 8, 9][:n_days]
            for seed in seeds:
                tot.append(run_one(scn, m, seed=seed, radius=rad)['total_cost'])
            tot = np.array(tot)
            mc.append(dict(scenario=scn, scenario_cn=SCN_CN[scn],
                           method=m, method_cn=METHOD_CN[m],
                           radius=float(rad), seeds=seeds,
                           mean=round(float(tot.mean()), 1),
                           std=round(float(tot.std()), 1),
                           worst=round(float(tot.max()), 1),
                           cvar95=round(cvar95(tot), 1),
                           n=len(tot)))
            print('%-8s %-5s 均值 %+9.0f  标准差 %7.0f  最差日 %+9.0f  CVaR95 %+9.0f'
                  % (SCN_CN[scn], METHOD_CN[m], tot.mean(), tot.std(),
                     tot.max(), cvar95(tot)))
        print('-' * 84)

    print('\n关键结论（10 天平均，正=净支出）：')
    for scn in SCN_CN:
        base = next(x for x in mc if x['scenario'] == scn and x['method'] == 'det')
        rob = next(x for x in mc if x['scenario'] == scn and x['method'] == 'mean_robust')
        box = next(x for x in mc if x['scenario'] == scn and x['method'] == 'box')
        diff = base['mean'] - rob['mean']
        verdict = '鲁棒省 %.0f 元' % diff if diff > 0 else '确定性省 %.0f 元' % (-diff)
        print('  %-8s 确定性 %+9.0f | 均值鲁棒 %+9.0f | 传统鲁棒 %+9.0f → %s'
              % (SCN_CN[scn], base['mean'], rob['mean'], box['mean'], verdict))

    out_mc = C.out_path('method_mc.json')
    with open(out_mc, 'w', encoding='utf-8') as f:
        json.dump(mc, f, ensure_ascii=False, indent=2)
    out_mc_csv = C.out_path('method_mc.csv')
    with open(out_mc_csv, 'w', encoding='utf-8') as f:
        f.write('场景,方法,半径,种子集合,平均成本_元,标准差_元,最差日_元,CVaR95_元,样本数\n')
        for r in mc:
            f.write('%s,%s,%.2f,"%s",%.1f,%.1f,%.1f,%.1f,%d\n'
                    % (r['scenario_cn'], r['method_cn'], r['radius'],
                       ';'.join(str(s) for s in r['seeds']),
                       r['mean'], r['std'], r['worst'], r['cvar95'], r['n']))
    print('\n已保存（蒙特卡洛）：%s' % out_mc_csv)
    return rows


if __name__ == '__main__':
    main()
