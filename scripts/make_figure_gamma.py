# -*- coding: utf-8 -*-
"""绘制 Γ（不确定预算）–成本曲线：鲁棒代价与尾部风险的权衡。

数据来源：outputs/gamma_budget.csv（由 scripts/exp_gamma_budget.py 生成）

图意：
    横轴 Γ = 参与最坏情形的时段数（0 = 确定性，24 = 全时段最坏）
    左纵轴 平均成本（元），右纵轴 CVaR95（元）
    水平虚线为确定性基线

输出：figures/fig_gamma_cost.png
"""
import csv
import os
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from envs import config as C  # noqa: E402

plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'DejaVu Sans']
plt.rcParams['font.family'] = ['Microsoft YaHei', 'DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False

SCN_CN = {'normal': '正常日', 'extreme_dev': '极端偏差日'}
SCN_NOTE = {
    'normal': '预测较准：小 Γ 即可省下保险费',
    'extreme_dev': '预测很差：需要大 Γ（全时段）才安全',
}


def load():
    p = C.out_path('gamma_budget.csv')
    with open(p, encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def pick(rows, scn, cfg_name):
    for r in rows:
        if r['scenario'] == scn and r['config'] == cfg_name:
            return r
    return None


def main():
    rows = load()
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))

    for ax, scn in zip(axes, ['normal', 'extreme_dev']):
        det = pick(rows, scn, '确定性')
        no_budget = pick(rows, scn, '均值鲁棒(无预算)')
        gamma_rows = [r for r in rows
                      if r['scenario'] == scn and r['config'].startswith('预算鲁棒')]
        gamma_rows.sort(key=lambda r: float(r['gamma']))
        g = [0.0] + [float(r['gamma']) for r in gamma_rows] + [24.0]
        mean = [float(det['mean'])] + [float(r['mean']) for r in gamma_rows] \
            + [float(no_budget['mean'])]
        cvar = [float(det['cvar95'])] + [float(r['cvar95']) for r in gamma_rows] \
            + [float(no_budget['cvar95'])]

        ax.plot(g, mean, 'o-', color='#2E6DB4', lw=2.0, ms=6, label='平均成本')
        ax.plot(g, cvar, 's--', color='#c0392b', lw=1.6, ms=5, label='CVaR95（尾部风险）')
        ax.axhline(float(det['mean']), color='#5c7a52', ls=':', lw=1.4,
                   label='确定性基线 %.0f 元' % float(det['mean']))
        ax.axhline(float(no_budget['mean']), color='#888888', ls='-.', lw=1.2,
                   label='全时段最坏(Γ=24) %.0f 元' % float(no_budget['mean']))

        # 标注 Γ=0 与 Γ=24 的含义
        ax.annotate('确定性\nΓ=0', (0, float(det['mean'])), xytext=(6, -30),
                    textcoords='offset points', fontsize=7.5, color='#5c7a52')
        ax.annotate('全时段\nΓ=24', (24, float(no_budget['mean'])), xytext=(-30, 14),
                    textcoords='offset points', fontsize=7.5, color='#666666')

        ax.set_xlabel('不确定预算 Γ（参与最坏情形的时段数）', fontsize=9)
        ax.set_ylabel('成本 (元)', fontsize=9)
        ax.set_title('%s — %s' % (SCN_CN[scn], SCN_NOTE[scn]), fontsize=10)
        ax.set_xticks([0, 4, 6, 8, 12, 24])
        ax.grid(alpha=0.3)
        for s in ('top', 'right'):
            ax.spines[s].set_visible(False)

    # 图例统一放在图外底部，避免遮挡曲线（右图数据在中上部）
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc='lower center', ncol=4, frameon=False,
               fontsize=8.5, bbox_to_anchor=(0.5, -0.06))

    fig.suptitle('Γ–成本曲线：鲁棒预算的经济性与安全性权衡', fontsize=12, y=1.00)
    fig.tight_layout()
    out = os.path.join(C.ROOT, 'figures', 'fig_gamma_cost.png')
    fig.savefig(out, dpi=180, bbox_inches='tight')
    plt.close(fig)
    print('已保存：', out)

    # 文字版结论
    print('\n=== 关键数字（答辩可直接引用）===')
    for scn in ('normal', 'extreme_dev'):
        det = pick(rows, scn, '确定性')
        nb = pick(rows, scn, '均值鲁棒(无预算)')
        g4 = pick(rows, scn, '预算鲁棒 Γ=4')
        print('%s：确定性 %.0f | Γ=4 %.0f | 全时段 %.0f'
              % (SCN_CN[scn], float(det['mean']), float(g4['mean']), float(nb['mean'])))
        ins_nb = (float(nb['mean']) - float(det['mean'])) / float(det['mean']) * 100
        ins_g4 = (float(g4['mean']) - float(det['mean'])) / float(det['mean']) * 100
        print('       保险费率：全时段 %+.1f%% | Γ=4 %+.1f%%' % (ins_nb, ins_g4))


if __name__ == '__main__':
    main()