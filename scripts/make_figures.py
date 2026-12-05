# -*- coding: utf-8 -*-
"""生成论文/答辩用图（真实数据）。输出到 figures/。"""
import json
import os
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from envs import config as C                     # noqa: E402
from envs.ieee33 import load_network             # noqa: E402

plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False
plt.rcParams['figure.dpi'] = 150

FIG = os.path.join(C.ROOT, 'figures')
os.makedirs(FIG, exist_ok=True)
NET = load_network(C.ROOT)


def summary_is_valid(summary):
    """仅接受 24 时段完整且零松弛的日前结果作为论文图证据。"""
    try:
        return (int(summary['n_periods_solved']) == 24
                and float(summary['relax_total']) <= 1e-5)
    except (KeyError, TypeError, ValueError):
        return False


def fig_topology():
    """图2：IEEE33 拓扑与 4 个 VPP 接入位置（标准画法：主链 1-18，三条支线）. """
    # 显式坐标：主链 1..18 横向；分支 19-22（从2）、23-25（从3）、26-33（从6）
    # 三条支线分层绘制，避免 19-22 与 26-33 在图上重叠、交错编号。
    xy = {}
    for i in range(1, 19):                      # 1..18 主链
        xy[i - 1] = (float(i - 1), 0.0)
    for k, n in enumerate(range(19, 23)):       # 19..22 从 bus2，向左侧展开
        xy[n - 1] = (1.0 - k * 1.5, -2.4)
    for k, n in enumerate(range(23, 26)):       # 23..25 从 bus3，向左侧展开
        xy[n - 1] = (2.0 - k * 1.5, -4.8)
    for k, n in enumerate(range(26, 34)):       # 26..33 从 bus6，向右侧展开
        xy[n - 1] = (5.0 + k * 1.05, -7.2)

    vpp_nodes = {7: 'VPP1', 14: 'VPP2', 23: 'VPP3', 29: 'VPP4'}
    fig, ax = plt.subplots(figsize=(13, 5.6))
    for b in range(NET.n_br):
        p, q = NET.f[b], NET.t[b]
        ax.plot([xy[p][0], xy[q][0]], [xy[p][1], xy[q][1]], '-', color='#8fa3b3', lw=1.6, zorder=1)
    for n in range(NET.n_bus):
        x, y = xy[n]
        if n in vpp_nodes:
            ax.scatter(x, y, s=150, c='#e8452c', marker='s', zorder=4,
                       edgecolors='white', linewidths=1.6)
            ax.annotate(vpp_nodes[n], (x, y), textcoords='offset points', xytext=(0, 15),
                        ha='center', fontsize=9.5, color='#b52d18', fontweight='bold')
            ax.annotate('bus%d' % (n + 1), (x, y), textcoords='offset points', xytext=(0, -18),
                        ha='center', fontsize=8, color='#b52d18')
        else:
            ax.scatter(x, y, s=90, c='#31576d', zorder=3, edgecolors='white', linewidths=1.1)
            dy = -16 if y == 0 else 12
            ax.annotate(str(n + 1), (x, y), textcoords='offset points', xytext=(0, dy),
                        ha='center', fontsize=8, color='#44606f')
    # 支线标注放在各支线末端右侧的空白处
    ax.annotate('支线 19-22', (-3.9, -2.4), fontsize=8, color='#667c8c',
                ha='right', va='center')
    ax.annotate('支线 23-25', (-1.4, -4.8), fontsize=8, color='#667c8c',
                ha='right', va='center')
    ax.annotate('支线 26-33', (12.8, -7.2), fontsize=8, color='#667c8c',
                ha='left', va='center')
    ax.set_title('图2  IEEE33 配电网拓扑与 4 个 VPP 接入位置（bus 8/15/24/30）', fontsize=12)
    ax.set_ylim(-8.6, 1.4)
    ax.margins(x=0.02)
    ax.axis('off')
    fig.tight_layout()
    p = os.path.join(FIG, 'fig2_topology.png')
    fig.savefig(p, bbox_inches='tight')
    plt.close(fig)
    return p


