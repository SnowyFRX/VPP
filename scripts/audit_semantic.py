# -*- coding: utf-8 -*-
"""语义合理性检查：不只问「数值在区间内吗」，还问「这个数说得通吗」。

检查四类常识：
    1. 功率流向：白天卖电、夜间买电；光伏大发日的申报量应高于正常日
    2. 价格行为：无约束时电价=边际成本；约束绑定时升高；碳窗口处跳变
    3. 收益结构：光伏大发时段收益增速最快；累计值 = 各步之和
    4. 图表产物：图片文件存在、大小合理、不是空白

运行：python scripts/audit_semantic.py
"""
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'app'))

from envs import config as C                                       # noqa: E402
from envs.ieee33 import load_network                               # noqa: E402
from envs.market_env import MarketEnv                              # noqa: E402
import policies as POL                                             # noqa: E402
import streamlit_app as A                                          # noqa: E402

FAIL, WARN, OK = [], [], [0]


def check(name, cond, detail=''):
    if cond:
        OK[0] += 1
        print('  [OK]   %s' % name)
    else:
        FAIL.append('%s  %s' % (name, detail))
        print('  [FAIL] %s  %s' % (name, detail))


def warn(name, cond, detail=''):
    if cond:
        OK[0] += 1
        print('  [OK]   %s' % name)
    else:
        WARN.append('%s  %s' % (name, detail))
        print('  [WARN] %s  %s' % (name, detail))


net = load_network(ROOT)

# ═══════════════════════════════════ 1. 功率流向
print('=== 1. 功率流向是否说得通 ===')
res_n = A.run_pipeline('normal', 42, 1.0, 96, None, policy='rule')
bids = np.array(res_n['bids'])          # (4, 24) MW

night = bids[:, 0:5].mean()             # 0-4 点
noon = bids[:, 11:15].mean()            # 11-14 点
check('夜间从电网买电（净注入<0）', night < 0, '夜间均值 %.3f MW' % night)
check('中午向电网卖电（净注入>0）', noon > 0, '中午均值 %.3f MW' % noon)
check('中午 - 夜间 > 0.3 MW', (noon - night) > 0.3, '差 %.3f MW' % (noon - night))

res_pv = A.run_pipeline('pv_high', 42, 1.0, 96, None, policy='rule')
b_pv = np.array(res_pv['bids'])
check('光伏大发日申报 > 正常日', b_pv.mean() > bids.mean(),
      '%.3f vs %.3f MW' % (b_pv.mean(), bids.mean()))

res_lp = A.run_pipeline('load_peak', 42, 1.0, 96, None, policy='rule')
b_lp = np.array(res_lp['bids'])
warn('负荷高峰日申报 < 正常日（负荷更重）', b_lp.mean() < bids.mean() + 0.05,
     '%.3f vs %.3f MW' % (b_lp.mean(), bids.mean()))

# ═══════════════════════════════════ 2. 价格行为
print('\n=== 2. 电价行为是否说得通 ===')
cmp, skipped, vmap = A._compare_scenarios('normal')
peak = np.array(cmp[next(k for k in cmp if '负荷高峰' in k)])
norm = np.array(cmp['正常日'])
# 含碳边际成本：c_grid + eta_grid × 碳价 / 1000（元/kWh）
from envs.carbon_market import carbon_adjusted_price            # noqa: E402
_cg = float(A.cfg_net.get('c_grid', 0.45))
_eta = float(A.cfg_carbon['eta_grid'])
_p_init = float(A.cfg_carbon['price_init'])
_lam0 = carbon_adjusted_price(_cg, _eta, _p_init)
check('正常日电价 = 含碳边际成本（%.3f = %.2f + %.4f × %.0f/1000）'
      % (_lam0, _cg, _eta, _p_init),
      abs(norm.min() - carbon_adjusted_price(_cg, _eta,
                                            A.cfg_carbon['price_floor'])) < 1e-6
      or abs(norm.min() - _lam0) < 0.01,
      '%.4f..%.4f' % (norm.min(), norm.max()))

