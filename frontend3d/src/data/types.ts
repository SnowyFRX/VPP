// 数据类型：字段与《给前端的数据字典》一一对应，中文列名原样保留在导入器中
export interface ContractRow {
  hour: number;          // 时段 0-23
  pgridKw: number;       // 上级购电_kW
  lmpMean: number;       // 平均电价 元/kWh
  lmpSpread: number;     // 最大价差 元/kWh
  vmin: number;          // 最低电压 p.u.
  bidsMW: number[];      // VPP1..4_bid_MW，正=卖 负=买
}

export interface DispatchRow {
  step: number;          // 0-95
  time: string;          // "HH:MM"
  vmin: number;          // Vmin_pu
  vmax: number;          // Vmax_pu
  vBus18: number;        // V_bus18_pu（真实末端电压）
  carbonPrice: number;   // 元/t
  cumProfit: number;     // cum_net_profit_yuan 元
}

export interface PriceMatrix {
  // values[hour][bus-1]，bus 1..33
  values: number[][];
}

export interface CarbonRow {
  t: number;             // 窗口步 32/64/88
  vpp: number;           // 1-4
  price: number;         // 元/t
  buy: number;           // t
  sell: number;          // t
  cash: number;          // 元 = price*(buy-sell)，正=支出
}

export interface Metrics {
  scenario: string;
  scenarioCn: string;
  seed: number;
  policy: string;
  daSolved: number;
  daValid: boolean;
  relaxTotal: number;
  lmpMean: number;
  lmpSpread: number;
  profitTotal: number;
  profitMarket: number;
  retailRev: number;
  profitByAgent?: number[];
  vmin: number;
  vmax: number;
  violSteps: number;
  nSteps: number;
  emission: number;
  carbonCashTotal: number;
  carbonShortfall: number;
  carbonPenalty: number;
  elapsed: number;
}

export interface AblationRow {
  scenario: string;
  scenarioCn: string;
  mode: string;          // full / no_network / no_carbon / det / box
  modeCn: string;
  daBlockingHours?: number;
  daPhysicalOverloadHours?: number;
  daMaxBranchLoading?: number;
  daLmpSpreadMax?: number;
  idNetProfit?: number;
  idMaxLoading?: number;
  idOverloadSteps?: number;
}

export interface McRow {
  scenarioCn: string;    // 场景（中文）
  method: string;        // 方法：确定性/传统鲁棒/均值鲁棒
  meanCost: number;      // 平均成本_元
  std: number;           // 标准差_元
  worst: number;         // 最差日_元
  cvar95: number;        // CVaR95_元
  n: number;             // 样本数
}

export interface SensRow {
  group: string;
  scenario: string;
  level: string;
  param: number;
  primaryName: string;
  primary: number;
  secondaryName?: string;
  secondary?: number;
}

export interface DayAheadRow {
  t: number;
  pgridKw: number;
  lmpRoot: number;
  lmpMean: number;
  lmpSpread: number;
  vmin: number;          // 已由 v2_min 开方
  vmax: number;          // 已由 v2_max 开方
  carbonPrice: number;
  carbonVolume: number;
}

export interface Dataset {
  source: 'demo' | 'imported';
  label: string;                       // 数据来源说明（UI 展示）
  importedFiles: string[];             // 已导入的真实文件名
  importedKinds: string[];             // 已导入的数据类别（contract/dispatch/price/carbon/metrics…）
  dayAhead?: DayAheadRow[];            // day_ahead_results_*.csv（可选）
  contract: ContractRow[];             // 24
  dispatch: DispatchRow[];             // 96
  price: PriceMatrix;                  // 24×33
  carbon: CarbonRow[];                 // 12
  metrics: Metrics | null;
  ablation: AblationRow[];
  mc: McRow[];
  sens: SensRow[];
}

export const SCENARIOS: { key: string; cn: string }[] = [
  { key: 'normal', cn: '正常日' },
  { key: 'pv_sunny', cn: '光伏大发日' },
  { key: 'load_peak', cn: '负荷高峰日' },
  { key: 'carbon_volatile', cn: '碳价波动日' },
  { key: 'extreme', cn: '极端偏差日' },
];
