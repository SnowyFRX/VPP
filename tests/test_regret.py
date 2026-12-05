# -*- coding: utf-8 -*-
"""Regret-based 鲁棒申报（regret_robust_bid）性质测试。

运行：python -m pytest tests/test_regret.py -v

覆盖：
1. 无不确定性退化到预测值
2. 最坏偏差成本不劣于 box / det
3. 申报量级保守性排序（box ≤ regret ≤ mean_robust ≤ det，量级越低越保守）
4. 不确定性放大时偏离量单调不减
5. floor / cap / 形状
6. day_ahead_bid 的 method='regret' 分支可用，且不改变其它方法行为
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from day_ahead.robust_bid import (deviation_cost, regret_robust_bid,      # noqa: E402
                                  mean_robust_bid, box_robust_bid,
                                  deterministic_bid, day_ahead_bid)


T = 24


def _fc():
    """正值的日内预测曲线。"""
    return 10.0 + 3.0 * np.sin(np.linspace(0.0, 3.0 * np.pi, T))


def _resid(seed=0, n=200, scale=0.2):
    rng = np.random.default_rng(seed)
    return rng.standard_normal((n, T)) * scale


def _worst_cost(bid, fc, resid, direction=-1):
    """最坏场景下的偏差惩罚总成本（direction=-1 与函数默认口径一致）。"""
    actual = fc[None, :] * (1.0 + resid)
    cost = deviation_cost(bid[None, :], actual, direction=direction)
    return float(cost.sum(axis=1).max())


def test_no_uncertainty_degenerates_to_forecast():
    """性质1：resid 全 0 → 申报 ≈ 预测值。"""
    fc = _fc()
    zeros = np.zeros((50, T))
    bid = regret_robust_bid(fc, zeros)
    assert bid.shape == (T,)
    assert np.allclose(bid, fc, atol=1e-9), np.max(np.abs(bid - fc))


def test_worst_cost_no_worse_than_box_and_det():
    """性质2a：regret 的最坏偏差成本不劣于 box 与 det（regret 直接最小化最坏成本）。

    说明：按任务期望「最坏成本 box ≥ regret ≥ mean_robust」实测并不完全成立——
    regret 直接优化最坏偏差成本，其最坏成本反而常低于 mean_robust（见交付报告）。
    本测试只断言可证且稳健的部分：regret ≤ box，regret ≤ det。
    """
    fc = _fc()
    resid = _resid(seed=0)
    wc_det = _worst_cost(deterministic_bid(fc), fc, resid)
    wc_box = _worst_cost(box_robust_bid(fc, resid, -1), fc, resid)
    wc_reg = _worst_cost(regret_robust_bid(fc, resid, direction=-1), fc, resid)
    assert wc_reg <= wc_box + 1e-6, (wc_reg, wc_box)
    assert wc_reg <= wc_det + 1e-6, (wc_reg, wc_det)


def test_conservativeness_bid_level_ordering():
    """性质2b：申报量级保守性排序 box ≤ regret ≤ mean_robust ≤ det（越低越保守）。"""
    fc = _fc()
    for seed in range(6):
        resid = _resid(seed=seed)
        m_box = float(box_robust_bid(fc, resid, -1).mean())
        m_reg = float(regret_robust_bid(fc, resid, direction=-1).mean())
        m_mr = float(mean_robust_bid(fc, resid, 1.0, -1).mean())
        m_det = float(deterministic_bid(fc).mean())
        assert m_box <= m_reg + 1e-6, (seed, m_box, m_reg)
        assert m_reg <= m_mr + 1e-6, (seed, m_reg, m_mr)
        assert m_mr <= m_det + 1e-6, (seed, m_mr, m_det)


def test_monotonicity_uncertainty_doubling():
    """性质3：不确定性放大（resid×2）时，申报与 fc 的偏离不应减小。"""
    fc = _fc()
    resid = _resid(seed=1)
    d1 = np.abs(regret_robust_bid(fc, resid, direction=-1) - fc)
    d2 = np.abs(regret_robust_bid(fc, resid * 2.0, direction=-1) - fc)
    # 逐时段偏离不减小（允许极小的数值误差）
    assert np.all(d2 >= d1 - 1e-9), np.where(d2 < d1 - 1e-9)[0]
    assert d2.mean() >= d1.mean()


def test_floor_cap_and_shape():
    """floor / cap 生效，输出为一维 (T,)。"""
    fc = _fc()
    resid = _resid(seed=2)
    lo, hi = 4.0, 9.0
    bid = regret_robust_bid(fc, resid, floor=lo, cap=hi)
    assert bid.shape == (T,)
    assert np.all(bid >= lo - 1e-9)
    assert np.all(bid <= hi + 1e-9)


def test_day_ahead_bid_regret_branch():
    """method='regret' 分支可用：p_bid = pv + wt - load，且其它分支行为不变。"""
    fc_pv = _fc()
    fc_wt = 0.5 * _fc()
    fc_ld = 2.0 + 0.2 * _fc()
    r_pv = _resid(seed=3, scale=0.15)
    r_wt = _resid(seed=4, scale=0.15)
    r_ld = _resid(seed=5, scale=0.10)
    cfg_vpp = {}

    out = day_ahead_bid(None, fc_pv, fc_wt, fc_ld, r_pv, r_wt, r_ld,
                        cfg_vpp, method='regret')
    p_bid = out['p_bid']
    assert p_bid.shape == (T,)
    assert np.all(np.isfinite(p_bid))
    assert np.allclose(p_bid, out['pv_rob'] + out['wt_rob'] - out['load_rob'])

    # 其它方法分支不受影响：det 仍等于预测净出力
    det = day_ahead_bid(None, fc_pv, fc_wt, fc_ld, r_pv, r_wt, r_ld,
                        cfg_vpp, method='det')
    assert np.allclose(det['p_bid'], fc_pv + fc_wt - fc_ld)
