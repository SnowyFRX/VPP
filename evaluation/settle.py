# -*- coding: utf-8 -*-
"""电碳结算（式13、式14）。

式(13) 电力结算：Cash_E = Σ[ λ^DA·P^DA + λ^ID·(P^ID - P^DA) + λ^imb·ΔP^imb ]
    设计要点：日前合同按合同价结算，日内调整只对「与日前合同之差」按日内价结算，
    实际偏差再按偏差价结算 —— 避免同一电量重复结算。

式(14) 碳结算：Cash_C = Σ λ^C·ΔC_w - ρ_short·Short_T
"""


def settle_electricity(p_da, p_id, p_real, lam_da, lam_id, lam_imb, dt=1.0):
    """返回 (总现金流 元, 明细 dict)。

    参数均为 seq（长度 T）或标量；功率单位 MW，价格 元/kWh。
    """
    n = len(p_da)
    cash = 0.0
    parts = dict(da=0.0, id_adj=0.0, imb=0.0)

    def _at(x, i):
        """价格允许传标量或逐时段序列，统一取值，避免接口不一致。"""
        return x[i] if hasattr(x, '__len__') else x

    for t in range(n):
        da = p_da[t]
        idp = p_id[t]
        real = p_real[t]
        # 日前合同电量
        c_da = _at(lam_da, t) * da * 1000.0 * dt
        # 日内调整量（只对差额结算）
        adj = idp - da
        c_id = _at(lam_id, t) * adj * 1000.0 * dt
        # 实际与日内计划的偏差
        imb = real - idp
        c_imb = _at(lam_imb, t) * imb * 1000.0 * dt
        parts['da'] += c_da
        parts['id_adj'] += c_id
        parts['imb'] += c_imb
        cash += c_da + c_id + c_imb
    return cash, parts


def check_no_double_count(p_da, p_id, p_real, lam_da, lam_id, lam_imb, dt=1.0):
    """自检：当日价=日内价=偏差价=1 时，总现金流应等于 Σ p_real·dt·1000。

    这是防「同一电量重复结算」的一致性检验。
    """
    T = len(p_da)
    one = [1.0] * T
    cash, _ = settle_electricity(p_da, p_id, p_real, one, one, 1.0, dt)
    expect = sum(p_real) * 1000.0 * dt
    return cash, expect, abs(cash - expect) < 1e-6 * max(1.0, abs(expect))


def settle_carbon(trade_volume_t, trade_price, shortfall_t, short_penalty):
    """碳结算：窗口交易现金流 - 日末缺额惩罚（元）。"""
    flow = sum(v * p for v, p in zip(trade_volume_t, trade_price))
    penalty = max(0.0, shortfall_t) * short_penalty
    return flow - penalty, dict(trade=flow, penalty=penalty)
