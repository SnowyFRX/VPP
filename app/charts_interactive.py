# -*- coding: utf-8 -*-
"""交互式图表（Plotly）：与 app/streamlit_app.py 里同名 fig_* 静态图一一对应。

每个 p_xxx(...) 与 fig_xxx(...) 接收**完全相同的数据**，只是呈现方式不同：

    悬停   ：十字光标 + 统一悬浮卡，精确读出每条曲线在该时刻的数值（含单位）
    缩放   ：框选放大、拖动平移、双击还原；右上角相机可保存 2 倍清晰 PNG
    图例   ：单击隐藏/显示某条曲线，双击只看这一条
    细节   ：悬浮卡里带上区间、价差、距电压限值裕度、较确定性基线的差值等派生量

数值口径不在本文件里重新计算：所有输入都来自仿真结果，这里只做呈现，
这样静态图（测试/导出用）与交互图不会出现两套数。

时间轴说明：24 点日前用「小时起点」、96 点日内用「15 min 步起点」，统一落在同一个
虚拟日期上做 date 轴，这样刻度、悬浮标题都直接是 HH:MM，缩放时也会自动细化刻度。
"""
from datetime import datetime, timedelta

import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# ── 与 app/theme.py 同一套暖奶油色板 ──
CREAM = '#f7f4ed'
CHARCOAL = '#1c1c1c'
MUTED = '#5f5f5d'
LINE = '#eceae4'
OFFWHITE = '#fcfbf8'
ACCENT = '#a8743f'
WARN = '#b4553f'
GOOD = '#5c7a52'
VPP_PALETTE = ['#B8860B', '#17A2A2', '#9B4F96', '#2E6DB4']
SCN_PALETTE = [CHARCOAL, '#5c7a52', '#c0392b', '#2E6DB4', '#9B4F96']
SCN_DASH = ['solid', 'dash', 'dashdot', 'dot', 'longdashdot']

# 浏览器渲染文字，不依赖服务器装了什么中文字体
FONT = ('"Microsoft YaHei","PingFang SC","Noto Sans CJK SC","WenQuanYi Zen Hei",'
        '"Helvetica Neue",Arial,sans-serif')

PLOT_CONFIG = dict(
    displaylogo=False,
    responsive=True,
    doubleClick='reset+autosize',
    modeBarButtonsToRemove=['lasso2d', 'select2d'],
    toImageButtonOptions=dict(format='png', scale=2, filename='vpp_chart'),
)

_CTX = dict(
    vmin=0.93, vmax=1.07,
    windows=(32, 64, 88),
    vpp_nodes=(8, 15, 24, 30),          # 1 起始的母线编号
    vpp_ids=(1, 2, 3, 4),
    scn_cn={'normal': '正常日', 'pv_high': '光伏大发日', 'load_peak': '负荷高峰日',
            'carbon_volatile': '碳价波动日', 'extreme_dev': '极端偏差日'},
    c_ref=0.4929,                        # 含碳边际成本（元/kWh），电价对比的参考线
)


def configure(**kw):
    """由 streamlit_app 在启动时注入算例参数（限值、碳窗口、VPP 节点等）。"""
    _CTX.update({k: v for k, v in kw.items() if v is not None})


# ═══════════════════════════════════════════════ 通用小工具
_T0 = datetime(2026, 1, 1)


def _hx(n):
    """n 个小时起点（日前）。"""
    return [_T0 + timedelta(hours=i) for i in range(n)]


def _sx(n):
    """n 个 15 min 步起点（日内）。"""
    return [_T0 + timedelta(minutes=15 * i) for i in range(n)]


def _at(hours):
    return _T0 + timedelta(hours=float(hours))


