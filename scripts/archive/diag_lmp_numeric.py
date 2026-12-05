# -*- coding: utf-8 -*-
"""诊断五：微扰法数值 LMP vs 对偶法 LMP，判定 t=19 的真实节点电价。"""
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'app'))

from day_ahead.clearing import clear_market  # noqa: E402
from day_ahead.robust_bid import day_ahead_bid  # noqa: E402
from envs import config as C  # noqa: E402
from envs.ieee33 import load_network  # noqa: E402
from envs.market_env import build_scenario  # noqa: E402

cfg_net = C.load_network_cfg()
cfg_vpp = C.load_vpp_cfg()
cfg_scn = C.load_scenario_cfg()
net = load_network(C.ROOT)
rng = np.random.default_rng(42)
scn = build_scenario('normal', cfg_scn, rng)
T = int(cfg_net['T_da'])
nA = len(cfg_vpp['vpps'])
nodes = [v['node'] - 1 for v in cfg_vpp['vpps']]
vpp_load_base = np.array([(v['pv'] + v['wt']) * cfg_vpp['scale'] * cfg_vpp['load_ratio']
                          for v in cfg_vpp['vpps']])
bids = np.zeros((nA, T))
for i, v in enumerate(cfg_vpp['vpps']):
    pv_fc = v['pv'] * cfg_vpp['scale'] * scn['pv']
    wt_fc = v['wt'] * cfg_vpp['scale'] * scn['wt']
    ld_fc = vpp_load_base[i] * scn['load'] / max(np.mean(scn['load']), 1e-9) * 0.6
    r_pv = rng.standard_normal((20, T)) * cfg_scn['err_sigma']['pv']
    r_wt = rng.standard_normal((20, T)) * cfg_scn['err_sigma']['wt']
    r_ld = rng.standard_normal((20, T)) * cfg_scn['err_sigma']['load']
    res = day_ahead_bid(v, pv_fc, wt_fc, ld_fc, r_pv, r_wt, r_ld,
                        cfg_vpp, radius=1.0, method='mean_robust')
    bids[i] = res['p_bid']


def solve(t, dload_kw=None):
    scale = float(scn['load'][t])
    lam = 0.45 + 0.10 * np.sin((t - 8) / 24 * 2 * np.pi)
    ub = np.maximum(bids[:, t] * 1000.0, 10.0)
    lb = np.minimum(bids[:, t] * 1000.0, -10.0)
    pl = net.p_load * scale
    ql = net.q_load * scale
    if dload_kw is not None:
        pl = pl + dload_kw
    return clear_market(net, nodes, np.full(nA, lam), lb, ub, pl, ql, cfg_net)


for t in (18, 19, 20):
    base_r = solve(t)
    lmp_dual = np.asarray(base_r['lmp'])
    obj0 = base_r['obj']
    num = np.zeros(net.n_bus)
    for k in range(net.n_bus):
        bump = np.zeros(net.n_bus)
        bump[k] = 1.0                      # +1 kW
        r2 = solve(t, bump)
        num[k] = (r2['obj'] - obj0) / (1.0 / 1000.0 / net.base_mva)
    print('\nt=%d  对偶LMP: min/mean/max=%.4f/%.4f/%.4f'
          % (t, lmp_dual.min(), lmp_dual.mean(), lmp_dual.max()))
    print('      数值LMP: min/mean/max=%.4f/%.4f/%.4f'
          % (num.min(), num.mean(), num.max()))
    print('      最大偏差=%.4f' % np.abs(num - lmp_dual).max())
