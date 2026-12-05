# -*- coding: utf-8 -*-
"""图表与场景数据回归测试：每项都对应一个已复现的问题。"""
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'app'))

import streamlit_app as A  # noqa: E402
from envs.distflow import VMAX, VMIN  # noqa: E402
from envs.carbon_market import CarbonMarket  # noqa: E402
from envs.market_env import MarketEnv  # noqa: E402
from scripts.run_day_ahead import run as run_day_ahead  # noqa: E402


def test_voltage_chart_keeps_both_standard_limits_visible():
    """电压图不能把 GB/T 12325 的 0.93/1.07 限值线裁到坐标外。"""
    fig = A.fig_voltage([(0.925, 1.075)], leaf=[0.94])
    lo, hi = fig.axes[0].get_ylim()
    assert lo < VMIN < hi
    assert lo < VMAX < hi


def test_voltage_price_chart_keeps_lower_limit_visible():
    """双轴图也不能用固定 0.94 起点裁掉 0.93 下限。"""
    lmp = np.full((24, 33), 0.45)
    voltage = np.linspace(1.01, 0.925, 24)
    fig = A.fig_voltage_price(voltage, lmp)
    lo, hi = fig.axes[0].get_ylim()
    assert lo < VMIN < hi


def test_voltage_violation_counter_uses_current_standard():
    """0.94/1.06 在 0.93/1.07 标准下不应被误报为越限。"""
    assert A.count_voltage_violations([(0.94, 1.06), (0.92, 1.0), (1.0, 1.08)]) == 2


def test_carbon_volatile_scenario_changes_intraday_carbon_price():
    """场景乘子必须进入日内模型，不能生成与正常日完全相同的碳价曲线。"""
    normal = A.run_pipeline('normal', 42, 1.0, 96, None, policy='rule')
    volatile = A.run_pipeline('carbon_volatile', 42, 1.0, 96, None, policy='rule')
    assert not np.allclose(normal['carbon_prices'], volatile['carbon_prices'])
    assert volatile['carbon_prices'][-1] > normal['carbon_prices'][-1]


def test_intraday_carbon_trades_have_cash_cost():
    """买入碳配额要付钱，且市场利润应扣除该成本。"""
    env = MarketEnv(scenario='normal', seed=42)
    env.reset(seed=42)
    done = False
    while not done:
        actions = np.column_stack([
            np.zeros(env.n_agents), np.zeros(env.n_agents), np.zeros(env.n_agents),
            0.15 * np.sin(np.arange(env.n_agents) + env.t / 8.0),
            np.full(env.n_agents, 0.1), np.zeros(env.n_agents), np.zeros(env.n_agents),
        ])
        _, _, terminated, truncated, _ = env.step(actions)
        done = terminated or truncated
    costs = np.array([r.get('carbon_cash', 0.0) for r in env.records])
    markets = np.array([r['market'] for r in env.records])
    profits = np.array([r['profit_total'] for r in env.records])
    penalties = np.array([r.get('carbon_penalty', 0.0) for r in env.records])
    gross_cash = sum(abs(x['cash']) for x in env.carbon_trades)
    assert gross_cash > 0.0
    assert np.allclose(profits, markets - np.cumsum(costs) - np.cumsum(penalties))


def test_external_carbon_supply_does_not_inflate_vpp_sales():
    """2 t 需求、0.5 t 内部供给：VPP 最多卖 0.5 t，外部供给补其余。"""
    cfg = dict(price_init=80.0, price_floor=50.0, price_cap=150.0,
               kappa=0.15, short_penalty=300.0, allowance_ratio=0.95,
               windows=[32, 64, 88], ext_supply=0.35)
    market = CarbonMarket(cfg, emission_baseline_t=1.0)
    _, traded, demand_ratio, supply_ratio = market.clear(
        np.array([2.0]), np.array([0.5]), w_idx=32)
    assert abs(traded - 1.2) < 1e-9       # 0.5 内部 + 0.7 外部
    assert abs(demand_ratio - 0.6) < 1e-9
    assert abs(supply_ratio - 1.0) < 1e-9
    assert abs(2.0 * demand_ratio - 0.5 * supply_ratio - 0.7) < 1e-9