def _hhmm(k):
    return '%02d:%02d' % (k // 4, (k % 4) * 15)


def _pad(values, ratio=0.12, min_pad=1e-3):
    v = np.asarray(values, dtype=float).ravel()
    v = v[np.isfinite(v)]
    if not v.size:
        return None
    lo, hi = float(v.min()), float(v.max())
    p = max((hi - lo) * ratio, min_pad)
    return [lo - p, hi + p]


def _runs(idx):
    """把递增整数索引合并成连续区间 [(start, end_inclusive), ...]。"""
    idx = [int(i) for i in idx]
    if not idx:
        return []
    out, s, p = [], idx[0], idx[0]
    for b in idx[1:]:
        if b == p + 1:
            p = b
        else:
            out.append((s, p))
            s = p = b
    out.append((s, p))
    return out


def _layout(fig, height, title=None, hover='x unified', legend_y=1.0):
    top = 92 if title else 58
    fig.update_layout(
        height=height, template=None,
        paper_bgcolor=CREAM, plot_bgcolor=CREAM,
        font=dict(family=FONT, size=12, color=CHARCOAL),
        margin=dict(l=72, r=36, t=top, b=62),
        hovermode=hover,
        hoverdistance=-1 if hover == 'x unified' else 20,
        spikedistance=-1,
        dragmode='zoom', bargap=0.25,
        hoverlabel=dict(bgcolor=OFFWHITE, bordercolor=LINE,
                        font=dict(family=FONT, size=12, color=CHARCOAL),
                        namelength=-1),
        legend=dict(orientation='h', yanchor='bottom', y=legend_y, xanchor='left', x=0,
                    bgcolor='rgba(0,0,0,0)', font=dict(size=11)),
    )
    if title:
        fig.update_layout(title=dict(text=title, x=0, xanchor='left', y=0.985,
                                     yanchor='top', font=dict(size=14, color=CHARCOAL)))
    axis = dict(gridcolor=LINE, linecolor=LINE, zeroline=False, ticks='outside',
                tickcolor=LINE, tickfont=dict(size=11, color=MUTED),
                title_font=dict(size=12, color=MUTED))
    fig.update_xaxes(showspikes=True, spikemode='toaxis', spikesnap='data',
                     spikethickness=1, spikecolor=MUTED, spikedash='dot', **axis)
    fig.update_yaxes(**axis)
    return fig


def _time_axis(fig, hours=24, major_h=2, minor_min=60, pad_min=0, **kw):
    """日前/日内共用的 date 轴：刻度即 HH:MM，缩放时自动细化。"""
    fig.update_xaxes(
        type='date', tickformat='%H:%M', hoverformat='%H:%M',
        tick0=_T0, dtick=int(major_h * 3600 * 1000),
        range=[_T0 - timedelta(minutes=pad_min), _T0 + timedelta(hours=hours, minutes=pad_min)],
        minor=dict(dtick=int(minor_min * 60 * 1000), ticks='outside', ticklen=2,
                   showgrid=False),
        **kw)


def _place(row=None, col=None, **extra):
    d = dict(extra)
    if row is not None:
        d['row'] = row
        d['col'] = col if col is not None else 1
    return d


def _add_step(fig, x, y, name, color, *, row=None, col=None, secondary_y=None,
              dash='solid', width=2.0, step=timedelta(hours=1), hover='%{y:.4f}',
              customdata=None, size=6, symbol='circle', legend=True,
              fill=None, fillcolor=None):
    """阶梯曲线：线条用 hv 阶梯如实表达「时段内恒定」，悬浮只挂在时段起点的圆点上。

    线条末尾补一个收口点（保持末值）让最后一格完整画出；收口点不参与悬浮，
    因此悬浮卡里不会出现并不存在的第 24 小时数据。
    """
    place = _place(row, col)
    if secondary_y is not None:
        place['secondary_y'] = secondary_y
    x = list(x)
    y = np.asarray(y, dtype=float)
    xc = x + [x[-1] + step]
    yc = np.append(y, y[-1])
    fig.add_trace(go.Scatter(
        x=xc, y=yc, mode='lines', name=name, legendgroup=name, showlegend=legend,
        line=dict(color=color, width=width, dash=dash, shape='hv'),
        fill=fill, fillcolor=fillcolor, hoverinfo='skip', connectgaps=False), **place)
    fig.add_trace(go.Scatter(
        x=x, y=y, mode='markers', name=name, legendgroup=name, showlegend=False,
        marker=dict(color=color, size=size, symbol=symbol,
                    line=dict(color=CREAM, width=1)),
        customdata=customdata, hovertemplate=hover + '<extra></extra>'), **place)


def _shade(fig, runs, to_x, color=ACCENT, alpha=0.14):
    """给连续区间画整块背景阴影（跨所有子图）。"""
    for s, e in runs:
        fig.add_shape(type='rect', xref='x', yref='paper', x0=to_x(s), x1=to_x(e + 1),
                      y0=0, y1=1, fillcolor=color, opacity=alpha, line_width=0,
                      layer='below')


def _windows(fig, n, label=True):
    """碳交易窗口竖参考线（32/64/88 步 = 8:00/16:00/22:00）。"""
    for w in _CTX['windows']:
        if w < n:
            x = _T0 + timedelta(minutes=15 * int(w))
            fig.add_shape(type='line', xref='x', yref='paper', x0=x, x1=x, y0=0, y1=1,
                          line=dict(color=MUTED, width=1, dash='dot'), opacity=0.55)
            if label:
                fig.add_annotation(x=x, y=1, xref='x', yref='paper', showarrow=False,
                                   text='碳窗口 %s' % _hhmm(int(w)), xanchor='left',
                                   yanchor='top', xshift=4, yshift=-2,
                                   font=dict(size=10, color=MUTED))


def _note(fig, x, y, text, color=CHARCOAL, ax=28, ay=-34, row=None, col=None, **kw):
    fig.add_annotation(x=x, y=y, text=text, showarrow=True, arrowhead=2, arrowsize=1,
                       arrowwidth=1, arrowcolor=color, ax=ax, ay=ay,
                       font=dict(size=11, color=color), bgcolor=OFFWHITE,
                       bordercolor=LINE, borderpad=3, **_place(row, col), **kw)


def _panel_title(fig, text, ydomain):
    """子图标题：贴在子图左上角（ydomain 形如 'y2 domain'）。"""
    fig.add_annotation(x=0, y=1, xref='paper', yref=ydomain, text=text,
                       showarrow=False, xanchor='left', yanchor='bottom', yshift=4,
                       font=dict(size=12, color=MUTED))


def _empty(msg, height=180):
    fig = go.Figure()
    fig.add_annotation(text=msg, x=0.5, y=0.5, xref='paper', yref='paper',
                       showarrow=False, font=dict(size=13, color=MUTED))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    _layout(fig, height)
    return fig


def _vpp_tag(bus):
    nodes, ids = list(_CTX['vpp_nodes']), list(_CTX['vpp_ids'])
    if bus in nodes:
        return 'VPP%d' % ids[nodes.index(bus)]
    return ''


# ═══════════════════════════════════════════════ 1. 日前申报曲线
def p_bids(bids):
    """4 个 VPP 的日前申报净出力 + 系统净申报合计；正=卖电、负=买电。"""
    bids = np.asarray(bids, dtype=float)
    n, T = bids.shape
    x = _hx(T)
    net = bids.sum(axis=0)
    symbols = ['circle', 'square', 'triangle-up', 'diamond']
    fig = go.Figure()
    for i in range(n):
        fig.add_trace(go.Scatter(
            x=x, y=bids[i], mode='lines+markers', name='VPP%d' % (i + 1),
            line=dict(color=VPP_PALETTE[i % 4], width=2),
            marker=dict(size=6, symbol=symbols[i % 4], line=dict(color=CREAM, width=1)),
            hovertemplate='%{fullData.name}：%{y:+.3f} MW<extra></extra>'))
    fig.add_trace(go.Scatter(
        x=x, y=net, mode='lines', name='系统净申报（合计）',
        line=dict(color=CHARCOAL, width=3, dash='dash'),
        fill='tozeroy', fillcolor='rgba(28,28,28,0.06)',
        hovertemplate='系统净申报（合计）：%{y:+.3f} MW<extra></extra>'))
    fig.add_hline(y=0, line=dict(color=MUTED, width=1, dash='dot'))
    js, jb = int(np.argmax(net)), int(np.argmin(net))
    _note(fig, x[js], net[js], '峰卖 %.3f MW · %02d:00' % (net[js], js), ax=0, ay=-34)
    _note(fig, x[jb], net[jb], '峰买 %.3f MW · %02d:00' % (net[jb], jb), ax=0, ay=36)
    _layout(fig, 420, title='各 VPP 日前申报净出力')
    _time_axis(fig, hours=24, major_h=2, minor_min=60, pad_min=30)
    fig.update_xaxes(title_text='日前时段（小时起点）')
    fig.update_yaxes(title_text='申报净出力 (MW)', range=_pad(np.concatenate([bids.ravel(), net]),
                                                          0.16, 0.05))
    return fig


# ═══════════════════════════════════════════════ 2. 节点电价（单场景 / 五场景对比）
def p_lmp(lmp_series, T, compare=None):
    """节点电价。compare 传入 {场景名: lmp矩阵} 时叠加多场景对比。"""
    if compare:
        return _p_lmp_compare(compare)
    arr = np.asarray(lmp_series, dtype=float)
    if arr.ndim != 2 or not arr.size:
        return _empty('暂无电价数据')
    Tn = arr.shape[0]
    x = _hx(Tn)
    mn, mx, mean = np.nanmin(arr, axis=1), np.nanmax(arr, axis=1), np.nanmean(arr, axis=1)
    spread = mx - mn
    fig = go.Figure()
    # 节点电价区间带：上沿 + 下沿 tonexty
    fig.add_trace(go.Scatter(x=x + [x[-1] + timedelta(hours=1)], y=np.append(mx, mx[-1]),
                             mode='lines', line=dict(width=0, shape='hv'),
                             hoverinfo='skip', showlegend=False, legendgroup='band'))
    fig.add_trace(go.Scatter(x=x + [x[-1] + timedelta(hours=1)], y=np.append(mn, mn[-1]),
                             mode='lines', line=dict(width=0, shape='hv'),
                             fill='tonexty', fillcolor='rgba(28,28,28,0.10)',
                             name='节点电价区间（min–max）', legendgroup='band',
                             hoverinfo='skip'))
    _add_step(fig, x, mean, '平均节点电价', CHARCOAL, width=2.4, size=7,
              hover=('平均节点电价：%{y:.4f} 元/kWh'
                     '（区间 %{customdata[0]:.4f}–%{customdata[1]:.4f}，价差 %{customdata[2]:.4f}）'),
              customdata=np.column_stack([mn, mx, spread]))
    runs = _runs(np.where(spread > 1e-6)[0])
    _shade(fig, runs, _at)
    pk = int(np.nanargmax(mean))
    _note(fig, x[pk], mean[pk], '峰值 %.4f 元/kWh · %02d:00' % (mean[pk], pk), ax=0, ay=-36)
    if runs:
        j = int(np.argmax(spread))
        _note(fig, x[j], mx[j], '最大节点价差 %.4f' % spread[j], color=WARN, ax=60, ay=-20)
    _layout(fig, 400, title='日前节点电价（阴影 = 网络阻塞时段）')
    _time_axis(fig, hours=24, major_h=2)
    fig.update_xaxes(title_text='日前时段（小时起点；每小时内电价恒定）')
    fig.update_yaxes(title_text='节点电价（元/kWh）', range=_pad(np.concatenate([mn, mx]), 0.16, 0.01))
    return fig


def _p_lmp_compare(compare):
    items = list(enumerate(compare.items()))
    items.sort(key=lambda kv: -float(np.nanmean(np.asarray(kv[1][1], dtype=float).mean(axis=1))))
    fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.10,
                        row_heights=[0.42, 0.29, 0.29])
    all_mean, all_zoom, peak = [], [], (0.0, '', -1)
    Tn = 24
    for k, (name, series) in items:
        arr = np.asarray(series, dtype=float)
        Tn = arr.shape[0]
        x = _hx(Tn)
        mean = np.nanmean(arr, axis=1)
        mn, mx = np.nanmin(arr, axis=1), np.nanmax(arr, axis=1)
        spread = mx - mn
        color = SCN_PALETTE[k % len(SCN_PALETTE)]
        dash = SCN_DASH[k % len(SCN_DASH)]
        symbol = ['circle', 'square', 'triangle-up', 'diamond', 'triangle-down'][k % 5]
        all_mean.append(mean)
        _add_step(fig, x, mean, name, color, row=1, dash=dash, symbol=symbol,
                  hover='%{fullData.name}：%{y:.4f} 元/kWh（%{customdata[0]:.4f}–%{customdata[1]:.4f}）',
                  customdata=np.column_stack([mn, mx]))
        _add_step(fig, x, spread, name, color, row=2, dash=dash, symbol=symbol,
                  legend=False, hover='%{fullData.name}：价差 %{y:.4f} 元/kWh')
        zoom = np.where(spread < 1e-6, mean, np.nan)
        all_zoom.append(zoom)
        _add_step(fig, x, zoom, name, color, row=3, dash=dash, symbol=symbol,
                  legend=False, hover='%{fullData.name}：%{y:.4f} 元/kWh', width=1.8, size=5)
        j = int(np.nanargmax(spread))
        if spread[j] > peak[0]:
            peak = (float(spread[j]), name, j)
    if peak[2] >= 0 and peak[0] > 1e-6:
        _note(fig, _at(peak[2]), peak[0],
              '最大价差 %.4f · %s · %02d:00' % (peak), color=WARN, row=2, ax=60, ay=-26)
    _layout(fig, 800, title='五场景节点电价对比', legend_y=1.04)
    fig.update_layout(margin=dict(l=72, r=38, t=96, b=64))
    _time_axis(fig, hours=Tn, major_h=2)
    fig.update_xaxes(title_text='日前时段（小时起点；每小时内电价恒定）', row=3, col=1)
    fig.update_yaxes(title_text='元/kWh', range=_pad(np.concatenate(all_mean), 0.14, 0.01),
                     row=1, col=1)
    smax = max(peak[0], 0.01)
    fig.update_yaxes(title_text='元/kWh', range=[-smax * 0.05, smax * 1.38], row=2, col=1)
    zoom_all = np.concatenate(all_zoom)
    fig.update_yaxes(title_text='元/kWh', range=_pad(zoom_all, 0.25, 0.0006), row=3, col=1)
    _panel_title(fig, '各场景平均节点电价', 'y domain')
    _panel_title(fig, '同时段节点价差 max–min（直接量化网络约束强度）', 'y2 domain')
    _panel_title(fig, '放大：非阻塞时段的碳价传导（纵轴已放大，非零起点）', 'y3 domain')
    return fig


