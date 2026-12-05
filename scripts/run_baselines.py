# -*- coding: utf-8 -*-
r"""运行机制消融与基线对比实验（对应申报书 2.10）。

对比五条基线：
    full / no_network / no_carbon / det / box
输出：
    outputs/ablation_compare.csv
    outputs/ablation_compare.json

运行：
    .\.venv\Scripts\python.exe scripts/run_baselines.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from baselines.ablations import run_all_ablations  # noqa: E402


def main():
    print('=' * 86)
    print('机制消融与对比基线实验（full / no_network / no_carbon / det / box）')
    print('=' * 86)
    rows = run_all_ablations(
        scenarios=['normal', 'pv_high', 'load_peak', 'carbon_volatile', 'extreme_dev'],
        seed=42,
        radius=1.0,
        policy='rule',
        save=True,
        verbose=True,
    )
    print('-' * 86)
    print('共完成 %d 组实验，已写入 outputs/ablation_compare.csv 与 .json' % len(rows))


if __name__ == '__main__':
    main()
