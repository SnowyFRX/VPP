# -*- coding: utf-8 -*-
"""图表诊断：导出所有场景的原始曲线与汇总，供修复前定位根因。"""
import json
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
from envs.distflow import VMAX, VMIN  # noqa: E402

OUT = os.path.join(ROOT, 'outputs', 'chart_diagnosis')
os.makedirs(OUT, exist_ok=True)
summary = {}

for scenario in A.SCENARIOS:
    r = A.run_pipeline(scenario, 42, 1.0, 96, None, policy='rule')
    bids = np.asarray(r['bids'])
    lmp = np.asarray(r['lmp_curves'])
    volt = np.asarray(r['v_series'])
    leaf = np.asarray(r['leaf_v'])
    carbon = np.asarray(r['carbon_prices'])
    profit = np.asarray(r['profit_cum'])
    expected_viol = int(np.sum((volt[:, 0] < VMIN) | (volt[:, 1] > VMAX)))
    summary[scenario] = {
        'bids_min_mw': float(bids.min()), 'bids_max_mw': float(bids.max()),
        'lmp_min': float(lmp.min()), 'lmp_max': float(lmp.max()),
        'lmp_lift_hours': np.where(lmp.mean(axis=1) > 0.451)[0].tolist(),
        'vmin': float(volt[:, 0].min()), 'vmax': float(volt[:, 1].max()),
        'leaf_min': float(leaf.min()), 'leaf_max': float(leaf.max()),
        'viol_reported': r['viol_steps'], 'viol_from_limits': expected_viol,
        'carbon_unique': np.unique(np.round(carbon, 6)).tolist(),
        'carbon_change_steps': np.where(np.abs(np.diff(carbon)) > 1e-8)[0].tolist(),
        'carbon_gross_buy_t': float(sum(x['buy'] for x in r.get('carbon_trades', []))),
        'carbon_gross_sell_t': float(sum(x['sell'] for x in r.get('carbon_trades', []))),
        'carbon_net_cash_yuan': r.get('carbon_cash_total', 0.0),
        'profit_start': float(profit[0]), 'profit_end': float(profit[-1]),
        'profit_decreasing_steps': int(np.sum(np.diff(profit) < 0)),
        'profit_total_reported': r['profit_total'],
        'relax_total': r['relax_total'],
    }
    fig, axes = plt.subplots(3, 2, figsize=(14, 11))
    fig.suptitle('%s / %s' % (scenario, r['scenario_cn']), fontsize=16)
    charts = [
        (A.fig_bids(bids), 'bids'),
        (A.fig_lmp(lmp, len(lmp)), 'lmp'),
        (A.fig_voltage(r['v_series'], leaf=r['leaf_v']), 'voltage'),
        (A.fig_profit(profit), 'profit'),
        (A.fig_carbon(carbon, r.get('carbon_trades')), 'carbon'),
        (A.fig_lmp_nodes(lmp), 'lmp_nodes'),
    ]
    for ax, (src, name) in zip(axes.flat, charts):
        src.canvas.draw()
        img = np.asarray(src.canvas.buffer_rgba())
        ax.imshow(img)
        ax.set_title(name)
        ax.axis('off')
        plt.close(src)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, '%s_contact.png' % scenario), dpi=130)
    plt.close(fig)

with open(os.path.join(OUT, 'summary.json'), 'w', encoding='utf-8') as f:
    json.dump(summary, f, ensure_ascii=False, indent=2)
print(json.dumps(summary, ensure_ascii=False, indent=2))
print('诊断目录:', OUT)
