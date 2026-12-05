# -*- coding: utf-8 -*-
"""交互式图表（app/charts_interactive.py）回归测试。

重点不是「能画出来」，而是「图里的数 == 输入的数」：
悬停数值、阶梯/差分关系、阴影区间、热力图矩阵方向都要与仿真结果逐点一致，
否则交互图会比静态图更容易误导人。

没有安装 plotly 时整组跳过（平台此时自动回退静态 matplotlib 图）。
"""
import os
import sys

import numpy as np
import pytest

pytest.importorskip('plotly')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, 'app')):
    if p not in sys.path:
        sys.path.insert(0, p)

import charts_interactive as CI  # noqa: E402

CI.configure(vmin=0.93, vmax=1.07, windows=(32, 64, 88),
             vpp_nodes=(8, 15, 24, 30), vpp_ids=(1, 2, 3, 4), c_ref=0.4929)


# ───────────────────────────── 构造数据
def _bids():
    rng = np.random.default_rng(0)
    return rng.normal(0, 0.3, size=(4, 24))


def _lmp(blocked=(9, 18, 19, 20), base=0.4929, high=0.5968, n=33):
    m = np.full((24, n), base)
    for t in blocked:
        m[t, 1:] = high
    return m


def _vseries(n=96, violate=()):
    lo = 0.97 - 0.02 * np.sin(np.linspace(0, np.pi, n))
    hi = np.full(n, 1.04)
    for k in violate:
        lo[k] = 0.92
    return np.column_stack([lo, hi])


def _trades():
    out = []
    for t, price in [(32, 80.1), (64, 80.4), (88, 81.5)]:
        for v in (1, 2):
            out.append(dict(t=t, vpp=v, price=price, buy=0.2 * v, sell=0.1, cash=price * 0.1 * v))
    return out


def _traces(fig, kind):
    return [t for t in fig.data if t.type == kind]


def _roundtrip(fig):
    """能序列化成 JSON 即说明 customdata / hovertemplate 没有非法类型。"""
    s = fig.to_json()
    assert isinstance(s, str) and len(s) > 100
    return s


# ───────────────────────────── 逐图检查
def test_bids_series_equal_input_and_net_is_sum():
    b = _bids()
    fig = CI.p_bids(b)
    sc = _traces(fig, 'scatter')
    assert len(sc) == 5                                   # 4 个 VPP + 系统合计
    for i in range(4):
        assert np.allclose(sc[i].y, b[i])
    assert np.allclose(sc[4].y, b.sum(axis=0))
    assert len(sc[0].x) == 24
    _roundtrip(fig)


def test_lmp_single_hover_carries_band_and_spread_and_shades_blocked_runs():
    lmp = _lmp()
    fig = CI.p_lmp(lmp, 24)
    marks = [t for t in fig.data if t.mode == 'markers']
    assert len(marks) == 1
    assert np.allclose(marks[0].y, lmp.mean(axis=1))
    cd = np.asarray(marks[0].customdata, dtype=float)     # min, max, spread
    assert np.allclose(cd[:, 0], lmp.min(axis=1))
    assert np.allclose(cd[:, 1], lmp.max(axis=1))
    assert np.allclose(cd[:, 2], lmp.max(axis=1) - lmp.min(axis=1))
    # 阻塞时段 [9] 与 [18,19,20] 合并成 2 块阴影
    rects = [s for s in fig.layout.shapes if s.type == 'rect']
    assert len(rects) == 2
    _roundtrip(fig)


def test_lmp_compare_has_three_panels_and_one_legend_entry_per_scenario():
    cmp = {'正常日': _lmp(blocked=()), '负荷高峰日': _lmp(), '碳价波动日': _lmp(blocked=(), base=0.4973)}
    fig = CI.p_lmp(None, 24, compare=cmp)
    legend_entries = [t for t in fig.data if t.showlegend]
    assert sorted(t.name for t in legend_entries) == sorted(cmp)
    ys = {t.yaxis for t in fig.data}
    assert ys == {'y', 'y2', 'y3'}                        # 均价 / 价差 / 放大
    # 放大面板里只允许非阻塞时段（阻塞时段为 NaN），碳价传导才看得见
    zoom = [t for t in fig.data if t.yaxis == 'y3' and t.mode == 'markers']
    peak = [t for t in zoom if t.name == '负荷高峰日'][0]
    y = np.asarray(peak.y, dtype=float)
    assert np.isnan(y[9]) and np.isnan(y[18]) and np.isfinite(y[0])
    _roundtrip(fig)


