# -*- coding: utf-8 -*-
"""诊断：为什么 LMP 只有一根针；对比不同晚高峰宽度下的绑定时段。"""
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
from envs.market_env import build_scenario, to_96  # noqa: E402


def load_profile(sigma_evening, sigma_morning=2.6, evening_peak=0.42):
    h = np.arange(24)
    base = 0.52
    base = base + 0.26 * np.exp(-((h - 9.0) / sigma_morning) ** 2)
    base = base + evening_peak * np.exp(-((h - 19.0) / sigma_evening) ** 2)
    return np.clip(base, 0.0, 1.5)


def run_curve(load24, pv_mult=1.0, wt_mult=1.0):
    cfg_net = C.load_network_cfg()
    cfg_vpp = C.load_vpp_cfg()
    cfg_scn = C.load_scenario_cfg()
    net = load_network(C.ROOT)
    rng = np.random.default_rng(42)
    T = int(cfg_net['T_da'])
    nA = len(cfg_vpp['vpps'])
    nodes = [v['node'] - 1 for v in cfg_vpp['vpps']]
    pv = to_96(np.clip(np.sin((np.arange(24) - 6) / 12 * np.pi), 0, None) ** 1.4)[::4][:T] * pv_mult
    wt = to_96(np.clip(0.45 + 0.25 * np.sin(np.arange(24) / 24 * 4 * np.pi), 0.05, 1.0))[::4][:T] * wt_mult
    vpp_load_base = np.array([(v['pv'] + v['wt']) * cfg_vpp['scale']
                              * cfg_vpp['load_ratio'] for v in cfg_vpp['vpps']])
    bids = np.zeros((nA, T))
    for i, v in enumerate(cfg_vpp['vpps']):
        pv_fc = v['pv'] * cfg_vpp['scale'] * pv
        wt_fc = v['wt'] * cfg_vpp['scale'] * wt
        ld_fc = vpp_load_base[i] * load24 / max(np.mean(load24), 1e-9) * 0.6
        r_pv = rng.standard_normal((20, T)) * cfg_scn['err_sigma']['pv']
        r_wt = rng.standard_normal((20, T)) * cfg_scn['err_sigma']['wt']
        r_ld = rng.standard_normal((20, T)) * cfg_scn['err_sigma']['ld'] if False else \
            rng.standard_normal((20, T)) * cfg_scn['err_sigma']['load']
        res = day_ahead_bid(v, pv_fc, wt_fc, ld_fc, r_pv, r_wt, r_ld,
                            cfg_vpp, radius=1.0, method='mean_robust')
        bids[i] = res['p_bid']
    lmp_mean, vmin, active = [], [], []
    for t in range(T):
        lam = 0.45 + 0.10 * np.sin((t - 8) / 24 * 2 * np.pi)
        ub = np.maximum(bids[:, t] * 1000.0, 10.0)
        lb = np.minimum(bids[:, t] * 1000.0, -10.0)
        r = clear_market(net, nodes, np.full(nA, lam), lb, ub,
                         net.p_load * float(load24[t]),
                         net.q_load * float(load24[t]), cfg_net)
        if r['ok']:
            lmp_mean.append(float(r['lmp'].mean()))
            vmin.append(float(np.sqrt(r['v2'].min())))
            active.append(int(r['relax_v'] > 1e-12))
    return np.array(lmp_mean), np.array(vmin), np.array(active)


if __name__ == '__main__':
    for sig in (2.4, 3.0, 3.6, 4.2):
        prof = load_profile(sig) * 1.25
        lmp, vmin, active = run_curve(prof)
        lifted = np.where(lmp > 0.4505)[0]
        print('sigma=%.1f  负荷峰值点=%d  电压最低=%.4f  抬升时段=%s  最低电压曲线=%s'
              % (sig, int(np.argmax(prof)), vmin.min(), lifted.tolist(),
                 np.round(vmin[16:22], 4).tolist()))
