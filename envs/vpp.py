# -*- coding: utf-8 -*-
"""VPP 内部资源模型（仿真器，不是优化器）。

对应申报书：
    式(1) 功率平衡   P_PV+P_WT+P_MT+P_dis+P_DR+P_buy = P_load+P_ch+P_sell+P_curt
                （申报书原式缺 P_DR 项，代码已含，见 test_vpp_power_balance）
    式(5) 燃气容量与爬坡
    式(6) 储能能量递推与 SOC 边界
    式(7) 可调负荷（需求响应）能力与全天能量中性
    式(8) 碳排放 e = ε_MT·P_MT·Δt + ε_grid·P_buy·Δt

单位约定：功率 MW（配置里 MW 折算后），能量 MWh，时间步 dt 小时。
"""
import numpy as np


class VPP:
    def __init__(self, cfg, common, carbon_cfg):
        s = common['scale']
        self.id = cfg['id']
        self.node = cfg['node']

        self.pv_cap = cfg['pv'] * s          # MW
        self.wt_cap = cfg['wt'] * s
        self.mt_cap = cfg['mt'] * s
        self.ess_p = cfg['ess_p'] * s
        self.ess_e = cfg['ess_e'] * s
        self.dr_cap = cfg['dr'] * s

        self.eta_ch = common['ess_eta_ch']
        self.eta_dis = common['ess_eta_dis']
        self.soc_min = common['ess_soc_min']
        self.soc_max = common['ess_soc_max']
        self.soc_init = common['ess_soc_init']
        self.soc_end = common['ess_soc_end']
        self.mt_ramp = common['mt_ramp_ratio'] * self.mt_cap
        self.mt_cost_a = common['mt_cost_a']
        self.mt_cost_b = common['mt_cost_b']
        self.dr_cost = common['dr_cost']

        self.eta_mt = carbon_cfg['eta_mt']
        self.eta_grid = carbon_cfg['eta_grid']

        # 内部负荷基准（MW），按新能源装机的比例给定
        self.load_base = (self.pv_cap + self.wt_cap) * common['load_ratio']

        self.reset()

    # ------------------------------------------------------------------ 状态
    def reset(self, soc0=None):
        self.soc = self.soc_init if soc0 is None else soc0
        self.p_mt_prev = 0.0
        self.e_ess = self.soc * self.ess_e
        self.dr_used = 0.0      # 累计已用 DR 电量（MWh），用于能量中性约束
        self.carbon_hold = 0.0  # 碳配额持仓（t）
        self.emission_cum = 0.0

    def state(self):
        return dict(
            soc=self.soc,
            p_mt_prev=self.p_mt_prev,
            dr_used=self.dr_used,
            carbon_hold=self.carbon_hold,
            emission_cum=self.emission_cum,
        )

    # ------------------------------------------------------------ 资源可用量
    def available(self, pv_avail, wt_avail, load):
        return dict(pv=pv_avail, wt=wt_avail, load=load,
                    mt_max=self.mt_cap,
                    mt_ramp_up=min(self.mt_cap, self.p_mt_prev + self.mt_ramp),
                    mt_ramp_dn=max(0.0, self.p_mt_prev - self.mt_ramp),
                    dr_max=self.dr_cap,
                    ess_dis_max=min(self.ess_p, (self.e_ess - self.soc_min * self.ess_e) * self.eta_dis),
                    ess_ch_max=min(self.ess_p, (self.soc_max * self.ess_e - self.e_ess) / self.eta_ch))

    # --------------------------------------------------------------- 一步仿真
    def step(self, dt, pv_avail, wt_avail, load, action):
        """按动作执行一步。action 是七类连续动作的字典（已裁剪到 [-1,1]）。

        返回 (净注入 MW, 明细 dict)。
        """
        a = action
        cap = self.available(pv_avail, wt_avail, load)

        # 储能：动作正=放电，负=充电
        ess = float(np.clip(a['ess'], -1.0, 1.0))
        if ess >= 0:
            p_dis = ess * cap['ess_dis_max']
            p_ch = 0.0
        else:
            p_dis = 0.0
            p_ch = -ess * cap['ess_ch_max']

        # 需求响应：动作正=削减负荷（等效增发），负=回补；受 DR 容量限制
        dr = float(np.clip(a['dr'], -1.0, 1.0)) * cap['dr_max']

        # 燃气：由「目标净注入」反推。
        # 物理逻辑：PV/WT 优先消纳，储能与 DR 按动作执行，燃气作为可控兜底补齐缺口，
        # 因此燃气出力不是一个独立动作，而是 p_bid 的结果（申报书七类动作中无独立燃气项）。
        net_target = float(np.clip(a['p_bid'], -1.0, 1.0)) * (self.pv_cap + self.wt_cap + self.mt_cap)

        # 光伏/风机：可用即用，动作可下调（弃电）
        curtail = float(np.clip(a.get('curtail', 0.0), 0.0, 1.0))
        p_pv = pv_avail * (1.0 - curtail)
        p_wt = wt_avail * (1.0 - curtail)

        # 缺口由燃气补：p_mt = 目标净注入 + 内部需求 - 已有供给
        p_mt_req = net_target + load + p_ch - (p_pv + p_wt + p_dis + dr)
        p_mt = float(np.clip(p_mt_req, cap['mt_ramp_dn'], cap['mt_ramp_up']))

        # 内部平衡：缺口由购电补，盈余售出
        supply = p_pv + p_wt + p_mt + p_dis + dr
        demand = load + p_ch
        net = supply - demand                     # 正=售出，负=购电
        p_sell = max(0.0, net)
        p_buy = max(0.0, -net)

        # 状态更新
        self.e_ess = self.e_ess + (self.eta_ch * p_ch - p_dis / self.eta_dis) * dt
        self.e_ess = float(np.clip(self.e_ess, self.soc_min * self.ess_e, self.soc_max * self.ess_e))
        self.soc = self.e_ess / self.ess_e
        self.p_mt_prev = p_mt
        self.dr_used += dr * dt

        # 排放与配额
        em = self.eta_mt * p_mt * dt + self.eta_grid * p_buy * dt
        self.emission_cum += em

        info = dict(p_pv=p_pv, p_wt=p_wt, p_mt=p_mt, p_dis=p_dis, p_ch=p_ch,
                    dr=dr, p_buy=p_buy, p_sell=p_sell, net=net,
                    emission=em, soc=self.soc, e_ess=self.e_ess,
                    curtail=curtail, dr_used=self.dr_used,
                    mt_ramp=cap['mt_ramp_up'])
        return net, info

    # ------------------------------------------------------------ 成本与收益
    def mt_cost(self, p_mt, dt):
        """燃气运行成本（元）。线性 + 二次项，体现边际成本递增。"""
        p_kw = p_mt * 1000.0
        return (self.mt_cost_a * p_kw + self.mt_cost_b * p_kw ** 2 / 1000.0) * (dt if dt else 1.0)

    def revenue(self, p_sell, p_buy, dt, c_sell, c_buy, dr=0.0):
        """电力现货收支（元）。"""
        return ((c_sell * p_sell - c_buy * p_buy) * 1000.0
                - self.dr_cost * abs(dr) * 1000.0) * dt
