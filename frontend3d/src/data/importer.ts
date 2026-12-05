// 严格导入器：遵守数据字典三条硬约束
// 1) UTF-8 BOM 剥离  2) 中文列名原样校验，缺字段直接报错不填默认  3) 单位不混（v2_* 开方）
import type {
  AblationRow, CarbonRow, ContractRow, DayAheadRow, Dataset, DispatchRow,
  McRow, Metrics, PriceMatrix, SensRow,
} from './types';
import { N_BUSES } from '../config';

interface Csv { headers: string[]; rows: string[][]; }

function parseCsv(text: string, name: string): Csv {
  const clean = text.replace(/^\uFEFF/, ''); // BOM
  const lines = clean.split(/\r?\n/).filter((l) => l.trim().length > 0);
  if (lines.length < 2) throw new Error(`${name}：文件为空或只有表头`);
  const headers = lines[0].split(',').map((h) => h.trim());
  const rows = lines.slice(1).map((l) => l.split(',').map((c) => c.trim()));
  return { headers, rows };
}

function col(csv: Csv, name: string, file: string): number {
  const i = csv.headers.indexOf(name);
  if (i < 0) throw new Error(`${file}：缺少必需列「${name}」（列名须与数据字典完全一致，不翻译不猜测）`);
  return i;
}

function num(csv: Csv, r: number, idx: number, cname: string, file: string): number {
  const raw = csv.rows[r][idx];
  const v = Number(raw);
  if (raw === undefined || raw === '' || Number.isNaN(v)) {
    throw new Error(`${file}：第 ${r + 2} 行「${cname}」不是有效数值：「${raw}」`);
  }
  return v;
}

function requireCols(csv: Csv, names: string[], file: string): number[] {
  return names.map((n) => col(csv, n, file));
}

function expectRows(csv: Csv, n: number, file: string): void {
  if (csv.rows.length !== n) throw new Error(`${file}：应有 ${n} 行数据，实际 ${csv.rows.length} 行`);
}

// ---------- 各文件解析 ----------

function importContract(csv: Csv, file: string): ContractRow[] {
  const names = ['时段', '上级购电_kW', '平均电价', '最大价差', '最低电压', 'VPP1_bid_MW', 'VPP2_bid_MW', 'VPP3_bid_MW', 'VPP4_bid_MW'];
  const idx = requireCols(csv, names, file);
  expectRows(csv, 24, file);
  return csv.rows.map((_, r) => ({
    hour: num(csv, r, idx[0], names[0], file),
    pgridKw: num(csv, r, idx[1], names[1], file),
    lmpMean: num(csv, r, idx[2], names[2], file),
    lmpSpread: num(csv, r, idx[3], names[3], file),
    vmin: num(csv, r, idx[4], names[4], file),
    bidsMW: [5, 6, 7, 8].map((k) => num(csv, r, idx[k], names[k], file)),
  }));
}

function importDispatch(csv: Csv, file: string): DispatchRow[] {
  const names = ['step', 'time', 'Vmin_pu', 'Vmax_pu', 'V_bus18_pu', 'carbon_price', 'cum_net_profit_yuan'];
  const idx = requireCols(csv, names, file);
  expectRows(csv, 96, file);
  return csv.rows.map((_, r) => ({
    step: num(csv, r, idx[0], names[0], file),
    time: csv.rows[r][idx[1]],
    vmin: num(csv, r, idx[2], names[2], file),
    vmax: num(csv, r, idx[3], names[3], file),
    vBus18: num(csv, r, idx[4], names[4], file),
    carbonPrice: num(csv, r, idx[5], names[5], file),
    cumProfit: num(csv, r, idx[6], names[6], file),
  }));
}

function importPrice(csv: Csv, file: string): PriceMatrix {
  const busNames = Array.from({ length: N_BUSES }, (_, i) => `bus_${String(i + 1).padStart(2, '0')}`);
  const idx = requireCols(csv, ['hour', ...busNames], file);
  expectRows(csv, 24, file);
  const values = csv.rows.map((_, r) => busNames.map((bn, k) => num(csv, r, idx[k + 1], bn, file)));
  return { values };
}

function importCarbon(csv: Csv, file: string): CarbonRow[] {
  const names = ['t', 'vpp', 'price', 'buy', 'sell', 'cash'];
  const idx = requireCols(csv, names, file);
  expectRows(csv, 12, file);
  return csv.rows.map((_, r) => ({
    t: num(csv, r, idx[0], names[0], file),
    vpp: num(csv, r, idx[1], names[1], file),
    price: num(csv, r, idx[2], names[2], file),
    buy: num(csv, r, idx[3], names[3], file),
    sell: num(csv, r, idx[4], names[4], file),
    cash: num(csv, r, idx[5], names[5], file),
  }));
}