def test_unsold_internal_carbon_is_not_duplicated_into_inventory():
    """内部未卖配额留在原 VPP，市场库存只能保存外部供给及其历史库存。"""
    cfg = dict(price_init=80.0, price_floor=50.0, price_cap=150.0,
               kappa=0.15, short_penalty=300.0, allowance_ratio=0.95,
               windows=[32, 64, 88], ext_supply=0.35)
    market = CarbonMarket(cfg, emission_baseline_t=1.0)
    _, traded1, _, supply_ratio1 = market.clear(
        np.array([1.0]), np.array([2.0]), w_idx=32)
    assert traded1 == 1.0
    assert supply_ratio1 == 0.5                 # VPP 卖 1 t，自己还留 1 t
    assert abs(market.inventory - 0.35) < 1e-9  # 只存新增外部供给，不能再存那 1 t

    _, traded2, _, _ = market.clear(np.array([1.0]), np.array([0.0]), w_idx=64)
    assert abs(traded2 - 0.7) < 1e-9            # 本期外部 0.35 + 上期外部库存 0.35
    assert abs(market.inventory) < 1e-9


def test_zero_carbon_demand_creates_no_external_supply():
    """零需求窗口不凭空产生外部配额库存。"""
    cfg = dict(price_init=80.0, price_floor=50.0, price_cap=150.0,
               kappa=0.15, short_penalty=300.0, allowance_ratio=0.95,
               windows=[32, 64, 88], ext_supply=0.35)
    market = CarbonMarket(cfg, emission_baseline_t=1.0)
    _, traded, _, _ = market.clear(np.array([0.0]), np.array([0.0]), w_idx=32)
    assert traded == 0.0
    assert market.inventory == 0.0


def test_day_ahead_carbon_price_only_changes_at_three_windows():
    """无需求窗口可以不变价，但任何价格变化都只能发生在 8/16/22 时。"""
    _, rows = run_day_ahead('carbon_volatile', 'mean_robust', radius=1.0,
                            seed=42, verbose=False)
    prices = np.array([r['carbon_price'] for r in rows])
    changed = set((np.where(np.abs(np.diff(prices)) > 1e-8)[0] + 1).tolist())
    assert changed <= {8, 16, 22}


def test_hourly_lmp_uses_steps_not_linear_triangles():
    """小时出清价在时段内保持不变，不能线性连成虚假的三角尖峰。"""
    lmp = np.full((24, 33), 0.45)
    lmp[19] = 0.48
    fig = A.fig_lmp(lmp, 24)
    assert fig.axes[0].lines[0].get_drawstyle() == 'steps-mid'


def test_node_lmp_chart_is_time_by_node_heatmap():
    """33 节点图要保留时间×节点方向，不能再用重叠细线掩盖价差。"""
    lmp = np.full((24, 33), 0.45)
    lmp[19, 17] = 0.50
    fig = A.fig_lmp_nodes(lmp)
    assert len(fig.axes[0].images) == 1
    image = fig.axes[0].images[0].get_array()
    assert image.shape == (33, 24)
    assert image[17, 19] == 0.50
    assert image[19, 17] == 0.45
    assert '节点' in fig.axes[0].get_ylabel()


def test_carbon_chart_marks_three_real_window_hours_and_volumes():
    """碳图横轴用 8/16/22 时，并单独显示买入与卖出量。"""
    prices = np.full(96, 80.0)
    prices[32:] = 82.0
    prices[64:] = 85.0
    prices[88:] = 88.0
    trades = [dict(t=32, vpp=1, price=82.0, buy=0.4, sell=0.1, cash=24.6),
              dict(t=64, vpp=1, price=85.0, buy=0.3, sell=0.2, cash=8.5)]
    fig = A.fig_carbon(prices, trades)
    assert np.allclose(fig.axes[0].lines[0].get_xdata(), [8, 16, 22])
    assert len(fig.axes) >= 2
    assert len(fig.axes[1].patches) == 6


