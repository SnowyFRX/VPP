# -*- coding: utf-8 -*-
"""诊断八：收紧线路容量后，负荷高峰是否能产生连续、合理的阻塞 LMP。"""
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
from envs.market_env import _profile_24h  # noqa: E402

cfg_vpp = C.load_vpp_cfg()
cfg_scn = C.load_scenario_cfg()
net = load_network(C.ROOT)
T = 24
nA = len(cfg_vpp['vpps'])
nodes = [v['node'] - 1 for v in cfg_vpp['vpps']]
scale = cfg_vpp['scale']
caps_kw = np.array([(v['pv'] + v['wt'] + v['mt']) * scale * 1000.0
                    for v in cfg_vpp['vpps']])
vpp_load_base = np.array([(v['pv'] + v['wt']) * scale * cfg_vpp['load_ratio']
                          for v in cfg_vpp['vpps']])


def run(mult, smax_kva):
    cfg_net = dict(C.load_network_cfg())
    cfg_net['smax_kva'] = smax_kva
    cfg_net['rho_v'] = 1e6
    cfg_net['rho_l'] = 1e6
    rng = np.random.default_rng(42)
    load = _profile_24h('load', cfg_scn, rng, mult['load'])
    pv = _profile_24h('pv', cfg_scn, rng, mult['pv'])
    wt = _profile_24h('wt', cfg_scn, rng, mult['wt'])
    rng = np.random.default_rng(42)
    bids = np.zeros((nA, T))
    for i, v in enumerate(cfg_vpp['vpps']):
        pv_fc = v['pv'] * scale * pv
        wt_fc = v['wt'] * scale * wt
        ld_fc = vpp_load_base[i] * load / max(np.mean(load), 1e-9) * 0.6
        r_pv = rng.standard_normal((20, T)) * cfg_scn['err_sigma']['pv']
        r_wt = rng.standard_normal((20, T)) * cfg_scn['err_sigma']['wt']
        r_ld = rng.standard_normal((20, T)) * cfg_scn['err_sigma']['load']
        bids[i] = day_ahead_bid(v, pv_fc, wt_fc, ld_fc, r_pv, r_wt, r_ld,
                                cfg_vpp, radius=1.0, method='mean_robust')['p_bid']
    lmp, vmin, lr, sv = [], [], [], []
    for t in range(T):
        ub = np.maximum(bids[:, t] * 1000.0, 10.0)
        lb = np.minimum(bids[:, t] * 1000.0, -10.0)
        r = clear_market(net, nodes, np.full(nA, 0.45), lb, ub,
                         net.p_load * float(load[t]), net.q_load * float(load[t]),
                         cfg_net)
        if r['ok']:
            lmp.append(float(r['lmp'].mean()))
            vmin.append(float(np.sqrt(r['v2'].min())))
            lr.append(float(np.max(np.abs(r['pbr_pu']) / net.smax)))
            sv.append(float(r['relax_v'] + r['relax_l']))
        else:
            lmp.append(np.nan); vmin.append(np.nan); lr.append(np.nan); sv.append(np.nan)
    return np.array(lmp), np.array(vmin), np.array(lr), np.array(sv)


SCN = {
    'normal': dict(load=1.00, pv=1.00, wt=1.00),
    'load_peak': dict(load=1.25, pv=0.85, wt=0.80),
    'extreme_dev': dict(load=1.15, pv=1.15, wt=0.75),
}
for smax in (1500, 2000, 2500):
    print('\n===== smax_kva=%d =====' % smax)
    for nm, mult in SCN.items():
        lmp, vmin, lr, sv = run(mult, smax)
        lifted = np.where(lmp > 0.4505)[0].tolist()
        print('%-12s 抬升=%-16s 均价=%.4f 最高=%.4f vmin=%.4f 线路负载=%.2f 松弛=%.1e'
              % (nm, str(lifted), np.nanmean(lmp), np.nanmax(lmp),
                 np.nanmin(vmin), np.nanmax(lr), np.nansum(sv)))