function importAblation(csv: Csv, file: string): AblationRow[] {
  const core = ['scenario', 'scenario_cn', 'mode', 'mode_cn'];
  const idx = requireCols(csv, core, file);
  const opt = (n: string) => csv.headers.indexOf(n);
  const get = (r: number, n: string): number | undefined => {
    const i = opt(n);
    if (i < 0) return undefined;
    const raw = csv.rows[r][i];
    if (raw === undefined || raw === '') return undefined;
    const v = Number(raw);
    if (Number.isNaN(v)) throw new Error(`${file}：第 ${r + 2} 行「${n}」不是有效数值`);
    return v;
  };
  return csv.rows.map((row, r) => ({
    scenario: row[idx[0]],
    scenarioCn: row[idx[1]],
    mode: row[idx[2]],
    modeCn: row[idx[3]],
    daBlockingHours: get(r, 'da_blocking_hours'),
    daPhysicalOverloadHours: get(r, 'da_physical_overload_hours'),
    daMaxBranchLoading: get(r, 'da_max_branch_loading'),
    daLmpSpreadMax: get(r, 'da_lmp_spread_max'),
    idNetProfit: get(r, 'id_net_profit_yuan'),
    idMaxLoading: get(r, 'id_max_loading'),
    idOverloadSteps: get(r, 'id_overload_steps'),
  }));
}

function importMc(csv: Csv, file: string): McRow[] {
  const names = ['场景', '方法', '平均成本_元', '标准差_元', '最差日_元', 'CVaR95_元', '样本数'];
  const idx = requireCols(csv, names, file);
  expectRows(csv, 15, file);
  return csv.rows.map((row, r) => ({
    scenarioCn: row[idx[0]],
    method: row[idx[1]],
    meanCost: num(csv, r, idx[2], names[2], file),
    std: num(csv, r, idx[3], names[3], file),
    worst: num(csv, r, idx[4], names[4], file),
    cvar95: num(csv, r, idx[5], names[5], file),
    n: num(csv, r, idx[6], names[6], file),
  }));
}

function importSens(csv: Csv, file: string): SensRow[] {
  const names = ['group', 'scenario', 'level', 'param', 'primary_metric_name', 'primary_metric'];
  const idx = requireCols(csv, names, file);
  const si = csv.headers.indexOf('secondary_metric');
  const sni = csv.headers.indexOf('secondary_metric_name');
  return csv.rows.map((row, r) => ({
    group: row[idx[0]],
    scenario: row[idx[1]],
    level: row[idx[2]],
    param: num(csv, r, idx[3], names[3], file),
    primaryName: row[idx[4]],
    primary: num(csv, r, idx[5], names[5], file),
    secondaryName: sni >= 0 ? row[sni] : undefined,
    secondary: si >= 0 && row[si] !== '' ? num(csv, r, si, 'secondary_metric', file) : undefined,
  }));
}

function importDayAhead(csv: Csv, file: string): DayAheadRow[] {
  const names = ['t', 'pgrid_kw', 'lmp_root', 'lmp_mean', 'lmp_spread', 'v2_min', 'v2_max', 'carbon_price', 'carbon_volume'];
  const idx = requireCols(csv, names, file);
  expectRows(csv, 24, file);
  return csv.rows.map((_, r) => ({
    t: num(csv, r, idx[0], names[0], file),
    pgridKw: num(csv, r, idx[1], names[1], file),
    lmpRoot: num(csv, r, idx[2], names[2], file),
    lmpMean: num(csv, r, idx[3], names[3], file),
    lmpSpread: num(csv, r, idx[4], names[4], file),
    // 硬约束 3：v2_* 是电压平方，转电压必须开方
    vmin: Math.sqrt(num(csv, r, idx[5], names[5], file)),
    vmax: Math.sqrt(num(csv, r, idx[6], names[6], file)),
    carbonPrice: num(csv, r, idx[7], names[7], file),
    carbonVolume: num(csv, r, idx[8], names[8], file),
  }));
}

function importMetrics(obj: Record<string, unknown>, file: string): Metrics {
  const need = [
    'scenario', 'scenario_cn', 'seed', 'policy', 'da_solved', 'da_valid', 'relax_total',
    'lmp_mean', 'lmp_spread', 'profit_total', 'profit_market', 'retail_rev',
    'vmin', 'vmax', 'viol_steps', 'n_steps', 'emission', 'carbon_cash_total',
    'carbon_shortfall', 'carbon_penalty', 'elapsed',
  ];
  for (const k of need) {
    if (!(k in obj)) throw new Error(`${file}：缺少必需键「${k}」`);
  }
  const n = (k: string): number => {
    const v = Number(obj[k]);
    if (Number.isNaN(v)) throw new Error(`${file}：键「${k}」不是有效数值`);
    return v;
  };
  return {
    scenario: String(obj.scenario), scenarioCn: String(obj.scenario_cn),
    seed: n('seed'), policy: String(obj.policy),
    daSolved: n('da_solved'), daValid: Boolean(obj.da_valid), relaxTotal: n('relax_total'),
    lmpMean: n('lmp_mean'), lmpSpread: n('lmp_spread'),
    profitTotal: n('profit_total'), profitMarket: n('profit_market'), retailRev: n('retail_rev'),
    profitByAgent: Array.isArray(obj.profit_by_agent) ? (obj.profit_by_agent as number[]) : undefined,
    vmin: n('vmin'), vmax: n('vmax'), violSteps: n('viol_steps'), nSteps: n('n_steps'),
    emission: n('emission'), carbonCashTotal: n('carbon_cash_total'),
    carbonShortfall: n('carbon_shortfall'), carbonPenalty: n('carbon_penalty'), elapsed: n('elapsed'),
  };
}

