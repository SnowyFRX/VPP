# -*- coding: utf-8 -*-
"""Spike：加入变压器容量上限 + 可中断负荷(IL)，探索能产生干净阻塞电价的参数。

目标形态（负荷高峰日）：
  - 不阻塞时段：LMP = c_grid = 0.45
  - 阻塞时段：LMP 连续抬升到 c_il（如 0.95），而非被惩罚项污染
  - 下游节点 LMP 高于上游（线路阻塞租金）
  - 零松弛
"""
import os
import sys

import numpy as np
from scipy.optimize import linprog

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'app'))

from envs import config as C  # noqa: E402
from envs import distflow as df  # noqa: E402
from envs.ieee33 import load_network  # noqa: E402
from envs.market_env import _profile_24h  # noqa: E402
from day_ahead.robust_bid import day_ahead_bid  # noqa: E402


def solve_with_il(net, vpp_nodes, bid_price, lb_kw, ub_kw, p_load, q_load,
                  cfg, pgrid_max_kw, il_max_kw, c_il, il_nodes=None,
                  smax_scale=1.0):
    """带 IL 与变压器上限的出清。

    变量: [Pnet(n_vpp), Pgrid, Qgrid, Pbr(n_br), Qbr(n_br), v2(n_bus),
           sV(n_bus), sL(n_br), IL(n_il)]
    """
    n_bus, n_br, n_vpp = net.n_bus, net.n_br, len(vpp_nodes)
    il_nodes = list(range(n_bus)) if il_nodes is None else il_nodes
    n_il = len(il_nodes)

    off = 0
    I = {}
    I['pnet'] = (off, off + n_vpp); off += n_vpp
    I['pgrid'] = (off, off + 2); off += 2
    I['pbr'] = (off, off + n_br); off += n_br
    I['qbr'] = (off, off + n_br); off += n_br
    I['v2'] = (off, off + n_bus); off += n_bus
    I['sv'] = (off, off + n_bus); off += n_bus
    I['sl'] = (off, off + n_br); off += n_br
    I['il'] = (off, off + n_il); off += n_il
    nvar = off

    base = net.base_mva
    v2min, v2max = df.V2MIN, df.V2MAX
    smax_pu = net.smax * smax_scale
    rho_v, rho_l = cfg['rho_v'], cfg['rho_l']

    c = np.zeros(nvar)
    c[I['pnet'][0]:I['pnet'][1]] = bid_price
    c[I['pgrid'][0]] = cfg['c_grid']
    c[I['sv'][0]:I['sv'][1]] = rho_v
    c[I['sl'][0]:I['sl'][1]] = rho_l
    c[I['il'][0]:I['il'][1]] = c_il

    rows_eq, b_eq = [], []
    node_of_vpp = {n: j for j, n in enumerate(vpp_nodes)}
    il_index = {n: j for j, n in enumerate(il_nodes)}

    # 有功 KCL：Pbr流入 - Pbr流出 + Pgrid + Pnet - IL = 负荷
    for n in range(n_bus):
        row = np.zeros(nvar)
        for b in range(n_br):
            if net.t[b] == n:
                row[I['pbr'][0] + b] += 1.0
            if net.f[b] == n:
                row[I['pbr'][0] + b] -= 1.0
        if n == 0:
            row[I['pgrid'][0]] += 1.0 / 1000.0 / base
        if n in node_of_vpp:
            row[I['pnet'][0] + node_of_vpp[n]] += 1.0 / 1000.0 / base
        if n in il_index:
            row[I['il'][0] + il_index[n]] += 1.0 / 1000.0 / base
        rows_eq.append(row)
        b_eq.append(p_load[n] / 1000.0 / base)

    # 无功 KCL
    for n in range(n_bus):
        row = np.zeros(nvar)
        for b in range(n_br):
            if net.t[b] == n:
                row[I['qbr'][0] + b] += 1.0
            if net.f[b] == n:
                row[I['qbr'][0] + b] -= 1.0
        if n == 0:
            row[I['pgrid'][0] + 1] += 1.0 / 1000.0 / base
        rows_eq.append(row)
        b_eq.append(q_load[n] / 1000.0 / base)

    r_pu = net.r / net.z_base
    x_pu = net.x / net.z_base
    for b in range(n_br):
        row = np.zeros(nvar)
        row[I['v2'][0] + net.t[b]] += 1.0
        row[I['v2'][0] + net.f[b]] -= 1.0
        row[I['pbr'][0] + b] += 2.0 * r_pu[b]
        row[I['qbr'][0] + b] += 2.0 * x_pu[b]
        rows_eq.append(row)
        b_eq.append(0.0)

    row = np.zeros(nvar)
    row[I['v2'][0]] = 1.0
    rows_eq.append(row)
    b_eq.append(float(cfg.get('v_root', 1.0)) ** 2)

    A_eq = np.array(rows_eq); b_eq = np.array(b_eq)

    rows_ub, b_ub = [], []
    for n in range(n_bus):
        r1 = np.zeros(nvar); r1[I['v2'][0] + n] = -1.0; r1[I['sv'][0] + n] = -1.0
        rows_ub.append(r1); b_ub.append(-v2min)
        r2 = np.zeros(nvar); r2[I['v2'][0] + n] = 1.0; r2[I['sv'][0] + n] = -1.0
        rows_ub.append(r2); b_ub.append(v2max)
    for b in range(n_br):
        for sign in (1.0, -1.0):
            r = np.zeros(nvar); r[I['pbr'][0] + b] = sign; r[I['sl'][0] + b] = -1.0
            rows_ub.append(r); b_ub.append(smax_pu[b])
        for sign in (1.0, -1.0):
            r = np.zeros(nvar); r[I['qbr'][0] + b] = sign; r[I['sl'][0] + b] = -1.0
            rows_ub.append(r); b_ub.append(smax_pu[b])
    A_ub = np.array(rows_ub); b_ub = np.array(b_ub)

    bounds = []
    for j in range(n_vpp):
        bounds.append((float(lb_kw[j]), float(ub_kw[j])))
    bounds.append((0.0, float(pgrid_max_kw)))
    bounds.append((-1.0e5, 1.0e5))
    for _ in range(n_br):
        bounds.append((-10.0, 10.0))
    for _ in range(n_br):
        bounds.append((-10.0, 10.0))
    for _ in range(n_bus):
        bounds.append((0.5, 1.5))
    for _ in range(n_bus):
        bounds.append((0.0, 1.0))
    for _ in range(n_br):
        bounds.append((0.0, 10.0))
    for _ in range(n_il):
        bounds.append((0.0, float(il_max_kw)))

    res = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq,
                  bounds=bounds, method='highs')
    if not res.success:
        return None
    x = res.x
    return dict(
        pnet=x[I['pnet'][0]:I['pnet'][1]],
        pgrid=float(x[I['pgrid'][0]]),
        pbr=x[I['pbr'][0]:I['pbr'][1]],
        v2=x[I['v2'][0]:I['v2'][1]],
        sv=x[I['sv'][0]:I['sv'][1]],
        sl=x[I['sl'][0]:I['sl'][1]],
        il=x[I['il'][0]:I['il'][1]],
        lmp=res.eqlin.marginals[:n_bus] / (base * 1000.0),
        obj=res.fun,
    )


