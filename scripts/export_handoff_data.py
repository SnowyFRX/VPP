# -*- coding: utf-8 -*-
"""为演示/前端对接准备一份真实数据包（导出到 outputs/handoff_data/）。

内容：
  1. 附录 D 标准导出包（load_peak 场景）—— 含 dispatch/price/carbon/contract CSV
  2. 汇总表：ablation_compare / method_mc / method_compare / sensitivity
  3. 各场景日前结果 CSV

运行：
    .\.venv\Scripts\python.exe scripts/export_handoff_data.py
"""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'app'))

from envs import config as C                      # noqa: E402
from evaluation.export_bundle import build_experiment_zip   # noqa: E402
import streamlit_app as A                        # noqa: E402

OUT = os.path.join(ROOT, 'outputs', 'handoff_data')
os.makedirs(OUT, exist_ok=True)

cfg_net = C.load_network_cfg()
cfg_vpp = C.load_vpp_cfg()
cfg_carbon = C.load_carbon_cfg()
cfg_scn = C.load_scenario_cfg()

# ── 1. 附录 D 导出包：负荷高峰日（阻塞特征最完整）──────────
print('[1/3] 生成附录 D 导出包（load_peak）…')
res = A.run_pipeline('load_peak', 42, 1.0, 96, None, policy='rule')
print('     LMP %.4f..%.4f  抬升时段 %s  价差 %.4f'
      % (min(r['平均电价'] for r in res['da_rows']),
         max(r['平均电价'] for r in res['da_rows']),
         [r['时段'] for r in res['da_rows'] if r['最大价差'] > 1e-6],
         max(r['最大价差'] for r in res['da_rows'])))
zbytes = build_experiment_zip(res, cfg_net, cfg_vpp, cfg_carbon, cfg_scn)
zp = os.path.join(OUT, 'export_bundle_load_peak.zip')
with open(zp, 'wb') as f:
    f.write(zbytes)
print('     ->', os.path.basename(zp), '(%d bytes)' % len(zbytes))

# 解压一份明文，方便直接看字段
import zipfile
with zipfile.ZipFile(zp) as zf:
    zf.extractall(os.path.join(OUT, 'export_bundle_load_peak'))
    print('     解压后文件:', sorted(zf.namelist()))

# ── 2. 汇总表 ────────────────────────────────────────────
print('[2/3] 拷贝汇总表…')
for name in ['ablation_compare.csv', 'ablation_compare.json',
             'method_mc.csv', 'method_mc.json',
             'method_compare.csv', 'method_compare.json']:
    src = os.path.join(ROOT, 'outputs', name)
    if os.path.exists(src):
        shutil.copy2(src, os.path.join(OUT, name))
        print('     ->', name)

sens = os.path.join(ROOT, 'outputs', 'sensitivity', 'sensitivity_results.csv')
if os.path.exists(sens):
    shutil.copy2(sens, os.path.join(OUT, 'sensitivity_results.csv'))
    print('     -> sensitivity_results.csv')

# ── 3. 各场景日前结果 ──────────────────────────────────
print('[3/3] 拷贝各场景日前结果…')
n = 0
for name in sorted(os.listdir(os.path.join(ROOT, 'outputs'))):
    if name.startswith('day_ahead_results_') and name.endswith('.csv'):
        shutil.copy2(os.path.join(ROOT, 'outputs', name), os.path.join(OUT, name))
        n += 1
print('     -> %d 个 day_ahead_results_*.csv' % n)

print('\n完成。数据包目录：', OUT)