def fig_results():
    """结果图：多场景 LMP / 电压 / 碳价。"""
    import csv
    files = {}
    for fn in os.listdir(os.path.join(C.ROOT, 'outputs')):
        if fn.startswith('day_ahead_results_') and fn.endswith('.csv'):
            key = fn.replace('day_ahead_results_', '').replace('.csv', '')
            files[key] = os.path.join(C.ROOT, 'outputs', fn)
    # 与网页一致：松弛或不完整结果的 LMP 不作为网络约束证据。
    for key in list(files):
        summary_path = os.path.join(C.ROOT, 'outputs',
                                    'day_ahead_summary_%s.json' % key)
        try:
            with open(summary_path, encoding='utf-8') as f:
                summary = json.load(f)
            if not summary_is_valid(summary):
                del files[key]
        except (OSError, json.JSONDecodeError):
            del files[key]
    if not files:
        return []
    out = []
    # 图A：LMP 曲线
    fig, ax = plt.subplots(figsize=(9, 4))
    for key, fp in sorted(files.items()):
        if not key.endswith('mean_robust'):
            continue
        t, lmp = [], []
        with open(fp, encoding='utf-8') as f:
            for row in csv.DictReader(f):
                t.append(int(row['t']))
                lmp.append(float(row['lmp_mean']))
        ax.plot(t, lmp, marker='o', ms=3, drawstyle='steps-mid',
                label=key.replace('_mean_robust', ''))
    ax.set_xlabel('时段 (h)')
    ax.set_ylabel('节点电价 LMP (元/kWh)')
    ax.set_title('图R1  各场景下平均节点电价')
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    p = os.path.join(FIG, 'figR1_lmp.png')
    fig.savefig(p)
    plt.close(fig)
    out.append(p)

    # 图B：电压范围
    fig, ax = plt.subplots(figsize=(9, 4))
    for key, fp in sorted(files.items()):
        if not key.endswith('mean_robust'):
            continue
        t, lo, hi = [], [], []
        with open(fp, encoding='utf-8') as f:
            for row in csv.DictReader(f):
                t.append(int(row['t']))
                lo.append(np.sqrt(float(row['v2_min'])))
                hi.append(np.sqrt(float(row['v2_max'])))
        ax.plot(t, lo, marker='v', ms=3, drawstyle='steps-mid',
                label=key.replace('_mean_robust', '') + ' Vmin')
    ax.axhline(0.93, ls='--', c='r', lw=1, label='下限 0.93')
    ax.axhline(1.07, ls='--', c='orange', lw=1, label='上限 1.07')
    ax.set_xlabel('时段 (h)')
    ax.set_ylabel('最低节点电压 (p.u.)')
    ax.set_title('图R2  各场景最低节点电压与限值')
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7, ncol=2)
    fig.tight_layout()
    p = os.path.join(FIG, 'figR2_voltage.png')
    fig.savefig(p)
    plt.close(fig)
    out.append(p)

    # 图C：碳价轨迹
    fig, ax = plt.subplots(figsize=(9, 4))
    for key, fp in sorted(files.items()):
        if not key.endswith('mean_robust'):
            continue
        t, cp = [], []
        with open(fp, encoding='utf-8') as f:
            for row in csv.DictReader(f):
                t.append(int(row['t']))
                cp.append(float(row['carbon_price']))
        ax.plot(t, cp, marker='s', ms=3, drawstyle='steps-post',
                label=key.replace('_mean_robust', ''))
    ax.set_xlabel('时段 (h)')
    ax.set_ylabel('碳价 (元/t)')
    ax.set_title('图R3  三个碳交易窗口的碳价变化（其余时段沿用）')
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    p = os.path.join(FIG, 'figR3_carbon.png')
    fig.savefig(p)
    plt.close(fig)
    out.append(p)
    return out


