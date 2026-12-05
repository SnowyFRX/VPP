# -*- coding: utf-8 -*-
"""全量自检：数据层 → 日前 → 日内 → 结算 → 图表 → 界面。

每个检查项都有明确的「合理区间」，越界即报错，不只检查「跑不跑得通」。

运行：python scripts/audit_all.py
"""
import json
import os
import sys
import traceback

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'app'))

from day_ahead.clearing import clear_market                        # noqa: E402
from day_ahead.robust_bid import day_ahead_bid                     # noqa: E402
from envs import config as C                                       # noqa: E402
from envs import distflow as df                                    # noqa: E402
from envs.ieee33 import load_network                               # noqa: E402
from envs.market_env import MarketEnv, build_scenario              # noqa: E402
from evaluation import metrics, settle                             # noqa: E402
import policies as POL                                             # noqa: E402

FAIL = []
WARN = []
OK = 0


def check(name, cond, detail=''):
    global OK
    if cond:
        OK += 1
        print('  [OK]   %s' % name)
    else:
        FAIL.append('%s  %s' % (name, detail))
        print('  [FAIL] %s  %s' % (name, detail))


def warn(name, cond, detail=''):
    if not cond:
        WARN.append('%s  %s' % (name, detail))
        print('  [WARN] %s  %s' % (name, detail))
    else:
        print('  [OK]   %s' % name)


def finite(name, arr, lo=None, hi=None):
    a = np.asarray(arr, dtype=float)
    if a.size == 0:
        check(name + ' 非空', False, '数组为空')
        return
    if not np.all(np.isfinite(a)):
        check(name + ' 有限', False, '含 NaN/Inf')
        return
    check(name + ' 有限', True)
    if lo is not None and hi is not None:
        inside = np.mean((a >= lo) & (a <= hi))
        check('%s 落在 [%.3g, %.3g]' % (name, lo, hi), inside > 0.999,
              '仅 %.1f%% 的点在区间内，实际 %.4f..%.4f' % (inside * 100, a.min(), a.max()))


# ══════════════════════════════════════ 1. 数据层
print('\n=== 1. 数据层 ===')
net = load_network(ROOT)
cfg_net = C.load_network_cfg()
cfg_vpp = C.load_vpp_cfg()
cfg_carbon = C.load_carbon_cfg()
cfg_scn = C.load_scenario_cfg()

check('节点数=33', net.n_bus == 33, str(net.n_bus))
check('支路数=32', net.n_br == 32, str(net.n_br))
check('总有功负荷=3715 kW', abs(net.p_load.sum() - 3715) < 1e-6, '%.2f' % net.p_load.sum())
check('总无功负荷=2300 kVar', abs(net.q_load.sum() - 2300) < 1e-6, '%.2f' % net.q_load.sum())
check('基准电压=12.66 kV', abs(cfg_net['base_kv'] - 12.66) < 1e-9)
check('碳窗口=[32,64,88]', cfg_carbon['windows'] == [32, 64, 88], str(cfg_carbon['windows']))
check('根电压 1.0 < v_root < 1.10', 1.0 < cfg_net['v_root'] < 1.10, str(cfg_net['v_root']))

v0, conv = net.solve_power_flow(v_root=cfg_net['v_root'])
check('基态潮流收敛', conv)
finite('基态电压', v0, 0.88, 1.12)
check('基态 Vmin≈0.9131（v_root=1.0）', abs(net.solve_power_flow(v_root=1.0)[0].min() - 0.9131) < 5e-4,
      '%.4f' % net.solve_power_flow(v_root=1.0)[0].min())
loss = net.branch_flow_kw()[0] - 3715.0
check('基态网损≈202.7 kW', abs(loss - 202.7) < 2.0, '%.1f' % loss)

# VPP 容量合理性
caps = np.array([(v['pv'] + v['wt'] + v['mt']) * cfg_vpp['scale'] for v in cfg_vpp['vpps']])
check('VPP 总装机 < 3×馈线负荷', caps.sum() < 3 * 3.715, '%.2f MW' % caps.sum())
check('折算系数 >0 且 <1', 0 < cfg_vpp['scale'] < 1, str(cfg_vpp['scale']))

# ══════════════════════════════════════ 2. DistFlow
print('\n=== 2. 线性化潮流 ===')
v2 = df.solve_distflow(net, np.zeros(net.n_bus))
v_ac = net.solve_power_flow(v_root=1.0)[0]
v2_shift = v2 - v2[0] + 1.0
rel = np.abs(v2_shift - v_ac ** 2) / (v_ac ** 2)
check('DistFlow 与 AC 偏差 <2%', rel.max() < 0.02, '%.2f%%' % (rel.max() * 100))

# ══════════════════════════════════════ 3. 日前：五场景
print('\n=== 3. 日前出清（五场景） ===')
nodes = [v['node'] - 1 for v in cfg_vpp['vpps']]
T = int(cfg_net['T_da'])
nA = len(cfg_vpp['vpps'])
vlb = np.array([(v['pv'] + v['wt']) * cfg_vpp['scale'] * cfg_vpp['load_ratio']
                for v in cfg_vpp['vpps']])

