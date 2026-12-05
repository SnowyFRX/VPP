# -*- coding: utf-8 -*-
"""生成 IEEE33 (case33bw) 标准算例数据：bus.csv / branch.csv。

来源：MATPOWER / Baran & Wu 1989 标准算例（baseMVA=10, baseKV=12.66）。
校验：有功负荷合计 3715 kW，无功负荷合计 2300 kVar。
"""
import csv
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(HERE), 'data')

# 节点负荷 (kW, kVar)，索引 = 节点号 1..33
LOAD = {
    1: (0, 0), 2: (100, 60), 3: (90, 40), 4: (120, 80), 5: (60, 30),
    6: (60, 20), 7: (200, 100), 8: (200, 100), 9: (60, 20), 10: (60, 20),
    11: (45, 30), 12: (60, 35), 13: (60, 35), 14: (120, 80), 15: (60, 10),
    16: (60, 20), 17: (60, 20), 18: (90, 40), 19: (90, 40), 20: (90, 40),
    21: (90, 40), 22: (90, 40), 23: (90, 50), 24: (420, 200), 25: (420, 200),
    26: (60, 25), 27: (60, 25), 28: (60, 20), 29: (120, 70), 30: (200, 600),
    31: (150, 70), 32: (210, 100), 33: (60, 40),
}

# 支路 (from, to, r[ohm], x[ohm])
BRANCH = [
    (1, 2, 0.0922, 0.0470), (2, 3, 0.4930, 0.2511), (3, 4, 0.3660, 0.1864),
    (4, 5, 0.3811, 0.1941), (5, 6, 0.8190, 0.7070), (6, 7, 0.1872, 0.6188),
    (7, 8, 0.7114, 0.2351), (8, 9, 1.0300, 0.7400), (9, 10, 1.0440, 0.7400),
    (10, 11, 0.1966, 0.0650), (11, 12, 0.3744, 0.1238), (12, 13, 1.4680, 1.1550),
    (13, 14, 0.5416, 0.7129), (14, 15, 0.5910, 0.5260), (15, 16, 0.7463, 0.5450),
    (16, 17, 1.2890, 1.7210), (17, 18, 0.7320, 0.5740), (2, 19, 0.1640, 0.1565),
    (19, 20, 1.5042, 1.3554), (20, 21, 0.4095, 0.4784), (21, 22, 0.7089, 0.9373),
    (3, 23, 0.4512, 0.3083), (23, 24, 0.8980, 0.7091), (24, 25, 0.8960, 0.7011),
    (6, 26, 0.2030, 0.1034), (26, 27, 0.2842, 0.1447), (27, 28, 1.0590, 0.9337),
    (28, 29, 0.8042, 0.7006), (29, 30, 0.5075, 0.2585), (30, 31, 0.9744, 0.9630),
    (31, 32, 0.3105, 0.3619), (32, 33, 0.3410, 0.5302),
]

# 支路容量 (kVA)，按标准算例各支路热稳限值给一个统一充裕值
SMAX_KVA = 10000.0


def main():
    assert len(BRANCH) == 32
    assert abs(sum(p for p, _ in LOAD.values()) - 3715) < 1e-6
    assert abs(sum(q for _, q in LOAD.values()) - 2300) < 1e-6

    with open(os.path.join(DATA, 'ieee33_bus.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['nodeid', 'nodetype', 'basekV', 'Pload_kW', 'Qload_kVar', 'x', 'y'])
        for n in range(1, 34):
            p, q = LOAD[n]
            w.writerow([n, 'slack' if n == 1 else 'PQ', 12.66, p, q, n * 20, 0])

    with open(os.path.join(DATA, 'ieee33_branch.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['branchid', 'fromnode', 'tonode', 'R_ohm', 'X_ohm', 'Smax_kVA'])
        for i, (fr, to, r, x) in enumerate(BRANCH, start=1):
            w.writerow([i, fr, to, r, x, SMAX_KVA])

    print('bus=33 branch=32  P_total=3715 kW  Q_total=2300 kVar')
    print('written to', DATA)


if __name__ == '__main__':
    main()
