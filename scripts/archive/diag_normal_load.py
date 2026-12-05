# -*- coding: utf-8 -*-
"""诊断二：正常日负荷乘子对最低电压与LMP抬升的影响。"""
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'app'))

import streamlit_app as A  # noqa: E402

orig = A.cfg_scn['multipliers']['normal']['load']
try:
    for mult in (1.00, 0.97, 0.95, 0.93, 0.90):
        A.cfg_scn['multipliers']['normal']['load'] = mult
        A._compare_scenarios.clear() if hasattr(A._compare_scenarios, 'clear') else None
        r = A.run_pipeline('normal', 42, 1.0, 32, None, policy='rule')
        lmp = np.asarray(r['lmp_curves'])
        lm = lmp.mean(axis=1)
        lifted = np.where(lm > 0.4505)[0].tolist()
        vmin_da = [float(np.sqrt(np.nanmin(lmp[t]))) for t in range(len(lm))]
        print('normal.load=%.2f  日前LMP抬升=%s  均价=%.5f  最高=%.5f  日前vmin=%.4f'
              % (mult, lifted, lm.mean(), lm.max(), min(vmin_da)))
finally:
    A.cfg_scn['multipliers']['normal']['load'] = orig
