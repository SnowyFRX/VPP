# -*- coding: utf-8 -*-
"""诊断九：提高 rho_v/rho_l（近硬约束）后，λ正弦下五场景 LMP 是否变干净。"""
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
    lmp, vmin, sv = [], [], []
    for t in range(T):
        lam = 0.45 if lam_mode == 'const' else 0.45 + 0.10 * np.sin((t - 8) / 24 * 2 * np.pi)
        ub = np.maximum(bids[:, t] * 1000.0, 10.0)
        lb = np.minimum(bids[:, t] * 1000.0, -10.0)
        r = clear_market(net, nodes, np.full(nA, lam), lb, ub,
                         net.p_load * float(load[t]), net.q_load * float(load[t]), cfg_net)
        lmp.append(float(r['lmp'].mean()) if r['ok'] else np.nan)
        vmin.append(float(np.sqrt(r['v2'].min())) if r['ok'] else np.nan)
        sv.append(float(r['relax_v'] + r['relax_l']) if r['ok'] else np.nan)
    return np.array(lmp), np.array(vmin), np.array(sv)


for rho in (1e7,):
    for lm in ('sin', 'const'):
        print('\n===== rho=%.0e λ=%s =====' % (rho, lm))
        for nm in ['normal', 'pv_high', 'load_peak', 'carbon_volatile', 'extreme_dev']:
            lmp, vmin, sv = run(nm, rho, lm)
            print('%-16s LMP: %.4f..%.4f  vmin=%.4f  松弛=%.1e'
                  % (nm, np.nanmin(lmp), np.nanmax(lmp), np.nanmin(vmin), np.nansum(sv)))
            print('        曲线=%s' % np.round(lmp, 4).tolist())
