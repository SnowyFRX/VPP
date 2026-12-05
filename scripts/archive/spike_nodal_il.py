# -*- coding: utf-8 -*-
"""Spike3：IL 分布到各节点，检查是否产生节点电价分化（空间价差）。"""
import os
import sys

import numpy as np
from scipy.optimize import linprog

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'app'))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

from envs import config as C  # noqa: E402
from envs import distflow as df  # noqa: E402
from envs.ieee33 import load_network  # noqa: E402
from spike_blocking import build_bids  # noqa: E402


def solve_nodal_il(net, vpp_nodes, bid_price, lb_kw, ub_kw, p_load, q_load,
                   cfg, pgrid_max_kw, segs, il_nodes, smax_scale=1.0):
    """IL 分布在各节点，每节点同一组分段报价。"""
    n_bus, n_br, n_vpp = net.n_bus, net.n_br, len(vpp_nodes)
    n_seg = len(segs)
    il_nodes = list(il_nodes)
    n_iln = len(il_nodes)

    off = 0
    I = {}
    I['pnet'] = (off, off + n_vpp); off += n_vpp
    I['pgrid'] = (off, off + 2); off += 2
    I['pbr'] = (off, off + n_br); off += n_br
    I['qbr'] = (off, off + n_br); off += n_br
    I['v2'] = (off, off + n_bus); off += n_bus
    I['sv'] = (off, off + n_bus); off += n_bus
    I['sl'] = (off, off + n_br); off += n_br
    I['il'] = (off, off + n_iln * n_seg); off += n_iln * n_seg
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
    for k in range(n_iln):
        for j, (_, price) in enumerate(segs):
            c[I['il'][0] + k * n_seg + j] = price

    rows_eq, b_eq = [], []
    node_of_vpp = {n: j for j, n in enumerate(vpp_nodes)}
    il_pos = {n: k for k, n in enumerate(il_nodes)}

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
        if n in il_pos:
            k = il_pos[n]
            for j in range(n_seg):
                row[I['il'][0] + k * n_seg + j] += 1.0 / 1000.0 / base
        rows_eq.append(row)
        b_eq.append(p_load[n] / 1000.0 / base)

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
    for k in range(n_iln):
        for cap, _ in segs:
            bounds.append((0.0, float(cap)))

    res = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq,
                  bounds=bounds, method='highs')
    if not res.success:
        return None
    x = res.x
    return dict(
        pnet=x[I['pnet'][0]:I['pnet'][1]],
        pgrid=float(x[I['pgrid'][0]]),
        v2=x[I['v2'][0]:I['v2'][1]],
        sv=x[I['sv'][0]:I['sv'][1]],
        sl=x[I['sl'][0]:I['sl'][1]],
        il=x[I['il'][0]:I['il'][1]],
        lmp=res.eqlin.marginals[:n_bus] / (base * 1000.0),
    )


def main():
    cfg_net = C.load_network_cfg()
    cfg_vpp = C.load_vpp_cfg()
    cfg_scn = C.load_scenario_cfg()
    net = load_network(C.ROOT)
    nodes = [v['node'] - 1 for v in cfg_vpp['vpps']]
    nA = len(nodes)

    segs = [(300, 0.60), (400, 0.95), (500, 1.35)]
    # IL 放在所有有负荷的节点
    il_nodes = [n for n in range(net.n_bus) if net.p_load[n] > 1.0]
    print('IL 节点数=%d' % len(il_nodes))

    for Pmax, smax_scale in [(4000, 1.0), (4000, 0.5), (3600, 0.4)]:
        print('\n===== Pmax=%d smax×%.1f =====' % (Pmax, smax_scale))
        for name in ['normal', 'load_peak']:
            load, bids = build_bids(name, cfg_vpp, cfg_scn)
            lmps, vmin, spread, sv_tot = [], [], [], []
            for t in range(24):
                ub = np.maximum(bids[:, t] * 1000.0, 10.0)
                lb = np.minimum(bids[:, t] * 1000.0, -10.0)
                r = solve_nodal_il(net, nodes, np.full(nA, cfg_net['c_grid']),
                                   lb, ub, net.p_load * float(load[t]),
                                   net.q_load * float(load[t]), cfg_net,
                                   Pmax, segs, il_nodes, smax_scale)
                if r is None:
                    lmps.append(np.nan); vmin.append(np.nan)
                    spread.append(np.nan); sv_tot.append(np.nan); continue
                lmps.append(float(r['lmp'].mean()))
                vmin.append(float(np.sqrt(r['v2'].min())))
                spread.append(float(r['lmp'].max() - r['lmp'].min()))
                sv_tot.append(float(r['sv'].sum() + r['sl'].sum()))
            lmps = np.array(lmps)
            print('  %-12s LMP %.4f..%.4f 抬升=%s vmin=%.4f 最大价差=%.4f 松弛=%.1e'
                  % (name, np.nanmin(lmps), np.nanmax(lmps),
                     np.where(lmps > 0.4505)[0].tolist(),
                     np.nanmin(vmin), np.nanmax(spread), np.nansum(sv_tot)))
            print('     曲线=', np.round(lmps, 4).tolist())


if __name__ == '__main__':
    main()
