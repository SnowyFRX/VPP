# -*- coding: utf-8 -*-
"""诊断七：VPP 出清界放宽到物理容量 + 电压硬约束（大惩罚），看能否得到干净阻塞 LMP。"""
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
print('各VPP总容量(kW)=', np.round(caps_kw, 1))
vpp_load_base = np.array([(v['pv'] + v['wt']) * scale * cfg_vpp['load_ratio']
                          for v in cfg_vpp['vpps']])


def run(mult, wide_bound, rho_v):
    cfg_net = dict(C.load_network_cfg())
    cfg_net['rho_v'] = rho_v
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
    lmp, vmin, sv_sum, pnet_use = [], [], [], []
    for t in range(T):
        lam = 0.45
        if wide_bound:
            ub = caps_kw.copy()
            lb = -caps_kw.copy()
        else:
            ub = np.maximum(bids[:, t] * 1000.0, 10.0)
            lb = np.minimum(bids[:, t] * 1000.0, -10.0)
        r = clear_market(net, nodes, np.full(nA, lam), lb, ub,
                         net.p_load * float(load[t]), net.q_load * float(load[t]),
                         cfg_net)
        if r['ok']:
            lmp.append(float(r['lmp'].mean()))
            vmin.append(float(np.sqrt(r['v2'].min())))
            sv_sum.append(float(r['relax_v']))
            pnet_use.append(np.asarray(r['pnet_kw']))
        else:
            lmp.append(np.nan); vmin.append(np.nan); sv_sum.append(np.nan)
            pnet_use.append(np.zeros(nA))
    return np.array(lmp), np.array(vmin), np.array(sv_sum), np.array(pnet_use)


SCN = {
    'normal': dict(load=1.00, pv=1.00, wt=1.00),
    'load_peak': dict(load=1.25, pv=0.85, wt=0.80),
    'extreme_dev': dict(load=1.15, pv=1.15, wt=0.75),
}
for rho in (1e7,):
    for wb in (False, True):
        print('\n===== wide_bound=%s rho_v=%.0e =====' % (wb, rho))
        for nm, mult in SCN.items():
            lmp, vmin, sv, pn = run(mult, wb, rho)
            lifted = np.where(lmp > 0.4505)[0].tolist()
            print('%-12s 抬升=%-14s 均价=%.4f 最高=%.4f vmin=%.4f 松弛合计=%.2e'
                  % (nm, str(lifted), np.nanmean(lmp), np.nanmax(lmp),
                     np.nanmin(vmin), np.nansum(sv)))
