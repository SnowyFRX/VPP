# -*- coding: utf-8 -*-
"""日内 96 步多智能体环境（Gymnasium 风格）。

接口约定（与申报书 2.13 的 JSON 字段表一一对应）：
    reset(scenario) -> obs: dict{agent_id: ndarray}
    step(actions: dict{agent_id: ndarray}) -> (obs, rewards, terminated, truncated, info)

七类连续动作（每类裁剪到 [-1,1]，环境按设备能力再裁剪）：
    [0] p_bid      电力申报量（相对可交易边界）
    [1] bid_inter  报价截距
    [2] bid_slope  报价斜率
    [3] ess        储能充放电（正=放）
    [4] dr         需求响应（正=削减负荷）
    [5] q_support  无功调节
    [6] carbon     碳配额需求残差

info 字段（与 2.13 一致）：
    time, vppid, nodeid, PDA, PID, lambdaDA, lambdaID, Chold, Ctrade,
    SOC, DRrebound, Vmin, Vmax, violationflag
"""
import numpy as np

import copy

try:
    import gymnasium as gym
    from gymnasium import spaces
    _GYM = True
except Exception:                                    # 允许无 gymnasium 运行
    gym = object
    spaces = None
    _GYM = False

from envs import config as C
from envs import distflow as df
from envs.distflow import VMAX, VMIN
from envs.carbon_market import CarbonMarket, carbon_adjusted_price
from envs.ieee33 import load_network
from envs.vpp import VPP


ACTION_DIM = 7
ACTION_NAMES = ['p_bid', 'bid_inter', 'bid_slope', 'ess', 'dr', 'q_support', 'carbon']


def _profile_24h(kind, cfg_scn, rng, mult):
    """生成 24 点基准曲线（归一化 0..1）。

    负荷采用**双峰**形状（早高峰约 9 点、晚高峰约 19 点），而不是正午单峰：
    配电网的真实日负荷就是双峰，傍晚负荷最高。用单峰会导致电压只在中午
    一个点跨过临界，约束「绑定」表现为孤立的一格，图上像一根针——
    那是曲线形状造成的假象，不是电网行为。
    """
    h = np.arange(24)
    if kind == 'load':
        base = 0.52
        base = base + 0.26 * np.exp(-((h - 9.0) / 2.6) ** 2)      # 早高峰
        base = base + 0.42 * np.exp(-((h - 19.0) / 2.4) ** 2)     # 晚高峰（最高）
    elif kind == 'pv':
        base = np.clip(np.sin((h - 6) / 12 * np.pi), 0, None) ** 1.4
    else:  # wt
        base = 0.45 + 0.25 * np.sin(h / 24 * 4 * np.pi) + 0.10 * rng.standard_normal(24)
        base = np.clip(base, 0.05, 1.0)
    return np.clip(base * mult, 0.0, 1.5)


def build_scenario(name, cfg_scn, rng):
    """构造一个 24 点场景：load / pv / wt 的归一化曲线 + 乘子。"""
    m = cfg_scn['multipliers'][name]
    return dict(
        name=name,
        load=_profile_24h('load', cfg_scn, rng, m['load']),
        pv=_profile_24h('pv', cfg_scn, rng, m['pv']),
        wt=_profile_24h('wt', cfg_scn, rng, m['wt']),
        carbon_mult=m['carbon'],
    )


def to_96(curve24):
    """24 点 -> 96 点（线性插值，每 15 分钟）。"""
    h = np.arange(24)
    h96 = np.arange(96) / 4.0
    return np.interp(h96, h, curve24)


