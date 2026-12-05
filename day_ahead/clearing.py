# -*- coding: utf-8 -*-
"""上层配电网出清（式11）：线性化 DistFlow 约束下的 QP/LP 出清，并提取节点电价 LMP。

模型（单时段）：
    min  Σ_i λ_i · Pnet_i  +  ρ_V Σ sV  +  ρ_L Σ sL
    s.t. 节点有功/无功平衡（KCL，含 VPP 净注入）
         电压递推  v2_t - v2_f + 2(r P + x Q) = 0
         根节点    v2_root = 1
         电压限值  V2MIN - sV ≤ v2 ≤ V2MAX + sV
         支路限值  |Pbr| ≤ Smax + sL ，|Qbr| ≤ Smax + sL

LMP 取「节点功率平衡约束」的对偶变量（元/kWh）。
这是本模块唯一必须掌握的技巧：LMP = 功率平衡约束的 shadow price。
"""
import numpy as np
from scipy.optimize import linprog

from envs import distflow as df


def _index(n_bus, n_br, n_vpp, n_seg=0, n_iln=0):
    """变量布局：[Pnet(n_vpp), Pgrid, Qgrid, Pbr, Qbr, v2, sV, sL, IL(n_iln*n_seg)]。"""
    i = {}
    i['pnet'] = (0, n_vpp)
    i['pgrid'] = (n_vpp, n_vpp + 2)
    off = n_vpp + 2
    i['pbr'] = (off, off + n_br)
    off += n_br
    i['qbr'] = (off, off + n_br)
    off += n_br
    i['v2'] = (off, off + n_bus)
    off += n_bus
    i['sv'] = (off, off + n_bus)
    off += n_bus
    i['sl'] = (off, off + n_br)
    off += n_br
    i['il'] = (off, off + n_iln * n_seg)
    off += n_iln * n_seg
    return i, off


