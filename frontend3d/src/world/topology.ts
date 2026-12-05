// IEEE33 节点拓扑（1-indexed，与数据字典 bus_01..bus_33 一致）
// 支路阻抗取标准 Baran & Wu case33 参数（Ω），仅用于电气距离比例（示意插值），不做潮流计算。
import * as THREE from 'three';

export interface Branch { from: number; to: number; r: number; x: number; }

export const BRANCHES: Branch[] = [
  { from: 1, to: 2, r: 0.0922, x: 0.0477 },
  { from: 2, to: 3, r: 0.4930, x: 0.2511 },
  { from: 3, to: 4, r: 0.3660, x: 0.1864 },
  { from: 4, to: 5, r: 0.3811, x: 0.1941 },
  { from: 5, to: 6, r: 0.8190, x: 0.7070 },
  { from: 6, to: 7, r: 0.1872, x: 0.6188 },
  { from: 7, to: 8, r: 0.7114, x: 0.2351 },
  { from: 8, to: 9, r: 1.0300, x: 0.7400 },
  { from: 9, to: 10, r: 1.0440, x: 0.7400 },
  { from: 10, to: 11, r: 0.1966, x: 0.0650 },
  { from: 11, to: 12, r: 0.3744, x: 0.1238 },
  { from: 12, to: 13, r: 1.4680, x: 1.1550 },
  { from: 13, to: 14, r: 0.5416, x: 0.7129 },
  { from: 14, to: 15, r: 0.5910, x: 0.5260 },
  { from: 15, to: 16, r: 0.7463, x: 0.5450 },
  { from: 16, to: 17, r: 1.2890, x: 1.7210 },
  { from: 17, to: 18, r: 0.7320, x: 0.5740 },
  { from: 2, to: 19, r: 0.1640, x: 0.1565 },
  { from: 19, to: 20, r: 1.5042, x: 1.3554 },
  { from: 20, to: 21, r: 0.4095, x: 0.4784 },
  { from: 21, to: 22, r: 0.7089, x: 0.9373 },
  { from: 3, to: 23, r: 0.4512, x: 0.3083 },
  { from: 23, to: 24, r: 0.8980, x: 0.7091 },
  { from: 24, to: 25, r: 0.8960, x: 0.7011 },
  { from: 6, to: 26, r: 0.2030, x: 0.1034 },
  { from: 26, to: 27, r: 0.2842, x: 0.1447 },
  { from: 27, to: 28, r: 1.0590, x: 0.9337 },
  { from: 28, to: 29, r: 0.8042, x: 0.7006 },
  { from: 29, to: 30, r: 0.5075, x: 0.2585 },
  { from: 30, to: 31, r: 0.9744, x: 0.9630 },
  { from: 31, to: 32, r: 0.3105, x: 0.3619 },
  { from: 32, to: 33, r: 0.3410, x: 0.5302 },
];

// 纸面布局坐标（XZ 平面，y 向上）。主干馈线横向，三条支线手绘展开。
export const BUS_POS: Record<number, THREE.Vector3> = {};
{
  const wob = (i: number, a: number) => Math.sin(i * 2.7) * a;
  for (let b = 1; b <= 18; b++) {
    BUS_POS[b] = new THREE.Vector3(-84 + (b - 1) * 8.4, 0, -18 + wob(b, 1.6));
  }
  const latA: [number, number, number][] = [[19, -74, -2], [20, -70, 12], [21, -66, 26], [22, -61, 40]];
  for (const [b, x, z] of latA) BUS_POS[b] = new THREE.Vector3(x, 0, z);
  const latB: [number, number, number][] = [[23, -66, -34], [24, -62, -48], [25, -57, -62]];
  for (const [b, x, z] of latB) BUS_POS[b] = new THREE.Vector3(x, 0, z);
  const latC: [number, number, number][] = [
    [26, -42, 4], [27, -39, 13], [28, -36, 22], [29, -32, 31],
    [30, -28, 40], [31, -24, 49], [32, -19, 58], [33, -14, 67],
  ];
  for (const [b, x, z] of latC) BUS_POS[b] = new THREE.Vector3(x, 0, z);
}

// 父节点表（辐射树，根为 bus1）
export const PARENT: Record<number, number> = {};
for (const br of BRANCHES) PARENT[br.to] = br.from;

// 电气距离（累计 r+x），归一化到 bus18（真实最低电压节点）
const DIST: Record<number, number> = { 1: 0 };
for (const br of BRANCHES) DIST[br.to] = DIST[br.from] + br.r + br.x;
const D18 = DIST[18];

/** 0(根)→1(bus18) 的电气距离比例，用于 Vmin/Vmax 之间的逐节点示意插值 */
export function busDepthFactor(bus: number): number {
  return Math.min(1, (DIST[bus] ?? 0) / D18);
}

/** 从根到 bus 的路径（含 bus） */
export function pathToRoot(bus: number): number[] {
  const path = [bus];
  let cur = bus;
  while (PARENT[cur] !== undefined) { cur = PARENT[cur]; path.push(cur); }
  return path;
}

// VPP 分区中心（相对接入母线偏移，避免与网架线条重叠）
export const VPP_DISTRICT_POS: Record<number, THREE.Vector3> = {
  8: BUS_POS[8].clone().add(new THREE.Vector3(2, 0, -24)),
  15: BUS_POS[15].clone().add(new THREE.Vector3(2, 0, -24)),
  24: BUS_POS[24].clone().add(new THREE.Vector3(-20, 0, -4)),
  30: BUS_POS[30].clone().add(new THREE.Vector3(20, 0, 4)),
};

export const PAPER_BOUNDS = { minX: -110, maxX: 85, minZ: -80, maxZ: 85 };