def test_voltage_shades_exactly_the_violating_steps_and_headroom_is_exact():
    v = _vseries(violate=(40, 41, 42, 70))
    fig = CI.p_voltage(v, leaf=v[:, 0] + 0.01)
    rects = [s for s in fig.layout.shapes if s.type == 'rect']
    assert len(rects) == 2                                # [40-42] 与 [70]
    lo = [t for t in fig.data if t.name == '全网最低电压'][0]
    assert np.allclose(lo.y, v[:, 0])
    assert np.allclose(np.asarray(lo.customdata, dtype=float), v[:, 0] - 0.93)
    # 碳窗口竖线（yref=paper）；上下限水平线是另一类 line，不在此列
    lines = [s for s in fig.layout.shapes if s.type == 'line' and s.yref == 'paper']
    assert len(lines) == 3                                # 三个碳窗口
    assert sorted(s.x0.hour for s in lines) == [8, 16, 22]
    _roundtrip(fig)


def test_voltage_without_violation_has_no_shading():
    fig = CI.p_voltage(_vseries())
    assert not [s for s in fig.layout.shapes if s.type == 'rect']


def test_carbon_window_points_and_bar_totals_match_trades():
    prices = np.full(96, 80.0)
    prices[32:] = 80.5
    prices[64:] = 81.0
    prices[88:] = 82.0
    tr = _trades()
    fig = CI.p_carbon(prices, tr)
    win = [t for t in fig.data if t.name == '窗口成交价'][0]
    assert [x.hour for x in win.x] == [8, 16, 22]
    assert np.allclose(win.y, [80.5, 81.0, 82.0])
    buy = [t for t in fig.data if t.name == '买入成交量'][0]
    sell = [t for t in fig.data if t.name == '卖出成交量'][0]
    assert np.allclose(buy.y, [0.2 + 0.4] * 3)            # VPP1 0.2 + VPP2 0.4
    assert np.allclose(sell.y, [0.1 + 0.1] * 3)
    assert 'VPP2' in buy.customdata[0][0]                 # 悬停明细带各 VPP
    _roundtrip(fig)


def test_carbon_without_trades_says_no_trade():
    fig = CI.p_carbon(np.full(96, 80.0), [])
    assert any('无成交' in (a.text or '') for a in fig.layout.annotations)


def test_profit_step_bars_are_exact_differences_of_cumulative_curve():
    prof = np.cumsum(np.r_[100.0, 40.0, -10.0, 50.0, np.zeros(92)])
    fig = CI.p_profit(prof)
    cum = [t for t in fig.data if t.name == '累计净收益'][0]
    bar = _traces(fig, 'bar')[0]
    assert np.allclose(cum.y, prof)
    assert np.allclose(bar.y, np.diff(np.r_[0.0, prof]))
    assert np.allclose(np.asarray(cum.customdata, dtype=float), bar.y)
    _roundtrip(fig)


def test_base_voltage_covers_all_buses_and_vpp_nodes_are_flagged():
    v = np.linspace(1.04, 0.96, 33)
    fig = CI.p_base_voltage(v)
    xs = np.concatenate([np.asarray(t.x) for t in _traces(fig, 'bar')])
    assert sorted(xs.tolist()) == list(range(1, 34))
    vpp = [t for t in fig.data if t.name == 'VPP 接入节点'][0]
    assert sorted(np.asarray(vpp.x).tolist()) == [8, 15, 24, 30]
    assert 'VPP1' in vpp.customdata[0][0]
    # 距下限裕度精确
    assert abs(float(vpp.customdata[0][1]) - (v[7] - 0.93)) < 1e-9
    _roundtrip(fig)


