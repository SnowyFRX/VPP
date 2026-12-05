// 演示数据：以 vpp_sim 真实运行结果为锚点（load_peak, seed=42, rule 策略）。
// 标注 ★ 的数值为数据字典/项目介绍中的真实值；其余曲线为保持锚点一致的示意插值，
// UI 中明确标注"演示数据"。导入真实 CSV 后全部替换。
import { CARBON_WINDOW_STEPS, N_BUSES, N_HOURS, N_STEPS } from '../config';
import type { AblationRow, CarbonRow, ContractRow, Dataset, DispatchRow, McRow, Metrics, PriceMatrix, SensRow } from './types';
import { busDepthFactor } from '../world/topology';

const BLOCK_HOURS = [9, 18, 19, 20];            // ★ 真实阻塞时段
const LMP_BASE = 0.4929;                        // ★ 含碳边际成本（0.45 + 0.5366×80/1000）
const LMP_BLOCK = 0.5968;                       // ★
const SPREAD_BLOCK = 0.1064;                     // ★ 含碳口径节点价差（原 0.15）

// ★ 碳价轨迹（carbon.csv 真实窗口成交价）
const CARBON_PRICES: [number, number][] = [[0, 80.0], [32, 80.349], [64, 81.192], [88, 83.893]];

function carbonPriceAt(step: number): number {
  let p = CARBON_PRICES[0][1];
  for (const [s, v] of CARBON_PRICES) if (step >= s) p = v;
  return p;
}

// 上级购电曲线（kW）：h0/h1 为真实样本 2587.3/2589.9；阻塞时段逼近变压器上限 4000（★ pgrid_max_kw）
const PGRID_ANCHOR: number[] = [
  2587.3, 2589.9, 2520, 2460, 2430, 2500, 2750, 3150, 3600, 3980,
  3550, 3300, 3200, 3150, 3250, 3450, 3700, 3900, 4000, 4000,
  3990, 3500, 3050, 2750,
];

// 各 VPP 日前申报（MW）：h0 为真实样本；白天光伏盈余转卖出，晚峰买电（示意）
function demoBids(h: number): number[] {
  if (h === 0) return [-0.2025, -0.1229, -0.1232, -0.2047]; // ★ 样本
  if (h === 1) return [-0.2051, -0.125, -0.1292, -0.2101];  // ★ 样本
  const sun = Math.max(0, Math.sin(((h - 6) / 12) * Math.PI)); // 6-18 点日照
  const peak = BLOCK_HOURS.includes(h) ? -0.25 : 0;
  const base = [-0.2, -0.12, -0.12, -0.2];
  const gain = [0.55, 0.38, 0.4, 0.58];
  return base.map((b, i) => +(b + sun * gain[i] + peak * (i === 0 || i === 3 ? 1 : 0.6)).toFixed(4));
}

function buildContract(): ContractRow[] {
  const rows: ContractRow[] = [];
  for (let h = 0; h < N_HOURS; h++) {
    const block = BLOCK_HOURS.includes(h);
    // 最低电压：夜间 0.985（★样本 0.9852），阻塞时段压到 0.9514（★字典示例）附近
    const vmin = block ? 0.9514 + (h === 9 ? 0 : 0.002 * (19 - Math.min(h, 19))) : 0.9852 - 0.02 * Math.max(0, Math.sin(((h - 6) / 14) * Math.PI));
    rows.push({
      hour: h,
      pgridKw: PGRID_ANCHOR[h],
      lmpMean: block ? LMP_BLOCK : LMP_BASE,
      lmpSpread: block ? SPREAD_BLOCK : 0,
      vmin: +vmin.toFixed(4),
      bidsMW: demoBids(h),
    });
  }
  return rows;
}

function buildDispatch(contract: ContractRow[]): DispatchRow[] {
  const rows: DispatchRow[] = [];
  const profitEnd = 17714.7; // ★ metrics.profit_total
  for (let s = 0; s < N_STEPS; s++) {
    const h = Math.floor(s / 4);
    const h2 = Math.min(23, h + 1);
    const f = (s % 4) / 4;
    const vmin = contract[h].vmin + (contract[h2].vmin - contract[h].vmin) * f;
    const hh = String(Math.floor(s / 4)).padStart(2, '0');
    const mm = String((s % 4) * 15).padStart(2, '0');
    // 累计净收益：step0 = 133.7（★样本），末端 17714.7（★），白天零售斜率略高（示意）
    const t = s / (N_STEPS - 1);
    const shape = t + 0.06 * Math.sin(t * Math.PI * 2 - 1.2);
    const cum = s === 0 ? 133.7 : 133.7 + (profitEnd - 133.7) * Math.max(0, shape) / (1 + 0.06 * Math.sin(Math.PI * 2 - 1.2));
    rows.push({
      step: s,
      time: `${hh}:${mm}`,
      vmin: +vmin.toFixed(5),
      vmax: 1.04,
      vBus18: +vmin.toFixed(5), // bus18 即全网最低电压节点（与真实样本一致）
      carbonPrice: carbonPriceAt(s),
      cumProfit: +cum.toFixed(1),
    });
  }
  return rows;
}

