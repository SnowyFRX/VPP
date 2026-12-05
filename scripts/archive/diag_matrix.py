# -*- coding: utf-8 -*-
"""定论实验：容量用 net.smax 后，rho × λ 组合下五场景的真实电压与电价。"""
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
vpp_load_base = np.array([(v['pv'] + v['wt']) * scale * cfg_vpp['load_ratio']
                          for v in cfg_vpp['vpps']])
MULT = cfg_scn['multipliers']


def run(name, rho, lam_mode):
    cfg_net = dict(C.load_network_cfg())
    cfg_net['rho_v'] = rho
    cfg_net['rho_l'] = rho
    m = MULT[name]
    rng = np.random.default_rng(42)
    load = _profile_24h('load', cfg_scn, rng, m['load'])
    pv = _profile_24h('pv', cfg_scn, rng, m['pv'])
    wt = _profile_24h('wt', cfg_scn, rng, m['wt'])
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
    lmp, vmin, vmax, sv = [], [], [], []
    for t in range(T):
        lam = 0.45 if lam_mode == 'const' else 0.45 + 0.10 * np.sin((t - 8) / 24 * 2 * np.pi)
        ub = np.maximum(bids[:, t] * 1000.0, 10.0)
        lb = np.minimum(bids[:, t] * 1000.0, -10.0)
        r = clear_market(net, nodes, np.full(nA, lam), lb, ub,
                         net.p_load * float(load[t]), net.q_load * float(load[t]), cfg_net)
        if r['ok']:
            lmp.append(float(r['lmp'].mean()))
            vmin.append(float(np.sqrt(r['v2'].min())))
            vmax.append(float(np.sqrt(r['v2'].max())))
            sv.append(float(r['relax_v'] + r['relax_l']))
        else:
            lmp.append(np.nan); vmin.append(np.nan); vmax.append(np.nan); sv.append(np.nan)
    return np.array(lmp), np.array(vmin), np.array(vmax), np.array(sv)


SCN = ['normal', 'pv_high', 'load_peak', 'carbon_volatile', 'extreme_dev']
for rho, lm in [(5000, 'sin'), (5000, 'const'), (1e6, 'const'), (1e6, 'sin')]:
    print('\n===== rho=%.0e λ=%s =====' % (rho, lm))
    for nm in SCN:
        lmp, vmin, vmax, sv = run(nm, rho, lm)
        lift = np.where(lmp > 0.4505)[0].tolist()
        print('  %-16s LMP=%.4f..%.4f lift=%-12s V=%.4f..%.4f 松弛=%.1e'
              % (nm, np.nanmin(lmp), np.nanmax(lmp), str(lift),
                 np.nanmin(vmin), np.nanmax(vmax), np.nansum(sv)))
