# -*- coding: utf-8 -*-
"""Spike6：定参。让正常日留裕度、负荷高峰日/极端日阻塞，并产生连续抬升。"""
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'app'))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

from envs import config as C  # noqa: E402
from envs.ieee33 import load_network  # noqa: E402
from envs.market_env import _profile_24h  # noqa: E402
from day_ahead.robust_bid import day_ahead_bid  # noqa: E402
from spike_nodal_il import solve_nodal_il  # noqa: E402


def build(name, cfg_vpp, cfg_scn, mult_override=None):
    m = dict(cfg_scn['multipliers'][name])
    if mult_override:
        m.update(mult_override)
    rng = np.random.default_rng(42)
    load = _profile_24h('load', cfg_scn, rng, m['load'])
    pv = _profile_24h('pv', cfg_scn, rng, m['pv'])
    wt = _profile_24h('wt', cfg_scn, rng, m['wt'])
    scale = cfg_vpp['scale']
    nA = len(cfg_vpp['vpps'])
    bl = np.array([(v['pv'] + v['wt']) * scale * cfg_vpp['load_ratio']
                   for v in cfg_vpp['vpps']])
    rng = np.random.default_rng(42)
    bids = np.zeros((nA, 24))
    for i, v in enumerate(cfg_vpp['vpps']):
        r_pv = rng.standard_normal((20, 24)) * cfg_scn['err_sigma']['pv']
        r_wt = rng.standard_normal((20, 24)) * cfg_scn['err_sigma']['wt']
        r_ld = rng.standard_normal((20, 24)) * cfg_scn['err_sigma']['load']
        bids[i] = day_ahead_bid(v, v['pv'] * scale * pv, v['wt'] * scale * wt,
                                bl[i] * load / max(np.mean(load), 1e-9) * 0.6,
                                r_pv, r_wt, r_ld, cfg_vpp, radius=1.0,
                                method='mean_robust')['p_bid']
    return load, bids


def main():
    cfg_net = C.load_network_cfg()
    cfg_vpp = C.load_vpp_cfg()
    cfg_scn = C.load_scenario_cfg()
    net = load_network(C.ROOT)
    nodes = [v['node'] - 1 for v in cfg_vpp['vpps']]
    nA = len(nodes)
    segs = [(300, 0.60), (400, 0.95), (500, 1.35)]
    il_nodes = [n for n in range(net.n_bus) if net.p_load[n] > 1.0]

    CASES = [
        ('normal', None),
        ('normal', dict(load=1.00)),
        ('load_peak', None),
        ('extreme_dev', None),
    ]
    for smax_scale in (0.45, 0.40, 0.35):
        print('\n########## smax×%.2f = %.0f kVA ##########'
              % (smax_scale, smax_scale * 10000))
        for name, ov in CASES:
            load, bids = build(name, cfg_vpp, cfg_scn, ov)
            lmps, spread, vmin, sv_tot, pg = [], [], [], [], []
            for t in range(24):
                ub = np.maximum(bids[:, t] * 1000.0, 10.0)
                lb = np.minimum(bids[:, t] * 1000.0, -10.0)
                r = solve_nodal_il(net, nodes, np.full(nA, cfg_net['c_grid']),
                                   lb, ub, net.p_load * float(load[t]),
                                   net.q_load * float(load[t]), cfg_net,
                                   4000, segs, il_nodes, smax_scale)
                if r is None:
                    for L in (lmps, spread, vmin, sv_tot, pg):
                        L.append(np.nan)
                    continue
                lmps.append(float(r['lmp'].mean()))
                spread.append(float(r['lmp'].max() - r['lmp'].min()))
                vmin.append(float(np.sqrt(r['v2'].min())))
                sv_tot.append(float(r['sv'].sum() + r['sl'].sum()))
                pg.append(float(r['pgrid']))
            lmps = np.array(lmps)
            tag = '%s%s' % (name, '' if ov is None else '/load=%.2f' % ov['load'])
            print('  %-22s 峰值负荷=%4.0f kW  抬升=%-14s LMP=%.4f..%.4f 价差=%.3f vmin=%.4f 松弛=%.1e'
                  % (tag, net.p_load.sum() * float(load.max()),
                     str(np.where(lmps > 0.4505)[0].tolist()),
                     np.nanmin(lmps), np.nanmax(lmps),
                     np.nanmax(spread), np.nanmin(vmin), np.nansum(sv_tot)))
            print('     曲线=', np.round(lmps, 4).tolist())


if __name__ == '__main__':
    main()