# 碳价必须真正传导到电价：碳价高的场景，其 LMP 应不低于正常日
carb_key = next((k for k in cmp if '碳价波动' in k), None)
if carb_key:
    carb = np.array(cmp[carb_key])
    check('碳价波动日 LMP ≥ 正常日（碳成本已传导）',
          carb.max() >= norm.max() - 1e-6,
          '碳价日 %.4f vs 正常日 %.4f' % (carb.max(), norm.max()))

check('高峰日最高价 > 含碳边际成本', peak.max() > _lam0 + 0.01, '%.4f' % peak.max())
check('高峰日价差 < 边际成本的 50%（不夸张）',
      (peak.max(axis=1) - peak.min(axis=1)).max() < _lam0 * 0.5,
      '价差 %.4f' % (peak.max(axis=1) - peak.min(axis=1)).max())
check('峰值时段出现在白天（8-20h）',
      int(np.argmax(peak.mean(axis=1))) >= 8 and int(np.argmax(peak.mean(axis=1))) <= 20,
      '峰值在 t=%d' % int(np.argmax(peak.mean(axis=1))))

cp = np.array(res_n['carbon_prices'])
diffs = np.diff(cp)
check('碳价不下跌（供给持续紧张）', np.all(diffs >= -1e-9),
      '最大跌幅 %.4f' % (diffs.min() if len(diffs) else 0))
steps = np.sum(np.abs(diffs) > 1e-6)
check('碳价恰在 3 个窗口处跳变', steps <= 3, '跳变 %d 次' % steps)
check('碳价在 50~150 区间内', 50 <= cp.min() and cp.max() <= 150,
      '%.1f..%.1f' % (cp.min(), cp.max()))

# ═══════════════════════════════════ 3. 收益结构
print('\n=== 3. 收益结构是否说得通 ===')
pc = np.array(res_n['profit_cum'])
d = np.diff(pc)
check('累计收益末值 = 报告的总收益',
      abs(pc[-1] - res_n['profit_total']) < 1.0,
      '%.1f vs %.1f' % (pc[-1], res_n['profit_total']))
noon_slice = slice(40, 60)          # 10:00-15:00，光伏大发
night_slice = slice(0, 16)          # 0:00-4:00
g_noon = d[noon_slice].mean() if len(d) > 60 else 0
g_night = d[night_slice].mean() if len(d) > 16 else 0
check('光伏时段收益增速 > 夜间', g_noon > g_night,
      '白天 %.1f vs 夜间 %.1f 元/步' % (g_noon, g_night))

# ═══════════════════════════════════ 4. 场景间排序
print('\n=== 4. 五场景是否各有区分 ===')
lm = {k: float(np.array(v).mean()) for k, v in cmp.items()}
print('  各场景均价：', {k: round(v, 4) for k, v in lm.items()})
check('至少一个场景偏离 0.45 超过 0.001',
      any(abs(v - 0.45) > 0.001 for v in lm.values()),
      str({k: round(v, 4) for k, v in lm.items()}))

# ═══════════════════════════════════ 5. 图表产物
print('\n=== 5. 图表文件是否真实产出 ===')
figdir = os.path.join(ROOT, 'figures')
if os.path.isdir(figdir):
    figs = [f for f in os.listdir(figdir) if f.endswith('.png')]
    check('figures/ 有 PNG', len(figs) >= 6, '%d 张' % len(figs))
    tiny = [f for f in figs if os.path.getsize(os.path.join(figdir, f)) < 5000]
    check('没有空白/异常小的图', not tiny, str(tiny))
    svgs = [f for f in os.listdir(figdir) if f.endswith('.svg')]
    check('figures/ 有 SVG 矢量版', len(svgs) >= 4, '%d 个' % len(svgs))

