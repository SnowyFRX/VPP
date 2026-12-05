# -*- coding: utf-8 -*-
"""申报书图件（图3-图8）：按《图件需求清单》绘制。

统一规范：正文宽 16 cm（figsize 6.3 in）、300 dpi、宋体/黑体、字号 >= 9 pt。
配色：VPP1 黄 #F2B705 / VPP2 青 #17A2A2 / VPP3 紫 #9B4F96 / VPP4 蓝 #2E6DB4
      电力流 橙 #E07B39 / 碳流 绿 #3E8E5A / 训练虚线 灰 #7A7A7A
输出：figures/fig3_timeline, fig4_carbon_coupling, fig5_vpp_internal,
      fig6_uncertainty, fig7_ctde, fig8_platform  （.png + .svg）
"""
import os
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from envs import config as C                      # noqa: E402

plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'DejaVu Sans']
# 中文用雅黑、拉丁与希腊字母回退到 DejaVu（雅黑缺 μ/λ/ε 等字形）
plt.rcParams['font.family'] = ['Microsoft YaHei', 'DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False
plt.rcParams['svg.fonttype'] = 'none'             # SVG 保留文字为文本，便于 Visio 编辑

FIG = os.path.join(C.ROOT, 'figures')
os.makedirs(FIG, exist_ok=True)

C_DA = '#DCE9F5'      # 日前 浅蓝
C_ID = '#DCEFE2'      # 日内 浅绿
C_TR = '#EDEDED'      # 训练 浅灰
C_ELEC = '#E07B39'    # 电力流
C_CARB = '#3E8E5A'    # 碳流
C_TRAIN = '#7A7A7A'   # 训练
VPP_C = ['#F2B705', '#17A2A2', '#9B4F96', '#2E6DB4']
EDGE = '#31576D'


def box(ax, x, y, w, h, text, fc='white', ec=EDGE, fs=8.5, bold=False,
        ls='-', lw=1.2, radius=0.012, tc='#1a1a1a'):
    p = FancyBboxPatch((x, y), w, h, boxstyle='round,pad=0.004,rounding_size=%f' % radius,
                       fc=fc, ec=ec, lw=lw, ls=ls, zorder=3)
    ax.add_patch(p)
    ax.text(x + w / 2, y + h / 2, text, ha='center', va='center', fontsize=fs,
            fontweight='bold' if bold else 'normal', color=tc, zorder=4,
            linespacing=1.45)


def arrow(ax, p1, p2, color=EDGE, ls='-', lw=1.3, style='-|>', rad=0.0, ms=9):
    a = FancyArrowPatch(p1, p2, arrowstyle=style, mutation_scale=ms,
                        color=color, lw=lw, ls=ls, zorder=2,
                        connectionstyle='arc3,rad=%f' % rad,
                        shrinkA=2, shrinkB=2)
    ax.add_patch(a)


def lab(ax, x, y, text, fs=7.5, color='#333333', ha='center', va='center',
        bold=False, style='normal'):
    ax.text(x, y, text, fontsize=fs, color=color, ha=ha, va=va,
            fontweight='bold' if bold else 'normal', style=style, zorder=5,
            bbox=dict(boxstyle='round,pad=0.15', fc='white', ec='none', alpha=0.85))


def canvas(w, h):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis('off')
    return fig, ax


def save(fig, name):
    outs = []
    for ext in ('png', 'svg'):
        p = os.path.join(FIG, '%s.%s' % (name, ext))
        fig.savefig(p, bbox_inches='tight', pad_inches=0.06,
                    dpi=300, facecolor='white')
        outs.append(p)
    plt.close(fig)
    return outs


# ══════════════════════════════════════════════════ 图3 两阶段时序
def fig3():
    fig, ax = canvas(6.6, 3.7)
    x0, x1 = 0.07, 0.95

    def xpos(hour):
        return x0 + (x1 - x0) * hour / 24.0

    # ── 日前区 ──
    ax.add_patch(FancyBboxPatch((0.03, 0.735), 0.94, 0.235,
                                boxstyle='round,pad=0.003,rounding_size=0.01',
                                fc=C_DA, ec=EDGE, lw=1.0, zorder=1))
    lab(ax, 0.05, 0.945, '日前  T=24（1 h/时段）', fs=8.5, ha='left', bold=True, color='#1F4E79')

    yDA = 0.845
    arrow(ax, (x0, yDA), (x1, yDA), color='#1F4E79', lw=1.5)
    for h in (0, 6, 12, 18, 24):
        x = xpos(h)
        ax.plot([x, x], [yDA - 0.010, yDA + 0.010], color='#1F4E79', lw=1.0, zorder=4)
        lab(ax, x, yDA - 0.030, '%dh' % h, fs=6.8)

    da = [('预测', 0), ('鲁棒申报', 6), ('出清', 12), ('合同/碳持仓', 18)]
    for name, h in da:
        x = xpos(h)
        box(ax, x - 0.058, 0.878, 0.116, 0.046, name, fc='white', fs=6.9, lw=1.0)
    for k in range(len(da) - 1):
        arrow(ax, (xpos(da[k][1]) + 0.058, 0.901), (xpos(da[k + 1][1]) - 0.058, 0.901),
              color=C_ELEC, lw=1.2, ms=7)

    # ── 日内区 ──
    ax.add_patch(FancyBboxPatch((0.03, 0.335), 0.94, 0.305,
                                boxstyle='round,pad=0.003,rounding_size=0.01',
                                fc=C_ID, ec=EDGE, lw=1.0, zorder=1))
    lab(ax, 0.05, 0.618, '日内  T=96（15 min/时段）', fs=8.5, ha='left', bold=True, color='#1E6B3A')

    yID = 0.545
    arrow(ax, (x0, yID), (x1, yID), color='#1E6B3A', lw=1.5)
    for hh in (0, 8, 16, 22, 24):
        x = xpos(hh)
        ax.plot([x, x], [yID - 0.010, yID + 0.010], color='#1E6B3A', lw=1.0, zorder=4)
        lab(ax, x, yID - 0.030, '%02d:00' % hh, fs=6.6)

    idp = [('观测', 0.5), ('策略动作', 4), ('扰动', 7), ('出清', 12), ('交付', 17), ('结算', 21.5)]
    for name, h in idp:
        x = xpos(h)
        box(ax, x - 0.047, 0.578, 0.094, 0.043, name, fc='white', fs=6.6, lw=1.0)
    for k in range(len(idp) - 1):
        arrow(ax, (xpos(idp[k][1]) + 0.047, 0.5995), (xpos(idp[k + 1][1]) - 0.047, 0.5995),
              color=C_ELEC, lw=1.1, ms=6)

    # 碳窗口：竖虚线穿过日内区，标签放在刻度下方错开
    for hh, step in ((8, 32), (16, 64), (22, 88)):
        x = xpos(hh)
        ax.plot([x, x], [0.385, 0.628], ls='--', color=C_CARB, lw=1.3, zorder=2)
        lab(ax, x, 0.415, '碳窗口\nstep %d' % step, fs=6.2, color=C_CARB, bold=True)

    # ── 衔接 ──
    arrow(ax, (0.905, 0.735), (0.905, 0.665), color=C_ELEC, lw=1.6)
    lab(ax, 0.893, 0.700, '合同/初始碳持仓\n（展成 96 点）', fs=6.4, color=C_ELEC, ha='right')
    arrow(ax, (0.075, 0.335), (0.075, 0.283), color=C_TRAIN, ls='--', lw=1.1, ms=7)
    lab(ax, 0.088, 0.309, '日内状态/偏差反馈', fs=6.4, color=C_TRAIN, ha='left')

    # ── 图例 ──
    ax.add_patch(Rectangle((0.05, 0.165), 0.022, 0.030, fc=C_DA, ec=EDGE, lw=0.8, zorder=3))
    lab(ax, 0.078, 0.180, '日前决策', fs=6.8, ha='left')
    ax.add_patch(Rectangle((0.185, 0.165), 0.022, 0.030, fc=C_ID, ec=EDGE, lw=0.8, zorder=3))
    lab(ax, 0.213, 0.180, '日内滚动', fs=6.8, ha='left')
    ax.plot([0.315, 0.345], [0.180, 0.180], color=C_CARB, ls='--', lw=1.4)
    lab(ax, 0.350, 0.180, '碳交易窗口', fs=6.8, ha='left')
    ax.plot([0.470, 0.500], [0.180, 0.180], color=C_ELEC, lw=1.6)
    lab(ax, 0.505, 0.180, '电力/合同流', fs=6.8, ha='left')
    ax.plot([0.620, 0.650], [0.180, 0.180], color=C_TRAIN, ls='--', lw=1.1)
    lab(ax, 0.655, 0.180, '状态反馈', fs=6.8, ha='left')

    ax.set_title('图3  电碳两阶段时序与交互', fontsize=10.5, pad=8)
    return save(fig, 'fig3_timeline')


# ══════════════════════════════════════════════════ 图4 出清-碳耦合
def fig4():
    fig, ax = canvas(6.6, 4.0)

    box(ax, 0.03, 0.62, 0.26, 0.15, 'VPP 报量报价\n配额买卖需求', fc='#FFF6DC', fs=8)
    box(ax, 0.37, 0.62, 0.26, 0.15, '配电网 LP 出清\n式(11) + DistFlow', fc=C_DA, fs=8, bold=True)
    box(ax, 0.71, 0.62, 0.26, 0.15, '节点电价 / 成交量\nλ_n, P_i', fc='#EAF3FA', fs=8)

    box(ax, 0.37, 0.20, 0.26, 0.15, '碳市场撮合\n式(15)', fc='#E6F2EA', fs=8, bold=True)
    box(ax, 0.03, 0.20, 0.26, 0.15, '碳价 λ^C\n式(16) 阻尼反馈', fc='#E6F2EA', fs=8)
    box(ax, 0.71, 0.20, 0.26, 0.15, '燃气与购电排放 e_t\n式(8)', fc='#F5EFE6', fs=8)

    # 上排横向
    arrow(ax, (0.29, 0.695), (0.37, 0.695), color=C_ELEC, lw=1.6)
    arrow(ax, (0.63, 0.695), (0.71, 0.695), color=C_ELEC, lw=1.6)
    # 出清 -> 排放
    arrow(ax, (0.50, 0.62), (0.84, 0.35), color=C_CARB, lw=1.4, rad=-0.12)
    lab(ax, 0.735, 0.475, '燃气出力\n购电量', fs=6.8, color=C_CARB)
    # 排放 -> 碳市场
    arrow(ax, (0.71, 0.275), (0.63, 0.275), color=C_CARB, lw=1.4)
    lab(ax, 0.67, 0.31, '配额需求', fs=6.6, color=C_CARB)
    # 碳市场 -> 碳价
    arrow(ax, (0.37, 0.275), (0.29, 0.275), color=C_CARB, lw=1.4)
    # 碳价 -> VPP报价（回环）
    arrow(ax, (0.16, 0.35), (0.16, 0.62), color=C_CARB, lw=1.6)
    lab(ax, 0.155, 0.485, '扩展接口：碳价 → 燃气边际成本\n→ 含碳购电基准 → VPP 重新报价', fs=6.8, color=C_CARB)
    # 节点电价 -> VPP（收益）
    arrow(ax, (0.84, 0.62), (0.84, 0.56), color=C_ELEC, lw=1.2, ls='--', ms=7)
    arrow(ax, (0.84, 0.56), (0.16, 0.56), color=C_ELEC, lw=1.0, ls='--', ms=7, rad=0.0)
    arrow(ax, (0.16, 0.56), (0.16, 0.62), color=C_ELEC, lw=1.0, ls='--', ms=7)
    lab(ax, 0.50, 0.585, '节点电价信号 → VPP 收益与下一轮报价', fs=6.6, color=C_ELEC)

    lab(ax, 0.50, 0.115, '注：当前轻量版将碳价用于持仓与结算；碳价→报价为扩展接口，虚线为价格信号',
        fs=6.8, color='#555555')
    ax.set_title('图4  上层配电网出清与碳市场耦合关系', fontsize=10.5, pad=6)
    return save(fig, 'fig4_carbon_coupling')


# ══════════════════════════════════════════════════ 图5 VPP 内部
def fig5():
    fig, ax = canvas(6.6, 4.2)

    # VPP 虚线大框
    ax.add_patch(FancyBboxPatch((0.10, 0.16), 0.56, 0.68,
                                boxstyle='round,pad=0.004,rounding_size=0.015',
                                fc='#FBFBFB', ec=VPP_C[0], lw=1.8, ls='--', zorder=1))
    lab(ax, 0.135, 0.805, 'VPP i（虚线框内为私有资源）', fs=7.6, ha='left',
        color='#9C7400', bold=True)

    # 内部资源
    res = [('光伏 PV', 0.13, 0.66), ('风机 WT', 0.30, 0.66), ('燃气 MT', 0.47, 0.66),
           ('储能 ESS', 0.13, 0.34), ('可调负荷 DR', 0.30, 0.34), ('固定负荷', 0.47, 0.34)]
    for name, x, y in res:
        box(ax, x, y, 0.135, 0.10, name, fc='white', fs=7.6)

    # 功率平衡节点
    ax.add_patch(plt.Circle((0.38, 0.525), 0.032, fc='#FFF3D0', ec=VPP_C[0], lw=1.6, zorder=4))
    lab(ax, 0.38, 0.525, 'Σ', fs=9, bold=True, color='#9C7400')
    lab(ax, 0.38, 0.472, '式(1) 功率平衡', fs=6.8, color='#9C7400', bold=True)

    for name, x, y in res:
        cx, cy = x + 0.0675, y + (0.10 if y < 0.5 else 0.0)
        arrow(ax, (cx, cy), (0.38 + (0.03 if cx < 0.38 else -0.03), 0.525),
              color=C_ELEC, lw=1.0, ms=6)

    # 对外接口
    arrow(ax, (0.66, 0.525), (0.80, 0.525), color=C_ELEC, lw=2.0)
    lab(ax, 0.73, 0.575, '净注入功率\nP_sell − P_buy', fs=7, color=C_ELEC, bold=True)
    box(ax, 0.80, 0.44, 0.17, 0.17, '配电网\nIEEE33', fc=C_DA, fs=8, bold=True)

    # 碳链
    arrow(ax, (0.537, 0.66), (0.537, 0.775), color=C_CARB, lw=1.3, ls='--', ms=7)
    lab(ax, 0.60, 0.775, '排放：燃气 + 购电\nε_MT·P_MT\n+ ε_grid·P_buy', fs=6.6, color=C_CARB, ha='left')
    box(ax, 0.80, 0.16, 0.17, 0.16, '碳市场\n配额/碳价', fc='#E6F2EA', fs=7.6)
    arrow(ax, (0.66, 0.36), (0.80, 0.245), color=C_CARB, lw=1.3, ls='--', ms=7)
    lab(ax, 0.735, 0.315, '配额需求', fs=6.4, color=C_CARB)

    # 注释
    lab(ax, 0.10, 0.10, '储能：SOC 递推式(6)；DR：记录累计调节量（能量中性为扩展约束）；无功：动作接口预留',
        fs=6.6, ha='left', color='#555555')
    ax.set_title('图5  VPP 内部资源与功率平衡', fontsize=10.5, pad=6)
    return save(fig, 'fig5_vpp_internal')


# ══════════════════════════════════════════════════ 图6 均值鲁棒不确定集
def fig6():
    fig, ax = plt.subplots(figsize=(6.6, 3.6))
    rng = np.random.default_rng(7)
    h = np.arange(24)
    base = 2.2 + 1.1 * np.sin((h - 7) / 24 * 2 * np.pi) ** 2
    fc = base
    mu = 0.05 * np.sin(h / 24 * 2 * np.pi) - 0.03      # 误差均值漂移
    half = 0.12                                        # 均值不确定集半宽（相对）

    worst = fc * (1 + mu - half)                       # 新能源少发的最坏均值
    best = fc * (1 + mu + half)

    ax.fill_between(h, fc * (1 + mu - half), fc * (1 + mu + half),
                    color='#BFD8EA', alpha=0.55, label='均值不确定集 U（均值漂移范围）')
    ax.plot(h, fc, 'k-', lw=2.0, label='预测新能源出力')
    ax.plot(h, worst, color='#D62728', ls='--', lw=1.8, label='最坏均值（少发方向）')
    ax.plot(h, fc * (1 + mu), color='#2E6DB4', ls=':', lw=1.4, label='误差均值 μ̂')
    ax.set_xlabel('时段 (h)', fontsize=9)
    ax.set_ylabel('新能源可用出力 (MW)', fontsize=9)
    ax.set_xlim(0, 23)
    ax.grid(alpha=0.28)
    ax.legend(fontsize=7.5, loc='upper left', framealpha=0.9)
    ax.set_title('图6  新能源侧日前均值鲁棒不确定集示意', fontsize=10.5, pad=6)
    ax.text(0.99, 0.03, '示意图，非算例结果', transform=ax.transAxes,
            ha='right', fontsize=7, color='#777777', style='italic')
    fig.tight_layout()
    return save(fig, 'fig6_uncertainty')


def poly_arrow(ax, pts, color=EDGE, ls='-', lw=1.2, ms=8):
    """折线箭头：前面各段用直线，最后一段带箭头。"""
    for i in range(len(pts) - 2):
        ax.plot([pts[i][0], pts[i + 1][0]], [pts[i][1], pts[i + 1][1]],
                color=color, ls=ls, lw=lw, zorder=2, solid_capstyle='round')
    arrow(ax, pts[-2], pts[-1], color=color, ls=ls, lw=lw, ms=ms)


# ══════════════════════════════════════════════════ 图7 CTDE 框架
def fig7():
    fig, ax = canvas(6.6, 4.4)

    lab(ax, 0.02, 0.955, '执行阶段（分散）', fs=7.6, ha='left', bold=True, color='#1F4E79')
    for k in range(4):
        x = 0.055 + k * 0.235
        box(ax, x, 0.78, 0.195, 0.13,
            'VPP%d 演员 π_θ\n本地观测 o_%d' % (k + 1, k + 1),
            fc='white', ec=VPP_C[k], lw=1.8, fs=7.4)
    box(ax, 0.055, 0.44, 0.89, 0.14, '配电网环境（96 步）：潮流校验 + 电碳结算 + 碳窗口',
        fc=C_ID, fs=8, bold=True)
    for k in range(4):
        x = 0.1525 + k * 0.235
        arrow(ax, (x, 0.78), (x, 0.585), color=C_ELEC, lw=1.3, ms=7)
    lab(ax, 0.955, 0.685, '动作 a\n(7 类连续量)', fs=6.6, color=C_ELEC, ha='right')

    # 训练区
    ax.add_patch(FancyBboxPatch((0.03, 0.055), 0.93, 0.32,
                                boxstyle='round,pad=0.004,rounding_size=0.012',
                                fc=C_TR, ec=C_TRAIN, lw=1.2, ls='--', zorder=1))
    lab(ax, 0.05, 0.345, '训练阶段（集中）—— 训练时使用，执行时移除', fs=7.4,
        ha='left', color='#4A4A4A', bold=True)

    box(ax, 0.10, 0.16, 0.25, 0.13, '集中式收益评论家 Q_r\n联合观测 + 联合动作', fc='white', fs=7.0)
    box(ax, 0.395, 0.16, 0.25, 0.13, '集中式约束评论家 Q_c\n估计越限风险价值', fc='white', fs=7.0)
    box(ax, 0.70, 0.16, 0.24, 0.13, '自然智能体\n负荷/新能源/配额扰动', fc='#F7E6E6', fs=6.9)

    # 环境 -> 评论家（垂直，不穿框）
    arrow(ax, (0.225, 0.44), (0.225, 0.295), color=C_TRAIN, ls='--', lw=1.2, ms=7)
    arrow(ax, (0.52, 0.44), (0.52, 0.295), color=C_TRAIN, ls='--', lw=1.2, ms=7)
    lab(ax, 0.238, 0.318, '联合观测/联合动作', fs=6.3, color=C_TRAIN, ha='left')
    lab(ax, 0.533, 0.318, '评价信号', fs=6.3, color=C_TRAIN, ha='left')

    # 评论家 -> 演员（左侧绕行，不穿环境框）
    poly_arrow(ax, [(0.10, 0.225), (0.022, 0.225), (0.022, 0.845), (0.055, 0.845)],
               color=C_TRAIN, ls='--', lw=1.2, ms=7)
    lab(ax, 0.032, 0.62, '策略更新', fs=6.2, color=C_TRAIN, ha='center')

    # 自然智能体 -> 环境（右侧上行）
    arrow(ax, (0.82, 0.295), (0.82, 0.44), color='#B03A3A', ls='--', lw=1.2, ms=7)
    arrow(ax, (0.70, 0.225), (0.645, 0.225), color='#B03A3A', ls='--', lw=1.2, ms=7)
    lab(ax, 0.672, 0.262, '不利扰动', fs=6.2, color='#B03A3A', ha='center')

    lab(ax, 0.55, 0.018, '奖励 = 本地利润 − 电压/线路越限惩罚 − 碳缺额惩罚',
        fs=6.8, color='#333333')
    ax.set_title('图7  日内 CTDE 与自然智能体训练框架', fontsize=10.5, pad=6)
    return save(fig, 'fig7_ctde')


# ══════════════════════════════════════════════════ 图8 平台四模块
def fig8():
    fig, ax = canvas(6.6, 3.9)

    mods = [
        ('① 数据导入', ['IEEE33 节点（已实现）', 'VPP 参数表', '24h/96 点预测场景', '碳参数'], 0.03, 0.54),
        ('② 日前调度', ['均值鲁棒申报', 'LP 出清 + 节点电价', '碳市场撮合', '合同与初始持仓'], 0.37, 0.54),
        ('③ 日内滚动', ['96 步多智能体策略', '碳窗口 8/16/22', '交付与潮流校验', '滚动执行/明细查看'], 0.71, 0.54),
        ('④ 结果分析', ['随机日成本对比', 'CVaR 尾部风险', '多方法对比', '图表与 CSV 导出'], 0.37, 0.06),
    ]
    for title, items, x, y in mods:
        box(ax, x, y, 0.26, 0.30, '', fc='white', ec=EDGE, lw=1.3)
        ax.add_patch(FancyBboxPatch((x, y + 0.245), 0.26, 0.055,
                                    boxstyle='round,pad=0.002,rounding_size=0.008',
                                    fc='#DCE9F5', ec=EDGE, lw=1.2, zorder=4))
        ax.text(x + 0.13, y + 0.272, title, ha='center', va='center',
                fontsize=8.4, fontweight='bold', color='#1F4E79', zorder=5)
        for k, it in enumerate(items):
            ax.text(x + 0.018, y + 0.215 - k * 0.052, '· ' + it, ha='left', va='center',
                    fontsize=7.0, color='#333333', zorder=5)

    # 流程箭头
    arrow(ax, (0.29, 0.69), (0.37, 0.69), color=C_ELEC, lw=1.5)
    arrow(ax, (0.63, 0.69), (0.71, 0.69), color=C_ELEC, lw=1.5)
    arrow(ax, (0.50, 0.54), (0.50, 0.36), color=C_ELEC, lw=1.5)
    lab(ax, 0.515, 0.45, '结果\n汇总', fs=6.6, color=C_ELEC, ha='left')
    arrow(ax, (0.37, 0.21), (0.29, 0.21), color=C_TRAIN, ls='--', lw=1.1, ms=7)
    lab(ax, 0.33, 0.245, '参数回灌', fs=6.4, color=C_TRAIN)

    lab(ax, 0.03, 0.02, '配置驱动：YAML 管算例参数；结果导出 CSV/JSON；当前实现 33 节点 4 VPP，69/123 节点为后续扩展',
        fs=6.5, ha='left', color='#555555')
    ax.set_title('图8  仿真平台四模块架构', fontsize=10.5, pad=6)
    return save(fig, 'fig8_platform')


if __name__ == '__main__':
    allp = []
    for fn in (fig3, fig4, fig5, fig6, fig7, fig8):
        ps = fn()
        allp += ps
        print('saved', os.path.basename(ps[0]), '+', os.path.basename(ps[1]))
    print('共 %d 个文件' % len(allp))
