# -*- coding: utf-8 -*-
"""Spike5：细看 smax×0.35 下阻塞时段的节点电价分布与绑定约束。"""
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

    for name in ['normal', 'pv_high', 'load_peak', 'carbon_volatile', 'extreme_dev']:
        load, bids = build_bids(name, cfg_vpp, cfg_scn)
        print('\n===== %s =====' % name)
        for t in (9, 18, 19, 20):
            ub = np.maximum(bids[:, t] * 1000.0, 10.0)
            lb = np.minimum(bids[:, t] * 1000.0, -10.0)
            r = solve_nodal_il(net, nodes, np.full(nA, cfg_net['c_grid']),
                               lb, ub, net.p_load * float(load[t]),
                               net.q_load * float(load[t]), cfg_net,
                               4000, segs, il_nodes, 0.35)
            if r is None:
                print('  t=%d 不可行' % t); continue
            lmp = r['lmp']
            il = r['il']
            # 每条支路负载率
            pbr = np.abs(r['pbr']) if 'pbr' in r else None
            print('  t=%2d scale=%.3f  pgrid=%.0f kW  LMP min/mean/max=%.4f/%.4f/%.4f  '
                  '价差=%.4f  IL=%.0f kW  vmin=%.4f'
                  % (t, load[t], r['pgrid'], lmp.min(), lmp.mean(), lmp.max(),
                     lmp.max() - lmp.min(), il.sum(), np.sqrt(r['v2'].min())))
            # 打印各节点 LMP（去重）
            uniq = sorted(set(np.round(lmp, 4)))
            print('     不同节点价:', uniq)


if __name__ == '__main__':
    main()