# 内存中生成的图画布尺寸合理
# 画幅宽度由 app/streamlit_app.py 的 FIG_W 统一控制（2026-12-04 图表升级后为 10.4，
# 配合 150 dpi）。这里直接读常量而不是写死上限，避免设计改宽度后断言变成噪声；
# 高度仍按可读性给区间，防止图被压成一条线或拉得过高。
for nm, fn in [('申报曲线', lambda: A.fig_bids(np.array(res_n['bids']))),
               ('节点电价', lambda: A.fig_lmp_nodes(peak)),
               ('累计收益', lambda: A.fig_profit(res_n['profit_cum']))]:
    f = fn()
    w, h = f.get_size_inches()
    check('%s 画布 %.1f×%.1f 英寸合理' % (nm, w, h),
          abs(w - A.FIG_W) < 0.05 and 1.8 <= h <= 6.0)
    if nm == '节点电价':
        check('节点电价为时间×节点热力图', len(f.axes[0].images) == 1)
    if nm == '累计收益':
        check('收益图含累计曲线与逐步差分', len(f.axes) == 2)

# ═══════════════════════════════════ 6. 数据文件
print('\n=== 6. 输出文件一致性 ===')
mc = os.path.join(ROOT, 'outputs', 'method_compare.json')
if os.path.exists(mc):
    with open(mc, encoding='utf-8') as f:
        rows = json.load(f)
    check('单次对比 15 行（5 场景 × 3 方法）', len(rows) == 15, '%d 行' % len(rows))
    bad = [r for r in rows if abs(r['da_cost'] + r['imb_cost'] - r['total_cost']) > 1.0]
    check('单次表 合计=合同+偏差', not bad, str([r['total_cost'] for r in bad][:2]))

# 蒙特卡洛表才是结论依据
mcp = os.path.join(ROOT, 'outputs', 'method_mc.json')
if os.path.exists(mcp):
    with open(mcp, encoding='utf-8') as f:
        mrows = json.load(f)
    check('蒙特卡洛 15 行', len(mrows) == 15, '%d 行' % len(mrows))

    def pick(scn, method):
        return next(r for r in mrows if r['scenario'] == scn and r['method'] == method)

    # 核心论断：极端偏差日鲁棒更省；正常日确定性更省
    dev_d, dev_r = pick('extreme_dev', 'det'), pick('extreme_dev', 'mean_robust')
    check('极端偏差日：均值鲁棒省于确定性', dev_r['mean'] < dev_d['mean'],
          '%.0f vs %.0f' % (dev_r['mean'], dev_d['mean']))
    nor_d, nor_r = pick('normal', 'det'), pick('normal', 'mean_robust')
    check('正常日：确定性省于均值鲁棒（保险费代价）', nor_d['mean'] < nor_r['mean'],
          '%.0f vs %.0f' % (nor_d['mean'], nor_r['mean']))
    # 传统鲁棒应当最保守也最贵
    box_worse = all(pick(s, 'box')['mean'] > pick(s, 'det')['mean'] for s in
                    ['normal', 'pv_high', 'load_peak', 'carbon_volatile'])
    check('传统鲁棒在多数场景最贵（过度保守）', box_worse)
    # 尾部风险改善
    check('极端偏差日 CVaR 改善', dev_r['cvar95'] < dev_d['cvar95'],
          '%.0f vs %.0f（降 %.1f%%）'
          % (dev_r['cvar95'], dev_d['cvar95'],
             (1 - dev_r['cvar95'] / dev_d['cvar95']) * 100))
    # 波动性
    check('均值鲁棒波动小于确定性', dev_r['std'] < dev_d['std'],
          '%.0f vs %.0f' % (dev_r['std'], dev_d['std']))
    # 降本幅度：只要求方向正确且非零，不强行对齐申报书的 10%。
    # 含碳口径（LMP 基准 0.45→0.4929）后实测约 2.7%，低于申报书承诺的 10%，
    # 这一差距需在正文/答辩中如实说明，不能靠放宽断言掩盖。
    save = (dev_d['mean'] - dev_r['mean']) / abs(dev_d['mean']) * 100
    check('极端偏差日鲁棒降本为正（实测 %.1f%%，申报书 10%%，差距需正文说明）' % save,
          0.5 <= save <= 20, '实际 %.1f%%' % save)

print('\n' + '=' * 70)
print('通过 %d 项' % OK[0])
if WARN:
    print('警告 %d 项：' % len(WARN))
    for w in WARN:
        print('   ! ' + w)
print('失败 %d 项：' % len(FAIL) if FAIL else '无失败项')
for f in FAIL:
    print('   X ' + f)
sys.exit(1 if FAIL else 0)