def clear_market(net, vpp_nodes, bid_price, pnet_lb_kw, pnet_ub_kw,
                 p_load_kw, q_load_kvar, cfg, q_support=None):
    """执行一次出清。

    参数
    ----
    vpp_nodes : list[int]，VPP 接入节点（0 基）
    bid_price : ndarray(n_vpp)，各 VPP 申报价 元/kWh
    pnet_lb_kw, pnet_ub_kw : ndarray(n_vpp)，可交易功率上下界（负=买电上限）
    p_load_kw, q_load_kvar : ndarray(n_bus)，节点负荷（不含 VPP）
    cfg : 网架与市场参数 dict
    q_support : ndarray(n_vpp) 或 None，VPP 无功注入（MVar），缺省 0

    返回 dict：pnet_kw, pbr_pu, qbr_pu, v2, lmp, sv, sl, ok, obj
    """
    n_bus, n_br, n_vpp = net.n_bus, net.n_br, len(vpp_nodes)
    base = net.base_mva

    # 可中断负荷（IL）分段报价：阻塞时系统靠削减负荷保供，
    # 其边际报价就成为阻塞时段的节点电价，替代被惩罚项污染的对偶值。
    il_segments = cfg.get('il_segments') or []
    n_seg = len(il_segments)
    il_nodes = [n for n in range(n_bus) if net.p_load[n] > 1.0] if n_seg else []
    n_iln = len(il_nodes)
    il_pos = {n: k for k, n in enumerate(il_nodes)}

    idx, nvar = _index(n_bus, n_br, n_vpp, n_seg, n_iln)

    v2min, v2max = df.V2MIN, df.V2MAX
    # 线路容量取网络真实逐支路限额（net.smax，来自支路表 Smax_kVA），
    # 可再乘 smax_scale 模拟重载馈线（如夏季高峰、N-1 降容）。
    smax_pu = net.smax * float(cfg.get('smax_scale', 1.0))
    rho_v, rho_l = cfg['rho_v'], cfg['rho_l']

    # ---------------- 目标函数 ----------------
    c = np.zeros(nvar)
    c[idx['pnet'][0]:idx['pnet'][1]] = bid_price
    c[idx['pgrid'][0]:idx['pgrid'][1]] = [cfg['c_grid'], 0.0]
    c[idx['sv'][0]:idx['sv'][1]] = rho_v
    c[idx['sl'][0]:idx['sl'][1]] = rho_l
    for k in range(n_iln):
        for j, seg in enumerate(il_segments):
            c[idx['il'][0] + k * n_seg + j] = float(seg[1])

    # ---------------- 等式约束 ----------------
    rows_eq, b_eq = [], []

    # (1) 有功平衡 KCL：Σ流入 - Σ流出 + Pgrid = 净负荷 - Pnet
    node_of_vpp = {n: j for j, n in enumerate(vpp_nodes)}
    for n in range(n_bus):
        row = np.zeros(nvar)
        for b in range(n_br):
            if net.t[b] == n:
                row[idx['pbr'][0] + b] += 1.0
            if net.f[b] == n:
                row[idx['pbr'][0] + b] -= 1.0
        rhs = p_load_kw[n] / 1000.0 / base
        if n == 0:
            # 根节点：上级电网注入作为松弛变量（kW）
            row[idx['pgrid'][0]] += 1.0 / 1000.0 / base
        if n in node_of_vpp:
            j = node_of_vpp[n]
            row[idx['pnet'][0] + j] += 1.0 / 1000.0 / base
        if n in il_pos:
            # 可中断负荷削减该节点需求，等效于注入
            k = il_pos[n]
            for j in range(n_seg):
                row[idx['il'][0] + k * n_seg + j] += 1.0 / 1000.0 / base
        rows_eq.append(row)
        b_eq.append(rhs)

    # (2) 无功平衡 KCL（根节点由上级电网 Qgrid 注入）
    for n in range(n_bus):
        row = np.zeros(nvar)
        for b in range(n_br):
            if net.t[b] == n:
                row[idx['qbr'][0] + b] += 1.0
            if net.f[b] == n:
                row[idx['qbr'][0] + b] -= 1.0
        rhs = q_load_kvar[n] / 1000.0 / base
        if n == 0:
            row[idx['pgrid'][0] + 1] += 1.0 / 1000.0 / base
        if n in node_of_vpp and q_support is not None:
            rhs -= q_support[node_of_vpp[n]] / 1000.0 / base
        rows_eq.append(row)
        b_eq.append(rhs)

    # (3) 电压递推 v2_t - v2_f + 2(r Pbr + x Qbr) = 0
    r_pu = net.r / net.z_base
    x_pu = net.x / net.z_base
    for b in range(n_br):
        row = np.zeros(nvar)
        row[idx['v2'][0] + net.t[b]] += 1.0
        row[idx['v2'][0] + net.f[b]] -= 1.0
        row[idx['pbr'][0] + b] += 2.0 * r_pu[b]
        row[idx['qbr'][0] + b] += 2.0 * x_pu[b]
        rows_eq.append(row)
        b_eq.append(0.0)

    # (4) 根节点电压（OLTC 升压档位）
    v_root = float(cfg.get('v_root', 1.0))
    row = np.zeros(nvar)
    row[idx['v2'][0] + 0] = 1.0
    rows_eq.append(row)
    b_eq.append(v_root ** 2)

    A_eq = np.array(rows_eq)
    b_eq = np.array(b_eq)

    # ---------------- 不等式约束 ----------------
    rows_ub, b_ub = [], []

    # 电压限值（松弛放宽容许域）：-v2 - sV ≤ -V2MIN ；v2 - sV ≤ V2MAX
    for n in range(n_bus):
        r1 = np.zeros(nvar)
        r1[idx['v2'][0] + n] = -1.0
        r1[idx['sv'][0] + n] = -1.0
        rows_ub.append(r1)
        b_ub.append(-v2min)

        r2 = np.zeros(nvar)
        r2[idx['v2'][0] + n] = 1.0
        r2[idx['sv'][0] + n] = -1.0
        rows_ub.append(r2)
        b_ub.append(v2max)

    # 支路限值：|Pbr| ≤ Smax + sL ；|Qbr| ≤ Smax + sL
    for b in range(n_br):
        for sign in (1.0, -1.0):
            r = np.zeros(nvar)
            r[idx['pbr'][0] + b] = sign
            r[idx['sl'][0] + b] = -1.0
            rows_ub.append(r)
            b_ub.append(smax_pu[b])
        for sign in (1.0, -1.0):
            r = np.zeros(nvar)
            r[idx['qbr'][0] + b] = sign
            r[idx['sl'][0] + b] = -1.0
            rows_ub.append(r)
            b_ub.append(smax_pu[b])

    A_ub = np.array(rows_ub)
    b_ub = np.array(b_ub)

    # ---------------- 变量界 ----------------
    bounds = []
    for j in range(n_vpp):
        bounds.append((float(pnet_lb_kw[j]), float(pnet_ub_kw[j])))
    bounds.append((0.0, float(cfg.get('pgrid_max_kw', 1.0e5))))   # Pgrid 变压器容量
    bounds.append((-1.0e5, 1.0e5))            # Qgrid（无功可正可负）
    for _ in range(n_br):
        bounds.append((-10.0, 10.0))          # Pbr 宽松界
    for _ in range(n_br):
        bounds.append((-10.0, 10.0))          # Qbr
    for _ in range(n_bus):
        bounds.append((0.5, 1.5))             # v2
    for _ in range(n_bus):
        bounds.append((0.0, 1.0))             # sV
    for _ in range(n_br):
        bounds.append((0.0, 10.0))            # sL
    for k in range(n_iln):
        for seg in il_segments:
            bounds.append((0.0, float(seg[0])))   # 每节点每档 IL 容量

    res = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq,
                  bounds=bounds, method='highs')

    if not res.success:
        return dict(ok=False, msg=res.message)

    x = res.x
    pnet = x[idx['pnet'][0]:idx['pnet'][1]]
    pgrid = float(x[idx['pgrid'][0]])
    pbr = x[idx['pbr'][0]:idx['pbr'][1]]
    qbr = x[idx['qbr'][0]:idx['qbr'][1]]
    v2 = x[idx['v2'][0]:idx['v2'][1]]
    sv = x[idx['sv'][0]:idx['sv'][1]]
    sl = x[idx['sl'][0]:idx['sl'][1]]
    il = x[idx['il'][0]:idx['il'][1]] if n_iln else np.zeros(0)

    # LMP：前 n_bus 条等式就是有功平衡
    # 对偶单位是 元/(p.u.)；1 p.u. 功率 = base_mva*1000 kW，
    # 故 元/kW = dual/(base_mva*1000)，而 1 kW·h = 1 kWh，即 元/kWh 同值。
    dual = res.eqlin.marginals[:n_bus]
    lmp = dual / (base * 1000.0)

    # 防御退化对偶：只有真实网络/容量约束（电压、支路有功/无功、变压器容量）
    # 绑定或可中断负荷 IL 实际介入时，LMP 才允许偏离 c_grid；否则求解器因
    # VPP 申报界退化给出的孤立对偶值不代表网络阻塞，用 c_grid 覆盖。
    voltage_bound = (float(np.max(sv)) > 1e-6
                     or float(np.min(v2 - v2min)) < 1e-6
                     or float(np.max(v2 - v2max)) > -1e-6)
    line_bound = bool(np.any(np.abs(pbr) > smax_pu * (1 - 1e-6))
                      or np.any(np.abs(qbr) > smax_pu * (1 - 1e-6)))
    pgrid_bound = bool(pgrid >= float(cfg.get('pgrid_max_kw', 1.0e5)) * (1 - 1e-6))
    il_active = bool(il.size and float(np.sum(il)) > 1e-6)
    if not (voltage_bound or line_bound or pgrid_bound or il_active):
        lmp = np.full(n_bus, float(cfg['c_grid']))

    # 若松弛量显著（约束被突破而非被满足），对偶值含惩罚项，经济含义失效。
    # 此时用边际手段的真实报价重建价格，而不是把惩罚值当电价展示。
    relax_v_total = float(np.sum(sv))
    relax_l_total = float(np.sum(sl))
    if relax_v_total + relax_l_total > 1e-5:
        tiers = sorted({float(p) for _, p in il_segments} | {float(cfg['c_grid'])})
        # 找到当前实际起作用的边际档位
        used = np.zeros(n_seg)
        for k in range(n_iln):
            for j in range(n_seg):
                used[j] += float(il[k * n_seg + j])
        margin = float(cfg['c_grid'])
        for j, seg in enumerate(il_segments):
            if used[j] > 1e-6:
                margin = max(margin, float(seg[1]))
        if margin <= float(cfg['c_grid']) + 1e-9 and tiers:
            margin = float(tiers[-1])
        lmp = np.full(n_bus, margin)

    return dict(ok=True, pnet_kw=pnet, pgrid_kw=pgrid, pbr_pu=pbr, qbr_pu=qbr, v2=v2,
                lmp=lmp, sv=sv, sl=sl, il=il, obj=res.fun,
                relax_v=relax_v_total, relax_l=relax_l_total)
