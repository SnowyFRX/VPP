# -*- coding: utf-8 -*-
"""IEEE33 辐射状配电网：拓扑 + 前推回代交流潮流（AC Power Flow）。"""
import csv
import os

import numpy as np


class IEEE33:
    """Baran & Wu 33 节点辐射网。节点编号 1..33，根节点为 1。"""

    def __init__(self, bus_csv, branch_csv, base_mva=10.0, base_kv=12.66):
        self.base_mva = float(base_mva)
        self.base_kv = float(base_kv)
        self.z_base = self.base_kv ** 2 / self.base_mva  # ohm

        # ---- 节点 ----
        self.n_bus = 0
        self.p_load = []
        self.q_load = []
        with open(bus_csv, encoding='utf-8') as f:
            for row in csv.DictReader(f):
                self.p_load.append(float(row['Pload_kW']))
                self.q_load.append(float(row['Qload_kVar']))
        self.n_bus = len(self.p_load)
        self.p_load = np.array(self.p_load)
        self.q_load = np.array(self.q_load)

        # ---- 支路（0-based 索引）----
        self.n_br = 0
        self.f = []
        self.t = []
        self.r = []
        self.x = []
        self.smax = []
        with open(branch_csv, encoding='utf-8') as f:
            for row in csv.DictReader(f):
                self.f.append(int(row['fromnode']) - 1)
                self.t.append(int(row['tonode']) - 1)
                self.r.append(float(row['R_ohm']))
                self.x.append(float(row['X_ohm']))
                self.smax.append(float(row['Smax_kVA']))
        self.n_br = len(self.f)
        self.f = np.array(self.f, dtype=int)
        self.t = np.array(self.t, dtype=int)
        self.r = np.array(self.r)
        self.x = np.array(self.x)
        self.z_pu = (self.r + 1j * self.x) / self.z_base
        self.smax = np.array(self.smax) / 1000.0 / self.base_mva  # p.u.

        self._build_tree()

    # ------------------------------------------------------------------ 拓扑
    def _build_tree(self):
        """建 parent / children / 拓扑序（辐射网，每条支路 to 节点有唯一父支路）。"""
        self.parent_branch = -np.ones(self.n_bus, dtype=int)
        self.children = [[] for _ in range(self.n_bus)]
        for b in range(self.n_br):
            p, c = self.f[b], self.t[b]
            self.parent_branch[c] = b
            self.children[p].append(b)

        # BFS 拓扑序（根在前）
        order = [0]
        for n in order:
            for b in self.children[n]:
                order.append(self.t[b])
        assert len(order) == self.n_bus, '网架非连通或不含环'
        self.order = order
        self.depth = np.zeros(self.n_bus, dtype=int)
        for n in order[1:]:
            self.depth[n] = self.depth[self.f[self.parent_branch[n]]] + 1
        self.reverse_order = order[::-1]

    def subtree_load(self, p, q):
        """按拓扑顺序把节点负荷累加到子树上，返回每条支路的通过功率（kW/kVar）。"""
        p_sum = p.copy()
        q_sum = q.copy()
        for n in self.reverse_order:
            b = self.parent_branch[n]
            if b >= 0:
                p_sum[self.f[b]] += p_sum[n]
                q_sum[self.f[b]] += q_sum[n]
        return p_sum, q_sum

    # ------------------------------------------------------------ 交流潮流
    def solve_power_flow(self, p_net_kw=None, q_net_kvar=None, v_root=1.0,
                         tol=1e-10, max_iter=200):
        """前推回代。p_net_kw/q_net_kvar 为各节点「净注入」（正=发电），缺省为 0。

        v_root 为根节点（变电站母线）电压，模拟 OLTC 升压档位。
        返回 V_pu (幅值), 收敛标志。
        """
        if p_net_kw is None:
            p_net_kw = np.zeros(self.n_bus)
        if q_net_kvar is None:
            q_net_kvar = np.zeros(self.n_bus)
        # 净负荷 = 负荷 - 注入（注入为正）
        p = (self.p_load - p_net_kw) / 1000.0 / self.base_mva
        q = (self.q_load - q_net_kvar) / 1000.0 / self.base_mva

        v = np.ones(self.n_bus, dtype=complex) * v_root
        for _ in range(max_iter):
            i_load = np.conj((p + 1j * q) / v)
            i_br = np.zeros(self.n_br, dtype=complex)
            # 后推：从叶到根累加电流
            for n in self.reverse_order:
                b = self.parent_branch[n]
                if b >= 0:
                    i_br[b] = i_load[n] + sum(
                        (i_br[c] for c in self.children[n]), 0j)
            # 前推：从根到叶更新电压
            v_new = np.ones(self.n_bus, dtype=complex) * v_root
            for n in self.order[1:]:
                b = self.parent_branch[n]
                v_new[n] = v_new[self.f[b]] - self.z_pu[b] * i_br[b]
            dv = np.max(np.abs(np.abs(v_new) - np.abs(v)))
            v = v_new
            if dv < tol:
                self._cache(v, i_br)
                return np.abs(v), True
        self._cache(v, i_br)
        return np.abs(v), False

    def _cache(self, v_complex, i_br):
        self._v_complex = v_complex
        self._i_br = i_br

    def branch_flow_kw(self, p_net_kw=None, ac=True):
        """按支路返回通过的有功功率（kW），正方向 from->to。

        ac=True 时用最近一次交流潮流的电压/电流算真实支路功率（含网损）；
        否则按纯功率求和（不计网损）。
        """
        if ac and getattr(self, '_i_br', None) is not None and p_net_kw is None:
            v = self._v_complex
            s_br = v[self.f] * np.conj(self._i_br) * self.base_mva * 1000.0
            return s_br.real
        if p_net_kw is None:
            p_net_kw = np.zeros(self.n_bus)
        p = (self.p_load - p_net_kw) / 1000.0 / self.base_mva
        p_sum, _ = self.subtree_load(p, np.zeros_like(p))
        return p_sum[self.t] * 1000.0 * self.base_mva

    def vpp_injection(self, vpp_p_kw):
        """把 {node: p_kw} 映射成节点净注入向量（kW）。"""
        inj = np.zeros(self.n_bus)
        for node, p in vpp_p_kw.items():
            inj[node - 1] += p
        return inj


def load_network(root='.'):
    d = os.path.join(root, 'data')
    return IEEE33(os.path.join(d, 'ieee33_bus.csv'), os.path.join(d, 'ieee33_branch.csv'))
