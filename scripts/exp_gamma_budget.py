# -*- coding: utf-8 -*-
"""Γ（不确定预算）敏感度实验：验证预算不确定集能否降低过度保守。

对比：确定性(det) / 传统鲁棒(box) / 均值鲁棒(全时段最坏, gamma=None)
      / 预算鲁棒(gamma = 4, 6, 8, 12)

每个设置跑 n_days 个随机日，统计平均成本、标准差、CVaR95。

运行：
    .\.venv\Scripts\python.exe scripts\exp_gamma_budget.py
输出：
    outputs/gamma_budget.csv
    outputs/gamma_budget.png
"""
import csv
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts.compare_methods import run_one, cvar95   # noqa: E402
from envs import config as C                          # noqa: E402

N_DAYS = 10
SCENARIOS = ['normal', 'extreme_dev']
CONFIGS = [
    ('确定性', 'det', None),
    ('传统鲁棒', 'box', None),
    ('均值鲁棒(无预算)', 'mean_robust', None),
    ('预算鲁棒 Γ=4', 'mean_robust', 4),
    ('预算鲁棒 Γ=6', 'mean_robust', 6),
    ('预算鲁棒 Γ=8', 'mean_robust', 8),
    ('预算鲁棒 Γ=12', 'mean_robust', 12),
]


def main():
    rows = []
    for scn in SCENARIOS:
        print('\n' + '=' * 70)
        print('场景：%s' % scn)
        print('=' * 70)
        for name, method, gamma in CONFIGS:
            tot = []
            for k in range(N_DAYS):
                seed = 1000 + k
                r = run_one(scn, method, seed=seed, radius=1.0, gamma=gamma)
                tot.append(r['total_cost'])
            tot = np.array(tot, dtype=float)
            row = dict(
                scenario=scn, config=name, method=method,
                gamma=('' if gamma is None else gamma),
                mean=float(tot.mean()), std=float(tot.std(ddof=1)),
                cvar95=cvar95(tot), worst=float(tot.max()),
                n=N_DAYS,
            )
            rows.append(row)
            print('  %-22s 平均 %8.1f 元  标准差 %7.1f  CVaR95 %8.1f'
                  % (name, row['mean'], row['std'], row['cvar95']))

    out = C.out_path('gamma_budget.csv')
    with open(out, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print('\n已保存：%s' % out)

    # 关键对比：预算鲁棒 vs 无预算
    print('\n' + '=' * 70)
    print('结论对比（极端偏差日，相对确定性基线）')
    print('=' * 70)
    ext = [r for r in rows if r['scenario'] == 'extreme_dev']
    base = next(r for r in ext if r['config'] == '确定性')
    for r in ext:
        save = (base['mean'] - r['mean']) / abs(base['mean']) * 100
        cv = (base['cvar95'] - r['cvar95']) / abs(base['cvar95']) * 100
        print('  %-22s 降本 %6.1f%%    CVaR95 改善 %6.1f%%'
              % (r['config'], save, cv))


if __name__ == '__main__':
    main()