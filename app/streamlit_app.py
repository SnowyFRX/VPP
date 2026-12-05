# -*- coding: utf-8 -*-
"""多 VPP 电碳两阶段竞价仿真平台（Streamlit 前端 + Python 计算脚本）。

形态说明：这是「脚本 + 网页前端」的轻量应用，不需要登录、数据库、服务器部署。
    - 计算全部在 envs/ day_ahead/ evaluation/ 里的 Python 模块
    - 本文件只负责界面、参数、出图
启动：
    python -m streamlit run app/streamlit_app.py
"""
import hashlib
import json
import os
import sys
import time

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import theme as TH                                                # noqa: E402
import policies as POL                                             # noqa: E402
from day_ahead.clearing import clear_market                        # noqa: E402
from day_ahead.robust_bid import day_ahead_bid                     # noqa: E402
from envs import config as C                                       # noqa: E402
from envs.carbon_market import CarbonMarket, carbon_adjusted_price  # noqa: E402
from envs.distflow import VMAX as DF_VMAX, VMIN as DF_VMIN
from envs.ieee33 import load_network                               # noqa: E402
from envs.market_env import ACTION_NAMES, MarketEnv, build_scenario, to_96  # noqa: E402
from evaluation import metrics                                     # noqa: E402
from evaluation.export_bundle import (build_experiment_zip, build_live_bundle,
                                      build_report_markdown)  # noqa: E402
from scripts.run_day_ahead import make_error_samples                # noqa: E402

APP_NAME = '多 VPP 电碳两阶段竞价仿真平台'
APP_VER = 'v0.5'
_CJK_FONTS = (['Microsoft YaHei', 'SimHei', 'DejaVu Sans']
              if sys.platform.startswith('win')
              else ['WenQuanYi Zen Hei', 'Noto Sans CJK SC', 'DejaVu Sans'])
plt.rcParams['font.sans-serif'] = _CJK_FONTS
plt.rcParams['font.family'] = 'sans-serif'
plt.rcParams['axes.unicode_minus'] = False
# 图表与暖奶油底协调：去边框、暖灰刻度、无网格重色
plt.rcParams['figure.facecolor'] = TH.CREAM
plt.rcParams['axes.facecolor'] = TH.CREAM
plt.rcParams['axes.edgecolor'] = TH.LINE
plt.rcParams['axes.labelcolor'] = TH.MUTED
plt.rcParams['xtick.color'] = TH.MUTED
plt.rcParams['ytick.color'] = TH.MUTED
plt.rcParams['grid.color'] = TH.LINE
plt.rcParams['text.color'] = TH.CHARCOAL
# 图表输出精度：150 dpi + 更大画幅，避免页面拉伸后发虚、字小、留白多
plt.rcParams['figure.dpi'] = 150
plt.rcParams['savefig.dpi'] = 150
plt.rcParams['axes.titlesize'] = 10.5
plt.rcParams['axes.labelsize'] = 9.5
plt.rcParams['xtick.labelsize'] = 8.5
plt.rcParams['ytick.labelsize'] = 8.5
plt.rcParams['legend.fontsize'] = 8.5

st.set_page_config(page_title=APP_NAME, layout='wide', page_icon='⚡',
                   initial_sidebar_state='expanded')
TH.inject(st)

PAGES = ['🏠 首页', '① 数据导入', '② 日前调度', '③ 日内滚动', '④ 结果分析', '⑤ 3D沙盘']
SCENARIOS = ['normal', 'pv_high', 'load_peak', 'carbon_volatile', 'extreme_dev']
SCN_CN = {'normal': '正常日', 'pv_high': '光伏大发日', 'load_peak': '负荷高峰日',
          'carbon_volatile': '碳价波动日', 'extreme_dev': '极端偏差日'}


# ═══════════════════════════════════════════════ 缓存与配置
@st.cache_resource
def get_net():
    return load_network(ROOT)


@st.cache_data
def get_cfg():
    return (C.load_network_cfg(), C.load_vpp_cfg(), C.load_carbon_cfg(),
            C.load_scenario_cfg())


net = get_net()
cfg_net, cfg_vpp, cfg_carbon, cfg_scn = get_cfg()
VPP_NODES = [v['node'] - 1 for v in cfg_vpp['vpps']]
VPP_C = TH.VPP_C
RETAIL_PRICE = 0.60       # 内部用户零售电价，元/kWh（轻量算例假设值）


def retail_revenue(env, step):
    """该步内部用户零售收入（元），供首页与日内页共用同一结算口径。"""
    return (sum(env._avail_load[i, step] for i in range(env.n_agents))
            * 1000.0 * RETAIL_PRICE * env.dt)


# ═══════════════════════════════════════════════ 交互图表（Plotly）统一入口
# 数据口径只在 fig_*（静态）与 p_*（交互）两处各自呈现，计算不在这里重复。
# 没装 plotly 时自动回退静态 matplotlib 图，平台照常可用。
try:
    import charts_interactive as CI                                 # noqa: E402
    CI.configure(vmin=DF_VMIN, vmax=DF_VMAX,
                 windows=tuple(cfg_carbon.get('windows', (32, 64, 88))),
                 vpp_nodes=tuple(int(v['node']) for v in cfg_vpp['vpps']),
                 vpp_ids=tuple(int(v['id']) for v in cfg_vpp['vpps']),
                 scn_cn=SCN_CN,
                 c_ref=carbon_adjusted_price(cfg_net.get('c_grid', 0.45),
                                             cfg_carbon['eta_grid'],
                                             cfg_carbon['price_init']))
    HAVE_PLOTLY = True
except Exception:                                                   # noqa: BLE001
    CI = None
    HAVE_PLOTLY = False

CHART_HINT = ('图表可交互：悬停读数 · 框选缩放 · 双击还原 · 点图例隐藏/显示曲线 · '
              '右上角相机保存高清 PNG。') if HAVE_PLOTLY else ''


def show(kind, *args, key=None, **kw):
    """渲染图表：优先交互版 CI.p_<kind>，回退静态版 fig_<kind>。"""
    if HAVE_PLOTLY:
        fig = getattr(CI, 'p_' + kind)(*args, **kw)
        st.plotly_chart(fig, width='stretch', theme=None, config=CI.PLOT_CONFIG,
                        key=key or ('chart_' + kind))
    else:
        st.pyplot(globals()['fig_' + kind](*args, **kw), width='stretch')


# ═══════════════════════════════════════════════ 绘图（matplotlib → 页面）
FIG_W = 10.4          # 统一画幅宽度（英寸）：配合 150 dpi，页面拉伸后依然清晰


def _style(ax):
    """统一图表风格：去上右框、暖灰网格、细刻度 + 次刻度。"""
    for s in ('top', 'right'):
        ax.spines[s].set_visible(False)
    ax.spines['left'].set_color(TH.LINE)
    ax.spines['bottom'].set_color(TH.LINE)
    ax.grid(alpha=0.55, lw=0.7, color=TH.LINE)
    ax.set_axisbelow(True)
    ax.tick_params(labelsize=8.5, length=3.5, width=0.7)
    ax.minorticks_on()
    ax.tick_params(which='minor', length=2, width=0.5, color=TH.LINE)
    ax.grid(which='minor', alpha=0.28, lw=0.45, color=TH.LINE)


def _hour_ticks(ax, T=24):
    """日前 24 时段：每 2 h 主刻度 + 每 1 h 次刻度，末时段补齐。"""
    ax.set_xticks(sorted(set(list(range(0, T, 2)) + [T - 1])))
    ax.set_xticks(range(T), minor=True)
    ax.set_xlim(-0.6, T - 0.4)