function buildPrice(): PriceMatrix {
  const values: number[][] = [];
  for (let h = 0; h < N_HOURS; h++) {
    const block = BLOCK_HOURS.includes(h);
    const row: number[] = [];
    for (let b = 1; b <= N_BUSES; b++) {
      // 阻塞时下游节点高于近根节点，最大价差 0.15（★）；按电气距离比例分布（示意）
      row.push(block ? +(LMP_BASE + SPREAD_BLOCK * busDepthFactor(b)).toFixed(4) : LMP_BASE);
    }
    values.push(row);
  }
  return { values };
}

// ★ carbon.csv 真实全量 12 行
const CARBON_REAL: CarbonRow[] = [
  { t: 32, vpp: 1, price: 80.349, buy: 0.105, sell: 0.0907, cash: 1.1496 },
  { t: 32, vpp: 2, price: 80.349, buy: 0.105, sell: 0.0984, cash: 0.5288 },
  { t: 32, vpp: 3, price: 80.349, buy: 0.105, sell: 0.0455, cash: 4.7807 },
  { t: 32, vpp: 4, price: 80.349, buy: 0.105, sell: 0.0907, cash: 1.1496 },
  { t: 64, vpp: 1, price: 81.192, buy: 0.105, sell: 0.0857, cash: 1.5640 },
  { t: 64, vpp: 2, price: 81.192, buy: 0.105, sell: 0.0986, cash: 0.5232 },
  { t: 64, vpp: 3, price: 81.192, buy: 0.1439, sell: 0.0, cash: 11.6846 },
  { t: 64, vpp: 4, price: 81.192, buy: 0.105, sell: 0.0857, cash: 1.5640 },
  { t: 88, vpp: 1, price: 83.893, buy: 0.0734, sell: 0.0517, cash: 1.8201 },
  { t: 88, vpp: 2, price: 83.893, buy: 0.0734, sell: 0.0926, cash: -1.6146 },
  { t: 88, vpp: 3, price: 83.893, buy: 0.2206, sell: 0.0, cash: 18.5093 },
  { t: 88, vpp: 4, price: 83.893, buy: 0.0734, sell: 0.0517, cash: 1.8201 },
];

// ★ metrics.json 真实示例（load_peak, seed=42, rule）
const METRICS_REAL: Metrics = {
  scenario: 'load_peak', scenarioCn: '负荷高峰日', seed: 42, policy: 'rule',
  daSolved: 24, daValid: true, relaxTotal: 0.0,
  lmpMean: 0.5107, lmpSpread: 0.1064,
  profitTotal: 18066.0, profitMarket: -19860.5, retailRev: 37926.5,
  vmin: 0.9533, vmax: 1.04, violSteps: 0, nSteps: 96,
  emission: 18.6709, carbonCashTotal: 43.48, carbonShortfall: 4.8641, carbonPenalty: 1459.23,
  elapsed: 0.5,
};

// ★ 消融核心对比（ablation_compare.csv 真实汇总：full / no_network）
function buildAblation(): AblationRow[] {
  const real: [string, string, number, number, number][] = [
    // [scenario, cn, full阻塞h, no_network过载h, no_network最大负载率]
    ['normal', '正常日', 0, 3, 1.12],
    ['pv_sunny', '光伏大发日', 0, 1, 1.02],
    ['load_peak', '负荷高峰日', 4, 7, 1.37],
    ['carbon_volatile', '碳价波动日', 0, 3, 1.12],
    ['extreme', '极端偏差日', 3, 3, 1.27],
  ];
  const rows: AblationRow[] = [];
  for (const [sc, cn, blockH, overH, load] of real) {
    rows.push({
      scenario: sc, scenarioCn: cn, mode: 'full', modeCn: '完整框架',
      daBlockingHours: blockH, daPhysicalOverloadHours: 0, daMaxBranchLoading: 1.0,
      daLmpSpreadMax: blockH > 0 ? 0.1064 : 0,
    });
    rows.push({
      scenario: sc, scenarioCn: cn, mode: 'no_network', modeCn: '无网络约束',
      daBlockingHours: 0, daPhysicalOverloadHours: overH, daMaxBranchLoading: load,
      daLmpSpreadMax: 0,
    });
  }
  return rows;
}

