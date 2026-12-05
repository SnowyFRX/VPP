// 实时数据自动加载：启动时尝试读取仿真平台写入的 live_data.json。
// 格式：{ generated_at, scenario, files: [{ name, content }] }，
// content 为 CSV/JSON 原文，复用严格导入器（BOM/中文列名/单位约束与手动导入完全一致）。
// 文件不存在（独立部署、未跑仿真）时静默回退演示数据，不影响任何现有行为。
import { importFile, mergeImport, type ImportResult } from './importer';
import { store } from './store';

export async function loadLiveData(): Promise<void> {
  let resp: Response;
  try {
    resp = await fetch('./live_data.json', { cache: 'no-store' });
  } catch {
    return; // 离线/file:// 等场景：保持演示数据
  }
  if (!resp.ok) return;

  let payload: { files?: { name: string; content: string }[] };
  try {
    payload = await resp.json();
  } catch {
    console.warn('live_data.json 解析失败，保持演示数据');
    return;
  }
  const files = payload.files ?? [];
  if (files.length === 0) return;

  const results: ImportResult[] = [];
  const errors: string[] = [];
  for (const f of files) {
    try {
      results.push(await importFile(new File([f.content], f.name)));
    } catch (err) {
      errors.push((err as Error).message);
    }
  }
  if (results.length > 0) {
    store.setData(mergeImport(store.data, results));
  }
  if (errors.length > 0) {
    console.warn('实时数据部分文件未通过校验（已跳过）：', errors);
  }
}