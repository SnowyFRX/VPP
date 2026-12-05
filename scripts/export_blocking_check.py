# -*- coding: utf-8 -*-
"""导出阻塞定价后的五场景图组，供目检。"""
import os
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'app'))

import streamlit_app as A  # noqa: E402
from envs.carbon_market import carbon_adjusted_price  # noqa: E402

OUT = os.path.join(ROOT, 'outputs', 'blocking_check')
os.makedirs(OUT, exist_ok=True)

for scn in A.SCENARIOS:
    r = A.run_pipeline(scn, 42, 1.0, 96, None, policy='rule')
    lmp = np.asarray(r['lmp_curves'])
    lm = lmp.mean(axis=1)
    sp = lmp.max(axis=1) - lmp.min(axis=1)
    # 阻塞判据用「节点价差」而非 LMP 绝对值：
    # 碳价上涨会让全网 LMP 整体抬升（0.4929→0.4949），那不是阻塞；
    # 只有同一时段内节点间出现价差，才说明网络约束被定价。
    _base = carbon_adjusted_price(A.cfg_net.get('c_grid', 0.45),
                                  A.cfg_carbon['eta_grid'],
                                  A.cfg_carbon['price_init'])
    print('%-16s LMP %.4f..%.4f  阻塞时段(价差>0)=%s  最大价差=%.4f vmin=%.4f relax=%.1e'
          % (scn, np.nanmin(lm), np.nanmax(lm),
             np.where(sp > 1e-6)[0].tolist(), np.nanmax(sp), r['vmin'],
             r['relax_total']))

    # 单场景六图
    charts = [
        (A.fig_bids(r['bids']), 'bids'),
        (A.fig_lmp(lmp, len(lmp)), 'lmp'),
        (A.fig_lmp_nodes(lmp), 'lmp_nodes'),
        (A.fig_voltage(r['v_series'], leaf=r.get('leaf_v')), 'voltage'),
        (A.fig_profit(r['profit_cum']), 'profit'),
        (A.fig_carbon(r['carbon_prices'], r.get('carbon_trades')), 'carbon'),
    ]
    fig, axes = plt.subplots(3, 2, figsize=(15, 12))
    fig.suptitle('%s / %s' % (scn, r['scenario_cn']), fontsize=16)
    for ax, (src, nm) in zip(axes.flat, charts):
        src.canvas.draw()
        ax.imshow(np.asarray(src.canvas.buffer_rgba()))
        ax.set_title(nm)
        ax.axis('off')
        plt.close(src)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, '%s.png' % scn), dpi=110)
    plt.close(fig)

# 五场景电价对比
cmp, skipped, vmap = A._compare_scenarios('normal', 42, 1.0)
fig = A.fig_lmp(np.zeros((24, 33)), 24, compare=cmp)
fig.savefig(os.path.join(OUT, 'compare.png'), dpi=130, bbox_inches='tight')
plt.close(fig)
print('skipped:', skipped)
print('输出目录:', OUT)