def test_profit_chart_reconciles_cumulative_and_step_values():
    """逐步柱必须等于累计曲线的差分，能解释每一次下降。"""
    profits = [100.0, 140.0, 130.0, 180.0]
    fig = A.fig_profit(profits)
    assert np.allclose(fig.axes[0].lines[0].get_ydata(), profits)
    heights = [p.get_height() for p in fig.axes[1].patches]
    assert np.allclose(heights, [100.0, 40.0, -10.0, 50.0])


def test_base_voltage_chart_uses_one_bar_per_bus():
    """基态电压按节点画柱状图，不用折线伪装成时间序列。"""
    voltage = np.linspace(1.04, 0.94, 33)
    fig = A.fig_base_voltage(voltage)
    assert len(fig.axes[0].patches) == 33
    assert fig.axes[0].get_xlabel().find('节点') >= 0


def test_method_cost_chart_uses_monte_carlo_mean_and_std():
    """方法对比画 10 日成本均值与标准差，不能拿单次结果或 LMP 代替。"""
    rows = []
    for scenario in ('正常日', '极端偏差日'):
        for method, mean, std in [('确定性', 100.0, 8.0),
                                  ('传统鲁棒', 150.0, 5.0),
                                  ('均值鲁棒', 120.0, 6.0)]:
            rows.append(dict(scenario_cn=scenario, method_cn=method,
                             mean=mean, std=std, n=10))
    fig = A.fig_method_costs(rows)
    assert len(fig.axes[0].patches) == 6
    assert '成本' in fig.axes[0].get_ylabel()
    bars = [c for c in fig.axes[0].containers if c.__class__.__name__ == 'BarContainer']
    errors = [c for c in fig.axes[0].containers if c.__class__.__name__ == 'ErrorbarContainer']
    assert len(bars) == 3
    assert len(errors) == 3
    assert all(len(c.lines[1]) == 2 for c in errors)


def test_intraday_retail_revenue_uses_same_rate_as_pipeline():
    """日内页与首页必须共用内部零售收入公式，避免一个盈利、另一个显示亏损。"""
    env = MarketEnv(scenario='normal', seed=42)
    env.reset(seed=42)
    expected = sum(env._avail_load[i, 0] for i in range(env.n_agents)) * 150.0
    assert abs(A.retail_revenue(env, 0) - expected) < 1e-9
    result = A.run_pipeline('normal', 42, 1.0, 48, None, policy='rule')
    retail_sum = sum(A.retail_revenue(env, k) for k in range(48))
    assert abs(result['retail_rev'] - retail_sum) < 1e-6


def test_day_ahead_summary_separates_price_and_spread():
    """均价与节点价差分面板展示，价差不再被均价柱压扁，场景用中文。"""
    rows = [dict(场景='normal', 方法='mean_robust', LMP均值=0.451,
                 最大价差=0.026),
            dict(场景='load_peak', 方法='mean_robust', LMP均值=0.453,
                 最大价差=0.05)]
    fig = A.fig_da_summary(rows)
    assert len(fig.axes) == 2
    assert '价差' in fig.axes[1].get_ylabel()
    labels = [t.get_text() for t in fig.axes[0].get_xticklabels()]
    assert labels == ['正常日', '负荷高峰日']


def test_intraday_page_accepts_legacy_session_without_retail_columns():
    """旧会话只有“累计利润”时也要可渲染，并提示重新运行统一口径。"""
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(os.path.join(ROOT, 'app', 'streamlit_app.py'), default_timeout=120)
    at.run()
    at.session_state['id'] = dict(
        hist=[dict(步=0, 时点='00:00', Vmin=1.0, Vmax=1.04, 碳价=80.0,
                   越限=0, 松弛=0.0, 累计利润=-100.0)],
        elapsed=0.1, policy='rule', prices=[80.0], trades=[])
    at.sidebar.radio[0].set_value('③ 日内滚动').run()
    assert not at.exception
    assert any('旧版日内结果' in x.value for x in at.info)