def fig_roadmap():
    """图1：技术路线（框图）。"""
    fig, ax = plt.subplots(figsize=(11, 5.6))
    boxes = [
        (0.02, 0.62, '输入层\nIEEE33参数\n4×VPP参数\n24h/96点场景'),
        (0.25, 0.62, '日前层\n均值鲁棒申报\n(式10)'),
        (0.46, 0.62, '上层出清\nDistFlow + LP\n节点电价 (式11)'),
        (0.68, 0.62, '碳市场\n撮合(15)\n阻尼价格反馈(16)'),
        (0.25, 0.20, '日内层\n策略接口 × 4\n规则基线 / MASAC待训练\n96步滚动'),
        (0.46, 0.20, '本地交付\nAC潮流校验\n电压/线路'),
        (0.68, 0.20, '电碳结算\n式(13)(14)'),
        (0.87, 0.41, '评价与反馈\n收益/越限\n碳缺额/CVaR'),
    ]
    w, h = 0.19, 0.24
    for x, y, txt in boxes:
        ax.add_patch(plt.Rectangle((x, y), w, h, fc='#eef4f8', ec='#31576d', lw=1.4, zorder=2))
        ax.text(x + w / 2, y + h / 2, txt, ha='center', va='center', fontsize=8.2, zorder=3)
    arrows = [
        ((0.21, 0.74), (0.25, 0.74)), ((0.44, 0.74), (0.46, 0.74)),
        ((0.65, 0.74), (0.68, 0.74)), ((0.775, 0.62), (0.775, 0.44)),
        ((0.25, 0.44), (0.25, 0.32)), ((0.44, 0.32), (0.46, 0.32)),
        ((0.65, 0.32), (0.68, 0.32)), ((0.87, 0.44), (0.87, 0.53)),
    ]
    for (x1, y1), (x2, y2) in arrows:
        ax.annotate('', xy=(x2, y2), xytext=(x1, y1),
                    arrowprops=dict(arrowstyle='->', color='#4a6f85', lw=1.5))
    ax.annotate('合同/碳持仓', xy=(0.6, 0.52), fontsize=7.5, color='#8a5a00', ha='center')
    ax.set_xlim(0, 1.08)
    ax.set_ylim(0.1, 0.95)
    ax.axis('off')
    ax.set_title('图1  项目总体技术路线（两阶段电碳竞价闭环）', fontsize=11)
    fig.tight_layout()
    p = os.path.join(FIG, 'fig1_roadmap.png')
    fig.savefig(p, bbox_inches='tight')
    plt.close(fig)
    return p


def fig_timeline():
    """图3：电碳两阶段时序与交互。"""
    fig, ax = plt.subplots(figsize=(10, 3.6))
    ax.axhline(0.5, color='#31576d', lw=1.2)
    ax.annotate('', xy=(0.98, 0.5), xytext=(0.05, 0.5),
                arrowprops=dict(arrowstyle='->', color='#31576d', lw=1.2))
    marks = [
        (0.08, 'D-1 日前\n均值鲁棒申报'),
        (0.30, '日前出清\n节点电价'),
        (0.50, '日前碳市场\n初始持仓'),
        (0.70, '日内 96 步\n(15 min)'),
        (0.88, '日末结算\n碳缺额惩罚'),
    ]
    for x, txt in marks:
        ax.plot([x, x], [0.44, 0.56], color='#31576d', lw=1.5)
        ax.text(x, 0.64, txt, ha='center', fontsize=8)
    for w, lab in [(0.70, '8:00'), (0.79, '16:00'), (0.86, '22:00')]:
        ax.plot([w], [0.5], 'o', ms=7, color='#e8452c')
    ax.text(0.79, 0.30, '碳窗口 t=32 / 64 / 88（96 步 0 起索引）',
            ha='center', fontsize=8, color='#b52d18')
    ax.set_ylim(0.15, 0.8)
    ax.axis('off')
    ax.set_title('图3A  电碳两阶段时序与碳交易窗口', fontsize=11)
    fig.tight_layout()
    p = os.path.join(FIG, 'fig3_timeline_simple.png')
    fig.savefig(p, bbox_inches='tight')
    plt.close(fig)
    return p


if __name__ == '__main__':
    ps = [fig_roadmap(), fig_topology(), fig_timeline()] + fig_results()
    for p in ps:
        print('saved', p)
