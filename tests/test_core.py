# -*- coding: utf-8 -*-
"""核心正确性测试。运行：python -m pytest tests -v"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from envs import config as C            # noqa: E402
from envs import distflow as df        # noqa: E402
from envs.carbon_market import CarbonMarket  # noqa: E402
from envs.ieee33 import load_network   # noqa: E402
from envs.vpp import VPP               # noqa: E402
from evaluation import settle          # noqa: E402

NET = load_network(C.ROOT)
CFG_NET = C.load_network_cfg()
CFG_VPP = C.load_vpp_cfg()
CFG_CARBON = C.load_carbon_cfg()


def test_base_flow_matches_standard():
    """基态潮流应与 IEEE33 标准值一致（Vmin=0.9131 @bus18，网损 202.7 kW）。"""
    v, ok = NET.solve_power_flow()
    assert ok
    assert abs(v.min() - 0.9131) < 5e-4, v.min()
    assert (v.argmin() + 1) == 18
    loss = NET.branch_flow_kw()[0] - 3715.0
    assert abs(loss - 202.7) < 2.0, loss


def test_root_voltage_shift():
    """根电压抬升后，末端电压应整体抬升。"""
    v1, _ = NET.solve_power_flow(v_root=1.0)
    v2, _ = NET.solve_power_flow(v_root=1.04)
    assert v2.min() > v1.min()
    assert 0.93 < v2.min() < 1.07


def test_distflow_close_to_ac():
    """线性化 DistFlow 与交流潮流的电压平方偏差应小于 2%。"""
    v_ac, _ = NET.solve_power_flow(v_root=CFG_NET['v_root'])
    v2 = df.solve_distflow(NET, np.zeros(NET.n_bus))
    # 线性化用 1.0 根电压，这里统一到同一根电压比较递推形状
    v2_shift = v2 - v2[0] + CFG_NET['v_root'] ** 2
    rel = np.abs(v2_shift - v_ac ** 2) / (v_ac ** 2)
    assert rel.max() < 0.02, rel.max()


def test_vpp_power_balance():
    """VPP 内部功率平衡。

    注意：申报书式(1) 写作
        P_PV+P_WT+P_MT+P_dis+P_buy = P_load+P_ch+P_sell+P_curt
    漏了需求响应项。DR 是「削减负荷」，等效于增发，必须进平衡式：
        P_PV+P_WT+P_MT+P_dis+P_DR+P_buy = P_load+P_ch+P_sell+P_curt
    否则 DR 一动作，电量账就对不上（差额恰好 = P_DR·Δt）。
    """
    v = VPP(CFG_VPP['vpps'][0], CFG_VPP, CFG_CARBON)
    a = dict(p_bid=0.3, bid_inter=0.0, bid_slope=0.0, ess=0.2, dr=0.1, q_support=0.0, carbon=0.0)
    net, info = v.step(0.25, pv_avail=v.pv_cap, wt_avail=v.wt_cap,
                       load=v.load_base, action=a)
    lhs = (info['p_pv'] + info['p_wt'] + info['p_mt']
           + info['p_dis'] + info['dr'] + info['p_buy'])
    rhs = v.load_base + info['p_ch'] + info['p_sell']
    assert abs(lhs - rhs) < 1e-9, (lhs, rhs)
    assert abs(net - info['p_sell'] + info['p_buy']) < 1e-9


def test_ess_energy_recursion():
    """储能能量递推：ΔE = η_ch·P_ch·Δt − P_dis·Δt/η_dis。"""
    v = VPP(CFG_VPP['vpps'][0], CFG_VPP, CFG_CARBON)
    e0 = v.e_ess
    a = dict(p_bid=0.0, bid_inter=0.0, bid_slope=0.0, ess=-0.5, dr=0.0, q_support=0.0, carbon=0.0)
    _, info = v.step(0.25, v.pv_cap, v.wt_cap, v.load_base, a)
    expect = e0 + v.eta_ch * info['p_ch'] * 0.25 - info['p_dis'] * 0.25 / v.eta_dis
    assert abs(v.e_ess - expect) < 1e-9, (v.e_ess, expect)


def test_carbon_balance():
    """碳平衡：持仓变化 = 买入 − 卖出 − 排放。"""
    v = VPP(CFG_VPP['vpps'][0], CFG_VPP, CFG_CARBON)
    v.carbon_hold = 5.0
    a = dict(p_bid=-0.5, bid_inter=0.0, bid_slope=0.0, ess=0.0, dr=0.0, q_support=0.0, carbon=0.0)
    _, info = v.step(0.25, 0.0, 0.0, v.load_base, a)
    assert info['emission'] > 0
    # 排放计入 cumulative；持仓变化由市场层处理，这里核对排放公式
    expect = v.eta_mt * info['p_mt'] * 0.25 + v.eta_grid * info['p_buy'] * 0.25
    assert abs(info['emission'] - expect) < 1e-12


def test_settlement_no_double_count():
    """结算一致性：三价相同后，总现金流应等于按实际电量单次结算。"""
    p_da = [1.0, 2.0, -1.5, 0.5]
    p_id = [1.2, 1.8, -1.0, 0.6]
    p_real = [1.1, 2.1, -1.2, 0.4]
    cash, expect, ok = settle.check_no_double_count(p_da, p_id, p_real, None, None, None)
    assert ok, (cash, expect)


def test_carbon_market_price_bounds():
    """碳价应在上下限内，且供不应求时上升。"""
    m = CarbonMarket(CFG_CARBON, emission_baseline_t=100.0)
    p0 = m.price
    m.clear(np.array([10.0]), np.array([2.0]), w_idx=32)
    assert m.price >= CFG_CARBON['price_floor'] - 1e-9
    assert m.price <= CFG_CARBON['price_cap'] + 1e-9
    assert m.price > p0, '供不应求时碳价应上升'


def test_carbon_windows_index():
    """碳窗口必须是 96 步里的 32/64/88，而不是 8/16/22。"""
    assert CFG_CARBON['windows'] == [32, 64, 88]


def test_clear_market_feasible():
    """出清应可行且无松弛；LMP 等于边际成本。"""
    from day_ahead.clearing import clear_market
    r = clear_market(NET, [7, 14, 23, 29], np.array([0.35] * 4),
                     np.array([-300.0] * 4), np.array([800.0] * 4),
                     NET.p_load.copy(), NET.q_load.copy(), CFG_NET)
    assert r['ok']
    assert r['relax_v'] < 1e-6 and r['relax_l'] < 1e-6
    assert abs(r['lmp'].mean() - 0.45) < 1e-6, r['lmp'].mean()