def test_node_heatmap_keeps_time_by_node_orientation():
    lmp = _lmp()
    lmp[19, 17] = 0.7
    fig = CI.p_lmp_nodes(lmp)
    hm = fig.data[0]
    z = np.asarray(hm.z, dtype=float)
    assert z.shape == (33, 24)                            # 纵轴节点、横轴时段
    assert np.allclose(z, lmp.T)
    assert z[17, 19] == 0.7
    assert 'bus18' in hm.text[17][19] and '0.7000' in hm.text[17][19]
    assert '阻塞加价' in hm.text[17][19]
    _roundtrip(fig)


def test_voltage_price_uses_secondary_axis_and_shades_lift():
    fig = CI.p_voltage_price(np.linspace(0.96, 0.94, 24), _lmp())
    assert {t.yaxis for t in fig.data} == {'y', 'y2'}
    assert len([s for s in fig.layout.shapes if s.type == 'rect']) == 2
    _roundtrip(fig)


def test_da_summary_filters_relaxed_scenarios_and_marks_blocking_count():
    rows = [
        dict(scenario='normal', method='mean_robust', lmp_mean=0.4929, lmp_spread_max=0.0,
             relax_total=0.0, n_periods_solved=24),
        dict(scenario='load_peak', method='mean_robust', lmp_mean=0.5059, lmp_spread_max=0.107,
             relax_total=0.0, n_periods_solved=24),
        dict(scenario='extreme_dev', method='mean_robust', lmp_mean=0.51, lmp_spread_max=0.2,
             relax_total=1.0, n_periods_solved=24),          # 有松弛，必须剔除
    ]
    fig = CI.p_da_summary(rows)
    bar = _traces(fig, 'bar')[0]
    assert list(bar.x) == ['正常日', '负荷高峰日']
    assert np.allclose(bar.y, [0.0, 0.107])
    assert any('1/2' in (a.text or '') for a in fig.layout.annotations)
    assert CI.p_da_summary([]) is not None                # 无合格结果时给出提示图而不是报错
    _roundtrip(fig)


def _mc_rows():
    rows = []
    for scn in ('正常日', '极端偏差日'):
        for m, mean in [('确定性', 1000.0), ('传统鲁棒', 1500.0), ('均值鲁棒', 1200.0)]:
            rows.append(dict(scenario_cn=scn, method_cn=m, mean=mean, std=80.0,
                             worst=mean + 200, cvar95=mean + 200, n=10))
    return rows


def test_method_costs_hover_reports_delta_vs_deterministic():
    fig = CI.p_method_costs(_mc_rows())
    bars = [t for t in _traces(fig, 'bar') if t.showlegend is not False]
    assert sorted(t.name for t in bars) == ['传统鲁棒', '均值鲁棒', '确定性']
    rob = [t for t in bars if t.name == '均值鲁棒'][0]
    assert np.allclose(rob.y, [1200.0, 1200.0])
    assert np.allclose(np.asarray(rob.customdata, dtype=float)[:, 4], [20.0, 20.0])   # +20%
    assert np.allclose(rob.error_y.array, [80.0, 80.0])
    _roundtrip(fig)


def test_ablation_summary_values_and_relative_worsening():
    rows = []
    for scn_cn, ov, sf0, sf1 in [('正常日', 3, 1.7, 2.1), ('负荷高峰日', 7, 4.8, 5.3)]:
        rows += [
            dict(scenario_cn=scn_cn, mode='full', da_physical_overload_hours=0,
                 id_carbon_shortfall_t=sf0),
            dict(scenario_cn=scn_cn, mode='no_network', da_physical_overload_hours=ov,
                 id_carbon_shortfall_t=sf0),
            dict(scenario_cn=scn_cn, mode='no_carbon', da_physical_overload_hours=0,
                 id_carbon_shortfall_t=sf1),
        ]
    fig = CI.p_ablation_summary(rows)
    nonet = [t for t in _traces(fig, 'bar') if t.name == '无网络约束（铜板）'][0]
    assert np.allclose(nonet.y, [3, 7])
    nocar = [t for t in _traces(fig, 'bar') if t.name == '无碳耦合'][0]
    assert np.allclose(nocar.customdata, [(2.1 - 1.7) / 1.7 * 100, (5.3 - 4.8) / 4.8 * 100])
    _roundtrip(fig)


