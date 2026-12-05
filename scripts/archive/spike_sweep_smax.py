# -*- coding: utf-8 -*-
"""Spike4：扫线路容量系数，找能产生真实节点价差的参数（IL 在节点，分段报价）。"""
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'app'))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

from envs import config as C  # noqa: E402
from envs.ieee33 import load_network  # noqa: E402
from spike_blocking import build_bids  # noqa: E402
from spike_nodal_il import solve_nodal_il  # noqa: E402


def main():
    cfg_net = C.load_network_cfg()
    cfg_vpp = C.load_vpp_cfg()
    cfg_scn = C.load_scenario_cfg()
    net = load_network(C.ROOT)
    nodes = [v['node'] - 1 for v in cfg_vpp['vpps']]
    nA = len(nodes)
    segs = [(300, 0.60), (400, 0.95), (500, 1.35)]
    il_nodes = [n for n in range(net.n_bus) if net.p_load[n] > 1.0]

    # 支路下游累计负荷（用于判断哪条支路最可能绑定）
    p_down = np.zeros(net.n_br)
    for b in range(net.n_br):
        # 简单近似：以 t 节点为根的子树负荷
        pass
    # 用拓扑序累加
    p_sum = net.p_load.copy()
    for n in net.reverse_order:
        b = net.parent_branch[n]
        if b >= 0:
            p_sum[net.f[b]] += p_sum[n]
    for b in range(net.n_br):
        p_down[b] = p_sum[net.t[b]]
    order = np.argsort(-p_down)[:6]
    print('下游负荷最大的支路:', [(int(b), round(float(p_down[b]), 0)) for b in order])
    print('支路容量 10000 kVA，主支路0下游负荷 %.0f kW' % p_down[0])

    load, bids = build_bids('load_peak', cfg_vpp, cfg_scn)
    print('\nload_peak 峰值负荷 %.0f kW' % (net.p_load.sum() * float(load.max())))

    for smax_scale in (0.35, 0.30, 0.25, 0.20):
        lmps, spread, vmin, sv_tot = [], [], [], []
        for t in range(24):
            ub = np.maximum(bids[:, t] * 1000.0, 10.0)
            lb = np.minimum(bids[:, t] * 1000.0, -10.0)
            r = solve_nodal_il(net, nodes, np.full(nA, cfg_net['c_grid']),
                               lb, ub, net.p_load * float(load[t]),
                               net.q_load * float(load[t]), cfg_net,
                               4000, segs, il_nodes, smax_scale)
            if r is None:
                lmps.append(np.nan); spread.append(np.nan)
                vmin.append(np.nan); sv_tot.append(np.nan); continue
            lmps.append(float(r['lmp'].mean()))
            spread.append(float(r['lmp'].max() - r['lmp'].min()))
            vmin.append(float(np.sqrt(r['v2'].min())))
            sv_tot.append(float(r['sv'].sum() + r['sl'].sum()))
        lmps = np.array(lmps)
        print('\n  smax×%.2f (=%.0f kVA): LMP %.4f..%.4f  最大价差=%.4f  vmin=%.4f  松弛=%.1e'
              % (smax_scale, smax_scale * 10000, np.nanmin(lmps),
                 np.nanmax(lmps), np.nanmax(spread), np.nanmin(vmin),
                 np.nansum(sv_tot)))
        print('     曲线=', np.round(lmps, 4).tolist())


if __name__ == '__main__':
    main()