class MarketEnv(gym.Env if _GYM else object):
    """多 VPP 日内滚动环境。"""

    metadata = {'render_modes': []}

    def __init__(self, cfg_net=None, cfg_vpp=None, cfg_carbon=None, cfg_scn=None,
                 scenario='normal', seed=42, dt=0.25, use_ac_flow=True,
                 enable_network=True, enable_carbon=True):
        self.cfg_net = cfg_net or C.load_network_cfg()
        self.cfg_vpp = cfg_vpp or C.load_vpp_cfg()
        self.cfg_carbon = cfg_carbon or C.load_carbon_cfg()
        self.cfg_scn = cfg_scn or C.load_scenario_cfg()
        self.dt = dt
        self.use_ac_flow = use_ac_flow
        self.enable_network = bool(enable_network)
        self.enable_carbon = bool(enable_carbon)
        self.rng = np.random.default_rng(seed)

        self.net = load_network(C.ROOT)
        self.n_agents = len(self.cfg_vpp['vpps'])
        self.nodes = [v['node'] - 1 for v in self.cfg_vpp['vpps']]
        self.T = int(self.cfg_net['T_id'])
        self.windows = list(self.cfg_carbon['windows'])

        # VPP 聚合的是「该节点原有的用户负荷」，所以潮流校验时要把这些节点的
        # 原始负荷置零，再由 VPP 的净注入体现——否则 VPP 内部负荷会被重复计算，
        # 相当于凭空多出 2 MW 负荷，电压会被压到 0.9 以下。
        self.net_eff = copy.deepcopy(self.net)
        for n in self.nodes:
            self.net_eff.p_load[n] = 0.0
            self.net_eff.q_load[n] = 0.0

        self.vpps = [VPP(v, self.cfg_vpp, self.cfg_carbon) for v in self.cfg_vpp['vpps']]
        # 碳市场基准排放（用一次粗估作免费配额基准）
        self.carbon = CarbonMarket(self.cfg_carbon, emission_baseline_t=self._baseline_emission())

        self.scenario_name = scenario
        self.scn = None
        self.t = 0
        self.obs_dim = 14

        if _GYM:
            self.action_space = spaces.Box(low=-1.0, high=1.0,
                                           shape=(self.n_agents, ACTION_DIM), dtype=np.float32)
            self.observation_space = spaces.Box(low=-10.0, high=10.0,
                                                shape=(self.n_agents, self.obs_dim), dtype=np.float32)

    # ------------------------------------------------------------------ 基线
    def _baseline_emission(self):
        """粗估全天排放（t），仅用于定免费配额基准。"""
        em = 0.0
        for v in self.cfg_vpp['vpps']:
            s = self.cfg_vpp['scale']
            em += self.cfg_carbon['eta_mt'] * (v['mt'] * s) * 0.5 * 24
            em += self.cfg_carbon['eta_grid'] * (v['pv'] * s * 0.4) * 24
        return max(em, 1.0)

    # ---------------------------------------------------------------- reset
    def reset(self, seed=None, options=None):
        if seed is not None:
            self.rng = np.random.default_rng(seed)
        name = (options or {}).get('scenario', self.scenario_name)
        self.scenario_name = name
        self.scn = build_scenario(name, self.cfg_scn, self.rng)

        # 每个 episode 都重新建立碳市场，避免价格、库存和历史跨回合泄漏。
        self.carbon = CarbonMarket(self.cfg_carbon,
                                   emission_baseline_t=self._baseline_emission())

        self.load96 = to_96(self.scn['load']) * self.net.p_load.sum() / 1000.0  # MW 总量
        self.pv96 = to_96(self.scn['pv'])
        self.wt96 = to_96(self.scn['wt'])
        self._prep_avail()

        self._last_vmin = 1.0
        self._last_vmax = 1.0
        self._last_violation = 0.0

        for v in self.vpps:
            v.reset()
        # 初始配额 = 基准排放 × 免费比例，按装机分摊
        s = self.cfg_vpp['scale']
        caps = np.array([(v['pv'] + v['wt'] + v['mt']) * s for v in self.cfg_vpp['vpps']])
        share = caps / caps.sum()
        total_allow = self.carbon.total_allowance
        for i, v in enumerate(self.vpps):
            v.carbon_hold = float(total_allow * share[i])

        self.t = 0
        self.records = []
        self.profit = np.zeros(self.n_agents)
        self._market_profit = np.zeros(self.n_agents)
        self._carbon_cash_cum = 0.0
        self._carbon_penalty = 0.0
        self._carbon_shortfall = np.zeros(self.n_agents)
        self.v_series = []
        self.loading_series = []
        self.carbon_trades = []
        return self._obs(), {}

    # ------------------------------------------------------------------ obs
    def _obs(self):
        T = self.T
        t = min(self.t, T - 1)
        lam_da = self._lambda_series[t]
        obs = np.zeros((self.n_agents, self.obs_dim))
        for i, v in enumerate(self.vpps):
            obs[i, 0] = v.soc
            obs[i, 1] = v.p_mt_prev / max(v.mt_cap, 1e-6)
            obs[i, 2] = v.dr_used / max(v.dr_cap * 4.0, 1e-6)
            obs[i, 3] = v.carbon_hold / max(self.carbon.total_allowance, 1e-6)
            obs[i, 4] = lam_da / 1000.0
            obs[i, 5] = self.carbon.price / 100.0
            obs[i, 6] = t / T
            obs[i, 7] = self.carbon.price / 100.0 - 0.8
            obs[i, 8] = float(t in self.windows)
            obs[i, 9] = self._last_vmin
            obs[i, 10] = self._last_vmax
            obs[i, 11] = self._last_violation
            obs[i, 12] = self._avail_pv[i, t] / max(v.pv_cap, 1e-6)
            obs[i, 13] = self._avail_load[i, t] / max(v.load_base * 1.5, 1e-6)
        return obs

    # ----------------------------------------------------------------- step
    def step(self, actions):
        t = self.t
        a_all = np.asarray(actions, dtype=float).reshape(self.n_agents, ACTION_DIM)
        a_all = np.clip(a_all, -1.0, 1.0)

        pnet = np.zeros(self.n_agents)
        infos = []
        for i, v in enumerate(self.vpps):
            a = dict(zip(ACTION_NAMES, a_all[i]))
            net_mw, info = v.step(self.dt, self._avail_pv[i, t], self._avail_wt[i, t],
                                  self._avail_load[i, t], a)
            pnet[i] = net_mw
            infos.append(info)

        # ---- 上层电力出清（用申报量作为边界）----
        bid = np.maximum(np.abs(pnet), 1e-3) * 1000.0           # kW
        c_net = self.cfg_net
        lam_da = float(self._lambda_series[t])
        clear = self._clear(pnet, bid, t)

        # ---- 交流潮流校验 ----
        v_min, v_max, viol = self._check_flow(pnet)
        self._last_vmin, self._last_vmax, self._last_violation = v_min, v_max, viol

        # ---- 碳窗口：只在 8:00 / 16:00 / 22:00 撮合（无碳耦合基线关闭撮合）----
        cprice = self.carbon.price
        carbon_cash = 0.0
        carbon_cash_by_agent = np.zeros(self.n_agents)
        if self.enable_carbon and t in self.windows:
            # 场景 carbon 乘子放大配额需求；与日前脚本采用同一口径。
            demand = np.array([max(0.0, -v.carbon_hold + v.emission_cum * 1.05) / 24.0 + 0.1
                               for v in self.vpps]) * float(self.scn['carbon_mult'])
            supply = np.array([max(0.0, v.carbon_hold - v.emission_cum) / 48.0 for v in self.vpps])
            cprice, traded, dr_, sr_ = self.carbon.clear(demand, supply, w_idx=t)
            for i, v in enumerate(self.vpps):
                buy = demand[i] * dr_
                sell = supply[i] * sr_
                v.carbon_hold += buy - sell
                # 现金流成本口径：买入为正、卖出为负（卖配额形成收入）。
                cash = cprice * (buy - sell)
                carbon_cash += cash
                carbon_cash_by_agent[i] = cash
                self.profit[i] -= cash
                self.carbon_trades.append(dict(t=t, vpp=i + 1, price=cprice,
                                               buy=buy, sell=sell, cash=cash))
        self._carbon_cash_cum += carbon_cash

        # ---- 收益 ----
        for i, v in enumerate(self.vpps):
            info = infos[i]
            rev = v.revenue(info['p_sell'], info['p_buy'], self.dt,
                            c_net['c_sell'], clear['lmp_kwh'][self.nodes[i]],
                            dr=info['dr'])
            cost = v.mt_cost(info['p_mt'], self.dt)
            self.profit[i] += rev - cost
            self._market_profit[i] += rev - cost

        dr_cost = float(sum(v.dr_cost * abs(infos[i]['dr']) * 1000.0 * self.dt
                            for i, v in enumerate(self.vpps)))

        # 日末碳缺额结算：排放超过持仓的部分按 short_penalty 收费（无碳耦合仅统计缺额，不计入奖励/惩罚）。
        carbon_penalties = np.zeros(self.n_agents)
        if self.t + 1 >= self.T:
            self._carbon_shortfall = np.array([
                max(0.0, v.emission_cum - v.carbon_hold) for v in self.vpps])
            if self.enable_carbon:
                carbon_penalties = np.array([
                    self.carbon.settle(float(x)) for x in self._carbon_shortfall])
                self.profit -= carbon_penalties
                self._carbon_penalty += float(carbon_penalties.sum())
        carbon_penalty = float(carbon_penalties.sum())

        # ---- 电压/线路惩罚进奖励；碳缺额已在上方进入结算 ----
        if self.enable_network:
            pen_v = 1000.0 * max(0.0, VMIN - v_min) + 1000.0 * max(0.0, v_max - VMAX)
        else:
            pen_v = 0.0
        rewards_market = rev_cost_reward(self, infos, clear, pen_v, c_net,
                                         penalize_line=self.enable_network)
        rewards = (rewards_market - carbon_cash_by_agent / 1000.0
                   - carbon_penalties / 1000.0)

        self.v_series.append((v_min, v_max))
        self.loading_series.append(clear['loading'])
        self.records.append(dict(t=t, pnet=pnet, lmp=clear['lmp_kwh'],
                                 cprice=cprice, v_min=v_min, v_max=v_max,
                                 violation=viol,
                                 carbon_cash=float(carbon_cash),
                                 carbon_cash_cum=float(self._carbon_cash_cum),
                                 carbon_penalty=carbon_penalty,
                                 carbon_shortfall_total=float(self._carbon_shortfall.sum()),
                                 dr_cost=dr_cost,
                                 market=float(self._market_profit.sum()),
                                 profit_total=float(self.profit.sum())))

        self.t += 1
        terminated = self.t >= self.T
        info = self._info(t, pnet, clear, cprice, v_min, v_max, viol,
                          carbon_penalty=carbon_penalty,
                          reward_electricity=float(rewards_market.sum()),
                          carbon_cash=carbon_cash)
        obs = self._obs() if not terminated else np.zeros((self.n_agents, self.obs_dim))
        return obs, rewards, terminated, False, info

    # -------------------------------------------------------------- 出清
    def _clear(self, pnet_mw, bid_kw, t):
        from day_ahead.clearing import clear_market
        cfg = dict(self.cfg_net)
        if not self.enable_network:
            # 无网络约束（铜板市场）：不执行网络限值出清，统一基准电价；
            # 但仍用线性化潮流估算真实支路负载，供事后安全指标对比。
            c_grid = float(cfg.get('c_grid', 0.45))
            inj = np.zeros(self.net.n_bus)
            for i, n in enumerate(self.nodes):
                inj[n] += pnet_mw[i] * 1000.0
            scale = self.load96[t] * 1000.0 / max(self.net.p_load.sum(), 1e-9)
            p_pu = (self.net_eff.p_load * scale - inj) / 1000.0 / self.net.base_mva
            q_pu = (self.net_eff.q_load * scale) / 1000.0 / self.net.base_mva
            p_sum, q_sum = self.net.subtree_load(p_pu, q_pu)
            p_br_pu = p_sum[self.net.t]
            q_br_pu = q_sum[self.net.t]
            r_pu = self.net.r / self.net.z_base
            x_pu = self.net.x / self.net.z_base
            v_root = float(cfg.get('v_root', 1.0))
            v2 = np.full(self.net.n_bus, v_root ** 2)
            for n in self.net.order[1:]:
                b = self.net.parent_branch[n]
                v2[n] = v2[self.net.f[b]] - 2.0 * (r_pu[b] * p_br_pu[b] + x_pu[b] * q_br_pu[b])
            smax_eff_pu = self.net.smax * float(cfg.get('smax_scale', 1.0))
            loading = np.abs(p_br_pu) / np.maximum(smax_eff_pu, 1e-9)
            return dict(lmp_kwh=np.full(self.net.n_bus, c_grid),
                        pbr_pu=p_br_pu, v2=v2, loading=loading, ok=True,
                        relax_v=0.0, relax_l=0.0)
        lam = float(self._lambda_series[t])
        # 含碳边际电价（元/kWh）：燃料/购电基准 + 碳成本。
        # 注意单位：_lambda_series 是元/MWh，clear_market 的 bid_price 要元/kWh。
        # 早期直接传 元/MWh 当 元/kWh（差 1000 倍），被 clearing 的 LMP 保护掩盖，
        # 此处统一改为由含碳基准价计算，与日前脚本同口径。
        cfg['c_grid'] = carbon_adjusted_price(
            cfg.get('c_grid', 0.45),
            float(self.cfg_carbon['eta_grid']),
            self.carbon.price)
        bid_price = float(cfg['c_grid'])
        bids = np.full(self.n_agents, bid_price)
        # 本时段的节点负荷（VPP 节点已置零，由净注入体现）
        scale = self.load96[t] * 1000.0 / max(self.net.p_load.sum(), 1e-9)
        pl = self.net_eff.p_load * scale
        ql = self.net_eff.q_load * scale
        ub = np.maximum(bid_kw, 1.0)
        lb = -np.maximum(bid_kw, 1.0)
        r = clear_market(self.net, self.nodes, bids, lb, ub, pl, ql, cfg)
        if not r['ok']:
            # 退化处理：用线性化潮流估一个可行点
            v2 = df.solve_distflow(self.net, pnet_mw * 1000.0)
            return dict(lmp_kwh=np.full(self.net.n_bus, lam), pbr_pu=np.zeros(self.net.n_br),
                        v2=v2, loading=np.zeros(self.net.n_br), ok=False,
                        relax_v=0.0, relax_l=0.0)
        pbr = np.abs(r['pbr_pu']) * self.net.base_mva * 1000.0     # kVA 近似
        loading = pbr / max(cfg['smax_kva'], 1e-9)
        return dict(lmp_kwh=r['lmp'], pbr_pu=r['pbr_pu'], v2=r['v2'],
                    loading=loading, ok=True, relax_v=r['relax_v'], relax_l=r['relax_l'])

    def _check_flow(self, pnet_mw):
        """AC 潮流校验，返回 (vmin, vmax, 越限标记)。

        用 net_eff：VPP 节点的原始负荷已置零，净注入即代表该节点的实际供需。
        """
        inj = np.zeros(self.net.n_bus)
        for i, n in enumerate(self.nodes):
            inj[n] += pnet_mw[i] * 1000.0
        if self.use_ac_flow:
            v, ok = self.net_eff.solve_power_flow(
                p_net_kw=inj, v_root=float(self.cfg_net.get('v_root', 1.0)))
        else:
            v2 = df.solve_distflow(self.net_eff, inj)
            v = np.sqrt(np.maximum(v2, 1e-6))
            ok = True
        viol = int(np.any(v < VMIN) or np.any(v > VMAX))
        return float(v.min()), float(v.max()), viol

    # --------------------------------------------------------------- info
    def _info(self, t, pnet, clear, cprice, vmin, vmax, viol,
              carbon_penalty=0.0, reward_electricity=0.0, carbon_cash=0.0):
        return dict(
            time=t, dt=self.dt,
            vppid=list(range(1, self.n_agents + 1)),
            nodeid=[n + 1 for n in self.nodes],
            Pnet_MW=pnet.tolist(),
            lambdaDA=float(self._lambda_series[t]),
            lambdaID=clear['lmp_kwh'].tolist(),
            carbon_price=float(cprice),
            Chold=[float(v.carbon_hold) for v in self.vpps],
            SOC=[float(v.soc) for v in self.vpps],
            emission=[float(v.emission_cum) for v in self.vpps],
            Vmin=vmin, Vmax=vmax,
            violationflag=viol,
            relax_v=clear.get('relax_v', 0.0),
            carbon_shortfall_total=float(self._carbon_shortfall.sum()),
            carbon_penalty=float(carbon_penalty),
            carbon_cash=float(carbon_cash),
            reward_electricity=float(reward_electricity),
            profit_total=float(self.profit.sum()),
        )

    # ------------------------------------------------------------ 辅助属性
    @property
    def _lambda_series(self):
        """96 点基准边际电价（元/MWh），用于观测归一化。

        去掉早期的人为正弦曲线（λ = 0.45 + 0.15·sin(...)）：
        那条正弦会在个别时段制造与网络约束无关的价格起伏。
        真实边际成本由 _clear() 里的含碳基准价决定。
        """
        if not hasattr(self, '_lam96'):
            base = np.full(24, 0.45)
            self._lam96 = to_96(base) * 1000.0     # 元/MWh
        return self._lam96

    def _prep_avail(self):
        """预计算各 VPP 的 PV/WT/负荷 96 点可用量（MW）。

        VPP 的内部负荷取该节点原始负荷（VPP 聚合的就是这批用户），
        因此潮流校验时该节点原始负荷置零、由净注入体现，不重复计算。
        """
        pv = np.zeros((self.n_agents, self.T))
        wt = np.zeros((self.n_agents, self.T))
        ld = np.zeros((self.n_agents, self.T))
        for i, v in enumerate(self.vpps):
            pv[i] = self.pv96 * v.pv_cap
            wt[i] = self.wt96 * v.wt_cap
            ld[i] = self.load96 * (self.net.p_load[self.nodes[i]] / 1000.0)
        self._avail_pv, self._avail_wt, self._avail_load = pv, wt, ld


def rev_cost_reward(env, infos, clear, pen_v, c_net, penalize_line=True):
    """奖励 = 本地净收益 - 电压/线路越限惩罚 - 碳缺额惩罚。"""
    r = np.zeros(env.n_agents)
    for i, v in enumerate(env.vpps):
        info = infos[i]
        rev = v.revenue(info['p_sell'], info['p_buy'], env.dt,
                        c_net['c_sell'], clear['lmp_kwh'][env.nodes[i]],
                        dr=info['dr'])
        cost = v.mt_cost(info['p_mt'], env.dt)
        r[i] = (rev - cost) / 1000.0          # 元 -> 千元，稳定量纲
    r -= pen_v
    if penalize_line:
        over = float(np.sum(np.clip(clear['loading'] - 1.0, 0, None)))
        r -= 200.0 * over
    return r
