# -*- coding: utf-8 -*-
"""日前均值鲁棒申报（式10）。

不确定集 U 取「误差均值的漂移区间」：
    μ ∈ [μ̂ - r·σ , μ̂ + r·σ]
只允许均值在有限范围内向不利方向漂移，不对任意极端场景做最坏准备——
这正是「均值鲁棒」相对传统鲁棒（Box/Wald）不那么保守的地方。

求解采用样本平均近似（SAA）+ 最坏均值漂移解析式：
    申报量 P_bid(t) = 可用量(t) · (1 + μ_worst(t))
其中 μ_worst 取不确定集中对收益最不利的均值。
"""
import numpy as np


def worst_mean_drift(resid, radius, direction):
    """取不确定集中的最不利均值。

    resid : (n_sample, T) 相对误差样本（正值表示实际大于预测）
    direction : +1 表示「越大越不利」（如负荷），-1 表示「越小越不利」（如新能源）
    """
    mu = resid.mean(axis=0)
    half = radius * resid.std(axis=0)
    lo, hi = mu - half, mu + half
    if direction > 0:
        return hi                      # 负荷偏大
    return lo                          # 新能源偏小


def worst_mean_drift_budget(resid, radius, direction, gamma=None):
    """预算不确定集（Bertsimas-Sim 型）：最多 gamma 个时段取最坏，其余取均值。

    背景：`worst_mean_drift` 让 24 个时段**全部**取最坏方向，现实中不会所有
    时段同时最坏，因此申报过度保守。引入不确定预算 Γ 后：

        gamma = 0      -> 全部取均值（等价确定性）
        gamma = T      -> 全部取最坏（等价原行为）
        0 < gamma < T  -> 只让最不利的 gamma 个时段取最坏，其余按均值

    gamma=None 时保持原行为（不改变既有结果）。
    """
    mu = resid.mean(axis=0)
    half = radius * resid.std(axis=0)
    lo, hi = mu - half, mu + half
    worst = hi if direction > 0 else lo
    T = len(mu)

    if gamma is None or gamma >= T:
        return worst                   # 原行为：全时段最坏

    n = int(np.clip(round(float(gamma)), 0, T))
    drift = mu.copy()
    if n > 0:
        # 按「取最坏比取均值更不利」的程度排序，选前 n 个时段
        harm = (worst - mu) if direction > 0 else (mu - worst)
        idx = np.argsort(-harm)[:n]
        drift[idx] = worst[idx]
    return drift


def mean_robust_bid(fc, resid, radius=1.0, direction=-1, cap=None, floor=0.0,
                    gamma=None):
    """均值鲁棒申报量。

    fc : (T,) 预测可用出力
    resid : (n_sample, T) 相对误差样本
    gamma : 不确定预算（参与的时段数）；None = 全部时段最坏（原行为）
    返回 (T,) 申报量
    """
    drift = worst_mean_drift_budget(resid, radius, direction, gamma)
    bid = fc * (1.0 + drift)
    bid = np.maximum(bid, floor)
    if cap is not None:
        bid = np.minimum(bid, cap)
    return bid


def deterministic_bid(fc):
    """确定性申报：直接用预测值（基线）。"""
    return fc.copy()


def box_robust_bid(fc, resid, direction=-1, k=2.0, cap=None):
    """传统鲁棒（Box 不确定集）：对所有样本取最坏值（更保守，基线）。"""
    if direction > 0:
        drift = np.max(resid, axis=0)
    else:
        drift = np.min(resid, axis=0)
    bid = fc * (1.0 + drift)
    bid = np.maximum(bid, 0.0)
    if cap is not None:
        bid = np.minimum(bid, cap)
    return bid + k * 0.0


def deviation_cost(bid, actual, c_imb=1.20, c_dev=0.10, direction=-1):
    """偏差惩罚成本近似（向量化，与项目结算口径一致）。

    偏差 imb = actual - bid：
        imb < 0（真实小于申报，少发/缺额）→ 按 c_imb 重罚
        imb > 0（真实大于申报，多发/多余）→ 按 c_dev 轻罚

    direction=-1：严格按上式（新能源类：申报偏高代价大 → 偏保守向下）
    direction=+1：镜像惩罚（负荷类：申报偏低代价大 → 偏保守向上）

    对 bid 逐元素是凸分段线性；actual 可带样本维，广播后返回同形状成本。
    """
    bid = np.asarray(bid, dtype=float)
    actual = np.asarray(actual, dtype=float)
    imb = actual - bid                      # >0 真实偏大，<0 真实偏小
    pos = np.maximum(imb, 0.0)              # 真实偏大（多发）
    neg = np.maximum(-imb, 0.0)             # 真实偏小（少发）
    if direction < 0:
        return c_dev * pos + c_imb * neg
    return c_imb * pos + c_dev * neg