# ═══════════════════════════════════════════════ 3. 日内 96 步电压
def p_voltage(v_series, leaf=None):
    """日内电压带：全网 min/max + 末端 bus18 + 限值 + 越限阴影 + 碳窗口。"""
    v = np.asarray(v_series, dtype=float)
    if v.ndim != 2 or v.shape[1] < 2 or not v.size:
        return _empty('暂无电压数据')
    lo, hi = v[:, 0], v[:, 1]
    n = len(lo)
    x = _sx(n)
    vmin, vmax = float(_CTX['vmin']), float(_CTX['vmax'])
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=x, y=hi, mode='lines', name='全网最高电压', line=dict(color=ACCENT, width=1.6),
        customdata=vmax - hi,
        hovertemplate='全网最高电压：%{y:.4f} p.u.（距上限 %{customdata:.4f}）<extra></extra>'))
    fig.add_trace(go.Scatter(
        x=x, y=lo, mode='lines', name='全网最低电压', line=dict(color=WARN, width=2.2),
        fill='tonexty', fillcolor='rgba(180,85,63,0.09)', customdata=lo - vmin,
        hovertemplate='全网最低电压：%{y:.4f} p.u.（距下限 %{customdata:+.4f}）<extra></extra>'))
    if leaf is not None and len(leaf):
        leaf = np.asarray(leaf, dtype=float)
        fig.add_trace(go.Scatter(
            x=x[:len(leaf)], y=leaf, mode='lines', name='末端节点 bus18',
            line=dict(color=GOOD, width=2), customdata=leaf - vmin,
            hovertemplate='末端节点 bus18：%{y:.4f} p.u.（距下限 %{customdata:+.4f}）<extra></extra>'))
    fig.add_hline(y=vmin, line=dict(color=WARN, width=1.2, dash='dash'),
                  annotation_text='下限 %.2f' % vmin, annotation_position='bottom right',
                  annotation_font=dict(size=11, color=WARN))
    fig.add_hline(y=vmax, line=dict(color=ACCENT, width=1.2, dash='dash'),
                  annotation_text='上限 %.2f' % vmax, annotation_position='top right',
                  annotation_font=dict(size=11, color=ACCENT))
    viol = np.where((lo < vmin) | (hi > vmax))[0]
    _shade(fig, _runs(viol), lambda k: _T0 + timedelta(minutes=15 * k), color=WARN, alpha=0.16)
    _windows(fig, n)
    if np.isfinite(lo).any():
        j = int(np.nanargmin(lo))
        _note(fig, x[j], lo[j], '最低 %.4f p.u. · %s' % (lo[j], _hhmm(j)), color=WARN,
              ax=34, ay=34)
    vals = [lo, hi, np.array([vmin, vmax])]
    if leaf is not None and len(leaf):
        vals.append(np.asarray(leaf, dtype=float))
    title = '日内电压轨迹（%d 步 × 15 min）· 越限 %d 步' % (n, len(viol))
    _layout(fig, 440, title=title)
    _time_axis(fig, hours=n / 4.0, major_h=2, minor_min=30)
    fig.update_xaxes(title_text='日内时刻（15 min/步）')
    fig.update_yaxes(title_text='电压 (p.u.)', range=_pad(np.concatenate(vals), 0.10, 0.004))
    return fig


