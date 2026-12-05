# -*- coding: utf-8 -*-
"""精确诊断 t=19：哪个约束绑定导致 LMP 抬升。"""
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

print('smax_kva 配置 =', cfg_net.get('smax_kva'))
print('net.smax(p.u.) min/max =', net.smax.min(), net.smax.max())
print('net.p_load.sum() =', net.p_load.sum())
for t in (17, 18, 19, 20):
    scale = float(scn['load'][t])
    lam = 0.45 + 0.10 * np.sin((t - 8) / 24 * 2 * np.pi)
    ub = np.maximum(bids[:, t] * 1000.0, 10.0)
    lb = np.minimum(bids[:, t] * 1000.0, -10.0)
    r = clear_market(net, nodes, np.full(nA, lam), lb, ub,
                     net.p_load * scale, net.q_load * scale, cfg_net)
    pbr = np.abs(r['pbr_pu'])
    ratio = pbr / net.smax
    b = int(np.argmax(ratio))
    print('t=%d scale=%.4f pgrid=%.1fkW  lmp_mean=%.5f  vmin=%.4f  '
          'relax_v=%.2e relax_l=%.2e  最大线路负载率=%.3f(支路%d: %.4f/%.4f)'
          % (t, scale, r['pgrid_kw'], r['lmp'].mean(), np.sqrt(r['v2'].min()),
             r['relax_v'], r['relax_l'], ratio.max(), b, pbr[b], net.smax[b]))