def regret_robust_bid(fc, resid, c_imb=1.20, c_dev=0.10, floor=0.0, cap=None,
                      n_grid=300, direction=-1):
    """Regret 鲁棒申报：最小化相对「完美信息最优」的最大遗憾。

    数学定义
    --------
    完美信息下已知真实实现 s，最优申报即真实值，事后成本
        cost*(s) = cost(fc·(1+resid[s]), s) = 0   （申报等于真实，偏差为 0）
    采用申报 x 相对场景 s 的遗憾
        regret(s, x) = cost(x, s) − cost*(s) = cost(x, s)
    Regret 鲁棒：min_x max_s regret(s, x)。

    实现
    ----
    成本对 x 是凸分段线性，最坏遗憾对 x 也凸；成本在时段间可分离，
    故逐时段一维网格搜索：在 [min_s fc·(1+resid[s]), max_s fc·(1+resid[s])]
    上取 n_grid 个候选点，各自算 max_s regret，取最小者。简单、稳定、可验证。

    参数
    ----
    fc : (T,) 预测值
    resid : (n_sample, T) 相对误差样本（>0 表示真实大于预测）
    direction : -1 新能源式（申报偏高更贵，偏保守向下）；+1 负荷式（镜像）
    返回 (T,) 申报量（已施加 floor / cap）
    """
    fc = np.asarray(fc, dtype=float)
    resid = np.asarray(resid, dtype=float)
    if resid.ndim == 1:
        resid = resid[None, :]
    T = fc.shape[0]
    bid = np.empty(T, dtype=float)
    ng = max(2, int(n_grid))
    for t in range(T):
        actual = fc[t] * (1.0 + resid[:, t])          # 场景 s 的真实实现
        lo, hi = float(np.min(actual)), float(np.max(actual))
        if hi - lo <= 1e-12:
            bid[t] = lo                                # 无不确定性：退化到真实值
            continue
        grid = np.linspace(lo, hi, ng)
        # 每个候选的最坏遗憾；cost*(s)=0，故 regret = cost(x, s)
        costs = deviation_cost(grid[:, None], actual[None, :],
                               c_imb, c_dev, direction)   # (ng, n_sample)
        worst = np.max(costs, axis=1)
        bid[t] = grid[int(np.argmin(worst))]
    bid = np.maximum(bid, floor)
    if cap is not None:
        bid = np.minimum(bid, cap)
    return bid


def _regret_cost_params():
    """读取 regret 成本参数：c_imb 取 configs/ieee33.yaml，c_dev 取 0.10。"""
    c_imb, c_dev = 1.20, 0.10
    try:
        from envs import config as _C
        c_imb = float(_C.load_network_cfg().get('c_imb', c_imb))
    except Exception:
        pass
    return c_imb, c_dev


def day_ahead_bid(vpp_list, pv_fc, wt_fc, load_fc, resid_pv, resid_wt, resid_load,
                  cfg_vpp, radius=1.0, method='mean_robust', gamma=None):
    """对一组 VPP 生成 24 点申报（net 出力 MW）。

    申报 = 均值鲁棒估计的 PV+WT+MT 可用出力 - 鲁棒估计的负荷。
    gamma : 不确定预算（None = 全部时段最坏，保持原行为）
    返回 dict: {'p_bid': (T,), 'pv_rob': ..., 'load_rob': ...}
    """
    if method == 'det':
        pv_r = deterministic_bid(pv_fc)
        wt_r = deterministic_bid(wt_fc)
        ld_r = deterministic_bid(load_fc)
    elif method == 'box':
        pv_r = box_robust_bid(pv_fc, resid_pv, -1)
        wt_r = box_robust_bid(wt_fc, resid_wt, -1)
        ld_r = box_robust_bid(load_fc, resid_load, +1)
    elif method == 'regret':
        c_imb_r, c_dev_r = _regret_cost_params()
        pv_r = regret_robust_bid(pv_fc, resid_pv, c_imb=c_imb_r, c_dev=c_dev_r,
                                 direction=-1)
        wt_r = regret_robust_bid(wt_fc, resid_wt, c_imb=c_imb_r, c_dev=c_dev_r,
                                 direction=-1)
        ld_r = regret_robust_bid(load_fc, resid_load, c_imb=c_imb_r, c_dev=c_dev_r,
                                 direction=+1)
    else:
        pv_r = mean_robust_bid(pv_fc, resid_pv, radius, -1, gamma=gamma)
        wt_r = mean_robust_bid(wt_fc, resid_wt, radius, -1, gamma=gamma)
        ld_r = mean_robust_bid(load_fc, resid_load, radius, +1, gamma=gamma)
    return dict(p_bid=pv_r + wt_r - ld_r, pv_rob=pv_r, wt_rob=wt_r, load_rob=ld_r)