// ★ method_mc.csv 真实全量 15 行（10 日蒙特卡洛）
const MC_REAL: McRow[] = [
  { scenarioCn: '正常日', method: '确定性', meanCost: 1268.7, std: 263.2, worst: 1611.3, cvar95: 1611.3, n: 10 },
  { scenarioCn: '正常日', method: '传统鲁棒', meanCost: 3458.2, std: 182.8, worst: 3837.1, cvar95: 3837.1, n: 10 },
  { scenarioCn: '正常日', method: '均值鲁棒', meanCost: 1855.2, std: 181.0, worst: 2218.9, cvar95: 2218.9, n: 10 },
  { scenarioCn: '光伏大发日', method: '确定性', meanCost: 329.3, std: 315.7, worst: 823.5, cvar95: 823.5, n: 10 },
  { scenarioCn: '光伏大发日', method: '传统鲁棒', meanCost: 2273.3, std: 184.9, worst: 2610.2, cvar95: 2610.2, n: 10 },
  { scenarioCn: '光伏大发日', method: '均值鲁棒', meanCost: 684.6, std: 180.6, worst: 966.3, cvar95: 966.3, n: 10 },
  { scenarioCn: '负荷高峰日', method: '确定性', meanCost: 4428.1, std: 306.3, worst: 4894.5, cvar95: 4894.5, n: 10 },
  { scenarioCn: '负荷高峰日', method: '传统鲁棒', meanCost: 5998.3, std: 170.0, worst: 6336.4, cvar95: 6336.4, n: 10 },
  { scenarioCn: '负荷高峰日', method: '均值鲁棒', meanCost: 4680.3, std: 188.9, worst: 4971.8, cvar95: 4971.8, n: 10 },
  { scenarioCn: '碳价波动日', method: '确定性', meanCost: 1599.1, std: 305.7, worst: 2040.6, cvar95: 2040.6, n: 10 },
  { scenarioCn: '碳价波动日', method: '传统鲁棒', meanCost: 3475.8, std: 187.7, worst: 3845.1, cvar95: 3845.1, n: 10 },
  { scenarioCn: '碳价波动日', method: '均值鲁棒', meanCost: 1960.6, std: 192.2, worst: 2295.9, cvar95: 2295.9, n: 10 },
  { scenarioCn: '极端偏差日', method: '确定性', meanCost: 3997.3, std: 549.0, worst: 5028.6, cvar95: 5028.6, n: 10 },
  { scenarioCn: '极端偏差日', method: '传统鲁棒', meanCost: 4629.5, std: 282.1, worst: 5016.6, cvar95: 5016.6, n: 10 },
  { scenarioCn: '极端偏差日', method: '均值鲁棒', meanCost: 3833.6, std: 333.6, worst: 4348.4, cvar95: 4348.4, n: 10 },
];

// ★ 敏感性（项目介绍附录 E 真实汇总；预测误差组仅有相对结论，导入真实文件后展示）
function buildSens(): SensRow[] {
  const rows: SensRow[] = [];
  const push = (group: string, scenario: string, level: string, param: number, pn: string, p: number, sn?: string, s?: number) =>
    rows.push({ group, scenario, level, param, primaryName: pn, primary: p, secondaryName: sn, secondary: s });
  push('碳价水平', 'carbon_volatile', '低(50元/t)', 50, '日内净收益(元)', 19019, '碳价终值(元/t)', 52.77);
  push('碳价水平', 'carbon_volatile', '中(80元/t)', 80, '日内净收益(元)', 18997);
  push('碳价水平', 'carbon_volatile', '高(150元/t)', 150, '日内净收益(元)', 18946);
  push('新能源渗透率', 'normal', '低(0.15)', 0.15, '日内净收益(元)', 13720);
  push('新能源渗透率', 'normal', '中(0.25)', 0.25, '日内净收益(元)', 19872);
  push('新能源渗透率', 'normal', '高(0.35)', 0.35, '日内净收益(元)', 24422);
  push('线路容量', 'load_peak', '宽松(0.50)', 0.5, '阻塞时段数(h)', 0, '最大节点价差(元/kWh)', 0);
  push('线路容量', 'load_peak', '正常(0.35)', 0.35, '阻塞时段数(h)', 4, '最大节点价差(元/kWh)', 0.15);
  push('线路容量', 'load_peak', '受限(0.28)', 0.28, '阻塞时段数(h)', 9, '最大节点价差(元/kWh)', 0.15);
  push('储能与DR容量', 'normal', '0.5×', 0.5, '日内净收益(元)', 17458);
  push('储能与DR容量', 'normal', '1.0×', 1.0, '日内净收益(元)', 17715);
  push('储能与DR容量', 'normal', '1.5×', 1.5, '日内净收益(元)', 17943);
  return rows;
}

export function buildDemoDataset(): Dataset {
  const contract = buildContract();
  return {
    source: 'demo',
    label: '演示数据 · 锚点取自 vpp_sim 真实结果（load_peak, seed=42, rule）',
    importedFiles: [],
    importedKinds: [],
    contract,
    dispatch: buildDispatch(contract),
    price: buildPrice(),
    carbon: CARBON_REAL,
    metrics: METRICS_REAL,
    ablation: buildAblation(),
    mc: MC_REAL,
    sens: buildSens(),
  };
}

export { CARBON_WINDOW_STEPS };
