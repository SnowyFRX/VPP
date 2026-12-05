# -*- coding: utf-8 -*-
"""诊断六：λ 形态与场景负荷对 LMP 形态的影响（目标是正常日平、高峰日连续抬升）。"""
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

cfg_net = dict(C.load_network_cfg())
cfg_vpp = C.load_vpp_cfg()
cfg_scn = C.load_scenario_cfg()
net = load_network(C.ROOT)
T = int(cfg_net['T_da'])
nA = len(cfg_vpp['vpps'])
nodes = [v['node'] - 1 for v in cfg_vpp['vpps']]
vpp_load_base = np.array([(v['pv'] + v['wt']) * cfg_vpp['scale'] * cfg_vpp['load_ratio']
                          for v in cfg_vpp['vpps']])


def scenario_curves(name, mult):
    rng = np.random.default_rng(42)
    load = _profile_24h('load', cfg_scn, rng, mult['load'])
    pv = _profile_24h('pv', cfg_scn, rng, mult['pv'])
    wt = _profile_24h('wt', cfg_scn, rng, mult['wt'])
    return load, pv, wt


def run(name, mult, lam_mode):
    load, pv, wt = scenario_curves(name, mult)
    rng = np.random.default_rng(42)
    bids = np.zeros((nA, T))
    for i, v in enumerate(cfg_vpp['vpps']):
        pv_fc = v['pv'] * cfg_vpp['scale'] * pv
        wt_fc = v['wt'] * cfg_vpp['scale'] * wt
        ld_fc = vpp_load_base[i] * load / max(np.mean(load), 1e-9) * 0.6
        r_pv = rng.standard_normal((20, T)) * cfg_scn['err_sigma']['pv']
        r_wt = rng.standard_normal((20, T)) * cfg_scn['err_sigma']['wt']
        r_ld = rng.standard_normal((20, T)) * cfg_scn['err_sigma']['load']
        bids[i] = day_ahead_bid(v, pv_fc, wt_fc, ld_fc, r_pv, r_wt, r_ld,
                                cfg_vpp, radius=1.0, method='mean_robust')['p_bid']
    lmp, vmin, loadrate = [], [], []
    for t in range(T):
        if lam_mode == 'const':
            lam = 0.45
        else:
            lam = 0.45 + 0.10 * np.sin((t - 8) / 24 * 2 * np.pi)
        ub = np.maximum(bids[:, t] * 1000.0, 10.0)
        lb = np.minimum(bids[:, t] * 1000.0, -10.0)
        r = clear_market(net, nodes, np.full(nA, lam), lb, ub,
                         net.p_load * float(load[t]), net.q_load * float(load[t]),
                         cfg_net)
        if r['ok']:
            lmp.append(float(r['lmp'].mean()))
            vmin.append(float(np.sqrt(r['v2'].min())))
            loadrate.append(float(np.max(np.abs(r['pbr_pu']) / net.smax)))
        else:
            lmp.append(np.nan); vmin.append(np.nan); loadrate.append(np.nan)
    lmp = np.array(lmp)
    return lmp, np.array(vmin), np.array(loadrate)


SCN = {
    'normal': dict(load=1.00, pv=1.00, wt=1.00, carbon=1.00),
    'pv_high': dict(load=0.90, pv=1.25, wt=0.90, carbon=1.00),
    'load_peak*': dict(load=1.45, pv=0.85, wt=0.80, carbon=1.05),
    'carbon_volatile': dict(load=1.00, pv=1.00, wt=1.00, carbon=1.60),
    'extreme_dev': dict(load=1.15, pv=1.15, wt=0.75, carbon=1.35),
}

for mode in ('const', 'sin'):
    print('\n================ λ=%s ================' % mode)
    for nm, mult in SCN.items():
        lmp, vmin, lr = run(nm, mult, mode)
        lifted = np.where(lmp > 0.4505)[0].tolist()
        print('%-16s 抬升=%-14s 均价=%.5f 最高=%.5f  出清vmin=%.4f  最大线路负载=%.2f'
              % (nm, str(lifted), np.nanmean(lmp), np.nanmax(lmp),
                 np.nanmin(vmin), np.nanmax(lr)))
