# -*- coding: utf-8 -*-
"""用 pandapower 的标准 case33bw 交叉验证自研前推回代潮流与参数表。"""
import sys

import numpy as np
import pandapower as pp
import pandapower.networks as pn

sys.path.insert(0, '.')
from envs.ieee33 import load_network  # noqa: E402

net = pn.case33bw()
pp.runpp(net, init='flat', calculate_voltage_angles=False, numba=False)

print('=== pandapower case33bw ===')
print('buses=%d lines=%d(含联络线) loads=%d' % (len(net.bus), len(net.line), len(net.load)))
print('Vmin=%.4f @bus%d' % (net.res_bus.vm_pu.min(), net.res_bus.vm_pu.idxmin() + 1))
print('P_loss=%.1f kW' % (net.res_line.pl_mw.sum() * 1000))
print('P_load=%.1f kW  Q_load=%.1f kVar' % (net.load.p_mw.sum() * 1000, net.load.q_mvar.sum() * 1000))

mine = load_network('.')

# ---- 支路按 (from,to) 匹配 ----
pp_r = net.line.r_ohm_per_km.values * net.line.length_km.values
pp_x = net.line.x_ohm_per_km.values * net.line.length_km.values
lookup = {}
for i in range(len(net.line)):
    key = (int(net.line.from_bus.at[i]) + 1, int(net.line.to_bus.at[i]) + 1)
    lookup[key] = (pp_r[i], pp_x[i], float(net.line.max_i_ka.at[i]))

print('\n=== 支路参数比对 ===')
bad = 0
for b in range(mine.n_br):
    key = (int(mine.f[b]) + 1, int(mine.t[b]) + 1)
    if key not in lookup:
        print('  br%02d %s 在标准算例中不存在' % (b + 1, key))
        bad += 1
        continue
    r0, x0, imax = lookup[key]
    if abs(mine.r[b] - r0) > 1e-6 or abs(mine.x[b] - x0) > 1e-6:
        print('  br%02d %s  我: r=%.4f x=%.4f | 标准: r=%.4f x=%.4f'
              % (b + 1, key, mine.r[b], mine.x[b], r0, x0))
        bad += 1
print('支路偏差条数 = %d / %d' % (bad, mine.n_br))

# ---- 节点负荷对比 ----
pp_p_node = np.zeros(33)
pp_q_node = np.zeros(33)
for i in range(len(net.load)):
    b = int(net.load.bus.at[i])
    pp_p_node[b] += net.load.p_mw.at[i] * 1000
    pp_q_node[b] += net.load.q_mvar.at[i] * 1000

print('\n=== 节点负荷比对 ===')
dp = np.abs(mine.p_load - pp_p_node)
dq = np.abs(mine.q_load - pp_q_node)
print('P 最大偏差 %.4f kW   Q 最大偏差 %.4f kVar' % (dp.max(), dq.max()))
for n in np.where((dp > 1e-6) | (dq > 1e-6))[0]:
    print('  bus%02d  我: P=%.1f Q=%.1f | 标准: P=%.1f Q=%.1f'
          % (n + 1, mine.p_load[n], mine.q_load[n], pp_p_node[n], pp_q_node[n]))

# ---- 潮流结果 ----
v_mine, ok = mine.solve_power_flow()
v_pp = net.res_bus.vm_pu.values
print('\n=== 潮流结果 ===')
print('自研:      Vmin=%.4f @bus%d  loss=%.1f kW'
      % (v_mine.min(), v_mine.argmin() + 1, mine.branch_flow_kw()[0] - 3715))
print('pandapower: Vmin=%.4f @bus%d' % (v_pp.min(), v_pp.argmin() + 1))
print('电压最大偏差 = %.5f p.u.' % np.abs(v_mine - v_pp).max())