def test_pipeline_records_radius_and_compare_uses_identical_inputs():
    """五场景对比必须与一键演示使用相同 seed/radius，主场景直接取主结果。"""
    result = A.run_pipeline('load_peak', 7, 2.0, 16, None, policy='rule')
    assert result['radius'] == 2.0
    compared, skipped, _ = A._compare_scenarios('load_peak', 7, 2.0)
    assert not skipped
    assert np.allclose(result['lmp_curves'], compared['负荷高峰日'])


def test_reset_clears_carbon_price_inventory_and_history():
    """每个 episode 都应从同一碳市场初态开始，不能继承上一回合。"""
    env = MarketEnv(scenario='normal', seed=42)
    env.reset(seed=42)
    env.carbon.price = 123.0
    env.carbon.inventory = 7.0
    env.carbon.history.append(dict(w=32, D=1.0))
    env.reset(seed=42)
    assert env.carbon.price == env.cfg_carbon['price_init']
    assert env.carbon.inventory == 0.0
    assert env.carbon.history == []


def test_terminal_carbon_shortfall_is_charged_to_profit_and_reward():
    """日末排放超过持仓时，缺额惩罚进入净利润和最终奖励。"""
    env = MarketEnv(scenario='normal', seed=42)
    env.reset(seed=42)
    for v in env.vpps:
        v.carbon_hold = 0.0
    done = False
    while not done:
        actions = np.zeros((env.n_agents, 7))
        _, rewards, terminated, truncated, info = env.step(actions)
        done = terminated or truncated
    assert info['carbon_shortfall_total'] > 0.0
    assert env._carbon_penalty > 0.0
    assert env.records[-1]['carbon_penalty'] > 0.0
    assert np.isclose(rewards.sum(),
                      info['reward_electricity']
                      - (info['carbon_cash'] + info['carbon_penalty']) / 1000.0)


def test_carbon_window_cash_is_included_in_reward():
    """第 32 步碳窗口的现金流必须进入当步奖励，而不是只改页面利润。"""
    env = MarketEnv(scenario='normal', seed=42)
    env.reset(seed=42)
    while env.t <= 32:
        _, rewards, _, _, info = env.step(np.zeros((env.n_agents, 7)))
    assert abs(info['carbon_cash']) > 1e-6
    assert np.isclose(rewards.sum(),
                      info['reward_electricity'] - info['carbon_cash'] / 1000.0)


def test_demand_response_cost_is_not_zero():
    """正 DR 动作要按配置计入调节成本，不能只改变功率而免费用。"""
    env = MarketEnv(scenario='normal', seed=42)
    env.reset(seed=42)
    actions = np.zeros((env.n_agents, 7))
    actions[:, 4] = 0.5
    env.step(actions)
    expected = sum(v.dr_cost * abs(v.dr_used) * 1000.0 for v in env.vpps)
    assert expected > 0.0
    assert abs(env.records[0]['dr_cost'] - expected) < 1e-9


def test_empty_day_ahead_metrics_are_safe():
    """全部时段失败时返回空指标，不对空序列取 max/mean。"""
    assert A.safe_da_metrics([]) == (None, None, 0.0)


def test_method_cost_chart_tolerates_missing_method_combination():
    """结果文件缺某个场景×方法时留空，不用 next() 让整页崩溃。"""
    rows = [dict(scenario_cn='正常日', method_cn='确定性', mean=100.0, std=8.0, n=10)]
    fig = A.fig_method_costs(rows)
    labels = [t.get_text() for t in fig.axes[0].texts]
    assert all('nan' not in x.lower() for x in labels)