scene_stat = {}
for scn_name in ['normal', 'pv_high', 'load_peak', 'carbon_volatile', 'extreme_dev']:
    rng = np.random.default_rng(42)
    scn = build_scenario(scn_name, cfg_scn, rng)
    bids = np.zeros((nA, T))
    for i, v in enumerate(cfg_vpp['vpps']):
        pv = v['pv'] * cfg_vpp['scale'] * scn['pv']
        wt = v['wt'] * cfg_vpp['scale'] * scn['wt']
        ld = vlb[i] * scn['load'] / max(np.mean(scn['load']), 1e-9) * 0.6
        ns = int(cfg_scn['n_train'])
        bids[i] = day_ahead_bid(
            v, pv, wt, ld,
            rng.standard_normal((ns, T)) * cfg_scn['err_sigma']['pv'],
            rng.standard_normal((ns, T)) * cfg_scn['err_sigma']['wt'],
            rng.standard_normal((ns, T)) * cfg_scn['err_sigma']['load'],
            cfg_vpp, radius=1.0, method='mean_robust')['p_bid']

    lmp_all, rv_max, rl_max, v2min_all, ok_all = [], 0.0, 0.0, [], True
    for t in range(T):
        lam = float(cfg_net.get('c_grid', 0.45))
        ub = np.maximum(bids[:, t] * 1000.0, 10.0)
        lb = np.minimum(bids[:, t] * 1000.0, -10.0)
        r = clear_market(net, nodes, np.full(nA, lam), lb, ub,
                         net.p_load * float(scn['load'][t]),
                         net.q_load * float(scn['load'][t]), cfg_net)
        if not r['ok']:
            ok_all = False
            break
        lmp_all.append(r['lmp'])
        rv_max = max(rv_max, r['relax_v'])
        rl_max = max(rl_max, r['relax_l'])
        v2min_all.append(r['v2'].min())

    check('%s 全部时段出清成功' % scn_name, ok_all)
    if ok_all:
        lmp_arr = np.array(lmp_all)
        finite('%s 申报量' % scn_name, bids, -5, 5)
        finite('%s 节点电价' % scn_name, lmp_arr, 0.0, 2.0)
        finite('%s 电压平方' % scn_name, v2min_all, 0.75, 1.30)
        check('%s 无电压松弛' % scn_name, rv_max < 1e-5, '%.2e' % rv_max)
        check('%s 无线路松弛' % scn_name, rl_max < 1e-5, '%.2e' % rl_max)
        # LMP 不应低于边际成本（0.45），除极端情况
        warn('%s LMP 不低于 0.40' % scn_name, lmp_arr.min() >= 0.40,
             '最低 %.4f' % lmp_arr.min())
        # 电价首尾应接近（负荷曲线对称性）
        drift = abs(lmp_arr.mean(axis=1)[0] - lmp_arr.mean(axis=1)[-1])
        warn('%s 首尾电价差异 <0.02' % scn_name, drift < 0.02, '差 %.4f' % drift)
        scene_stat[scn_name] = dict(
            lmp_mean=float(lmp_arr.mean()), lmp_max=float(lmp_arr.max()),
            spread=float((lmp_arr.max(axis=1) - lmp_arr.min(axis=1)).max()),
            bind_steps=int(np.sum((np.array(v2min_all) - df.V2MIN) < 2e-3)))

print('\n  场景汇总：')
for k, s in scene_stat.items():
    print('    %-16s 均价 %.4f  最高 %.4f  价差 %.4f  近限时段 %d'
          % (k, s['lmp_mean'], s['lmp_max'], s['spread'], s['bind_steps']))

# 关键合理性判据（基于真实网络阻塞定价）
check('正常日全网同价（无阻塞，价差≈0）', scene_stat['normal']['spread'] <= 1e-6,
      '价差 %.6f' % scene_stat['normal']['spread'])
check('负荷高峰日出现空间价差（线路阻塞）',
      scene_stat['load_peak']['spread'] > 0.01,
      '价差 %.4f' % scene_stat['load_peak']['spread'])
check('负荷高峰日电价抬升但不夸张（<1.5 倍）',
      scene_stat['load_peak']['lmp_max'] < 0.45 * 1.5,
      '最高 %.4f' % scene_stat['load_peak']['lmp_max'])
# 阻塞电价必须落在 IL 报价档位或边际成本上，不能是惩罚项数值
_tiers = [0.45] + [float(p) for _, p in (cfg_net.get('il_segments') or [])]
_bad = [float(v) for v in np.unique(np.round(lmp_arr, 6))
        if not any(abs(v - t) < 1e-5 for t in _tiers)]
check('阻塞电价落在报价档位内（未被惩罚污染）', not _bad, str(_bad[:5]))