def test_sensitivity_one_panel_per_group_with_secondary_metric_in_hover():
    rows = []
    for g in ('碳价水平', '新能源渗透率', '线路容量', '预测误差幅度', '储能与DR容量'):
        for i, lvl in enumerate(('低', '中', '高')):
            rows.append(dict(group=g, scenario='normal', level=lvl, param=i,
                             primary_metric_name='主指标', primary_metric=float(i * 10 - 5),
                             secondary_metric_name='辅指标', secondary_metric=i + 0.5))
    fig = CI.p_sensitivity(rows)
    bars = _traces(fig, 'bar')
    assert len(bars) == 5
    assert np.allclose(bars[0].y, [-5.0, 5.0, 15.0])      # 负值照实画，不取绝对值
    assert bars[0].customdata[0][0] == '辅指标'
    _roundtrip(fig)


def test_empty_inputs_degrade_to_message_not_exception():
    assert CI.p_voltage(np.zeros((0, 2))) is not None
    assert CI.p_lmp_nodes(np.zeros((0, 0))) is not None
    assert CI.p_method_costs([]) is not None
    assert CI.p_ablation_summary([]) is not None
    assert CI.p_sensitivity([]) is not None


def test_plot_config_enables_png_export_and_hides_logo():
    assert CI.PLOT_CONFIG['displaylogo'] is False
    assert CI.PLOT_CONFIG['toImageButtonOptions']['format'] == 'png'
    assert CI.PLOT_CONFIG['doubleClick'].startswith('reset')


def test_voltage_price_does_not_shade_carbon_step_without_congestion():
    lmp = _lmp()
    lmp[23, :] = 0.4951                                   # 仅碳价抬升，33节点完全无价差
    fig = CI.p_voltage_price(np.linspace(0.96, 0.94, 24), lmp)
    assert len([s for s in fig.layout.shapes if s.type == 'rect']) == 2
    _roundtrip(fig)


def test_unified_hover_charts_include_series_names_and_fast_spikes():
    figs = [
        CI.p_bids(_bids()),
        CI.p_lmp(_lmp(), 24),
        CI.p_lmp(None, 24, compare={'正常日': _lmp(blocked=()), '负荷高峰日': _lmp()}),
        CI.p_voltage(_vseries(violate=(40,)), leaf=_vseries()[:, 0] + 0.01),
        CI.p_profit(np.cumsum(np.ones(96))),
        CI.p_voltage_price(np.linspace(0.96, 0.94, 24), _lmp()),
    ]
    prefixes = ('系统净申报', '平均节点电价', '全网最高电压', '全网最低电压',
                '末端节点', '累计净收益', '本步净收益')
    for fig in figs:
        assert fig.layout.hovermode == 'x unified'
        assert fig.layout.hoverdistance == -1
        assert fig.layout.xaxis.spikesnap == 'data'
        assert fig.layout.xaxis.spikemode == 'toaxis'
        for tr in fig.data:
            ht = getattr(tr, 'hovertemplate', None)
            if not ht:
                continue
            assert '<b>' not in ht
            assert ('%{fullData.name}' in ht or (tr.name and tr.name in ht)
                    or any(p in ht for p in prefixes))


def test_heatmap_avoids_axis_and_colorbar_label_overlap():
    fig = CI.p_lmp_nodes(_lmp())
    hm = fig.data[0]
    assert hm.colorbar.title.side == 'top'
    assert fig.layout.margin.l >= 100
    assert fig.layout.yaxis.title.standoff >= 10
    _roundtrip(fig)