# ═══════════════════════════════════════════════ 4. 碳价与成交
def p_carbon(prices, trades=None):
    """碳市场双面板：上 = 96 步价格轨迹 + 三窗口成交价；下 = 分窗口买卖成交量。"""
    prices = np.asarray(prices, dtype=float)
    windows = [int(w) for w in _CTX['windows']]
    n = len(prices)
    if not n:
        return _empty('暂无碳价数据')
    nw = len(windows)
    wp = np.array([prices[w] if w < n else np.nan for w in windows])
    buy, sell, cash = np.zeros(nw), np.zeros(nw), np.zeros(nw)
    detail = [[] for _ in range(nw)]
    for rec in trades or []:
        hit = [j for j, w in enumerate(windows) if w == int(rec['t'])]
        if not hit:
            continue
        j = hit[0]
        b, s, c = float(rec.get('buy', 0.0)), float(rec.get('sell', 0.0)), float(rec.get('cash', 0.0))
        buy[j] += b
        sell[j] += s
        cash[j] += c
        detail[j].append('VPP%s：买 %.3f / 卖 %.3f t · 现金 %+.1f 元'
                         % (rec.get('vpp', '?'), b, s, c))
    fig = make_subplots(rows=2, cols=1, shared_xaxes=False, vertical_spacing=0.2,
                        row_heights=[0.56, 0.44])
    # 上：完整 96 步价格轨迹（窗口之间保持不变）
    xs = _sx(n)
    fig.add_trace(go.Scatter(
        x=xs + [xs[-1] + timedelta(minutes=15)], y=np.append(prices, prices[-1]),
        mode='lines', name='日内价格轨迹（96 步）', line=dict(color=MUTED, width=1.6, shape='hv'),
        hoverinfo='skip'), row=1, col=1)
    fig.add_trace(go.Scatter(
        x=xs, y=prices, mode='markers', name='日内价格轨迹（96 步）', showlegend=False,
        marker=dict(size=4, color=MUTED, opacity=0.0),
        hovertemplate='时刻 %{x|%H:%M}<br>碳价：%{y:.3f} 元/t<extra></extra>'), row=1, col=1)
    labels, wx = [], []
    for i, w in enumerate(windows):
        wx.append(_T0 + timedelta(minutes=15 * w))
        if np.isfinite(wp[i]):
            d = ''
            if i > 0 and np.isfinite(wp[i - 1]):
                dd = wp[i] - wp[i - 1]
                d = '（%+.2f）' % dd if abs(dd) > 1e-9 else '（持平）'
            labels.append('%.3f%s' % (wp[i], d))
        else:
            labels.append('尚未到达')
    fig.add_trace(go.Scatter(
        x=wx, y=wp, mode='lines+markers+text', name='窗口成交价', text=labels,
        textposition='top center', textfont=dict(size=11, color=GOOD),
        line=dict(color=GOOD, width=2, dash='dash'),
        marker=dict(size=11, color=GOOD, line=dict(color=CREAM, width=2)),
        customdata=np.column_stack([buy, sell]),
        hovertemplate=('窗口 %{x|%H:%M}<br>成交价：%{y:.3f} 元/t<br>'
                       '成交 买 %{customdata[0]:.3f} / 卖 %{customdata[1]:.3f} tCO₂<extra></extra>')),
        row=1, col=1)
    fin = np.concatenate([prices[np.isfinite(prices)], wp[np.isfinite(wp)]])
    if fin.size:
        lo_p, hi_p = float(fin.min()), float(fin.max())
        span = max(hi_p - lo_p, 1.0)
        fig.update_yaxes(range=[max(0.0, lo_p - span * 0.55), hi_p + span * 0.85],
                         row=1, col=1)
    # 下：分窗口买卖量
    cats = ['%02d:00' % (w // 4) for w in windows]
    cd = [['<br>'.join(detail[j]) if detail[j] else '（无成交明细）', float(cash[j])]
          for j in range(nw)]
    fig.add_trace(go.Bar(
        x=cats, y=buy, name='买入成交量', marker_color=WARN, width=0.3, offset=-0.33,
        text=['%.3f' % v if v > 1e-12 else '' for v in buy], textposition='outside',
        customdata=cd,
        hovertemplate=('<b>买入 %{y:.4f} tCO₂</b><br>净现金流 %{customdata[1]:+.1f} 元'
                       '<br>%{customdata[0]}<extra></extra>')), row=2, col=1)
    fig.add_trace(go.Bar(
        x=cats, y=sell, name='卖出成交量', marker_color=ACCENT, width=0.3, offset=0.03,
        text=['%.3f' % v if v > 1e-12 else '' for v in sell], textposition='outside',
        customdata=cd,
        hovertemplate=('<b>卖出 %{y:.4f} tCO₂</b><br>净现金流 %{customdata[1]:+.1f} 元'
                       '<br>%{customdata[0]}<extra></extra>')), row=2, col=1)
    mv = float(max(buy.max(), sell.max())) if nw else 0.0
    if mv > 1e-12:
        fig.update_yaxes(range=[0, mv * 1.35], row=2, col=1)
    else:
        fig.add_annotation(text='本日无成交', x=0.5, y=0.5, xref='x2 domain', yref='y2 domain',
                           showarrow=False, font=dict(size=13, color=MUTED))
    _layout(fig, 640, title='碳价轨迹与三个交易窗口', hover='closest', legend_y=1.05)
    _time_axis(fig, hours=24, major_h=2, minor_min=60, row=1, col=1)
    fig.update_xaxes(title_text='日内时刻', row=1, col=1)
    fig.update_xaxes(title_text='碳交易窗口', type='category', row=2, col=1)
    fig.update_yaxes(title_text='碳价 (元/t)', row=1, col=1)
    fig.update_yaxes(title_text='成交量 (tCO₂)', row=2, col=1)
    fig.update_layout(barmode='overlay')
    for w in windows:
        if w < n:
            x = _T0 + timedelta(minutes=15 * w)
            fig.add_shape(type='line', xref='x', yref='y domain', x0=x, x1=x, y0=0, y1=1,
                          line=dict(color=MUTED, width=1, dash='dot'), opacity=0.5)
    _panel_title(fig, '价格轨迹（窗口之间价格保持不变）', 'y domain')
    _panel_title(fig, '分窗口买卖成交量（悬停看各 VPP 明细与现金流）', 'y2 domain')
    return fig


# ═══════════════════════════════════════════════ 5. 累计 / 逐步净收益
def p_profit(profits):
    """累计净收益与逐步净收益；逐步柱严格等于累计值差分。"""
    vals = np.asarray(profits, dtype=float)
    if not vals.size:
        vals = np.zeros(1)
    n = len(vals)
    x = _sx(n)
    steps = np.diff(np.concatenate([[0.0], vals]))
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.1,
                        row_heights=[0.55, 0.45])
    fig.add_trace(go.Scatter(
        x=x, y=vals, mode='lines', name='累计净收益', line=dict(color=ACCENT, width=2.6),
        fill='tozeroy', fillcolor='rgba(168,116,63,0.10)', customdata=steps,
        hovertemplate=('累计净收益：%{y:,.1f} 元（本步 %{customdata:+,.1f} 元）'
                       '<extra></extra>')), row=1, col=1)
    fig.add_trace(go.Bar(
        x=x, y=steps, name='本步净收益', width=0.82 * 15 * 60 * 1000,
        marker_color=[GOOD if v >= 0 else WARN for v in steps], opacity=0.88,
        hovertemplate='本步净收益：%{y:+,.1f} 元<extra></extra>'), row=2, col=1)
    fig.add_hline(y=0, line=dict(color=MUTED, width=1), row=1, col=1)
    fig.add_hline(y=0, line=dict(color=MUTED, width=1), row=2, col=1)
    _note(fig, x[-1], vals[-1], '期末 %.1f 元' % vals[-1], row=1, ax=-50, ay=-30)
    if n > 2:
        j = int(np.argmin(vals))
        if vals[j] < 0:
            _note(fig, x[j], vals[j], '最低 %.1f 元 · %s' % (vals[j], _hhmm(j)), color=WARN,
                  row=1, ax=40, ay=30)
    if n >= 2 and steps[-1] < 0 and abs(steps[-1]) > 0.5 * float(np.max(np.abs(steps[:-1]))):
        _note(fig, x[-1], steps[-1], '日末碳缺额结算 %.0f 元' % steps[-1], color=WARN,
              row=2, ax=-70, ay=-6)
    _windows(fig, n)
    _layout(fig, 600, title='累计净收益与逐步净收益（柱 = 累计曲线的逐步差分）')
    _time_axis(fig, hours=n / 4.0, major_h=2, minor_min=30)
    fig.update_xaxes(title_text='日内时刻（15 min/步）', row=2, col=1)
    fig.update_yaxes(title_text='累计 (元)', range=_pad(np.concatenate([vals, [0.0]]), 0.14, 1.0),
                     row=1, col=1)
    fig.update_yaxes(title_text='本步 (元)', range=_pad(np.concatenate([steps, [0.0]]), 0.18, 1.0),
                     row=2, col=1)
    return fig


# ═══════════════════════════════════════════════ 6. 基态电压（33 节点）
def p_base_voltage(voltage):
    """基态电压按节点画柱状图；悬停给出距上下限的裕度与 VPP 归属。"""
    v = np.asarray(voltage, dtype=float)
    nodes = np.arange(1, len(v) + 1)
    vmin, vmax = float(_CTX['vmin']), float(_CTX['vmax'])
    is_vpp = np.array([int(b) in set(int(k) for k in _CTX['vpp_nodes']) for b in nodes])
    # customdata 含字符串与数值，必须用 object 数组，否则 numpy 会把数值也转成字符串
    cd = np.empty((len(v), 3), dtype=object)
    for i, b in enumerate(nodes):
        tag = _vpp_tag(int(b))
        cd[i] = [(' · ' + tag) if tag else '', float(v[i] - vmin), float(vmax - v[i])]
    hover = ('<b>bus%{x}%{customdata[0]}</b><br>电压 %{y:.4f} p.u.'
             '<br>距下限 %{customdata[1]:+.4f} · 距上限 %{customdata[2]:+.4f}<extra></extra>')
    fig = go.Figure()
    fig.add_trace(go.Bar(x=nodes[~is_vpp], y=v[~is_vpp], name='普通节点', width=0.72,
                         marker_color=CHARCOAL, opacity=0.88, customdata=cd[~is_vpp],
                         hovertemplate=hover))
    fig.add_trace(go.Bar(x=nodes[is_vpp], y=v[is_vpp], name='VPP 接入节点', width=0.72,
                         marker_color=ACCENT, opacity=0.95, customdata=cd[is_vpp],
                         hovertemplate=hover,
                         text=['%.4f' % t for t in v[is_vpp]], textposition='outside',
                         textfont=dict(size=10, color=CHARCOAL)))
    fig.add_hline(y=vmin, line=dict(color=WARN, width=1.2, dash='dash'),
                  annotation_text='下限 %.2f' % vmin, annotation_position='bottom left',
                  annotation_font=dict(size=11, color=WARN))
    fig.add_hline(y=vmax, line=dict(color=ACCENT, width=1.2, dash='dash'),
                  annotation_text='上限 %.2f' % vmax, annotation_position='top left',
                  annotation_font=dict(size=11, color=ACCENT))
    jm = int(np.argmin(v))
    _note(fig, int(nodes[jm]), v[jm], '最低 %.4f p.u. @ bus%d' % (v[jm], jm + 1), color=WARN,
          ax=0, ay=-44)
    _layout(fig, 400, title='基态电压（v_root 抬升后；橙色 = VPP 接入节点）', hover='closest')
    fig.update_layout(barmode='overlay')
    fig.update_xaxes(title_text='节点编号', tickmode='linear', tick0=1, dtick=1,
                     tickfont=dict(size=10, color=MUTED), showspikes=False)
    fig.update_yaxes(title_text='电压 (p.u.)',
                     range=_pad(np.concatenate([v, [vmin, vmax]]), 0.10, 0.004))
    return fig


# ═══════════════════════════════════════════════ 7. 33 节点 × 时间 电价热力图
def p_lmp_nodes(lmp_matrix, title_note=''):
    """时间×节点热力图：悬停读出任一时段、任一节点的电价与相对本时段最低价的加价。"""
    arr = np.asarray(lmp_matrix, dtype=float)
    if arr.ndim != 2 or not arr.size:
        return _empty('暂无节点电价数据')
    T, n = arr.shape
    finite = arr[np.isfinite(arr)]
    lo = float(finite.min()) if finite.size else 0.0
    hi = float(finite.max()) if finite.size else 1.0
    if hi - lo < 1e-6:
        hi = lo + 0.001
    row_min = np.nanmin(arr, axis=1)
    text = []
    for j in range(n):
        line = []
        for t in range(T):
            val = arr[t, j]
            if not np.isfinite(val):
                line.append('无数据')
                continue
            tag = _vpp_tag(j + 1)
            extra = val - row_min[t]
            line.append('时段 %02d:00–%02d:00<br>bus%d%s<br>电价 <b>%.4f</b> 元/kWh<br>%s'
                        % (t, t + 1, j + 1, (' · ' + tag) if tag else '', val,
                           ('较本时段最低价 +%.4f（阻塞加价）' % extra) if extra > 1e-6
                           else '与本时段最低价持平'))
        text.append(line)
    ticktext = []
    for j in range(n):
        tag = _vpp_tag(j + 1)
        ticktext.append('bus%d·%s' % (j + 1, tag) if tag else 'bus%d' % (j + 1))
    fig = go.Figure(go.Heatmap(
        z=arr.T, x=np.arange(T) + 0.5, y=np.arange(1, n + 1), text=text,
        hovertemplate='%{text}<extra></extra>', zmin=lo, zmax=hi, xgap=1, ygap=1,
        colorscale='YlOrRd',
        colorbar=dict(title=dict(text='元/kWh', side='top', font=dict(size=11, color=MUTED)),
                      thickness=14, len=0.90, x=1.02, outlinewidth=0,
                      tickfont=dict(size=11, color=MUTED))))
    fig.add_hline(y=1.5, line=dict(color=CHARCOAL, width=1, dash='dot'), opacity=0.5)
    _layout(fig, 640, title=title_note or '节点电价热力图（悬停读出任意时段 × 节点）', hover='closest')
    fig.update_layout(margin=dict(l=118, r=76, t=78, b=64))
    fig.update_xaxes(title_text='日前时段（小时）', title_standoff=10, automargin=True,
                     range=[0, T], tickmode='array',
                     tickvals=list(range(0, T + 1, 2)),
                     ticktext=['%02d:00' % t for t in range(0, T + 1, 2)], showspikes=False)
    fig.update_yaxes(title_text='节点（虚线下为根节点 bus1）', title_standoff=14, automargin=True,
                     range=[0.5, n + 0.5],
                     tickmode='array', tickvals=list(range(1, n + 1)), ticktext=ticktext,
                     tickfont=dict(size=10, color=MUTED))
    return fig


# ═══════════════════════════════════════════════ 8. 电压-电价双轴
def p_voltage_price(v_curve, lmp_matrix):
    """电压与电价双轴图：让「电压压到下限 → 电价跳升」的因果一眼可见。"""
    v = np.asarray(v_curve, dtype=float)
    lmp = np.asarray(lmp_matrix, dtype=float)
    T = len(v)
    x = _hx(T)
    vmin = float(_CTX['vmin'])
    mean = lmp.mean(axis=1)
    mn, mx = lmp.min(axis=1), lmp.max(axis=1)
    spread = mx - mn
    fig = make_subplots(specs=[[{'secondary_y': True}]])
    fig.add_trace(go.Scatter(
        x=x, y=v, mode='lines+markers', name='全网最低电压',
        line=dict(color=WARN, width=2.4), marker=dict(size=6, line=dict(color=CREAM, width=1)),
        customdata=v - vmin,
        hovertemplate='全网最低电压：%{y:.4f} p.u.（距下限 %{customdata:+.4f}）<extra></extra>'),
        row=1, col=1, secondary_y=False)
    fig.add_hline(y=vmin, line=dict(color=WARN, width=1.2, dash='dash'),
                  annotation_text='电压下限 %.2f' % vmin, annotation_position='bottom right',
                  annotation_font=dict(size=11, color=WARN))
    _add_step(fig, x, mean, '平均节点电价', CHARCOAL, row=1, col=1, secondary_y=True,
              width=2.4, size=7,
              hover='平均节点电价：%{y:.4f} 元/kWh（节点区间 %{customdata[0]:.4f}–%{customdata[1]:.4f}）',
              customdata=np.column_stack([mn, mx]))
    _shade(fig, _runs(np.where(spread > 1e-5)[0]), _at)
    jv = int(np.nanargmin(v))
    _note(fig, x[jv], v[jv], '最低 %.4f p.u. · %02d:00' % (v[jv], jv), color=WARN, ax=40, ay=34)
    pk = int(np.argmax(mean))
    fig.add_annotation(x=x[pk], y=mean[pk], yref='y2', text='峰值 %.4f 元/kWh · %02d:00' % (mean[pk], pk),
                       showarrow=True, arrowhead=2, arrowcolor=CHARCOAL, ax=0, ay=-34,
                       font=dict(size=11, color=CHARCOAL), bgcolor=OFFWHITE, bordercolor=LINE,
                       borderpad=3)
    _layout(fig, 430, title='电压压线 → 电价抬升（阴影 = 网络阻塞时段）')
    fig.update_layout(margin=dict(l=72, r=76, t=92, b=62))
    _time_axis(fig, hours=24, major_h=2)
    fig.update_xaxes(title_text='日前时段（小时起点）')
    fig.update_yaxes(title_text='电压 (p.u.)', title_font=dict(color=WARN),
                     tickfont=dict(color=WARN), range=_pad(np.concatenate([v, [vmin]]), 0.14, 0.004),
                     secondary_y=False)
    fig.update_yaxes(title_text='电价 (元/kWh)', title_font=dict(color=CHARCOAL),
                     range=_pad(mean, 0.34, 0.008), showgrid=False, secondary_y=True)
    return fig


# ═══════════════════════════════════════════════ 9. 日前汇总（各场景）
def p_da_summary(rows):
    """日前汇总：均价与节点价差分面板，避免同一纵轴压扁小数值。"""
    scn_cn = _CTX['scn_cn']
    order = list(scn_cn)
    selected = [r for r in rows
                if r.get('method', r.get('方法')) == 'mean_robust'
                and float(r.get('relax_total', r.get('松弛总量', 0.0)) or 0.0) <= 1e-5
                and int(r.get('n_periods_solved', r.get('时段数', 24)) or 0) == 24]
    if not selected:
        return _empty('没有满足“24 时段完整且零松弛”的日前结果')
    selected.sort(key=lambda r: order.index(r.get('scenario', r.get('场景')))
                  if r.get('scenario', r.get('场景')) in order else 99)
    names = [scn_cn.get(r.get('scenario', r.get('场景')), str(r.get('scenario', r.get('场景'))))
             for r in selected]
    means = np.array([float(r.get('lmp_mean', r.get('LMP均值'))) for r in selected])
    spreads = np.array([float(r.get('lmp_spread_max', r.get('最大价差'))) for r in selected])
    c_ref = float(_CTX['c_ref'])
    fig = make_subplots(rows=1, cols=2, horizontal_spacing=0.12,
                        subplot_titles=('平均电价（纵轴已放大，非零起点）', '网络约束造成的空间价差'))
    sx, sy = [], []
    for nm, m in zip(names, means):
        sx += [nm, nm, None]
        sy += [c_ref, m, None]
    fig.add_trace(go.Scatter(x=sx, y=sy, mode='lines', line=dict(color=MUTED, width=2),
                             opacity=0.5, hoverinfo='skip', showlegend=False), row=1, col=1)
    fig.add_trace(go.Scatter(
        x=names, y=means, mode='markers+text', name='场景平均电价',
        marker=dict(size=13, color=CHARCOAL), text=['%.4f' % m for m in means],
        textposition='top center', customdata=means - c_ref,
        hovertemplate=('<b>%{x}</b><br>平均电价 %{y:.4f} 元/kWh'
                       '<br>较含碳边际成本 %{customdata:+.4f}<extra></extra>')), row=1, col=1)
    fig.add_hline(y=c_ref, line=dict(color=MUTED, width=1.2, dash='dot'), row=1, col=1,
                  annotation_text='含碳边际成本 %.4f' % c_ref, annotation_position='bottom right',
                  annotation_font=dict(size=11, color=MUTED))
    fig.add_trace(go.Bar(
        x=names, y=spreads, name='最大节点价差', marker_color=ACCENT, opacity=0.9, width=0.55,
        text=['%.4f' % s for s in spreads], textposition='outside',
        hovertemplate='<b>%{x}</b><br>最大节点价差 %{y:.4f} 元/kWh<extra></extra>'), row=1, col=2)
    n_block = int(np.sum(spreads > 1e-6))
    fig.add_annotation(text='%d/%d 个场景出现阻塞价差' % (n_block, len(spreads)),
                       x=1, y=1.0, xref='x2 domain', yref='y2 domain', xanchor='right',
                       yanchor='top', showarrow=False, font=dict(size=11, color=MUTED))
    _layout(fig, 400, hover='closest')
    fig.update_layout(showlegend=False, margin=dict(l=72, r=32, t=74, b=62))
    fig.update_annotations(font=dict(size=12, color=CHARCOAL))
    fig.update_xaxes(showspikes=False)
    fig.update_yaxes(title_text='元/kWh', range=_pad(np.append(means, c_ref), 0.4, 0.002),
                     row=1, col=1)
    s_top = float(max(list(spreads) + [0.01]))
    fig.update_yaxes(title_text='元/kWh', range=[-s_top * 0.12, s_top * 1.3], row=1, col=2)
    return fig


# ═══════════════════════════════════════════════ 10. 蒙特卡洛方法对比
def p_method_costs(rows):
    """蒙特卡洛成本对比：上 = 随机日均值±标准差；下 = CVaR95 尾部风险。"""
    method_order = ['确定性', '传统鲁棒', '均值鲁棒']
    methods = [m for m in method_order if any(r['method_cn'] == m for r in rows)]
    if not methods:
        return _empty('暂无蒙特卡洛数据')
    colors = {'确定性': CHARCOAL, '传统鲁棒': ACCENT, '均值鲁棒': GOOD}
    scn_cn = _CTX['scn_cn']
    scenarios = [s for s in scn_cn.values() if any(r['scenario_cn'] == s for r in rows)]
    n_mc = int(rows[0].get('n', 10)) if rows else 10

    def pick(scn, m):
        return next((r for r in rows if r['scenario_cn'] == scn and r['method_cn'] == m), None)

    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.14,
                        row_heights=[0.56, 0.44])
    all_top, all_cvar = [], []
    for m in methods:
        means, stds, worst, cvar, nn, delta = [], [], [], [], [], []
        for s in scenarios:
            r, base = pick(s, m), pick(s, '确定性')
            m_val = float(r['mean']) if r else np.nan
            s_val = float(r['std']) if r else 0.0
            c_val = float(r.get('cvar95', np.nan)) if r else np.nan
            means.append(m_val)
            stds.append(s_val)
            worst.append(float(r['worst']) if r else np.nan)
            cvar.append(c_val)
            nn.append(int(r.get('n', n_mc)) if r else 0)
            if np.isfinite(m_val):
                all_top.append(m_val + (s_val if np.isfinite(s_val) else 0.0))
            if np.isfinite(c_val):
                all_cvar.append(c_val)
            if r and base and abs(float(base['mean'])) > 1e-9:
                delta.append((float(r['mean']) - float(base['mean'])) / abs(float(base['mean'])) * 100)
            else:
                delta.append(np.nan)
        cd = np.column_stack([stds, worst, cvar, nn, delta])
        fig.add_trace(go.Bar(
            x=scenarios, y=means, name=m, legendgroup=m, marker_color=colors[m], opacity=0.9,
            error_y=dict(type='data', array=stds, color=MUTED, thickness=1.3, width=4),
            text=['%.0f' % v if np.isfinite(v) else '' for v in means], textposition='outside',
            textfont=dict(size=10), customdata=cd,
            hovertemplate=('<b>%{x} · ' + m + '</b><br>平均成本 %{y:,.0f} 元'
                           '<br>标准差 %{customdata[0]:,.0f} · 最差日 %{customdata[1]:,.0f}'
                           '<br>CVaR95 %{customdata[2]:,.0f}（样本 %{customdata[3]} 日）'
                           '<br>较确定性 %{customdata[4]:+.1f}%<extra></extra>')),
            row=1, col=1)
        fig.add_trace(go.Bar(
            x=scenarios, y=cvar, name=m, legendgroup=m, showlegend=False,
            marker=dict(color=colors[m], opacity=0.75,
                        pattern=dict(shape='/', fgcolor='rgba(255,255,255,0.65)',
                                     bgcolor=colors[m], size=6, solidity=0.35)),
            text=['%.0f' % v if np.isfinite(v) else '' for v in cvar], textposition='outside',
            textfont=dict(size=10),
            hovertemplate=('<b>%{x} · ' + m + '</b><br>CVaR95 %{y:,.0f} 元<extra></extra>')),
            row=2, col=1)
    _layout(fig, 640, title='方法对比 · %d 日蒙特卡洛' % n_mc, hover='closest', legend_y=1.05)
    fig.update_layout(barmode='group', bargap=0.22, bargroupgap=0.06)
    fig.update_xaxes(showspikes=False)
    fig.update_xaxes(title_text='场景', row=2, col=1)
    max_top = max(all_top) if all_top else 0.0
    max_cvar = max(all_cvar) if all_cvar else 0.0
    if max_top > 0:
        fig.update_yaxes(title_text='平均结算成本 (元)', range=[0, max_top * 1.24], row=1, col=1)
    else:
        fig.update_yaxes(title_text='平均结算成本 (元)', rangemode='tozero', row=1, col=1)
    if max_cvar > 0:
        fig.update_yaxes(title_text='CVaR95 (元)', range=[0, max_cvar * 1.24], row=2, col=1)
    else:
        fig.update_yaxes(title_text='CVaR95 (元)', rangemode='tozero', row=2, col=1)
    _panel_title(fig, '随机日平均成本（柱 = 均值，误差线 = 标准差）', 'y domain')
    _panel_title(fig, '尾部风险：最差 5%% 日的平均成本（%d 日样本即最差 1 日）' % n_mc, 'y2 domain')
    return fig


