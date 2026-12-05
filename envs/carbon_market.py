# -*- coding: utf-8 -*-
"""碳市场：撮合 + 带阻尼的价格反馈。

对应申报书：
    式(15)  Σ C_buy,i,w - Σ C_sell,i,w = C_ext,w + C_inv,w
    式(16)  λ_w = λ_{w-1} + κ (D_w - S_w) / S_w

说明：这是带阻尼的启发式协调，不宣称求出严格的主从博弈均衡（申报书已如此声明）。
"""
import numpy as np


def carbon_adjusted_price(c_grid, eta_grid, carbon_price):
    """含碳边际成本（元/kWh）= 燃料/购电基准成本 + 碳成本。

    单位推导：
        eta_grid  : tCO2/MWh
        carbon_price : 元/t
        eta_grid × price = 元/MWh，再 /1000 得 元/kWh

    示例：eta_grid=0.5366、碳价 80 元/t → 碳成本 0.0429 元/kWh。
    若基准 0.45，则含碳边际成本约 0.493 元/kWh。
    """
    return float(c_grid) + float(eta_grid) * float(carbon_price) / 1000.0


class CarbonMarket:
    def __init__(self, cfg, emission_baseline_t):
        self.cfg = cfg
        self.price = float(cfg['price_init'])
        self.floor = float(cfg['price_floor'])
        self.cap = float(cfg['price_cap'])
        self.kappa = float(cfg['kappa'])
        self.short_penalty = float(cfg['short_penalty'])
        self.allowance_ratio = float(cfg['allowance_ratio'])
        self.windows = list(cfg['windows'])
        self.ext_ratio = float(cfg['ext_supply'])
        # 免费配额按基准排放量分配（t）
        self.total_allowance = emission_baseline_t * self.allowance_ratio
        self.inventory = 0.0
        self.history = []

    # ------------------------------------------------------------------ 撮合
    def clear(self, demand_t, supply_t, w_idx=None):
        """一个窗口的撮合：统一碳价，内部供给优先成交，外部供给与历史库存补足缺口。

        未成交申报不进入持仓和现金流；内部未成交供给留在 VPP 持仓，不计入市场库存。
        demand_t / supply_t: 各主体的买入/卖出申报量（t）。
        返回 (成交碳价, 总成交量, 买方成交比例, 卖方成交比例)
        """
        D = float(np.sum(demand_t))
        S = float(np.sum(supply_t))
        # 外部新增供给 + 上期库存；内部 VPP 卖方只能卖出自己的申报量。
        ext = self.ext_ratio * D if w_idx is not None and D > 1e-12 else 0.0
        inventory_before = self.inventory
        avail = S + ext + inventory_before
        traded = min(D, avail)

        d_ratio = (traded / D) if D > 1e-12 else 0.0
        # 内部供给优先成交；外部供给与库存只补足内部成交后的缺口。
        internal_sold = min(S, D)
        s_ratio = (internal_sold / S) if S > 1e-12 else 0.0
        external_sold = min(ext, max(0.0, traded - internal_sold))
        inventory_sold = max(0.0, traded - internal_sold - external_sold)

        # 价格反馈（式16）
        if S > 1e-9:
            self.price = self.price + self.kappa * (D - S) / S * self.price * 0.1
        else:
            self.price = self.price * (1.0 + 0.05 * (D > 0))
        self.price = float(np.clip(self.price, self.floor, self.cap))

        # 内部未成交供给仍留在各 VPP 持仓中，不能再计入市场库存。
        # 市场库存只保存外部供给及其历史结余，避免下一窗口重复出售。
        self.inventory = max(0.0, inventory_before + ext
                             - external_sold - inventory_sold)
        self.history.append(dict(w=w_idx, D=D, S=S, traded=traded,
                                 internal_sold=internal_sold,
                                 external_sold=external_sold,
                                 inventory_sold=inventory_sold,
                                 price=self.price, inv=self.inventory))
        return self.price, traded, d_ratio, s_ratio

    def settle(self, shortfall_t):
        """日末结算：对剩余缺额计收惩罚（元）。"""
        return float(max(0.0, shortfall_t) * self.short_penalty)