def _step_ticks(ax, n=96):
    """日内 96 步：每 2 h（8 步）主刻度标 HH:MM，每 30 min 次刻度。"""
    major = list(range(0, n, 8))
    if major[-1] != n - 1:
        major.append(n - 1)
    ax.set_xticks(major, ['%02d:%02d' % (k // 4, (k % 4) * 15) for k in major])
    ax.set_xticks(range(0, n, 2), minor=True)
    ax.set_xlim(-0.8, n - 0.2)


def _carbon_window_marks(ax, n=96, label=False):
    """碳交易窗口（32/64/88 步）竖参考线；label=True 时标时刻。"""
    for w in cfg_carbon.get('windows', [32, 64, 88]):
        if w < n:
            ax.axvline(w, color=TH.MUTED, ls=':', lw=0.8, alpha=0.55, zorder=1)
            if label:
                ax.text(w, ax.get_ylim()[1], ' %02d:%02d' % (w // 4, (w % 4) * 15),
                        fontsize=7, color=TH.MUTED, va='top', ha='left', alpha=0.8)


def fig_lmp(lmp_series, T, compare=None):
    """节点电价。compare 传入 {场景名: lmp矩阵} 时叠加多场景对比。

    上方面板：各场景平均电价（小时出清价，steps-mid，时段内恒定）。
    下方面板：各场景同时段节点价差（max−min），直接量化网络约束强度。
    单场景模式：节点电价区间带 + 均线 + 阻塞时段阴影 + 峰值精确标注。
    """
    colors = [TH.CHARCOAL, '#5c7a52', '#c0392b', '#2E6DB4', '#9B4F96']
    linestyles = ['-', '--', '-.', ':', (0, (5, 1, 1, 1))]
    markers = ['o', 's', '^', 'D', 'v']
    widths = [1.8, 1.8, 2.0, 1.8, 2.3]

    if compare:
        fig, (ax, axd) = plt.subplots(
            2, 1, figsize=(FIG_W, 4.9), sharex=True,
            gridspec_kw={'height_ratios': [1.45, 1.0]})
        items = list(enumerate(compare.items()))
        items.sort(key=lambda kv: -float(np.mean(np.asarray(kv[1][1]).mean(axis=1))))
        all_y, all_d = [], []
        spread_peak = (0.0, '', -1)
        for k, (name, series) in items:
            arr = np.asarray(series, dtype=float)
            y_mean = np.nanmean(arr, axis=1)
            y_spread = np.nanmax(arr, axis=1) - np.nanmin(arr, axis=1)
            all_y.append(y_mean)
            all_d.append(y_spread)
            c = colors[k % len(colors)]
            ls = linestyles[k % len(linestyles)]
            mk = markers[k % len(markers)]
            lw = widths[k % len(widths)]
            ax.plot(np.arange(len(arr)), y_mean, color=c, lw=lw, ls=ls,
                    marker=mk, ms=3.6, markevery=2, alpha=0.92,
                    drawstyle='steps-mid', label=name)
            axd.plot(np.arange(len(arr)), y_spread, color=c, lw=lw, ls=ls,
                     marker=mk, ms=3.2, markevery=2, alpha=0.92,
                     drawstyle='steps-mid')
            j = int(np.nanargmax(y_spread))
            if y_spread[j] > spread_peak[0]:
                spread_peak = (float(y_spread[j]), name, j)
        _padded_ylim(ax, np.concatenate(all_y), pad_ratio=0.14, min_pad=0.01)
        ax.set_ylabel('平均节点电价（元/kWh）')
        ax.legend(fontsize=8.5, frameon=False, ncol=5,
                  loc='lower center', bbox_to_anchor=(0.5, 1.02))
        _style(ax)

        # 碳价传导放大框：只画「非阻塞时段」的平均电价。
        # 否则阻塞（0.49→0.60）与碳价传导（0.4949→0.4973）量级差 20 倍，
        # 后者会被压成一条线，看不出碳价确实进了电价。
        # 使用标准 ax.inset_axes 替代 axes_grid1.inset_axes，与 tight_layout 完全兼容
        axins = ax.inset_axes([0.04, 0.56, 0.34, 0.35])
        nb_vals, nb_labels = [], []
        for k, (name, series) in items:
            arr = np.asarray(series, dtype=float)
            ym = np.nanmean(arr, axis=1)
            sp = np.nanmax(arr, axis=1) - np.nanmin(arr, axis=1)
            m = sp < 1e-6                      # 非阻塞时段
            if not np.any(m):
                continue
            c = colors[k % len(colors)]
            axins.plot(np.arange(len(arr))[m], ym[m], color=c,
                       lw=1.4 if k else 1.6, ls=linestyles[k % len(linestyles)],
                       marker=markers[k % len(markers)], ms=2.4, alpha=0.95,
                       drawstyle='steps-mid')
            nb_vals.append(ym[m])
            nb_labels.append((name, float(ym[m].max())))
        if nb_vals:
            _padded_ylim(axins, np.concatenate(nb_vals),
                         pad_ratio=0.18, min_pad=0.0006)
            if len(nb_labels) > 1:
                nb_labels.sort(key=lambda x: -x[1])
                axins.annotate('%s %.4f' % (nb_labels[0][0], nb_labels[0][1]),
                               (0.03, 0.94), xycoords='axes fraction',
                               fontsize=6.2, va='top', color=TH.CH_WARN)
        axins.set_title('放大：非阻塞段的碳价传导', fontsize=7.2, pad=2)
        axins.tick_params(labelsize=6.2, length=2, width=0.5)
        for s in ('top', 'right'):
            axins.spines[s].set_visible(False)
        axins.grid(alpha=0.22, lw=0.5)

        axd.axhline(0.0, color=TH.LINE, lw=1.0)
        _padded_ylim(axd, np.concatenate(all_d + [np.zeros(1)]),
                     pad_ratio=0.22, min_pad=0.004)
        if spread_peak[2] >= 0 and spread_peak[0] > 1e-6:
            axd.annotate('最大价差 %.4f · %s · %d时'
                         % (spread_peak[0], spread_peak[1], spread_peak[2]),
                         (spread_peak[2], spread_peak[0]),
                         xytext=(0, 9), textcoords='offset points',
                         ha='center', fontsize=8.5, color=TH.CH_WARN)
        axd.set_ylabel('节点价差 max-min（元/kWh）')
        axd.set_xlabel('日前时段（0–23 h）')
        _hour_ticks(axd, T)
        _style(axd)
        fig.tight_layout()
        return fig

    fig, ax = plt.subplots(figsize=(FIG_W, 3.4))
    x = np.arange(T)
    arr = np.asarray(lmp_series, dtype=float)
    y_min, y_max, y_mean = arr.min(axis=1), arr.max(axis=1), arr.mean(axis=1)
    ax.fill_between(x, y_min, y_max, step='mid',
                    color=TH.CHARCOAL, alpha=0.10, label='节点电价区间（min–max）')
    ax.plot(x, y_mean, color=TH.CHARCOAL, lw=2.0,
            marker='o', ms=3.4, drawstyle='steps-mid', label='平均节点电价')
    # 阻塞时段（存在节点价差）整块阴影，连续时段合并
    lift = np.where(y_max - y_min > 1e-6)[0]
    if len(lift):
        start = prev = int(lift[0])
        for b in lift[1:]:
            b = int(b)
            if b == prev + 1:
                prev = b
            else:
                ax.axvspan(start - 0.48, prev + 0.48, color=TH.CH_ACCENT, alpha=0.13)
                start = prev = b
        ax.axvspan(start - 0.48, prev + 0.48, color=TH.CH_ACCENT, alpha=0.13)
    peak_t = int(np.nanargmax(y_mean))
    ax.annotate('峰值 %.4f 元/kWh · %d时' % (y_mean[peak_t], peak_t),
                (peak_t, y_mean[peak_t]), xytext=(0, 10),
                textcoords='offset points', ha='center', fontsize=8.5)
    if len(lift):
        spread = y_max - y_min
        j = int(np.argmax(spread))
        ax.annotate('最大节点价差 %.4f' % spread[j], (j, y_max[j]),
                    xytext=(6, -12), textcoords='offset points',
                    ha='left', fontsize=8.5, color=TH.CH_WARN)
    _padded_ylim(ax, np.concatenate([y_min, y_max]), pad_ratio=0.16, min_pad=0.01)
    ax.set_xlabel('日前时段（0–23 h）')
    ax.set_ylabel('节点电价（元/kWh）')
    _hour_ticks(ax, T)
    ax.legend(fontsize=8.5, frameon=False, ncol=2,
              loc='lower center', bbox_to_anchor=(0.5, 1.02))
    _style(ax)
    fig.tight_layout()
    return fig


def count_voltage_violations(v_series):
    """按 15 分钟步统计越限，统一使用当前电压限值。"""
    v = np.asarray(v_series, dtype=float)
    if v.size == 0:
        return 0
    return int(np.sum((v[:, 0] < DF_VMIN) | (v[:, 1] > DF_VMAX)))


def _padded_ylim(ax, values, pad_ratio=0.08, min_pad=1e-3):
    """坐标同时容纳曲线、限值和标注，避免固定范围裁线。"""
    vals = np.asarray(values, dtype=float)
    vals = vals[np.isfinite(vals)]
    if not vals.size:
        return
    lo, hi = float(vals.min()), float(vals.max())
    pad = max((hi - lo) * pad_ratio, min_pad)
    ax.set_ylim(lo - pad, hi + pad)


def fig_voltage(v_series, leaf=None):
    """日内 96 步电压带：全网 min/max + 末端 bus18 + 限值 + 越限阴影 + 碳窗口。"""
    fig, ax = plt.subplots(figsize=(FIG_W, 3.6))
    v = np.asarray(v_series, dtype=float)
    if v.ndim != 2 or v.shape[1] < 2:
        v = np.full((1, 2), np.nan)
    lo, hi = v[:, 0], v[:, 1]
    t = np.arange(len(lo))
    ax.fill_between(t, lo, hi, color=TH.CH_WARN, alpha=0.09, label='全网电压范围')
    ax.plot(t, lo, color=TH.CH_WARN, lw=1.7, label='全网最低电压')
    ax.plot(t, hi, color=TH.CH_ACCENT, lw=1.2, alpha=0.8, label='全网最高电压')
    if leaf is not None and len(leaf):
        ax.plot(t[:len(leaf)], leaf, color=TH.CH_GOOD, lw=1.5, label='末端节点 bus18')
    ax.axhline(DF_VMIN, ls='--', c=TH.CH_WARN, lw=1.0, alpha=0.85,
               label='下限 %.2f' % DF_VMIN)
    ax.axhline(DF_VMAX, ls='--', c=TH.CH_ACCENT, lw=1.0, alpha=0.85,
               label='上限 %.2f' % DF_VMAX)
    values = [lo, hi, np.array([DF_VMIN, DF_VMAX])]
    if leaf is not None and len(leaf):
        values.append(np.asarray(leaf, dtype=float))
    _padded_ylim(ax, np.concatenate(values), pad_ratio=0.10, min_pad=0.004)
    # 越限步整段红色阴影（含上下限两侧）
    viol = np.where((lo < DF_VMIN) | (hi > DF_VMAX))[0]
    for k in viol:
        ax.axvspan(k - 0.5, k + 0.5, color=TH.CH_WARN, alpha=0.16, zorder=0)
    _carbon_window_marks(ax, len(lo), label=True)
    # 全局最低电压精确标注
    if np.isfinite(lo).any():
        j = int(np.nanargmin(lo))
        ax.annotate('最低 %.4f p.u. · %02d:%02d' % (lo[j], j // 4, (j % 4) * 15),
                    (j, lo[j]), xytext=(8, -14), textcoords='offset points',
                    fontsize=8.5, color=TH.CH_WARN,
                    arrowprops=dict(arrowstyle='->', color=TH.CH_WARN, lw=0.8))
    ax.set_xlabel('日内时刻（15 min/步，共 %d 步）' % len(lo))
    ax.set_ylabel('电压 (p.u.)')
    _step_ticks(ax, len(lo))
    ax.legend(fontsize=8, ncol=5, frameon=False, loc='upper center',
              bbox_to_anchor=(0.5, -0.20))
    _style(ax)
    fig.tight_layout()
    return fig


def fig_carbon(prices, trades=None):
    """碳市场双面板：上 = 96 步价格轨迹 + 三窗口成交价精确标注；下 = 分窗口买卖成交量。"""
    prices = np.asarray(prices, dtype=float)
    windows = np.asarray(cfg_carbon.get('windows', [32, 64, 88]), dtype=int)
    hours = windows / 4.0
    wp = np.array([prices[w] if w < len(prices) else np.nan for w in windows])
    buy = np.zeros(len(windows))
    sell = np.zeros(len(windows))
    for rec in trades or []:
        hit = np.where(windows == int(rec['t']))[0]
        if hit.size:
            j = int(hit[0])
            buy[j] += float(rec.get('buy', 0.0))
            sell[j] += float(rec.get('sell', 0.0))

    fig, (ax, axv) = plt.subplots(2, 1, figsize=(FIG_W, 5.0),
                                  gridspec_kw={'height_ratios': [1.5, 1.0]})
    # 第一条线必须是三窗口成交价（回归测试按 lines[0] 校验横轴 8/16/22）
    ax.plot(hours, wp, color=TH.CH_GOOD, lw=1.8, ls='--', marker='o', ms=7,
            zorder=4, label='窗口成交价')
    # 完整 96 步价格轨迹（窗口之间保持不变，steps-post 如实呈现）
    ax.plot(np.arange(len(prices)) / 4.0, prices, color=TH.MUTED, lw=1.1,
            alpha=0.75, drawstyle='steps-post', zorder=2, label='日内价格轨迹（96 步）')
    finite_prices = wp[np.isfinite(wp)]
    for i, (h, p) in enumerate(zip(hours, wp)):
        if np.isfinite(p):
            delta = ''
            if i > 0 and np.isfinite(wp[i - 1]):
                d = p - wp[i - 1]
                delta = '（%+.2f）' % d if abs(d) > 1e-9 else '（持平）'
            label = '%.3f%s' % (p, delta)
        else:
            label = '尚未到达'
        ax.annotate(label, (h, p if np.isfinite(p) else float(np.nanmedian(prices))),
                    xytext=(0, 11), textcoords='offset points',
                    ha='center', fontsize=8.5, color=TH.CH_GOOD)
    all_p = np.concatenate([prices[np.isfinite(prices)], finite_prices]) \
        if finite_prices.size else prices[np.isfinite(prices)]
    if all_p.size:
        p_lo, p_hi = float(np.min(all_p)), float(np.max(all_p))
        span = max(p_hi - p_lo, 1.0)
        ax.set_ylim(max(0.0, p_lo - span * 0.55), p_hi + span * 0.85)
    else:
        ax.set_ylim(0.0, 100.0)
    for w in windows:
        if w < len(prices):
            ax.axvline(w / 4.0, color=TH.MUTED, ls=':', lw=0.8, alpha=0.5)
    ax.set_xlim(-0.4, 24.0)
    ax.set_xticks(range(0, 25, 2))
    ax.set_xticks(range(24), minor=True)
    ax.set_ylabel('碳价 (元/t)')
    ax.set_title('碳价轨迹与三个交易窗口（8:00 / 16:00 / 22:00）', loc='left')
    ax.legend(fontsize=8, frameon=False, ncol=2, loc='lower right')
    _style(ax)

    width = 0.34
    b1 = axv.bar(hours - width / 2 - 0.02, buy, width=width,
                 color=TH.CH_WARN, label='买入成交量')
    b2 = axv.bar(hours + width / 2 + 0.02, sell, width=width,
                 color=TH.CH_ACCENT, label='卖出成交量')
    for bars in (b1, b2):
        axv.bar_label(bars, labels=['%.3f' % p.get_height()
                                    if p.get_height() > 1e-12 else '' for p in bars],
                      padding=2, fontsize=7.5, color=TH.MUTED)
    max_vol = float(max(np.max(buy), np.max(sell))) if len(buy) else 0.0
    if max_vol > 1e-12:
        axv.set_ylim(0.0, max_vol * 1.32)
    axv.set_xticks(hours, ['%02d:00' % int(h) for h in hours])
    axv.set_xlabel('碳交易窗口')
    axv.set_ylabel('成交量 (tCO₂)')
    axv.legend(fontsize=8, frameon=False, ncol=2, loc='upper left')
    _style(axv)
    if not np.any(buy + sell > 1e-12):
        axv.text(0.5, 0.45, '本日无成交', transform=axv.transAxes,
                 ha='center', fontsize=9.5, color=TH.MUTED)
    fig.tight_layout()
    return fig


def fig_profit(profits):
    """累计净收益与逐步净收益对照；逐步柱严格等于累计值差分。

    上：累计曲线 + 碳窗口参考线 + 期末/最低点精确标注。
    下：逐步柱（红=支出步），最大三步标数值，日末碳缺额结算单独注释。
    """
    vals = np.asarray(profits, dtype=float)
    if not vals.size:
        vals = np.zeros(1)
    x = np.arange(len(vals))
    steps = np.diff(np.concatenate([[0.0], vals]))
    fig, (ax, axs) = plt.subplots(2, 1, figsize=(FIG_W, 5.0), sharex=True,
                                  gridspec_kw={'height_ratios': [1.45, 1.0]})
    ax.plot(x, vals, color=TH.CH_ACCENT, lw=2.0, marker='o', ms=2.6,
            markevery=max(len(vals) // 24, 1))
    ax.fill_between(x, 0, vals, color=TH.CH_ACCENT, alpha=0.10)
    ax.axhline(0, color=TH.LINE, lw=1.0)
    ax.annotate('期末 %.1f 元' % vals[-1], (x[-1], vals[-1]),
                xytext=(-4, 12), textcoords='offset points', ha='right', fontsize=9)
    if len(vals) > 2:
        j = int(np.argmin(vals))
        if vals[j] < 0:
            ax.annotate('最低 %.1f 元 · %02d:%02d' % (vals[j], j // 4, (j % 4) * 15),
                        (j, vals[j]), xytext=(8, -12), textcoords='offset points',
                        fontsize=8.5, color=TH.CH_WARN,
                        arrowprops=dict(arrowstyle='->', color=TH.CH_WARN, lw=0.8))
    _padded_ylim(ax, np.concatenate([vals, [0.0]]), pad_ratio=0.14, min_pad=1.0)
    _carbon_window_marks(ax, len(vals), label=True)
    ax.set_ylabel('累计净收益 (元)')
    _style(ax)

    colors = [TH.CH_GOOD if v >= 0 else TH.CH_WARN for v in steps]
    bars = axs.bar(x, steps, width=0.82, color=colors, alpha=0.88)
    # 只给绝对值最大且彼此间隔 ≥8 步的几步标数（末步由碳缺额注释覆盖），避免标签重叠
    picked = []
    for k in np.argsort(-np.abs(steps)):
        k = int(k)
        if k == len(steps) - 1:
            continue
        if all(abs(k - p) >= 8 for p in picked):
            picked.append(k)
        if len(picked) >= 3:
            break
    labels = ['%.0f' % steps[k] if k in picked else '' for k in range(len(steps))]
    axs.bar_label(bars, labels=labels, padding=2, fontsize=7.5, color=TH.MUTED)
    axs.axhline(0, color=TH.LINE, lw=1.0)
    _padded_ylim(axs, np.concatenate([steps, [0.0]]), pad_ratio=0.18, min_pad=1.0)
    if len(steps) >= 2 and steps[-1] < 0 and abs(steps[-1]) > 0.5 * float(np.max(np.abs(steps[:-1]))):
        axs.annotate('日末碳缺额结算 (%.0f 元)' % steps[-1],
                     (x[-1], steps[-1]), xytext=(-10, 4),
                     textcoords='offset points', ha='right', va='bottom',
                     fontsize=8, color=TH.CH_WARN,
                     arrowprops=dict(arrowstyle='->', color=TH.CH_WARN, lw=0.8))
    _carbon_window_marks(axs, len(vals))
    axs.set_xlabel('日内时刻（15 min/步）')
    axs.set_ylabel('本步净收益 (元)')
    _step_ticks(axs, len(vals))
    _style(axs)
    fig.tight_layout()
    return fig


def fig_base_voltage(voltage):
    """基态电压按节点画柱状图；节点编号不是连续时间，不用折线连接。

    全部 33 节点逐一刻度；VPP 接入节点与最低电压节点标精确值（4 位小数）。
    """
    v = np.asarray(voltage, dtype=float)
    nodes = np.arange(1, len(v) + 1)
    fig, ax = plt.subplots(figsize=(FIG_W, 3.5))
    colors = [TH.CH_ACCENT if i in VPP_NODES else TH.CH_MAIN for i in range(len(v))]
    bars = ax.bar(nodes, v, width=0.72, color=colors, alpha=0.88)
    ax.axhline(DF_VMIN, color=TH.CH_WARN, ls='--', lw=1.0, label='下限 %.2f' % DF_VMIN)
    ax.axhline(DF_VMAX, color=TH.CH_ACCENT, ls='--', lw=1.0, label='上限 %.2f' % DF_VMAX)
    # VPP 节点 + 最低电压节点标精确值
    jmin = int(np.argmin(v))
    label_idx = sorted(set(list(VPP_NODES) + [jmin]))
    ax.bar_label(bars, labels=['%.4f' % v[k] if k in label_idx else ''
                               for k in range(len(v))],
                 padding=2, fontsize=7.5, color=TH.CHARCOAL)
    _padded_ylim(ax, np.concatenate([v, [DF_VMIN, DF_VMAX]]), pad_ratio=0.10, min_pad=0.004)
    # 最低电压标注放在柱顶上方空白带。原来的 (10,-16) 偏移会压到右侧柱体上，
    # 红字叠黑柱完全不可读；这里沿同一 x 竖直拉箭头，路径上只有空白。
    top = ax.get_ylim()[1]
    ytxt = float(v.max()) + (top - float(v.max())) * 0.30
    ha = 'left' if jmin < 5 else ('right' if jmin > len(v) - 6 else 'center')
    ax.annotate('最低 %.4f p.u. @ bus%d' % (v[jmin], jmin + 1),
                (nodes[jmin], v[jmin]), xytext=(nodes[jmin], ytxt),
                textcoords='data', ha=ha, va='bottom',
                fontsize=8.5, color=TH.CH_WARN,
                arrowprops=dict(arrowstyle='->', color=TH.CH_WARN, lw=0.8,
                                shrinkA=1, shrinkB=2))
    ax.set_xticks(nodes)
    ax.tick_params(axis='x', labelsize=7.5)
    ax.set_xlabel('节点编号（橙色 = VPP 接入节点 8 / 15 / 24 / 30）')
    ax.set_ylabel('电压 (p.u.)')
    ax.legend(fontsize=8.5, frameon=False, ncol=2, loc='upper center',
              bbox_to_anchor=(0.5, 1.14))
    _style(ax)
    fig.tight_layout()
    return fig


def fig_lmp_nodes(lmp_matrix, title_note=''):
    """时间×节点热力图：每个时段、每个节点的电价与空间价差。

    33 节点全部标出；偏离本时段最低价的节点（阻塞加价 cell）逐格标 3 位小数。
    """
    arr = np.asarray(lmp_matrix, dtype=float)       # (T, n_bus)
    if arr.ndim != 2 or not arr.size:
        arr = np.full((1, 33), np.nan)
    T, n = arr.shape
    fig, ax = plt.subplots(figsize=(FIG_W, 4.6))
    finite = arr[np.isfinite(arr)]
    lo = float(finite.min()) if finite.size else 0.0
    hi = float(finite.max()) if finite.size else 1.0
    if hi - lo < 1e-6:
        hi = lo + 0.001
    im = ax.imshow(arr.T, aspect='auto', origin='lower', cmap='YlOrRd',
                   vmin=lo, vmax=hi, extent=(-0.5, T - 0.5, 0.5, n + 0.5),
                   interpolation='nearest')
    xticks = sorted(set(list(range(0, T, 2)) + [T - 1]))
    ax.set_xticks(xticks)
    ax.set_xticks(range(T), minor=True)
    vpp_tag = {v['node']: 'bus%d·VPP%d' % (v['node'], v['id']) for v in cfg_vpp['vpps']}
    ax.set_yticks(range(1, n + 1),
                  [vpp_tag.get(j, 'bus%d' % j) for j in range(1, n + 1)])
    ax.tick_params(axis='y', labelsize=6.8)
    for j in VPP_NODES:
        ax.get_yticklabels()[j].set_color(TH.CH_ACCENT)
        ax.get_yticklabels()[j].set_fontweight('bold')
    if n >= 2:
        ax.axhline(1.5, color='#333333', ls=':', lw=0.7, alpha=0.45)
    # 阻塞加价 cell 精确标注：只标注关键节点（4 个 VPP + 末端 bus18 + 顶行 bus33）
    # 以及垂向跳变边界，避免 32 行连续重复铺满 128 个白底文字框显得杂乱。
    row_min = np.nanmin(arr, axis=1)
    key_rows = set(VPP_NODES) | {0, min(17, n - 1), n - 1}
    for t in range(T):
        for j in range(n):
            val = arr[t, j]
            if not (np.isfinite(val) and val - row_min[t] > 1e-6):
                continue
            prev_diff = (j == 0) or (abs(val - arr[t, j - 1]) > 1e-4)
            if j in key_rows or prev_diff:
                ax.text(t, j + 1, '%.3f' % val, ha='center', va='center',
                        fontsize=6.4, color='#2c1d0b',
                        bbox=dict(boxstyle='round,pad=0.14', fc='#fcfbf8',
                                  alpha=0.72, lw=0))
    ax.set_xlabel('日前时段（0–23 h）')
    ax.set_ylabel('节点（虚线下为根节点 bus1；橙色加粗 = VPP 接入）')
    if title_note:
        ax.set_title(title_note, loc='left')
    cb = fig.colorbar(im, ax=ax, pad=0.015, fraction=0.035)
    cb.set_label('节点电价 (元/kWh)')
    cb.ax.tick_params(labelsize=7.5)
    cb.locator = plt.MaxNLocator(nbins=6)
    cb.update_ticks()
    # 保持 y 轴 6.8 号小字不被覆盖，避免 33 个节点刻度互相挤叠
    ax.tick_params(axis='x', labelsize=8.0, length=0)
    ax.tick_params(axis='y', labelsize=6.8, length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    fig.tight_layout()
    return fig


def fig_voltage_price(v_curve, lmp_matrix):
    """电压与电价双轴图：让「电压压到下限 → 电价跳升」的因果一眼可见。

    单看电价是一根孤立的针，说不清为什么跳；叠上同一条电压曲线，
    读者就能看到：电压一路下滑、在触及时限的那一格，电价才抬头。
    """
    fig, ax1 = plt.subplots(figsize=(FIG_W, 3.6))
    v_curve = np.asarray(v_curve, dtype=float)
    T = len(v_curve)
    x = np.arange(T)

    ax1.plot(x, v_curve, color=TH.CH_WARN, lw=2.0, marker='o', ms=3.0,
             markevery=2, label='全网最低电压')
    ax1.axhline(DF_VMIN, ls='--', color=TH.CH_WARN, lw=1.0, alpha=0.7,
                label='电压下限 %.2f' % DF_VMIN)
    ax1.set_xlabel('日前时段（0–23 h）')
    ax1.set_ylabel('电压 (p.u.)', color=TH.CH_WARN)
    ax1.tick_params(axis='y', labelcolor=TH.CH_WARN)
    _padded_ylim(ax1, np.concatenate([v_curve, np.array([DF_VMIN])]),
                 pad_ratio=0.12, min_pad=0.004)
    jv = int(np.nanargmin(v_curve))
    # 标注放在谷值左上方空白区，避免压到 0.93 下限虚线或右侧边界
    dx = -16 if jv >= T - 7 else 14
    ha_v = 'right' if jv >= T - 7 else 'left'
    ax1.annotate('最低 %.4f p.u. · %d时' % (v_curve[jv], jv),
                 (jv, v_curve[jv]), xytext=(dx, 14), textcoords='offset points',
                 ha=ha_v, fontsize=8.3, color=TH.CH_WARN,
                 bbox=dict(boxstyle='round,pad=0.22', fc=TH.CREAM, ec=TH.LINE, alpha=0.92),
                 arrowprops=dict(arrowstyle='->', color=TH.CH_WARN, lw=0.85))

    ax2 = ax1.twinx()
    lmp_arr = np.asarray(lmp_matrix, dtype=float)
    lmp_mean = lmp_arr.mean(axis=1)
    lmp_spread = lmp_arr.max(axis=1) - lmp_arr.min(axis=1)
    ax2.plot(x, lmp_mean, color=TH.CHARCOAL, lw=2.0, marker='o', ms=3.0,
             drawstyle='steps-mid', label='平均节点电价')
    ax2.set_ylabel('电价 (元/kWh)', color=TH.CHARCOAL)
    ax2.tick_params(axis='y', labelcolor=TH.CHARCOAL)
    _padded_ylim(ax2, lmp_mean, pad_ratio=0.30, min_pad=0.008)
    peak_t = int(np.argmax(lmp_mean))
    ax2.annotate('峰值 %.4f 元/kWh · %d时' % (lmp_mean[peak_t], peak_t),
                 (peak_t, lmp_mean[peak_t]), xytext=(0, 10),
                 textcoords='offset points', ha='center', fontsize=8.5)

    # 阴影只标「存在网络阻塞价差」的时段；连续时段合并为整块阴影，避免碳价台阶被误标。
    lift = np.where(lmp_spread > 1e-5)[0]
    if len(lift):
        start = prev = int(lift[0])
        for b in lift[1:]:
            b = int(b)
            if b == prev + 1:
                prev = b
            else:
                ax1.axvspan(start - 0.48, prev + 0.48, color=TH.CH_ACCENT, alpha=0.14)
                start = prev = b
        ax1.axvspan(start - 0.48, prev + 0.48, color=TH.CH_ACCENT, alpha=0.14)

    _hour_ticks(ax1, T)
    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, fontsize=8.5, frameon=False,
               loc='upper center', bbox_to_anchor=(0.5, -0.20), ncol=3)
    for s in ('top',):
        ax1.spines[s].set_visible(False)
        ax2.spines[s].set_visible(False)
    ax1.grid(alpha=0.45, lw=0.7, color=TH.LINE)
    ax1.minorticks_on()
    fig.tight_layout()
    return fig


def fig_bids(bids):
    """4 个 VPP 的日前申报净出力 + 系统净申报合计；正=卖电、负=买电。"""
    bids = np.asarray(bids, dtype=float)
    fig, ax = plt.subplots(figsize=(FIG_W, 3.6))
    colors = ['#B8860B', VPP_C[1], VPP_C[2], VPP_C[3]]
    markers = ['o', 's', '^', 'D']
    for i in range(bids.shape[0]):
        ax.plot(np.arange(24), bids[i], color=colors[i], lw=1.7,
                marker=markers[i], ms=3.2, markevery=2, label='VPP%d' % (i + 1))
    net = bids.sum(axis=0)
    ax.fill_between(np.arange(24), 0, net, color=TH.CHARCOAL, alpha=0.06)
    ax.plot(np.arange(24), net, color=TH.CHARCOAL, lw=2.2, ls='--',
            label='系统净申报（合计）')
    ax.axhline(0, color=TH.LINE, lw=1.0, ls=':')
    # 系统净申报的峰卖/峰买精确标注
    js, jb = int(np.argmax(net)), int(np.argmin(net))
    ax.annotate('峰卖 %.3f MW · %d时' % (net[js], js), (js, net[js]),
                xytext=(0, 10), textcoords='offset points', ha='center', fontsize=8.5)
    ax.annotate('峰买 %.3f MW · %d时' % (net[jb], jb), (jb, net[jb]),
                xytext=(0, -14), textcoords='offset points', ha='center', fontsize=8.5)
    _padded_ylim(ax, np.concatenate([bids.ravel(), net]), pad_ratio=0.16, min_pad=0.05)
    _hour_ticks(ax, 24)
    ax.set_xlabel('日前时段（0–23 h）')
    ax.set_ylabel('申报净出力 (MW)')
    ax.legend(fontsize=8.5, ncol=5, frameon=False,
              loc='lower center', bbox_to_anchor=(0.5, 1.02))
    _style(ax)
    fig.tight_layout()
    return fig


def safe_da_metrics(rows):
    """日前指标安全汇总；全部失败时返回空电价而不是对空序列取均值。"""
    if not rows:
        return None, None, 0.0
    return (float(np.mean([x['平均电价'] for x in rows])),
            float(max(x['最大价差'] for x in rows)),
            float(sum(x['上级购电_kW'] for x in rows)))


def fig_da_summary(rows):
    """日前汇总：均价与节点价差分面板，避免同一纵轴压扁小数值。"""
    selected = [r for r in rows
                if r.get('method', r.get('方法')) == 'mean_robust'
                and float(r.get('relax_total', r.get('松弛总量', 0.0)) or 0.0) <= 1e-5
                and int(r.get('n_periods_solved', r.get('时段数', 24)) or 0) == 24]
    if not selected:
        fig, ax = plt.subplots(figsize=(FIG_W, 1.8))
        ax.text(0.5, 0.5, '没有满足“24 时段完整且零松弛”的日前结果',
                ha='center', va='center', fontsize=10, color=TH.MUTED)
        ax.axis('off')
        return fig
    selected.sort(key=lambda r: list(SCN_CN).index(r.get('scenario', r.get('场景')))
                  if r.get('scenario', r.get('场景')) in SCN_CN else 99)
    names = [SCN_CN.get(r.get('scenario', r.get('场景')),
                        str(r.get('scenario', r.get('场景')))) for r in selected]
    means = [float(r.get('lmp_mean', r.get('LMP均值'))) for r in selected]
    spreads = [float(r.get('lmp_spread_max', r.get('最大价差'))) for r in selected]
    x = np.arange(len(selected))
    fig, (ax, axs) = plt.subplots(1, 2, figsize=(FIG_W, 3.6), sharex=True)
    # 基线改用「含碳边际成本」：真实 LMP 已随碳价抬到 0.4929 起，
    # 若仍用 0.45 作参考线，所有点都会显得"高于边际成本"，偏离量被夸大。
    c_grid = carbon_adjusted_price(cfg_net.get('c_grid', 0.45),
                                   cfg_carbon['eta_grid'], cfg_carbon['price_init'])
    # 均价差异只有 0.001 元/kWh 量级，纵轴必然截断。截断轴上画柱会把 0.001
    # 画成巨幅落差，所以改用「相对边际成本的偏离」点图：点不暗示零基线，
    # 竖线长度直接读作偏离量。数值本身不动。
    ax.vlines(x, c_grid, means, color=TH.MUTED, alpha=0.45, lw=1.6, zorder=2)
    ax.scatter(x, means, s=62, color=TH.CH_MAIN, zorder=3)
    for xi, mv in zip(x, means):
        ax.annotate('%.4f' % mv, (xi, mv), textcoords='offset points',
                    xytext=(0, 9), ha='center', fontsize=8.5, color=TH.CHARCOAL)
    ax.axhline(c_grid, color=TH.MUTED, ls=':', lw=1.0,
               label='含碳边际成本 %.4f' % c_grid)
    _padded_ylim(ax, means + [c_grid], pad_ratio=0.35, min_pad=0.002)
    ax.set_ylabel('平均节点电价 (元/kWh)')
    ax.set_title('平均电价（纵轴已放大，非零起点）')
    ax.set_xticks(x, names)
    ax.legend(fontsize=8, frameon=False, loc='lower right')
    _style(ax)

    b2 = axs.bar(x, spreads, color=TH.CH_ACCENT, width=0.62, alpha=0.88)
    axs.bar_label(b2, fmt='%.4f', padding=3, fontsize=8.5)
    # 零价差场景的标签贴在 y=0 上，原先 ylim 从 0 起会被坐标轴下沿裁掉；
    # 向下留一段余量让「0.0000」完整显示。
    s_top = max(spreads + [0.01])
    axs.set_ylim(-s_top * 0.16, s_top * 1.28)
    axs.set_ylabel('最大同时段节点价差 (元/kWh)')
    axs.set_title('网络约束造成的空间价差')
    axs.set_xticks(x, names)
    n_block = sum(1 for s in spreads if s > 1e-6)
    axs.text(0.99, 0.96, '%d/%d 个场景出现阻塞价差' % (n_block, len(spreads)),
             transform=axs.transAxes, ha='right', va='top',
             fontsize=8, color=TH.MUTED)
    _style(axs)
    fig.tight_layout()
    return fig


def fig_method_costs(rows):
    """蒙特卡洛成本对比：上 = 随机日均值±标准差；下 = CVaR95 尾部风险。"""
    methods = [m for m in ['确定性', '传统鲁棒', '均值鲁棒']
               if any(r['method_cn'] == m for r in rows)]
    colors = [TH.CHARCOAL, TH.CH_ACCENT, TH.CH_GOOD]
    scenarios = [s for s in SCN_CN.values() if any(r['scenario_cn'] == s for r in rows)]
    x = np.arange(len(scenarios))
    width = 0.24
    n_mc = int(rows[0].get('n', 10)) if rows else 10
    has_cvar = any(np.isfinite(float(r.get('cvar95', np.nan))) for r in rows)
    fig, axes = plt.subplots(2 if has_cvar else 1, 1,
                             figsize=(FIG_W, 5.2 if has_cvar else 3.6),
                             sharex=True,
                             gridspec_kw={'height_ratios': [1.35, 1.0]} if has_cvar else None)
    ax = axes[0] if has_cvar else axes
    for j, method in enumerate(methods):
        color = colors[['确定性', '传统鲁棒', '均值鲁棒'].index(method)]
        means, stds = [], []
        for scenario_name in scenarios:
            match = next((r for r in rows if r['scenario_cn'] == scenario_name
                          and r['method_cn'] == method), None)
            means.append(float(match['mean']) if match is not None else np.nan)
            stds.append(float(match['std']) if match is not None else 0.0)
        offset = (j - (len(methods) - 1) / 2.0) * width
        bars = ax.bar(x + offset, means, width=width, yerr=stds,
                      capsize=3, color=color, alpha=0.86, label=method,
                      error_kw={'lw': 0.9, 'ecolor': TH.MUTED})
        labels = ['%.0f' % v if np.isfinite(v) else '' for v in means]
        ax.bar_label(bars, labels=labels, padding=3, fontsize=8)
    ax.set_ylabel('平均结算成本 (元)')
    ax.set_title('方法对比 · %d 日蒙特卡洛（柱=均值，误差线=标准差）' % n_mc, loc='left')
    ax.set_ylim(bottom=0)
    ax.legend(fontsize=8.5, frameon=False, ncol=3, loc='upper left')
    _style(ax)

    if has_cvar:
        axc = axes[1]
        for j, method in enumerate(methods):
            color = colors[['确定性', '传统鲁棒', '均值鲁棒'].index(method)]
            cvars = []
            for scenario_name in scenarios:
                match = next((r for r in rows if r['scenario_cn'] == scenario_name
                              and r['method_cn'] == method), None)
                cvars.append(float(match.get('cvar95', np.nan))
                             if match is not None else np.nan)
            offset = (j - (len(methods) - 1) / 2.0) * width
            bars = axc.bar(x + offset, cvars, width=width, color=color, alpha=0.62,
                           hatch='//', edgecolor='white', linewidth=0.6)
            labels = ['%.0f' % v if np.isfinite(v) else '' for v in cvars]
            axc.bar_label(bars, labels=labels, padding=3, fontsize=8)
        axc.set_ylim(bottom=0)
        axc.set_ylabel('CVaR95 (元)')
        axc.set_title('尾部风险：最差 5%% 日的平均成本（%d 日样本即最差 1 日）' % n_mc,
                      loc='left')
        axc.set_xticks(x, scenarios)
        axc.set_xlabel('场景')
        _style(axc)
    else:
        ax.set_xticks(x, scenarios)
        ax.set_xlabel('场景')
    fig.tight_layout()
    return fig


def fig_ablation_summary(rows):
    """机制消融双面板对比：左 = 无网络约束导致的物理过载时段；右 = 无碳耦合导致的碳缺额恶化。"""
    scenarios = [s for s in SCN_CN.values()
                 if any(r.get('scenario_cn') == s for r in rows)]
    if not scenarios:
        fig, ax = plt.subplots(figsize=(FIG_W, 2.4))
        ax.text(0.5, 0.5, '暂无消融对比数据', ha='center', va='center', color=TH.MUTED)
        ax.axis('off')
        return fig
    x = np.arange(len(scenarios))
    w = 0.34

    def _pick(scn_cn, mode, key):
        m = next((r for r in rows if r.get('scenario_cn') == scn_cn and r.get('mode') == mode), None)
        return float(m.get(key, 0.0)) if m is not None and m.get(key) is not None else 0.0

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(FIG_W, 3.6))

    # 左图：物理过载时段（完整框架 vs 无网络约束）
    ov_full = [_pick(s, 'full', 'da_physical_overload_hours') for s in scenarios]
    ov_nonet = [_pick(s, 'no_network', 'da_physical_overload_hours') for s in scenarios]
    b1 = ax1.bar(x - w / 2, ov_full, width=w, color=TH.CH_GOOD, alpha=0.88, label='完整框架')
    b2 = ax1.bar(x + w / 2, ov_nonet, width=w, color=TH.CH_WARN, alpha=0.88, label='无网络约束（铜板）')
    ax1.bar_label(b1, fmt='%.0f', padding=2, fontsize=8)
    ax1.bar_label(b2, fmt='%.0f', padding=2, fontsize=8)
    ax1.set_ylim(0, max(ov_nonet + [2.0]) * 1.28)
    ax1.set_xticks(x, scenarios, rotation=10)
    ax1.set_ylabel('物理过载时段 (h)')
    ax1.set_title('网络约束消融：忽略容量引发的过载风险', loc='left')
    ax1.legend(fontsize=8, frameon=False, loc='upper left')
    _style(ax1)

    # 右图：日末碳缺额（完整框架 vs 无碳耦合）
    sf_full = [_pick(s, 'full', 'id_carbon_shortfall_t') for s in scenarios]
    sf_nocarb = [_pick(s, 'no_carbon', 'id_carbon_shortfall_t') for s in scenarios]
    b3 = ax2.bar(x - w / 2, sf_full, width=w, color=TH.CHARCOAL, alpha=0.82, label='完整框架')
    b4 = ax2.bar(x + w / 2, sf_nocarb, width=w, color=TH.CH_ACCENT, alpha=0.88, label='无碳耦合')
    ax2.bar_label(b3, fmt='%.2f', padding=2, fontsize=7.8)
    ax2.bar_label(b4, fmt='%.2f', padding=2, fontsize=7.8)
    ax2.set_ylim(0, max(sf_nocarb + [1.0]) * 1.28)
    ax2.set_xticks(x, scenarios, rotation=10)
    ax2.set_ylabel('日末碳缺额 (tCO₂)')
    ax2.set_title('电碳耦合消融：关闭碳市场后的履约恶化', loc='left')
    ax2.legend(fontsize=8, frameon=False, loc='upper left')
    _style(ax2)

    fig.tight_layout()
    return fig


# ═══════════════════════════════════════════════ 策略（来自 policies 注册表）
# 内置 rule / random / zero 定义在 policies/builtin.py；
# 组员接入的算法（如 MASAC）注册后在侧栏自动出现，无需改本文件。


# ═══════════════════════════════════════════════ 完整流程（一键演示）
def run_pipeline(scenario, seed, radius=1.0, n_steps=96, progress=None, policy='rule'):
    """跑完整流程：场景 → 日前申报 → 24 时段出清 → 96 步日内 → 指标。

    policy 取自 policies 注册表，组员接入的算法会出现在同一个下拉里。
    """
    rng = np.random.default_rng(int(seed))
    scn = build_scenario(scenario, cfg_scn, rng)
    T = int(cfg_net['T_da'])
    nA = len(cfg_vpp['vpps'])

    def tick(p, msg):
        if progress is not None:
            progress.progress(p, text=msg)

    # ---- 1. 日前申报 ----
    tick(0.05, '① 生成预测场景与误差样本…')
    vpp_load_base = np.array([(v['pv'] + v['wt']) * cfg_vpp['scale']
                              * cfg_vpp['load_ratio'] for v in cfg_vpp['vpps']])
    bids = np.zeros((nA, T))
    for i, v in enumerate(cfg_vpp['vpps']):
        pv_fc = v['pv'] * cfg_vpp['scale'] * scn['pv']
        wt_fc = v['wt'] * cfg_vpp['scale'] * scn['wt']
        ld_fc = vpp_load_base[i] * scn['load'] / max(np.mean(scn['load']), 1e-9) * 0.6
        n_s = int(cfg_scn['n_train'])
        r_pv = make_error_samples(rng, n_s, T, cfg_scn['err_sigma']['pv'])
        r_wt = make_error_samples(rng, n_s, T, cfg_scn['err_sigma']['wt'])
        r_ld = make_error_samples(rng, n_s, T, cfg_scn['err_sigma']['load'])
        res = day_ahead_bid(v, pv_fc, wt_fc, ld_fc, r_pv, r_wt, r_ld,
                            cfg_vpp, radius=radius, method='mean_robust')
        bids[i] = res['p_bid']

    # ---- 2. 日前 24 时段出清（碳成本传导：lambda 随碳价阶梯抬升）----
    tick(0.20, '② 日前 24 时段出清…')
    lmp_curves = np.full((T, net.n_bus), np.nan)
    da_rows, relax_tot, da_solved = [], 0.0, 0
    carbon_da = CarbonMarket(cfg_carbon, emission_baseline_t=1.0)
    carbon_da.total_allowance = 0.0
    for t in range(T):
        scale_t = float(scn['load'][t])
        # 上级电网购电与 VPP 申报统一按「燃料成本 + 碳成本」，见 run_day_ahead.py 同口径
        cfg_t = dict(cfg_net)
        cfg_t['c_grid'] = carbon_adjusted_price(
            cfg_net.get('c_grid', 0.45), cfg_carbon['eta_grid'], carbon_da.price)
        lam = cfg_t['c_grid']
        ub = np.maximum(bids[:, t] * 1000.0, 10.0)
        lb = np.minimum(bids[:, t] * 1000.0, -10.0)
        r = clear_market(net, VPP_NODES, np.full(nA, lam), lb, ub,
                         net.p_load * scale_t, net.q_load * scale_t, cfg_t)
        if r['ok']:
            lmp_curves[t] = r['lmp']
            da_solved += 1
            relax_tot += r['relax_v'] + r['relax_l']
            da_rows.append(dict(时段=t, 上级购电_kW=round(r['pgrid_kw'], 1),
                                平均电价=round(float(r['lmp'].mean()), 4),
                                最大价差=round(float(r['lmp'].max() - r['lmp'].min()), 4),
                                最低电压=round(float(np.sqrt(r['v2'].min())), 4)))
            # 碳窗口撮合（与 run_day_ahead.py 同口径），推动下一段 lambda 抬升
            if t in (8, 16, 22):
                buy_kw = np.maximum(-np.asarray(r['pnet_kw']), 0.0) / 1000.0
                em = cfg_carbon['eta_grid'] * buy_kw
                cm = float(scn['carbon_mult'])
                carbon_da.clear(np.array([em.sum() * 0.12 * cm]),
                                np.array([em.sum() * 0.06]), w_idx=t)
        tick(0.20 + 0.25 * (t + 1) / T, '② 日前出清 %d/%d 时段…' % (t + 1, T))

    # ---- 3. 日内 96 步 ----
    tick(0.48, '③ 日内 96 步滚动…')
    env = MarketEnv(scenario=scenario, seed=int(seed), cfg_net=cfg_net,
                    cfg_vpp=cfg_vpp, cfg_carbon=cfg_carbon, cfg_scn=cfg_scn)
    obs, _ = env.reset(seed=int(seed))
    t0 = time.time()
    retail_rev = 0.0          # VPP 向内部用户售电的收入（元）
    policy_err = None
    for k in range(n_steps):
        acts, perr = POL.invoke(policy, env)
        if perr and policy_err is None:
            policy_err = perr
        obs, rew, term, trunc, info = env.step(acts)
        # 售电收入 = 该步 VPP 内部负荷 × 零售电价
        retail_rev += retail_revenue(env, env.t - 1)
        tick(0.48 + 0.42 * (k + 1) / n_steps, '③ 日内滚动 %d/%d 步…' % (k + 1, n_steps))
        if term:
            break
    elapsed = time.time() - t0

    # ---- 4. 指标 ----
    tick(0.95, '④ 汇总指标…')
    v_series = env.v_series
    viol = count_voltage_violations(v_series)
    # env.records 的字段名是 cprice（见 envs/market_env.py 的 step）
    prices = [rec['cprice'] for rec in env.records] if env.records else [env.carbon.price]
    emission_total = float(sum(v.emission_cum for v in env.vpps))

    # 末端节点电压轨迹（bus18 是 IEEE33 最长馈线的末端）
    LEAF = 17
    leaf_v = []
    for rec in env.records:
        inj = np.zeros(env.net.n_bus)
        for i, n in enumerate(env.nodes):
            inj[n] += rec['pnet'][i] * 1000.0
        v, _ = env.net_eff.solve_power_flow(
            p_net_kw=inj, v_root=float(cfg_net.get('v_root', 1.0)))
        leaf_v.append(float(v[LEAF]))

    # 累计净收益轨迹：profit_total 是逐步累计的市场净现金流，
    # 再叠加每一步的内部售电收入，得到完整的净收益路径
    profit_cum = []
    prev = 0.0
    for k, rec in enumerate(env.records):
        step_retail = retail_revenue(env, k)
        cur = rec.get('profit_total', 0.0)
        profit_cum.append(round(cur + prev + step_retail, 1))
        prev += step_retail        # 零售收入累加进基数，市场部分由 profit_total 自带累计

    res = dict(
        scenario=scenario, scenario_cn=SCN_CN[scenario], seed=int(seed),
        radius=float(radius),
        bids=bids, lmp_curves=lmp_curves, da_rows=da_rows,
        v_series=v_series, leaf_v=leaf_v, carbon_prices=prices,
        carbon_trades=env.carbon_trades,
        carbon_cash=[float(rec.get('carbon_cash', 0.0)) for rec in env.records],
        carbon_cash_total=float(sum(rec.get('carbon_cash', 0.0) for rec in env.records)),
        carbon_shortfall=float(np.sum(getattr(env, '_carbon_shortfall',
                                              np.zeros(env.n_agents)))),
        carbon_penalty=float(getattr(env, '_carbon_penalty', 0.0)),
        profit_cum=profit_cum,
        profit_total=float(env.profit.sum() + retail_rev),
        profit_market=float(env.profit.sum()),
        retail_rev=float(retail_rev),
        profit_by_agent=[float(x) for x in env.profit],
        viol_steps=viol, n_steps=len(v_series), elapsed=elapsed,
        relax_total=relax_tot,
        da_solved=da_solved,
        da_valid=bool(da_solved == T and relax_tot <= 1e-5),
        vmin=float(min(x[0] for x in v_series)) if v_series else None,
        vmax=float(max(x[1] for x in v_series)) if v_series else None,
        lmp_mean=float(np.mean([x['平均电价'] for x in da_rows])) if da_rows else None,
        lmp_spread=float(max([x['最大价差'] for x in da_rows])) if da_rows else None,
        emission=emission_total,
        policy=policy,
        policy_error=policy_err,
    )
    tick(1.0, '完成')
    return res


# ═══════════════════════════════════════════════ 多场景电价对比（只跑日前，快）
@st.cache_data(show_spinner=False)
def _compare_scenarios(current, seed=42, radius=1.0):
    """为五个场景各跑一遍日前 24 时段出清，返回 {场景名: lmp 序列}。

    只做日前，不跑 96 步日内——日内太慢，电价对比不需要它。
    用同一 seed，保证「同一批老天爷」下比较不同场景。
    """
    out = {}
    skipped = []
    vmap = {}
    T = int(cfg_net['T_da'])
    nA = len(cfg_vpp['vpps'])
    vpp_load_base = np.array([(v['pv'] + v['wt']) * cfg_vpp['scale']
                              * cfg_vpp['load_ratio'] for v in cfg_vpp['vpps']])
    for scn_name in SCENARIOS:
        try:
            rng = np.random.default_rng(seed)
            scn = build_scenario(scn_name, cfg_scn, rng)
            bids = np.zeros((nA, T))
            for i, v in enumerate(cfg_vpp['vpps']):
                pv_fc = v['pv'] * cfg_vpp['scale'] * scn['pv']
                wt_fc = v['wt'] * cfg_vpp['scale'] * scn['wt']
                ld_fc = vpp_load_base[i] * scn['load'] / max(np.mean(scn['load']), 1e-9) * 0.6
                n_s = int(cfg_scn['n_train'])
                r_pv = make_error_samples(rng, n_s, T, cfg_scn['err_sigma']['pv'])
                r_wt = make_error_samples(rng, n_s, T, cfg_scn['err_sigma']['wt'])
                r_ld = make_error_samples(rng, n_s, T, cfg_scn['err_sigma']['load'])
                res = day_ahead_bid(v, pv_fc, wt_fc, ld_fc, r_pv, r_wt, r_ld,
                                    cfg_vpp, radius=radius, method='mean_robust')
                bids[i] = res['p_bid']
            curves = np.full((T, net.n_bus), np.nan)
            vmins = np.full(T, np.nan)
            relax_max = 0.0
            solved = 0
            carbon_cmp = CarbonMarket(cfg_carbon, emission_baseline_t=1.0)
            carbon_cmp.total_allowance = 0.0
            for t in range(T):
                # 与 run_pipeline / run_day_ahead 同口径：含碳边际成本
                cfg_t = dict(cfg_net)
                cfg_t['c_grid'] = carbon_adjusted_price(
                    cfg_net.get('c_grid', 0.45), cfg_carbon['eta_grid'],
                    carbon_cmp.price)
                lam = cfg_t['c_grid']
                ub = np.maximum(bids[:, t] * 1000.0, 10.0)
                lb = np.minimum(bids[:, t] * 1000.0, -10.0)
                r = clear_market(net, VPP_NODES, np.full(nA, lam), lb, ub,
                                 net.p_load * float(scn['load'][t]),
                                 net.q_load * float(scn['load'][t]), cfg_t)
                if r['ok']:
                    curves[t] = r['lmp']
                    vmins[t] = float(np.sqrt(r['v2'].min()))
                    solved += 1
                    relax_max = max(relax_max, r['relax_v'] + r['relax_l'])
                    if t in (8, 16, 22):
                        buy_kw = np.maximum(-np.asarray(r['pnet_kw']), 0.0) / 1000.0
                        em = cfg_carbon['eta_grid'] * buy_kw
                        cm = float(scn['carbon_mult'])
                        carbon_cmp.clear(np.array([em.sum() * 0.12 * cm]),
                                         np.array([em.sum() * 0.06]), w_idx=t)
            # 防护：松弛一旦介入，LMP 是被惩罚项污染的数，不能当「网络约束起作用」的证据。
            # 这类场景直接跳过，宁可在图上少一条线，也不画出假峰。
            if solved == T and relax_max <= 1e-5:
                key = '%s%s' % ('' if scn_name == current else '· ', SCN_CN[scn_name])
                out[key] = curves
                vmap[key] = vmins
            else:
                skipped.append(SCN_CN[scn_name])
        except Exception:                                    # noqa: BLE001
            skipped.append(SCN_CN[scn_name])
    return out, skipped, vmap


# ═══════════════════════════════════════════════ 3D 沙盘数据同步
SANDBOX_DIR = os.path.join(ROOT, 'app', 'static', 'sandbox')


def _sandbox_extras(scenario):
    """outputs/ 里已有的真实汇总表，供沙盘的对比 / 敏感性页展示。"""
    outdir = os.path.join(ROOT, 'outputs')
    cand = {
        'ablation_compare.csv': os.path.join(outdir, 'ablation_compare.csv'),
        'method_mc.csv': os.path.join(outdir, 'method_mc.csv'),
        'sensitivity_results.csv': os.path.join(outdir, 'sensitivity', 'sensitivity_results.csv'),
        'day_ahead_results_%s_mean_robust.csv' % scenario:
            os.path.join(outdir, 'day_ahead_results_%s_mean_robust.csv' % scenario),
    }
    extras = {}
    for name, path in cand.items():
        if os.path.isfile(path):
            with open(path, 'rb') as fh:
                extras[name] = fh.read()
    return extras


def _sandbox_build_ver():
    """沙盘构建产物（index.html + assets）内容哈希。

    重建前端后即使 live_data 不变，iframe URL 也会变化，
    避免浏览器沿用缓存的旧 index.html / 旧 JS（曾导致修复后仍显示旧画面）。
    """
    h = hashlib.sha1()
    idx = os.path.join(SANDBOX_DIR, 'index.html')
    if os.path.isfile(idx):
        with open(idx, 'rb') as fh:
            h.update(fh.read())
    adir = os.path.join(SANDBOX_DIR, 'assets')
    if os.path.isdir(adir):
        for name in sorted(os.listdir(adir)):
            fp = os.path.join(adir, name)
            if os.path.isfile(fp):
                h.update(name.encode('utf-8'))
                with open(fp, 'rb') as fh:
                    h.update(fh.read())
    return h.hexdigest()[:8]


def _sync_sandbox(res):
    """把仿真结果写成沙盘 live_data.json，返回（版本号, 文件名列表）。

    版本号 = 数据内容哈希（不含生成时间）：内容不变时 iframe 不重载，
    避免调侧栏参数等无关 rerun 把沙盘画面重置。
    """
    bundle = build_live_bundle(res, cfg_net, cfg_vpp, cfg_carbon, cfg_scn,
                               extras=_sandbox_extras(res['scenario']))
    names = [f['name'] for f in bundle['files']]
    ver = hashlib.sha1(json.dumps(bundle['files'], ensure_ascii=False)
                       .encode('utf-8')).hexdigest()[:12]
    payload = json.dumps(bundle, ensure_ascii=False)
    os.makedirs(SANDBOX_DIR, exist_ok=True)
    fp = os.path.join(SANDBOX_DIR, 'live_data.json')
    old = None
    if os.path.isfile(fp):
        with open(fp, encoding='utf-8') as fh:
            old = fh.read()
    if old != payload:
        with open(fp, 'w', encoding='utf-8') as fh:
            fh.write(payload)
    return ver, names


# ═══════════════════════════════════════════════ 侧栏
st.sidebar.markdown('### 仿真平台')
st.sidebar.caption('多 VPP 电碳两阶段竞价 · IEEE33 · 4 VPP')
st.sidebar.divider()

page = st.sidebar.radio('模块', PAGES, label_visibility='collapsed')

st.sidebar.divider()
st.sidebar.markdown('**运行参数**')
scenario = st.sidebar.selectbox('场景', SCENARIOS, format_func=lambda x: SCN_CN[x])
seed = st.sidebar.number_input('随机种子', 0, 9999, 42, step=1,
                               help='固定种子后，每次运行结果一致，便于复现')
radius = st.sidebar.slider('不确定集半径', 0.0, 3.0, 1.0, 0.1,
                           help='越大越保守；对应申报书中「均值漂移范围」')
demo_policy = st.sidebar.selectbox('日内策略', POL.names(),
                                   format_func=POL.describe,
                                   help='来自 policies 注册表；组员接入的算法会自动出现在这里')

st.sidebar.divider()
demo_btn = st.sidebar.button('▶ 一键演示（跑完整流程）',
                             width='stretch')
st.sidebar.caption('依次执行：场景生成 → 日前申报 → 24 时段出清 → 96 步日内 → 指标')

# 策略接入状态（组员一眼能看出自己接到哪一步）
with st.sidebar.expander('策略接入状态'):
    for n in POL.names():
        ok, msg = POL.status(n)
        st.caption('%s %s — %s' % ('●' if ok else '○', n, msg))

st.sidebar.divider()
st.sidebar.caption('**算例**\n\n'
                   '节点 33 · 支路 32 · 基准 12.66 kV\n\n'
                   '电压限值 %.2f–%.2f p.u.\n\n' % (DF_VMIN, DF_VMAX) +
                   '碳窗口 8:00 / 16:00 / 22:00\n\n'
                   '折算系数 %.2f' % cfg_vpp['scale'])
st.sidebar.divider()
st.sidebar.caption('%s · %s' % (APP_VER, '2026'))


# ═══════════════════════════════════════════════ 一键演示
_just_ran = False
if demo_btn:
    st.session_state['demo_running'] = True
    prog = st.progress(0.0, text='准备中…')
    st.session_state['demo'] = run_pipeline(scenario, seed, radius, 96, prog,
                                            policy=demo_policy)
    prog.empty()
    st.session_state['demo_running'] = False
    _just_ran = True
    st.success('演示完成：场景「%s」，策略 `%s`，96 步用时 %.2f 秒'
               % (SCN_CN[scenario], demo_policy, st.session_state['demo']['elapsed']))
    if page != PAGES[0]:
        st.info('图表都在 🏠 首页展示，点左侧「首页」查看。')


# ═══════════════════════════════════════════════ 首页
if page == PAGES[0]:
    TH.hero(st, '合肥工业大学 · 大学生创新训练项目',
            '多 VPP 电碳两阶段竞价<br>仿真平台',
            '计及网络约束的多虚拟电厂电碳两阶段竞价策略与仿真平台。'
            '以 IEEE33 配电网与 4 个虚拟电厂为算例，日前做均值鲁棒申报、'
            '上层做 LP 出清与碳市场撮合，日内做 96 步多智能体滚动。')

    TH.stats(st, [
        ('%d' % net.n_bus, '配电网节点'),
        ('%d' % len(cfg_vpp['vpps']), '虚拟电厂'),
        ('%d' % int(cfg_net['T_da']), '日前时段 (1h)'),
        ('%d' % int(cfg_net['T_id']), '日内时段 (15min)'),
        ('%.0f%%' % (cfg_vpp['scale'] * 100), '容量折算系数'),
    ])

    if 'demo' in st.session_state:
        r = st.session_state['demo']
        TH.rule(st)
        st.markdown('#### 演示结果 · %s · 种子 %d' % (r['scenario_cn'], r['seed']))
        TH.pills(st, [
            ('零松弛' if r['relax_total'] <= 1e-5 else '存在松弛 %.1e' % r['relax_total'],
             'ok' if r['relax_total'] <= 1e-5 else 'warn'),
            ('策略 · %s' % r.get('policy', 'rule'), 'accent'),
            ('96 步用时 %.2fs' % r['elapsed'], ''),
            ('电压越限 %d 步' % r['viol_steps'], 'ok' if r['viol_steps'] == 0 else 'warn'),
        ])
        st.caption('日内 %d 步（%.1f ms/步），日前已求解 %d/%d 时段，出清松弛总量 %.2e'
                   % (r['n_steps'], r['elapsed'] / max(r['n_steps'], 1) * 1000,
                      r.get('da_solved', 24), int(cfg_net['T_da']), r['relax_total']))

        m1, m2, m3, m4 = st.columns(4)
        m1.metric('平均节点电价 · 元/kWh',
                  '--' if r['lmp_mean'] is None else '%.4f' % r['lmp_mean'])
        m2.metric('系统总排放 · tCO2', '%.2f' % (r['emission'] or 0),
                  help='燃气直接排放 + 上级购电隐含排放')
        m3.metric('日内净收益 · 元', '%.0f' % r['profit_total'],
                  help='含向内部用户售电收入；与电网/碳市场的净现金流为 %.0f 元'
                       % r['profit_market'])
        m4.metric('电压越限步数', r['viol_steps'], '%d 步中' % r['n_steps'])
        st.caption('碳交易净支出 %.2f 元；日末碳缺额 %.4f tCO₂，缺额惩罚 %.2f 元。'
                   % (r.get('carbon_cash_total', 0.0), r.get('carbon_shortfall', 0.0),
                      r.get('carbon_penalty', 0.0)))

        st.markdown('##### 各 VPP 日前申报曲线')
        st.caption('负值=从电网买电，正值=向电网卖电。中午光伏大发时卖出，夜间买入。'
                   + CHART_HINT)
        show('bids', r['bids'], key='home_bids')

        st.markdown('##### 节点电价：五个场景对比')
        st.caption('正常日与光伏大发日网络裕度充足，全网同价（**0.4929 元/kWh = 含碳边际成本**，'
                   '即购电基准 0.45 + 碳成本 0.0429）；**碳价波动日因碳价更高，LMP 上限升到 0.4973**，'
                   '可见碳成本已传导进电价；负荷高峰日与极端偏差日峰值时段触及主馈线容量，'
                   '系统调用可中断负荷（IL）保供，其分段报价成为该时段节点电价。')
        with st.spinner('正在跑另外四个场景做对比…'):
            cmp, skipped, vmap = _compare_scenarios(r['scenario'], r['seed'], r['radius'])
        if cmp:
            # 当前场景直接采用主运行结果；其它场景使用相同 seed/radius 重算。
            cmp, vmap = dict(cmp), dict(vmap)
            current_key = r['scenario_cn']
            if r.get('da_valid') and current_key in cmp:
                cmp[current_key] = r['lmp_curves']
                vmap[current_key] = [x['最低电压'] for x in r['da_rows']]
            show('lmp', r['lmp_curves'], len(r['lmp_curves']), compare=cmp,
                 key='home_lmp_compare')
        else:
            st.warning('没有满足“24 时段完整且零松弛”的场景，本页不绘制 LMP 证据图。')
        if skipped:
            st.warning('以下场景未满足“24 时段完整且零松弛”，已从电价证据图中剔除：%s'
                       % '、'.join(skipped))

        # 负荷高峰日：先把「电压压线 → 电价抬升」的因果画出来，再摊开 33 节点
        peak_key = next((k for k in (cmp or {}) if '负荷高峰' in k), None)
        if peak_key and peak_key in vmap:
            peak = np.array(cmp[peak_key])
            vpk = np.array(vmap[peak_key])
            st.markdown('##### 负荷高峰日：主馈线触及容量，电价随之抬升')
            st.caption('红线是全网最低电压，黑线是平均节点电价。阴影标出电价实际抬升的时段——'
                       '这些时段主馈线潮流触及容量上限，系统必须调用可中断负荷（IL）才能保供，'
                       'IL 的边际报价（0.60 / 0.95 元/kWh）因此成为该时段的节点电价。'
                       '这正是「计及网络约束」被真实定价的过程。')
            show('voltage_price', vpk, peak, key='home_vprice')

            st.markdown('##### 负荷高峰日：33 个节点的电价热力图')
            spread = peak.max(axis=1) - peak.min(axis=1)
            spread_t = int(np.argmax(spread))
            st.caption('横轴为时段、纵轴为节点；颜色越深电价越高。最大同时段价差 %.4f 元/kWh，'
                       '出现在 t=%d——该时段主馈线阻塞，下游节点电价高于近根节点。'
                       '未阻塞时段全网统一为 0.4929 元/kWh（含碳边际成本）。'
                       % (spread.max(), spread_t))
            show('lmp_nodes', peak, key='home_lmp_nodes')

        st.markdown('##### 日内电压轨迹')
        st.caption('同时显示全网最低/最高电压与 bus18；0.93/1.07 限值完整保留。'
                   '未触限也是有效结果，不为了视觉效果强行制造越限。')
        show('voltage', r['v_series'], leaf=r.get('leaf_v'), key='home_voltage')

        st.markdown('##### 累计净收益与逐步净收益')
        st.caption('期末 %.1f 元；上图为累计净收益，下图为其逐步差分。'
                   '下降表示该步净支出，碳窗口买配额会形成现金支出。' % r['profit_total'])
        show('profit', r.get('profit_cum') or [], key='home_profit')

        st.markdown('##### 碳价与碳成交量')
        st.caption('仅在 8:00 / 16:00 / 22:00 撮合；点标为成交价，柱为 4 个 VPP 合计买卖量。'
                   '无成交时沿用上一价格；内部买卖可能相互抵消，不等于没有交易。')
        show('carbon', r['carbon_prices'], r.get('carbon_trades'), key='home_carbon')

        with st.expander('查看明细数据 / 导出'):
            st.dataframe(pd.DataFrame(r['da_rows']), width='stretch', hide_index=True)
            dc1, dc2, dc3 = st.columns(3)
            dc1.download_button('导出日前明细 CSV',
                                pd.DataFrame(r['da_rows']).to_csv(index=False).encode('utf-8-sig'),
                                'day_ahead_%s.csv' % r['scenario'], 'text/csv')
            dc2.download_button(
                '导出标准实验包（ZIP · 附录D）',
                build_experiment_zip(r, cfg_net, cfg_vpp, cfg_carbon, cfg_scn),
                'experiment_%s_%s_seed%s.zip' % (r['scenario'], r.get('policy', 'rule'), r['seed']),
                'application/zip',
            )
            dc3.download_button(
                '导出实验报告模板（MD）',
                build_report_markdown(r, cfg_net, cfg_vpp, cfg_carbon).encode('utf-8'),
                'report_%s_%s_seed%s.md' % (r['scenario'], r.get('policy', 'rule'), r['seed']),
                'text/markdown',
            )
    else:
        TH.rule(st)
        st.markdown('#### 四个模块')
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            TH.card(st, '① 数据导入', '读取 IEEE33 网架、4 个 VPP 参数、碳参数，'
                                    '做数据校验与基态潮流。')
        with c2:
            TH.card(st, '② 日前调度', '均值鲁棒申报 → 24 时段 LP 出清 → '
                                    '节点电价 → 碳市场反馈。')
        with c3:
            TH.card(st, '③ 日内滚动', '96 步 × 15 min：本地观测 → 七类动作 → '
                                    '出清 → 潮流校验 → 结算。')
        with c4:
            TH.card(st, '④ 结果分析', '汇总日前出清、随机日成本与 CVaR，'
                                    '支持多方法对比与导出。')

        st.markdown('<div style="height:1.6rem"></div>', unsafe_allow_html=True)
        st.info('点击左侧 **▶ 一键演示**，平台会自动跑完'
                '「场景生成 → 日前出清 → 96 步日内 → 指标汇总」并在此出图，约 3 秒。')

        st.caption('模型层已与 pandapower 标准算例逐位对齐，并通过单元测试与语义验收；'
                   'MASAC 训练待接入（环境接口已就绪）。')


# ═══════════════════════════════════════════ ① 数据导入
elif page == PAGES[1]:
    TH.page_header(st, '模块 01 · 数据层',
                   '① 数据导入',
                   '读取节点表、支路表、VPP 表、时序表与碳参数表，并在导入阶段做校验。')

    c1, c2, c3, c4 = st.columns(4)
    c1.metric('节点数', net.n_bus)
    c2.metric('支路数', net.n_br)
    c3.metric('VPP 数', len(cfg_vpp['vpps']))
    c4.metric('折算系数', cfg_vpp['scale'])

    st.subheader('数据校验')
    rows = [
        ('有功负荷合计', '%.1f kW' % net.p_load.sum(), '应为 3715 kW',
         '通过' if abs(net.p_load.sum() - 3715) < 1e-6 else '不通过'),
        ('无功负荷合计', '%.1f kVar' % net.q_load.sum(), '应为 2300 kVar',
         '通过' if abs(net.q_load.sum() - 2300) < 1e-6 else '不通过'),
        ('基准电压', '%.2f kV' % cfg_net['base_kv'], 'IEEE33 标准 12.66 kV',
         '通过' if abs(cfg_net['base_kv'] - 12.66) < 1e-9 else '不通过'),
        ('碳窗口索引', str(cfg_carbon['windows']), '96 步里应为 [32, 64, 88]',
         '通过' if cfg_carbon['windows'] == [32, 64, 88] else '不通过'),
    ]
    total_cap = sum((v['pv'] + v['wt'] + v['mt']) * cfg_vpp['scale']
                    for v in cfg_vpp['vpps'])
    rows.append(('VPP 总装机', '%.2f MW' % total_cap, '应小于馈线负荷 3.715 MW 的 2 倍',
                 '通过' if total_cap < 2 * 3.715 else '容量过大'))
    st.dataframe(pd.DataFrame(rows, columns=['检查项', '实测', '期望', '结论']),
                 width='stretch', hide_index=True)

    st.subheader('基态潮流')
    v0, ok = net.solve_power_flow(v_root=cfg_net['v_root'])
    loss = net.branch_flow_kw()[0] - 3715.0
    a1, a2, a3, a4 = st.columns(4)
    a1.metric('收敛', '是' if ok else '否')
    a2.metric('最低电压', '%.4f p.u.' % v0.min(), 'bus%d' % (v0.argmin() + 1))
    a3.metric('最高电压', '%.4f p.u.' % v0.max())
    a4.metric('网损', '%.1f kW' % loss, '%.2f%%' % (loss / 3715 * 100))
    show('base_voltage', v0, key='data_base_voltage')
    st.caption('每个柱对应一个节点；橙色为 VPP 接入位置，虚线为 0.93/1.07 电压限值。')

    st.subheader('VPP 参数')
    vdf = pd.DataFrame([{
        'VPP': 'VPP%d' % v['id'], '接入节点': v['node'],
        'PV (MW)': round(v['pv'] * cfg_vpp['scale'], 3),
        'WT (MW)': round(v['wt'] * cfg_vpp['scale'], 3),
        'MT (MW)': round(v['mt'] * cfg_vpp['scale'], 3),
        'ESS (MW/MWh)': '%.2f/%.2f' % (v['ess_p'] * cfg_vpp['scale'],
                                       v['ess_e'] * cfg_vpp['scale']),
        'DR (MW)': round(v['dr'] * cfg_vpp['scale'], 3),
    } for v in cfg_vpp['vpps']])
    st.dataframe(vdf, width='stretch', hide_index=True)
    st.caption('注：容量已按 scale=%.2f 折算，避免装机远超馈线负荷导致潮流全面反送。'
               % cfg_vpp['scale'])


# ═══════════════════════════════════════════ ② 日前调度
elif page == PAGES[2]:
    TH.page_header(st, '模块 02 · 日前层',
                   '② 日前调度',
                   '均值鲁棒申报 → 上层 LP 出清 → 节点电价 → 碳市场反馈。')

    c1, c2, c3 = st.columns(3)
    method = c1.selectbox('申报方法', ['mean_robust', 'regret', 'det', 'box'],
                          format_func=lambda x: {'mean_robust': '均值鲁棒（本项目）',
                                                 'regret': '遗憾鲁棒（最小最大遗憾）',
                                                 'det': '确定性（基线）',
                                                 'box': '传统鲁棒（基线）'}[x])
    rad = c2.slider('不确定集半径', 0.0, 3.0, float(radius), 0.1, key='da_rad')
    run = c3.button('▶ 运行日前', width='stretch')

    if run:
        rng = np.random.default_rng(int(seed))
        scn = build_scenario(scenario, cfg_scn, rng)
        T = int(cfg_net['T_da'])
        nA = len(cfg_vpp['vpps'])
        vpp_load_base = np.array([(v['pv'] + v['wt']) * cfg_vpp['scale']
                                  * cfg_vpp['load_ratio'] for v in cfg_vpp['vpps']])
        bids = np.zeros((nA, T))
        with st.spinner('生成场景并求解鲁棒申报…'):
            for i, v in enumerate(cfg_vpp['vpps']):
                pv_fc = v['pv'] * cfg_vpp['scale'] * scn['pv']
                wt_fc = v['wt'] * cfg_vpp['scale'] * scn['wt']
                ld_fc = vpp_load_base[i] * scn['load'] / max(np.mean(scn['load']), 1e-9) * 0.6
                n_s = int(cfg_scn['n_train'])
                r_pv = make_error_samples(rng, n_s, T, cfg_scn['err_sigma']['pv'])
                r_wt = make_error_samples(rng, n_s, T, cfg_scn['err_sigma']['wt'])
                r_ld = make_error_samples(rng, n_s, T, cfg_scn['err_sigma']['load'])
                res = day_ahead_bid(v, pv_fc, wt_fc, ld_fc, r_pv, r_wt, r_ld,
                                    cfg_vpp, radius=rad, method=method)
                bids[i] = res['p_bid']

        rows, lmp_curves, relax_tot = [], [], 0.0
        prog = st.progress(0.0, text='逐时段出清…')
        carbon_page = CarbonMarket(cfg_carbon, emission_baseline_t=1.0)
        carbon_page.total_allowance = 0.0
        for t in range(T):
            scale_t = float(scn['load'][t])
            # 与首页/脚本同口径：含碳边际成本
            cfg_t = dict(cfg_net)
            cfg_t['c_grid'] = carbon_adjusted_price(
                cfg_net.get('c_grid', 0.45), cfg_carbon['eta_grid'],
                carbon_page.price)
            lam = cfg_t['c_grid']
            ub = np.maximum(bids[:, t] * 1000.0, 10.0)
            lb = np.minimum(bids[:, t] * 1000.0, -10.0)
            r = clear_market(net, VPP_NODES, np.full(nA, lam), lb, ub,
                             net.p_load * scale_t, net.q_load * scale_t, cfg_t)
            if r['ok']:
                lmp_curves.append(r['lmp'])
                relax_tot += r['relax_v'] + r['relax_l']
                rows.append(dict(时段=t, 上级购电_kW=round(r['pgrid_kw'], 1),
                                 平均电价=round(float(r['lmp'].mean()), 4),
                                 最大价差=round(float(r['lmp'].max() - r['lmp'].min()), 4),
                                 最低电压=round(float(np.sqrt(r['v2'].min())), 4),
                                 松弛=float('%.2e' % (r['relax_v'] + r['relax_l']))))
                if t in (8, 16, 22):
                    buy_kw = np.maximum(-np.asarray(r['pnet_kw']), 0.0) / 1000.0
                    em = cfg_carbon['eta_grid'] * buy_kw
                    cm = float(scn['carbon_mult'])
                    carbon_page.clear(np.array([em.sum() * 0.12 * cm]),
                                      np.array([em.sum() * 0.06]), w_idx=t)
            prog.progress((t + 1) / T)
        prog.empty()
        st.session_state['da'] = dict(rows=rows, bids=bids, lmp=lmp_curves,
                                      relax=relax_tot, method=method,
                                      scenario=scenario, seed=int(seed))
        if relax_tot > 1e-5:
            st.warning('出清使用了松弛（总量 %.2e）。明细保留用于诊断，但 LMP 含惩罚项，'
                       '本页不绘制其电价证据图。' % relax_tot)
        else:
            st.success('日前出清完成：%d 个时段，零松弛' % len(rows))

    if 'da' in st.session_state:
        d = st.session_state['da']
        st.caption('当前结果：%s · 种子 %s · 方法 %s'
                   % (SCN_CN.get(d.get('scenario'), d.get('scenario', '未记录')),
                      d.get('seed', '未记录'), d['method']))
        m1, m2, m3 = st.columns(3)
        mean_lmp, max_spread, grid_energy = safe_da_metrics(d['rows'])
        m1.metric('平均节点电价', '--' if mean_lmp is None else '%.4f 元/kWh' % mean_lmp)
        m2.metric('最大价差', '--' if max_spread is None else '%.4f 元/kWh' % max_spread)
        m3.metric('上级购电合计', '%.0f kWh' % grid_energy)

        st.subheader('各 VPP 申报曲线')
        show('bids', d['bids'], key='da_bids')
        st.subheader('节点电价')
        if d.get('relax', 0.0) > 1e-5:
            st.info('本次存在松弛，电价图已隐藏；请先调整负荷或容量参数，再复核零松弛结果。')
        elif len(d['lmp']) != int(cfg_net['T_da']):
            st.warning('仅 %d/%d 个时段成功出清，为避免时间轴错位，不绘制连续电价曲线。'
                       % (len(d['lmp']), int(cfg_net['T_da'])))
        else:
            show('lmp', d['lmp'], len(d['lmp']), key='da_lmp')
        st.subheader('出清明细')
        st.dataframe(pd.DataFrame(d['rows']), width='stretch', hide_index=True)
        st.download_button('导出 CSV',
                           pd.DataFrame(d['rows']).to_csv(index=False).encode('utf-8-sig'),
                           'day_ahead_%s_%s_seed%s.csv'
                           % (d.get('scenario', scenario), d['method'], d.get('seed', 'na')), 'text/csv')
    else:
        TH.empty_state(
            st, '○ ○ ○',
            '还没有日前出清结果',
            '选定申报方法与不确定集半径后点「▶ 运行日前」。'
            '本页会给出 24 时段逐时段出清、节点电价与可导出的明细表。',
            [('1', '选申报方法'), ('2', '定不确定集半径'), ('3', '运行日前')])


# ═══════════════════════════════════════════ ③ 日内滚动
elif page == PAGES[3]:
    TH.page_header(st, '模块 03 · 日内层',
                   '③ 日内滚动',
                   '96 步 × 15 min：本地观测 → 七类动作 → 出清 → 潮流校验 → 结算。')

    c1, c2, c3 = st.columns(3)
    pol_names = POL.names()
    policy = c1.selectbox('策略', pol_names, format_func=POL.describe,
                          help='列表来自 policies 注册表；组员接入的算法会自动出现在这里')
    speed = c2.slider('演示步数', 16, 96, 48, 16)
    run = c3.button('▶ 开始日内', width='stretch')

    if run:
        env = MarketEnv(scenario=scenario, seed=int(seed), cfg_net=cfg_net,
                        cfg_vpp=cfg_vpp, cfg_carbon=cfg_carbon, cfg_scn=cfg_scn)
        obs, _ = env.reset(seed=int(seed))
        rng = np.random.default_rng(int(seed))
        hist, rewards = [], []
        retail_cum = 0.0
        pol_err = None
        prog = st.progress(0.0, text='滚动中…')
        t0 = time.time()
        for k in range(speed):
            acts, perr = POL.invoke(policy, env)
            if perr and pol_err is None:
                pol_err = perr
            obs, rew, term, trunc, info = env.step(acts)
            retail_cum += retail_revenue(env, env.t - 1)
            rewards.append(float(np.sum(rew)))
            hist.append(dict(步=info['time'],
                             时点='%02d:%02d' % (info['time'] // 4, (info['time'] % 4) * 15),
                             Vmin=round(info['Vmin'], 4), Vmax=round(info['Vmax'], 4),
                             碳价=round(info['carbon_price'], 2),
                             越限=info['violationflag'],
                             松弛=float('%.1e' % info['relax_v']),
                             市场净现金流=round(info['profit_total'], 0),
                             累计零售收入=round(retail_cum, 0),
                             累计净收益=round(info['profit_total'] + retail_cum, 0)))
            prog.progress((k + 1) / speed)
            if term:
                break
        prog.empty()
        elapsed = time.time() - t0
        st.session_state['id'] = dict(hist=hist, elapsed=elapsed, policy=policy,
                                      prices=[rec['cprice'] for rec in env.records],
                                      trades=env.carbon_trades)
        if pol_err:
            st.warning('策略 `%s` 未能正常出动作，已回退零动作：%s' % (policy, pol_err))
        st.success('完成 %d 步，用时 %.2f 秒（%.1f ms/步）· 策略 %s'
                   % (len(hist), elapsed, elapsed / max(len(hist), 1) * 1000, policy))

    if 'id' in st.session_state:
        d = st.session_state['id']
        df = pd.DataFrame(d['hist'])
        m1, m2, m3, m4 = st.columns(4)
        m1.metric('步数', len(df))
        m2.metric('最低电压', '%.4f' % df['Vmin'].min())
        m3.metric('越限步数', int(df['越限'].sum()))
        if '累计净收益' in df.columns:
            m4.metric('末态净收益 · 元', '%.0f' % df['累计净收益'].iloc[-1],
                      help='与首页同口径：市场净现金流 + 内部零售收入')
            st.caption('净收益 = 市场净现金流 + 内部零售收入；明细同时列出两项，便于逐格对账。')
        else:
            m4.metric('旧结果市场现金流 · 元', '%.0f' % df['累计利润'].iloc[-1])
            st.info('当前为旧版日内结果，未包含内部零售收入；点击“开始日内”重新生成统一口径。')

        st.subheader('电压轨迹')
        show('voltage', [(a, b) for a, b in zip(df['Vmin'], df['Vmax'])], key='id_voltage')
        st.subheader('碳价与成交量')
        st.caption('横轴只列实际交易窗口；演示不足 88 步时，后续窗口显示为尚未到达。')
        show('carbon', d.get('prices', df['碳价'].tolist()), d.get('trades'), key='id_carbon')

        st.subheader('逐步明细')
        st.dataframe(df, width='stretch', hide_index=True, height=260)
    else:
        TH.empty_state(
            st, '○ ○ ○',
            '还没有日内滚动结果',
            '选定策略与演示步数后点「▶ 开始日内」。'
            '本页会给出 96 步电压轨迹、碳价与成交量，以及可逐格对账的明细表。',
            [('1', '选日内策略'), ('2', '定演示步数'), ('3', '开始日内')])


# ═══════════════════════════════════════════ ④ 结果分析
elif page == PAGES[4]:
    TH.page_header(st, '模块 04 · 评估层',
                   '④ 结果分析',
                   '汇总日前出清、随机日结算成本与 CVaR；支持多方法对比与导出。')

    outdir = os.path.join(ROOT, 'outputs')
    files = sorted([f for f in os.listdir(outdir) if f.endswith('.json')]) \
        if os.path.isdir(outdir) else []

    if files:
        st.subheader('已有结果（outputs/）')
        rows = []
        for f in files:
            with open(os.path.join(outdir, f), encoding='utf-8') as fh:
                d = json.load(fh)
            if not isinstance(d, dict):
                continue        # 跳过 method_compare.json 等列表型结果
            rows.append({'结果': f.replace('.json', ''), '场景': d.get('scenario'),
                         '方法': d.get('method'), 'LMP均值': d.get('lmp_mean'),
                         '最大价差': d.get('lmp_spread_max'),
                         '碳价终值': d.get('carbon_price_final'),
                         '时段数': d.get('n_periods_solved'),
                         '松弛总量': d.get('relax_total')})
        if not rows:
            st.info('outputs/ 里的 JSON 都不是单条结果格式。')
        else:
            df = pd.DataFrame(rows)
            st.dataframe(df, width='stretch', hide_index=True)
            st.subheader('各场景日前出清（均值鲁棒）')
            st.caption('左图为各场景均价相对系统边际成本（虚线）的偏离，'
                       '注意纵轴已放大、非零起点；右图为最大同时段节点价差，'
                       '方法经济优劣看下方蒙特卡洛成本。')
            show('da_summary', rows, key='an_da_summary')
            st.download_button('导出汇总 CSV', df.to_csv(index=False).encode('utf-8-sig'),
                               'summary.csv', 'text/csv')

    # 蒙特卡洛对比（结论依据）
    mcp = os.path.join(outdir, 'method_mc.json')
    if os.path.exists(mcp):
        with open(mcp, encoding='utf-8') as fh:
            mrows = json.load(fh)
        if isinstance(mrows, list) and mrows:
            n_mc = int(mrows[0].get('n', 10))
            st.subheader('方法对比 · 蒙特卡洛（结论依据）')
            det_ext = next((r['mean'] for r in mrows if r['scenario'] == 'extreme_dev'
                            and r['method'] == 'det'), None)
            rob_ext = next((r['mean'] for r in mrows if r['scenario'] == 'extreme_dev'
                            and r['method'] == 'mean_robust'), None)
            conclusion = ''
            if det_ext and rob_ext is not None:
                saving = (det_ext - rob_ext) / abs(det_ext) * 100.0
                conclusion = ('极端偏差日：均值鲁棒相对确定性%s %.1f%%。'
                              % ('降本' if saving >= 0 else '增本', abs(saving)))
            st.caption('每个场景与方法运行 %d 个随机日；柱为平均成本，误差线为标准差。%s'
                       '样本数为 10 时，CVaR95 是最差 1 日的均值，因此等于“最差日”。'
                       % (n_mc, conclusion))
            mdf = pd.DataFrame([{
                '场景': r['scenario_cn'], '方法': r['method_cn'],
                '平均成本': r['mean'], '标准差': r['std'],
                '最差日': r['worst'], 'CVaR95': r['cvar95'],
            } for r in mrows])
            st.dataframe(mdf, width='stretch', hide_index=True)
            show('method_costs', mrows, key='an_method_costs')
            st.download_button('导出蒙特卡洛 CSV',
                               mdf.to_csv(index=False).encode('utf-8-sig'),
                               'method_mc.csv', 'text/csv')

    # 方法对比结果（compare_methods.py 生成，列表型）
    mc_path = os.path.join(outdir, 'method_compare.json')
    if os.path.exists(mc_path):
        with open(mc_path, encoding='utf-8') as fh:
            mc = json.load(fh)
        if isinstance(mc, list) and mc:
            st.subheader('单次实现明细（仅供查看，不足以下结论）')
            st.caption('日前合同 + 实时偏差结算；少报按 1.20 元/kWh 补购，多发按 0.10 元/kWh 回收。'
                       '各电费均为成本口径，负值表示该环节净收入；合计 = 合同电费 + 偏差电费。')
            mcdf = pd.DataFrame([{
                '场景': r['scenario_cn'], '方法': r['method_cn'],
                '合同电费': r['da_cost'], '偏差电费': r['imb_cost'],
                '合计': r['total_cost'], '少报MWh': r['short_mwh'],
            } for r in mc])
            st.dataframe(mcdf, width='stretch', hide_index=True)
    else:
        st.info('outputs/ 下还没有结果。先回首页点「一键演示」，或执行 '
                '`python scripts/run_day_ahead.py`。')

    # 机制消融基线对比（无网络约束 / 无碳耦合 / 确定性 / 传统鲁棒）
    abl_path = os.path.join(outdir, 'ablation_compare.json')
    st.divider()
    st.subheader('机制消融基线对比（申报书 2.10）')
    if os.path.exists(abl_path):
        with open(abl_path, encoding='utf-8') as fh:
            abl = json.load(fh)
        if isinstance(abl, list) and abl:
            adf = pd.DataFrame([{
                '场景': r.get('scenario_cn', r.get('scenario')),
                '基线': r.get('mode_cn', r.get('mode')),
                '日前LMP均值': r.get('da_lmp_mean'),
                '最大价差': r.get('da_lmp_spread_max'),
                '物理过载时段(h)': r.get('da_physical_overload_hours'),
                '日内净收益(元)': r.get('id_net_profit_yuan'),
                '碳缺额(t)': r.get('id_carbon_shortfall_t'),
                '隐性碳罚(元)': r.get('id_implied_carbon_penalty_yuan'),
                '最低电压': r.get('id_vmin'),
            } for r in abl])
            st.caption('对比完整框架与「无网络约束」「无碳耦合」「确定性」「传统鲁棒」基线；'
                       '无网络约束仍按真实容量核验物理过载，无碳耦合关闭含碳电价与碳撮合但仍统计未履约缺额。')
            show('ablation_summary', abl, key='an_ablation')
            st.dataframe(adf, width='stretch', hide_index=True)
            st.download_button('导出消融对比 CSV',
                               adf.to_csv(index=False).encode('utf-8-sig'),
                               'ablation_compare.csv', 'text/csv')
    else:
        st.caption(r'尚未生成机制消融数据；在终端运行 '
                   r'`.\.venv\Scripts\python.exe scripts/run_baselines.py` 后刷新即可查看。')

    # 附录 E 参数敏感性分析
    sens_path = os.path.join(outdir, 'sensitivity', 'sensitivity_results.json')
    sens_png = os.path.join(outdir, 'sensitivity', 'fig_sensitivity.png')
    st.subheader('关键参数敏感性分析（申报书附录 E）')
    if os.path.exists(sens_path):
        with open(sens_path, encoding='utf-8') as fh:
            srows = json.load(fh)
        if isinstance(srows, list) and srows:
            sdf = pd.DataFrame([{
                '参数组': r.get('group'),
                '场景': r.get('scenario'),
                '档位': r.get('level'),
                '主指标': '%s = %s' % (r.get('primary_metric_name'), r.get('primary_metric')),
                '辅助指标': '%s = %s' % (r.get('secondary_metric_name'), r.get('secondary_metric')),
            } for r in srows])
            st.dataframe(sdf, width='stretch', hide_index=True)
            if HAVE_PLOTLY:
                st.plotly_chart(CI.p_sensitivity(srows), width='stretch', theme=None,
                                config=CI.PLOT_CONFIG, key='an_sensitivity')
            elif os.path.exists(sens_png):
                st.image(sens_png, width='stretch')
            st.download_button('导出敏感性分析 CSV',
                               sdf.to_csv(index=False).encode('utf-8-sig'),
                               'sensitivity_results.csv', 'text/csv')
    else:
        st.caption(r'尚未生成附录 E 敏感性数据；在终端运行 '
                   r'`.\.venv\Scripts\python.exe scripts/run_sensitivity.py` 后刷新即可查看。')

    st.divider()
    st.subheader('CVaR 计算器')
    c1, c2 = st.columns([1, 3])
    alpha = c1.slider('置信水平 α', 0.80, 0.99, 0.95, 0.01)
    demo = np.random.default_rng(int(seed)).normal(-5000, 3000, 200)
    c2.caption('用 200 个模拟损失样本演示尾部风险（由收益取负，数值越大越差）')
    st.metric('CVaR（最差 %.0f%% 的均值）' % ((1 - alpha) * 100),
              '%.0f 元' % metrics.cvar(demo, alpha))
    st.caption('真实 CVaR 需在测试场景集上跑完 96 步后统计，这里仅演示口径。')

# ═══════════════════════════════════════════════ ⑤ 3D 沙盘
elif page == PAGES[5]:
    TH.page_header(st, '模块 05 · 展示层',
                   '⑤ 3D 沙盘',
                   '嵌入 frontend3d 沙盘（纯展示层，不重写仿真内核）。仿真结果按'
                   '《给前端的数据字典》自动同步，无需手动导入。')

    if not os.path.isfile(os.path.join(SANDBOX_DIR, 'index.html')):
        st.error('沙盘产物缺失：请先构建并同步 —— '
                 r'`.\.venv\Scripts\python.exe scripts/sync_sandbox.py --build`'
                 '（需要 node/npm）。')
    else:
        c1, c2 = st.columns([1, 3])
        if c1.button('▶ 跑仿真并同步到沙盘', width='stretch'):
            prog = st.progress(0.0, text='准备中…')
            st.session_state['demo'] = run_pipeline(scenario, seed, radius, 96,
                                                    prog, policy=demo_policy)
            prog.empty()
        live_fp = os.path.join(SANDBOX_DIR, 'live_data.json')
        if 'demo' in st.session_state:
            r = st.session_state['demo']
            ver, names = _sync_sandbox(r)
            c2.caption('已同步真实结果：%s · 种子 %d · 策略 `%s` · %d 个数据文件'
                       % (r['scenario_cn'], r['seed'], r['policy'], len(names)))
        elif os.path.isfile(live_fp):
            ver = '%d' % int(os.path.getmtime(live_fp))
            c2.caption('展示上次同步的仿真结果；点左侧按钮用当前侧栏参数重新跑。')
        else:
            ver = 'demo'
            c2.caption('尚未跑仿真：沙盘当前为演示数据（关键数值锚定真实结果）。')
        # height 只是兜底：theme.py 里按视口高度覆盖（calc(100vh - 138px)），
        # 保证沙盘整块落在首屏内，不必滚外层页面才看得到时间轴。
        # 必须使用 components.iframe(src=...)：Streamlit 1.67 的 st.iframe() 会把不带
        # http(s):// 的相对路径当成原始 HTML (srcdoc) 渲染成纯文本，同时丢失 src 属性。
        _iframe_url = 'app/static/sandbox/index.html?v=%s.%s' % (ver, _sandbox_build_ver())
        components.iframe(src=_iframe_url, height=860, scrolling=False)
        st.caption('拖拽旋转 / 滚轮缩放 / 右键平移 · 空格播放 96 步回放 · '
                   '红 tick = 碳窗口、橙带 = 阻塞时段 · 顶栏可收起两侧面板或全屏。')

TH.footer(st, '%s · %s · 合肥工业大学大学生创新训练项目 · '
              '模型层通过单元测试、语义检查与界面验收' % (APP_NAME, APP_VER))