# ═══════════════════════════════════════════════ 11. 机制消融
def p_ablation_summary(rows):
    """机制消融双面板：左 = 忽略网络约束的物理过载；右 = 关闭碳市场的碳缺额恶化。"""
    scn_cn = _CTX['scn_cn']
    scenarios = [s for s in scn_cn.values() if any(r.get('scenario_cn') == s for r in rows)]
    if not scenarios:
        return _empty('暂无消融对比数据')

    def pick(scn, mode, key):
        m = next((r for r in rows if r.get('scenario_cn') == scn and r.get('mode') == mode), None)
        return float(m[key]) if m is not None and m.get(key) is not None else 0.0

    ov_full = [pick(s, 'full', 'da_physical_overload_hours') for s in scenarios]
    ov_net = [pick(s, 'no_network', 'da_physical_overload_hours') for s in scenarios]
    sf_full = [pick(s, 'full', 'id_carbon_shortfall_t') for s in scenarios]
    sf_car = [pick(s, 'no_carbon', 'id_carbon_shortfall_t') for s in scenarios]
    fig = make_subplots(rows=1, cols=2, horizontal_spacing=0.1,
                        subplot_titles=('网络约束消融：忽略容量引发的过载风险',
                                        '电碳耦合消融：关闭碳市场后的履约恶化'))
    fig.add_trace(go.Bar(x=scenarios, y=ov_full, name='完整框架', legendgroup='full',
                         marker_color=GOOD, opacity=0.9, text=['%.0f' % v for v in ov_full],
                         textposition='outside',
                         hovertemplate='<b>%{x}</b><br>完整框架 物理过载 %{y:.0f} h<extra></extra>'),
                  row=1, col=1)
    fig.add_trace(go.Bar(x=scenarios, y=ov_net, name='无网络约束（铜板）', marker_color=WARN,
                         opacity=0.9, text=['%.0f' % v for v in ov_net], textposition='outside',
                         hovertemplate='<b>%{x}</b><br>无网络约束 物理过载 %{y:.0f} h<extra></extra>'),
                  row=1, col=1)
    fig.add_trace(go.Bar(x=scenarios, y=sf_full, name='完整框架', legendgroup='full',
                         showlegend=False, marker_color=CHARCOAL, opacity=0.85,
                         text=['%.2f' % v for v in sf_full], textposition='outside',
                         hovertemplate='<b>%{x}</b><br>完整框架 碳缺额 %{y:.3f} t<extra></extra>'),
                  row=1, col=2)
    worse = [(b - a) / a * 100 if a > 1e-9 else np.nan for a, b in zip(sf_full, sf_car)]
    fig.add_trace(go.Bar(x=scenarios, y=sf_car, name='无碳耦合', marker_color=ACCENT, opacity=0.9,
                         text=['%.2f' % v for v in sf_car], textposition='outside', customdata=worse,
                         hovertemplate=('<b>%{x}</b><br>无碳耦合 碳缺额 %{y:.3f} t'
                                        '<br>较完整框架 %{customdata:+.1f}%<extra></extra>')),
                  row=1, col=2)
    # legend_y=1.15 把水平图例抬到 subplot 标题之上，否则两者在顶部重叠。
    _layout(fig, 420, hover='closest', legend_y=1.15)
    fig.update_layout(barmode='group', bargap=0.25,
                      margin=dict(l=72, r=32, t=122, b=62))
    fig.update_annotations(font=dict(size=12, color=CHARCOAL))
    fig.update_xaxes(showspikes=False)
    fig.update_yaxes(title_text='物理过载时段 (h)', range=[0, max(ov_net + [2.0]) * 1.3],
                     row=1, col=1)
    fig.update_yaxes(title_text='日末碳缺额 (tCO₂)', range=[0, max(sf_car + [1.0]) * 1.3],
                     row=1, col=2)
    return fig