# ══════════════════════════════════════ 4. 日内环境
print('\n=== 4. 日内 96 步环境 ===')
for pol in POL.names():
    env = MarketEnv(scenario='normal', seed=7)
    obs, _ = env.reset(seed=7)
    check('%s obs 形状 (4,14)' % pol, obs.shape == (nA, env.obs_dim), str(obs.shape))
    finite('%s obs' % pol, obs, -50, 50)
    done = False
    steps = 0
    perr = None
    while not done:
        acts, perr = POL.invoke(pol, env)
        obs, rew, term, trunc, info = env.step(acts)
        finite('%s reward' % pol, rew, -1e6, 1e6) if steps == 0 else None
        done = term or trunc
        steps += 1
    check('%s 跑满 96 步' % pol, steps == 96, str(steps))
    if pol == 'masac':
        warn('masac 优雅降级（未就绪）', perr is not None)
    vs = np.array(env.v_series)
    check('%s 电压在 [0.88, 1.12]' % pol, vs.min() > 0.88 and vs.max() < 1.12,
          '%.4f..%.4f' % (vs.min(), vs.max()))
    socs = [r for r in env.records]
    s_ok = all(0.05 <= v.soc <= 0.95 for v in env.vpps)
    check('%s SOC 在边界内' % pol, s_ok,
          str([round(v.soc, 3) for v in env.vpps]))
    finite('%s 利润' % pol, env.profit, -1e7, 1e7)

# ══════════════════════════════════════ 5. 结算
print('\n=== 5. 结算一致性 ===')
cash, expect, ok = settle.check_no_double_count(
    [1.0, 2.0, -1.5], [1.2, 1.8, -1.0], [1.1, 2.1, -1.2], None, None, None)
check('无重复结算', ok, 'cash=%.3f expect=%.3f' % (cash, expect))
check('结算等式闭合', abs(cash - expect) < 1e-6)
c2, parts = settle.settle_electricity([1.0], [1.0], [1.0], [0.45], [0.45], [1.2])
check('单时段结算 = 电价×电量', abs(c2 - 0.45 * 1.0 * 1000.0) < 1e-6, '%.2f' % c2)

# ══════════════════════════════════════ 6. 指标
print('\n=== 6. 指标函数 ===')
nv, amt = metrics.voltage_violation(np.array([0.92, 1.0, 1.08]))
check('越限计数正确', nv == 2, str(nv))
check('越限幅度正确', abs(amt - 0.01) < 1e-9, '%.4f' % amt)
cv = metrics.cvar([1, 2, 3, 4, 5, 6, 7, 8, 9, 100], 0.9)
check('CVaR 为尾部均值', abs(cv - 100.0) < 1e-6, '%.2f' % cv)

# ══════════════════════════════════════ 7. 图表数据
print('\n=== 7. 图表数据管线 ===')
import streamlit_app as A                                        # noqa: E402

res = A.run_pipeline('normal', 42, 1.0, 96, None, policy='rule')
finite('申报曲线', res['bids'], -5, 5)
finite('累计收益', res['profit_cum'], -1e7, 1e7)
finite('末端电压', res['leaf_v'], 0.88, 1.12)
finite('碳价', res['carbon_prices'], 0, 1000)
check('累计收益末值 = 总收益', abs(res['profit_cum'][-1] - res['profit_total']) < 1.0,
      '%.1f vs %.1f' % (res['profit_cum'][-1], res['profit_total']))
check('末端电压长度 = 96', len(res['leaf_v']) == 96, str(len(res['leaf_v'])))
check('碳价单调台阶（3 个窗口）', len(set(np.round(res['carbon_prices'], 4))) <= 6,
      str(len(set(np.round(res['carbon_prices'], 4)))))

cmp, skipped, vmap = A._compare_scenarios('normal')
check('五场景全部可用（无剔除）', len(skipped) == 0, str(skipped))
for k, v in cmp.items():
    finite('对比曲线 %s' % k, np.array(v), 0.0, 2.0)

# 所有绘图函数不报错
fns = [('fig_bids', lambda: A.fig_bids(res['bids'])),
       ('fig_lmp', lambda: A.fig_lmp(res['lmp_curves'], len(res['lmp_curves']))),
       ('fig_lmp 对比', lambda: A.fig_lmp(res['lmp_curves'], len(res['lmp_curves']), compare=cmp)),
       ('fig_voltage', lambda: A.fig_voltage(res['v_series'], leaf=res['leaf_v'])),
       ('fig_carbon', lambda: A.fig_carbon(res['carbon_prices'])),
       ('fig_profit', lambda: A.fig_profit(res['profit_cum'])),
       ('fig_lmp_nodes', lambda: A.fig_lmp_nodes(np.array(list(cmp.values())[2])))]
for nm, fn in fns:
    try:
        f = fn()
        check('绘图 %s' % nm, f is not None)
    except Exception as e:                                       # noqa: BLE001
        check('绘图 %s' % nm, False, '%s: %s' % (type(e).__name__, e))

# ══════════════════════════════════════ 汇总
print('\n' + '=' * 70)
print('通过 %d 项' % OK)
if WARN:
    print('警告 %d 项：' % len(WARN))
    for w in WARN:
        print('   ! ' + w)
if FAIL:
    print('失败 %d 项：' % len(FAIL))
    for f in FAIL:
        print('   X ' + f)
else:
    print('无失败项')
sys.exit(1 if FAIL else 0)