def build_bids(name, cfg_vpp, cfg_scn, T=24):
    m = cfg_scn['multipliers'][name]
    rng = np.random.default_rng(42)
    load = _profile_24h('load', cfg_scn, rng, m['load'])
    pv = _profile_24h('pv', cfg_scn, rng, m['pv'])
    wt = _profile_24h('wt', cfg_scn, rng, m['wt'])
    scale = cfg_vpp['scale']
    nA = len(cfg_vpp['vpps'])
    base_load = np.array([(v['pv'] + v['wt']) * scale * cfg_vpp['load_ratio']
                          for v in cfg_vpp['vpps']])
    rng = np.random.default_rng(42)
    bids = np.zeros((nA, T))
    for i, v in enumerate(cfg_vpp['vpps']):
        pv_fc = v['pv'] * scale * pv
        wt_fc = v['wt'] * scale * wt
        ld_fc = base_load[i] * load / max(np.mean(load), 1e-9) * 0.6
        r_pv = rng.standard_normal((20, T)) * cfg_scn['err_sigma']['pv']
        r_wt = rng.standard_normal((20, T)) * cfg_scn['err_sigma']['wt']
        r_ld = rng.standard_normal((20, T)) * cfg_scn['err_sigma']['load']
        bids[i] = day_ahead_bid(v, pv_fc, wt_fc, ld_fc, r_pv, r_wt, r_ld,
                                cfg_vpp, radius=1.0, method='mean_robust')['p_bid']
    return load, bids


def main():
    cfg_net = C.load_network_cfg()
    cfg_vpp = C.load_vpp_cfg()
    cfg_scn = C.load_scenario_cfg()
    net = load_network(C.ROOT)
    nodes = [v['node'] - 1 for v in cfg_vpp['vpps']]
    nA = len(nodes)

    for name in ['normal', 'load_peak']:
        load, bids = build_bids(name, cfg_vpp, cfg_scn)
        print('\n===== %s =====' % name)
        for pgrid_max, il_max, c_il, smax_scale in [
                (4000, 2000, 0.95, 1.0),
                (3600, 2000, 0.95, 1.0),
                (4000, 2000, 0.95, 0.6),
                (3600, 2000, 0.95, 0.6),
                (3400, 2000, 1.20, 0.6),
        ]:
            lmps, vmin, il_used, sv_sum = [], [], [], []
            for t in range(24):
                lam = cfg_net['c_grid']
                ub = np.maximum(bids[:, t] * 1000.0, 10.0)
                lb = np.minimum(bids[:, t] * 1000.0, -10.0)
                r = solve_with_il(net, nodes, np.full(nA, lam), lb, ub,
                                  net.p_load * float(load[t]),
                                  net.q_load * float(load[t]), cfg_net,
                                  pgrid_max, il_max, c_il, smax_scale=smax_scale)
                if r is None:
                    lmps.append(np.nan); vmin.append(np.nan)
                    il_used.append(np.nan); sv_sum.append(np.nan); continue
                lmps.append(float(r['lmp'].mean()))
                vmin.append(float(np.sqrt(r['v2'].min())))
                il_used.append(float(r['il'].sum()))
                sv_sum.append(float(r['sv'].sum() + r['sl'].sum()))
            lmps = np.array(lmps)
            print('  Pmax=%d IL=%d c_il=%.2f smax×%.1f | LMP %.4f..%.4f | '
                  'vmin=%.4f | IL合计=%.0f kW | 松弛=%.1e'
                  % (pgrid_max, il_max, c_il, smax_scale,
                     np.nanmin(lmps), np.nanmax(lmps), np.nanmin(vmin),
                     np.nansum(il_used), np.nansum(sv_sum)))
            print('     LMP曲线=', np.round(lmps, 4).tolist())


if __name__ == '__main__':
    main()