def test_static_figures_reject_relaxed_or_incomplete_result():
    """静态论文图与网页共用同一规则：松弛或不完整日前结果不得作为证据。"""
    from scripts.make_figures import summary_is_valid
    assert summary_is_valid(dict(n_periods_solved=24, relax_total=0.0))
    assert not summary_is_valid(dict(n_periods_solved=24, relax_total=1e-3))
    assert not summary_is_valid(dict(n_periods_solved=23, relax_total=0.0))


# ══════════════════════════════════ 网络阻塞定价（变压器上限 + 可中断负荷）
def _il_cfg():
    """阻塞定价所需参数：变压器上限、可中断负荷分段报价。"""
    from envs import config as C
    cfg = dict(C.load_network_cfg())
    cfg['pgrid_max_kw'] = 4000.0
    cfg['il_segments'] = [[300.0, 0.60], [400.0, 0.95], [500.0, 1.35]]
    cfg['smax_scale'] = 0.35
    return cfg


def _real_bids(scenario):
    """用真实均值鲁棒申报生成 VPP 交易边界（与主流程同口径）。"""
    from envs import config as C
    from day_ahead.robust_bid import day_ahead_bid
    from envs.market_env import build_scenario

    cfg_vpp = C.load_vpp_cfg()
    cfg_scn = C.load_scenario_cfg()
    scn = build_scenario(scenario, cfg_scn, np.random.default_rng(42))
    scale = cfg_vpp['scale']
    base_load = np.array([(v['pv'] + v['wt']) * scale * cfg_vpp['load_ratio']
                          for v in cfg_vpp['vpps']])
    rng = np.random.default_rng(42)
    bids = np.zeros((len(cfg_vpp['vpps']), 24))
    for i, v in enumerate(cfg_vpp['vpps']):
        r_pv = rng.standard_normal((20, 24)) * cfg_scn['err_sigma']['pv']
        r_wt = rng.standard_normal((20, 24)) * cfg_scn['err_sigma']['wt']
        r_ld = rng.standard_normal((20, 24)) * cfg_scn['err_sigma']['load']
        bids[i] = day_ahead_bid(
            v, v['pv'] * scale * scn['pv'], v['wt'] * scale * scn['wt'],
            base_load[i] * scn['load'] / max(np.mean(scn['load']), 1e-9) * 0.6,
            r_pv, r_wt, r_ld, cfg_vpp, radius=1.0, method='mean_robust')['p_bid']
    return scn, bids


def _solve_at(scn, bids, t, cfg):
    from envs import config as C
    from envs.ieee33 import load_network
    from day_ahead.clearing import clear_market

    net = load_network(C.ROOT)
    nodes = [v['node'] - 1 for v in C.load_vpp_cfg()['vpps']]
    ub = np.maximum(bids[:, t] * 1000.0, 10.0)
    lb = np.minimum(bids[:, t] * 1000.0, -10.0)
    return clear_market(net, nodes, np.full(len(nodes), 0.45), lb, ub,
                        net.p_load * float(scn['load'][t]),
                        net.q_load * float(scn['load'][t]), cfg)


def test_unblocked_market_price_equals_system_marginal_cost():
    """正常日不阻塞：全网电价 = 上级电网边际成本 0.45，且无 IL、无松弛。"""
    cfg = _il_cfg()
    scn, bids = _real_bids('normal')
    r = _solve_at(scn, bids, 3, cfg)
    assert r['ok']
    assert np.allclose(r['lmp'], 0.45)
    assert float(np.sum(r['il'])) == 0.0
    assert r['relax_v'] + r['relax_l'] == 0.0