// ---------- 类型识别与入口 ----------

function detectCsv(headers: string[]): string | null {
  const has = (n: string) => headers.includes(n);
  if (has('时段') && has('上级购电_kW')) return 'contract';
  if (has('step') && has('cum_net_profit_yuan')) return 'dispatch';
  if (has('hour') && has('bus_01') && has('bus_33')) return 'price';
  if (has('t') && has('vpp') && has('buy') && has('sell')) return 'carbon';
  if (has('scenario') && has('mode') && has('mode_cn')) return 'ablation';
  if (has('场景') && has('方法') && has('CVaR95_元')) return 'mc';
  if (has('group') && has('primary_metric')) return 'sens';
  if (has('t') && has('pgrid_kw') && has('v2_min')) return 'dayahead';
  return null;
}

export interface ImportResult {
  fileName: string;
  key: string;
  kind: string;
  patch: Partial<Dataset>;
}

export async function importFile(f: File): Promise<ImportResult> {
  const text = await f.text();
  const name = f.name;
  if (name.toLowerCase().endsWith('.json')) {
    let obj: Record<string, unknown>;
    try { obj = JSON.parse(text.replace(/^\uFEFF/, '')); } catch { throw new Error(`${name}：JSON 解析失败`); }
    if ('cfg_net' in obj) return { fileName: name, key: 'config', kind: '配置快照（存档用，前端不展示）', patch: {} };
    if ('profit_total' in obj) return { fileName: name, key: 'metrics', kind: 'metrics 汇总', patch: { metrics: importMetrics(obj, name) } };
    throw new Error(`${name}：无法识别的 JSON（既非 metrics.json 也非 config_snapshot.json）`);
  }
  const csv = parseCsv(text, name);
  const kind = detectCsv(csv.headers);
  switch (kind) {
    case 'contract': return { fileName: name, key: 'contract', kind: '日前合同', patch: { contract: importContract(csv, name) } };
    case 'dispatch': return { fileName: name, key: 'dispatch', kind: '日内轨迹', patch: { dispatch: importDispatch(csv, name) } };
    case 'price': return { fileName: name, key: 'price', kind: '节点电价矩阵', patch: { price: importPrice(csv, name) } };
    case 'carbon': return { fileName: name, key: 'carbon', kind: '碳交易明细', patch: { carbon: importCarbon(csv, name) } };
    case 'ablation': return { fileName: name, key: 'ablation', kind: '机制消融', patch: { ablation: importAblation(csv, name) } };
    case 'mc': return { fileName: name, key: 'mc', kind: '蒙特卡洛对比', patch: { mc: importMc(csv, name) } };
    case 'sens': return { fileName: name, key: 'sens', kind: '敏感性分析', patch: { sens: importSens(csv, name) } };
    case 'dayahead': return { fileName: name, key: 'dayahead', kind: '日前结果（v2 已开方）', patch: { dayAhead: importDayAhead(csv, name) } };
    default:
      throw new Error(`${name}：无法识别的 CSV。表头须与数据字典一致（收到：${csv.headers.slice(0, 6).join(', ')}…）`);
  }
}

export function mergeImport(base: Dataset, results: ImportResult[]): Dataset {
  const next: Dataset = { ...base, importedFiles: [...base.importedFiles], importedKinds: [...base.importedKinds] };
  for (const r of results) {
    Object.assign(next, r.patch);
    if (!next.importedFiles.includes(r.fileName)) next.importedFiles.push(r.fileName);
    if (!next.importedKinds.includes(r.key)) next.importedKinds.push(r.key);
  }
  if (next.importedFiles.length > 0) {
    next.source = 'imported';
    const core = ['contract', 'dispatch', 'price', 'carbon', 'metrics'];
    const missing = core.filter((k) => !next.importedKinds.includes(k));
    next.label = `已导入真实数据：${next.importedFiles.join('、')}` +
      (missing.length > 0 ? '（其余部分仍为演示数据）' : '（核心文件齐全）');
  }
  return next;
}
