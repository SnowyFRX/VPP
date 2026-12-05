# -*- coding: utf-8 -*-
"""线性化 DistFlow（LinDistFlow），电压采用 **V²（p.u.²）** 口径。

为什么是 V²：
    严格线性化形式是  v²_j = v²_i - 2(r·P + x·Q)
    若把 U 当幅值代入递推，越限判据会差一个量级。故全程用 v²。

递推（单时段，纯功率求和，不计网损）：
    P_br = 子树负荷之和 ；  v²_child = v²_parent - 2 (r_pu·P_br_pu + x_pu·Q_br_pu)
"""
import numpy as np

# 电压限值（p.u. 与 p.u.² 两种口径都在这里定义，避免各处口径漂移）
# 按 GB/T 12325：10 kV 及以下三相供电允许 ±7%
VMIN = 0.93
VMAX = 1.07
V2MIN = VMIN ** 2   # 0.8649
V2MAX = VMAX ** 2   # 1.1449


def node_net_pq(net, p_net_kw, q_net_kvar=None):
    """净注入 -> 净负荷（p.u.）。注入为正，负荷为正表示消耗。"""
    if q_net_kvar is None:
        q_net_kvar = np.zeros(net.n_bus)
    p = (net.p_load - p_net_kw) / 1000.0 / net.base_mva
    q = (net.q_load - q_net_kvar) / 1000.0 / net.base_mva
    return p, q


def branch_pq(net, p_net_kw, q_net_kvar=None):
    """返回各支路通过功率（p.u.），正方向 from->to。

    支路 b 为 f->t，通过它的功率 = 节点 t 的子树总和（subtree_load 已把后代累加进来）。
    """
    p, q = node_net_pq(net, p_net_kw, q_net_kvar)
    p_sum, q_sum = net.subtree_load(p, q)
    return p_sum[net.t], q_sum[net.t]


def solve_distflow(net, p_net_kw, q_net_kvar=None):
    """线性化潮流：返回 v2 (p.u.²)，长度 n_bus。"""
    p_br, q_br = branch_pq(net, p_net_kw, q_net_kvar)
    r_pu = net.r / net.z_base
    x_pu = net.x / net.z_base
    v2 = np.ones(net.n_bus)
    for n in net.order[1:]:
        b = net.parent_branch[n]
        v2[n] = v2[net.f[b]] - 2.0 * (r_pu[b] * p_br[b] + x_pu[b] * q_br[b])
    return v2


def incidence(net):
    """构造 LP 用的关联矩阵。

    返回 A_flow (n_br × n_bus)：支路功率 = A_flow @ 节点净负荷（p.u.）。
    即 P_br[b] = Σ_n A_flow[b, n] * p_load[n]（该支路下游所有节点之和）。
    """
    A = np.zeros((net.n_br, net.n_bus))
    # 每条支路的下游节点集合
    down = [[] for _ in range(net.n_br)]
    for n in net.reverse_order:
        b = net.parent_branch[n]
        if b >= 0:
            down[b].append(n)
            down[b].extend(down_of(net, down, n))
    for b in range(net.n_br):
        for n in down[b]:
            A[b, n] = 1.0
    return A


def subtree_mask(net):
    """返回 S (n_br × n_bus) 0/1 矩阵：S[b, n] = 1 表示节点 n 在支路 b 的下游。"""
    S = np.zeros((net.n_br, net.n_bus))
    for b in range(net.n_br):
        stack = [net.t[b]]
        while stack:
            n = stack.pop()
            S[b, n] = 1.0
            for cb in net.children[n]:
                stack.append(net.t[cb])
    return S


def distflow_matrix(net):
    """生成 v2 = 1 - M @ p_load 形式（线性），M 形状 (n_bus, n_bus)，含 Q 项需分开。

    返回 (Mp, Mq)：v2 = 1 - Mp @ p_pu - Mq @ q_pu
    """
    S = subtree_mask(net)
    r_pu = net.r / net.z_base
    x_pu = net.x / net.z_base

    # 每条支路对下游节点电压降的贡献系数
    Mp = np.zeros((net.n_bus, net.n_bus))
    Mq = np.zeros((net.n_bus, net.n_bus))
    for n in net.order[1:]:
        b = net.parent_branch[n]
        # 从根到 n 路径上的所有支路
        path = []
        cur = n
        while net.parent_branch[cur] >= 0:
            bb = net.parent_branch[cur]
            path.append(bb)
            cur = net.f[bb]
        for bb in path:
            Mp[n, :] += 2.0 * r_pu[bb] * S[bb, :]
            Mq[n, :] += 2.0 * x_pu[bb] * S[bb, :]
    return Mp, Mq