def test_blocked_market_raises_price_to_il_bid_and_splits_nodes():
    """阻塞时：电价抬到 IL 报价，且下游节点电价高于上游（空间价差 > 0）。"""
    cfg = _il_cfg()
    scn, bids = _real_bids('load_peak')
    peak_t = int(np.argmax(scn['load']))
    r = _solve_at(scn, bids, peak_t, cfg)
    assert r['ok']
    assert r['relax_v'] + r['relax_l'] == 0.0
    assert float(np.sum(r['il'])) > 0.0            # 必须动用了可中断负荷
    assert r['lmp'].max() > 0.45 + 1e-6            # 电价必须抬升
    tiers = [p for _, p in cfg['il_segments']]
    assert any(abs(r['lmp'].max() - t) < 1e-5 for t in tiers)


def test_blocking_price_is_clean_not_penalty_contaminated():
    """阻塞电价必须落在报价集合内（0.45 或 IL 档位），不得出现惩罚级数值。"""
    cfg = _il_cfg()
    allowed = [0.45] + [p for _, p in cfg['il_segments']]
    for name in ('normal', 'load_peak', 'extreme_dev'):
        scn, bids = _real_bids(name)
        for t in range(24):
            r = _solve_at(scn, bids, t, cfg)
            assert r['ok'], '%s t=%d 不可行' % (name, t)
            for v in np.unique(np.round(r['lmp'], 6)):
                assert any(abs(v - a) < 1e-5 for a in allowed), \
                    '%s t=%d 出现非法电价 %.4f' % (name, t, v)


def test_load_peak_has_multi_period_blocking_not_single_spike():
    """负荷高峰日应出现多时段连续阻塞，而不是孤立一根针。"""
    cfg = _il_cfg()
    scn, bids = _real_bids('load_peak')
    lifted = []
    for t in range(24):
        r = _solve_at(scn, bids, t, cfg)
        if r['ok'] and r['lmp'].mean() > 0.45 + 1e-6:
            lifted.append(t)
    assert len(lifted) >= 2, '只阻塞了 %d 个时段：%s' % (len(lifted), lifted)
    assert all(8 <= t <= 21 for t in lifted), '阻塞时段不在日间：%s' % lifted


def test_ui_and_script_share_ar1_error_samples(tmp_path, monkeypatch):
    """同场景/seed/radius 下，UI 与 CSV 的 24 点 LMP 必须逐点一致。"""
    from envs import config as C
    from scripts.run_day_ahead import run as run_da
    monkeypatch.setattr(C, 'out_path', lambda name: str(tmp_path / name))
    app = A.run_pipeline('normal', 7, 2.0, 16, None, policy='rule')
    _, rows = run_da('normal', 'mean_robust', radius=2.0, seed=7, verbose=False)
    ui_curve = np.asarray(app['lmp_curves']).mean(axis=1)
    csv_curve = np.array([r['lmp_mean'] for r in rows])
    assert np.allclose(ui_curve, csv_curve, atol=1e-9)


def test_partial_day_ahead_failure_keeps_original_time_positions(monkeypatch):
    """失败时段保留 NaN 原位，后续时段不能左移，且结果标记为不可作证据。"""
    original = A.clear_market
    calls = [0]

    def fail_first(*args, **kwargs):
        calls[0] += 1
        if calls[0] == 1:
            return dict(ok=False)
        return original(*args, **kwargs)

    monkeypatch.setattr(A, 'clear_market', fail_first)
    result = A.run_pipeline('normal', 42, 1.0, 16, None, policy='rule')
    curves = np.asarray(result['lmp_curves'])
    assert curves.shape == (24, 33)
    assert np.isnan(curves[0]).all()
    assert np.isfinite(curves[1]).all()
    assert result['da_solved'] == 23
    assert not result['da_valid']


def test_result_summary_rejects_relaxed_rows():
    """结果分析图也不能混入松弛污染的 LMP。"""
    rows = [dict(场景='normal', 方法='mean_robust', LMP均值=1.5,
                 最大价差=1.0, 时段数=24, 松弛总量=1e-3)]
    fig = A.fig_da_summary(rows)
    assert '没有满足' in fig.axes[0].texts[0].get_text()