# ═══════════════════════════════════════════════ 12. 附录 E 敏感性
def p_sensitivity(rows):
    """附录 E 五组敏感性：每组一个小图，悬停同时给出主指标与辅助指标。"""
    groups = []
    for r in rows:
        if r['group'] not in groups:
            groups.append(r['group'])
    if not groups:
        return _empty('暂无敏感性数据')
    ncol = 3
    nrow = (len(groups) + ncol - 1) // ncol
    fig = make_subplots(rows=nrow, cols=ncol, subplot_titles=groups,
                        vertical_spacing=0.2 if nrow > 1 else 0.1, horizontal_spacing=0.09)
    palette = ['#8c877c', ACCENT, WARN]
    for gi, g in enumerate(groups):
        sub = [r for r in rows if r['group'] == g]
        rr, cc = gi // ncol + 1, gi % ncol + 1
        ys = [float(r['primary_metric']) for r in sub]
        cd = [[r['secondary_metric_name'], r['secondary_metric'], r['scenario']] for r in sub]
        fig.add_trace(go.Bar(
            x=[r['level'] for r in sub], y=ys, name=g, showlegend=False,
            marker_color=[palette[i % 3] for i in range(len(sub))], opacity=0.92,
            text=[('%d' % v) if abs(v - round(v)) < 1e-6 and abs(v) >= 1 else '%.2f' % v for v in ys],
            textposition='outside', customdata=cd,
            hovertemplate=('<b>' + g + ' · %{x}</b><br>' + sub[0]['primary_metric_name']
                           + ' <b>%{y}</b><br>%{customdata[0]} %{customdata[1]}'
                           '<br>场景 %{customdata[2]}<extra></extra>')), row=rr, col=cc)
        lo, hi = min(ys + [0.0]), max(ys + [0.0])
        span = max(hi - lo, 1.0)
        fig.update_yaxes(title_text=sub[0]['primary_metric_name'], title_font=dict(size=10),
                         range=[lo - (span * 0.18 if lo < 0 else 0.0), hi + span * 0.25],
                         row=rr, col=cc)
    _layout(fig, 330 * nrow + 40, title='关键参数敏感性分析（申报书附录 E）', hover='closest')
    fig.update_annotations(font=dict(size=12, color=CHARCOAL))
    fig.update_xaxes(showspikes=False, tickfont=dict(size=10, color=MUTED))
    fig.update_layout(margin=dict(l=68, r=28, t=96, b=56))
    return fig
