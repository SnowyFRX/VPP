# -*- coding: utf-8 -*-
"""评价指标：净收益、电压越限时长、线路过载次数、碳缺额、系统排放、计算时间、CVaR。

指标同时按「主体」和「系统」两个层面统计（申报书 2.7 的要求）。
"""
import numpy as np


def voltage_violation(v_pu, vmin=0.93, vmax=1.07):
    """返回 (越限节点-时段数, 越限时长小时, 最大越限量)。"""
    under = v_pu < vmin
    over = v_pu > vmax
    n_viol = int(np.sum(under) + np.sum(over))
    amount = 0.0
    if np.any(under):
        amount = max(amount, float(np.max(vmin - v_pu[under])))
    if np.any(over):
        amount = max(amount, float(np.max(v_pu[over] - vmax)))
    return n_viol, amount


def line_overload_ratio(loading):
    """loading: 支路负载率数组 (n_br, T)。返回 (过载次数, 最大负载率)。"""
    cnt = int(np.sum(loading > 1.0))
    mx = float(np.max(loading)) if loading.size else 0.0
    return cnt, mx


def cvar(losses, alpha=0.95):
    """条件风险价值：最差 (1-alpha) 分位的均值。

    losses 是「损失」序列（越大越差），如负收益。
    """
    x = np.sort(np.asarray(losses, dtype=float))[::-1]
    k = max(1, int(np.ceil((1.0 - alpha) * len(x))))
    return float(np.mean(x[:k]))


def summarize(profit_by_agent, v_pu_series, loading_series, carbon_shortfall,
              emission, runtime_s, dt_h=0.25):
    """汇总一份指标字典。"""
    n_viol, v_amount = voltage_violation(np.asarray(v_pu_series))
    n_over, mx_load = line_overload_ratio(np.asarray(loading_series))
    total_profit = float(np.sum(profit_by_agent))
    return dict(
        profit_total=total_profit,
        profit_by_agent=[float(x) for x in profit_by_agent],
        v_viol_count=n_viol,
        v_viol_hours=n_viol * dt_h,
        v_viol_amount=v_amount,
        line_overload_count=n_over,
        line_max_loading=mx_load,
        carbon_shortfall=float(carbon_shortfall),
        emission=float(emission),
        runtime_s=float(runtime_s),
    )
