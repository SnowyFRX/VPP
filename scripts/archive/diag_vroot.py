# -*- coding: utf-8 -*-
"""诊断三：根电压 v_root 对五场景阻塞分布的影响。"""
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'app'))

import streamlit_app as A  # noqa: E402
from envs import config as C  # noqa: E402

orig = A.cfg_net.get('v_root', 1.0)
try:
    for vr in (1.04, 1.05, 1.06, 1.07):
        A.cfg_net['v_root'] = vr
        print('\n=== v_root=%.2f ===' % vr)
        for scn in ['normal', 'load_peak', 'extreme_dev']:
            r = A.run_pipeline(scn, 42, 1.0, 16, None, policy='rule')
            lmp = np.asarray(r['lmp_curves'])
            lm = lmp.mean(axis=1)
            lifted = np.where(lm > 0.4505)[0].tolist()
            # 日前出清最低电压（从 da_rows）
            print('  %-12s 抬升=%-12s 均价=%.5f 最高=%.5f 日前最低电压=%.4f'
                  % (scn, str(lifted), lm.mean(), lm.max(),
                     min(x['最低电压'] for x in r['da_rows'])))
finally:
    A.cfg_net['v_root'] = orig
