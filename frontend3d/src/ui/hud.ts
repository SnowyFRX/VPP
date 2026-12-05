// HUD：面板 / 时间轴 / 手绘图表 / 导入 / 弹窗 / 提示
import { COLORS, HAND_FONT, NUM_FONT, V_LIMITS, CARBON_WINDOW_STEPS, N_STEPS, VPP_BUSES } from '../config';
import { store } from '../data/store';
import { importFile, mergeImport, type ImportResult } from '../data/importer';
import { busDepthFactor } from '../world/topology';
import { mulberry32 } from '../world/doodle';
import type { Dataset } from '../data/types';

const $ = <T extends HTMLElement>(id: string): T => document.getElementById(id) as T;

export class Hud {
  private charts: { canvas: HTMLCanvasElement; draw: (step: number) => void }[] = [];
  private toastTimer = 0;

  constructor() {
    this.wireButtons();
    this.wireTimeline();
    this.wireImport();
    this.buildCharts();
    store.on('step', () => this.onStep());
    store.on('data', () => this.onData());
    store.on('state', () => this.onState());
    store.on('carbonWindow', (w) => this.showCarbonModal(w as number));
    store.on('pick', () => this.onPick());
    window.addEventListener('keydown', (e) => {
      if (e.code === 'Space' && !(e.target instanceof HTMLInputElement) && !(e.target instanceof HTMLSelectElement)) {
        e.preventDefault();
        store.togglePlay();
      }
      if (e.code === 'Escape') this.closeModals();
    });
    this.onData();
    this.onState();
    this.onStep();
  }

  // ---------- 事件接线 ----------

  private wireButtons(): void {
    $('btnPlay').addEventListener('click', () => store.togglePlay());
    $('btnColor').addEventListener('click', () => {
      store.setColorMode(store.colorMode === 'voltage' ? 'lmp' : 'voltage');
    });
    $('btnAblation').addEventListener('click', () => {
      store.setAblationMode(store.ablationMode === 'full' ? 'no_network' : 'full');
    });
    $('btnIsolate').addEventListener('click', () => store.setIsolate(!store.isolate));
    $('btnPanels').addEventListener('click', () => {
      const off = document.body.classList.toggle('panels-off');
      $('btnPanels').classList.toggle('danger', off);
      // 面板收起后画布尺寸不变，但隐藏期间 canvas 的 clientWidth 归零，
      // 重新显示后要按新尺寸重画一次图表。
      window.requestAnimationFrame(() => this.redrawCharts());
    });
    $('btnFull').addEventListener('click', () => {
      if (document.fullscreenElement) { void document.exitFullscreen(); return; }
      void document.documentElement.requestFullscreen().catch(() => {
        this.toast('当前环境不允许全屏：外层页面未授予 fullscreen 权限', 'err');
      });
    });
    document.addEventListener('fullscreenchange', () => {
      $('btnFull').classList.toggle('danger', !!document.fullscreenElement);
      window.dispatchEvent(new Event('resize'));
      window.requestAnimationFrame(() => this.redrawCharts());
    });
    $('btnHelp').addEventListener('click', () => $('helpOverlay').classList.remove('hidden'));
    $('helpClose').addEventListener('click', () => $('helpOverlay').classList.add('hidden'));
    $('carbonClose').addEventListener('click', () => $('carbonModal').classList.add('hidden'));
    $('infoClose').addEventListener('click', () => store.setPicked(null));
    $('menuPlay').addEventListener('click', () => {
      $('menu').classList.add('hidden');
      store.playing = true;
      store.emit('state');
    });
    $('menuHelp').addEventListener('click', () => {
      $('menu').classList.add('hidden');
      $('helpOverlay').classList.remove('hidden');
    });
    document.querySelectorAll<HTMLButtonElement>('.tabBtn').forEach((btn) => {
      btn.addEventListener('click', () => {
        document.querySelectorAll('.tabBtn').forEach((b) => b.classList.remove('active'));
        document.querySelectorAll('.tabPage').forEach((p) => p.classList.add('hidden'));
        btn.classList.add('active');
        $(btn.dataset.target!).classList.remove('hidden');
        this.redrawCharts();
      });
    });
  }

  private wireTimeline(): void {
    const slider = $<HTMLInputElement>('timeline');
    slider.addEventListener('input', () => store.setStep(Number(slider.value)));
    $<HTMLSelectElement>('speed').addEventListener('change', (e) => {
      store.speed = Number((e.target as HTMLSelectElement).value);
    });
  }

  private wireImport(): void {
    const input = $<HTMLInputElement>('fileInput');
    const open = () => input.click();
    $('btnImport').addEventListener('click', open);
    $('menuImport').addEventListener('click', open);
    input.addEventListener('change', async () => {
      const files = Array.from(input.files ?? []);
      input.value = '';
      if (files.length === 0) return;
      const results: ImportResult[] = [];
      const errors: string[] = [];
      for (const f of files) {
        try { results.push(await importFile(f)); }
        catch (err) { errors.push((err as Error).message); }
      }
      if (results.length > 0) {
        store.setData(mergeImport(store.data, results));
        this.toast(`导入成功：${results.map((r) => `${r.fileName}（${r.kind}）`).join('；')}`, 'ok');
      }
      if (errors.length > 0) this.toast(`导入失败：${errors.join('；')}`, 'err', 12000);
    });
  }

  // ---------- 渲染 ----------

  private onData(): void {
    const ds = store.data;
    const badge = $('dataBadge');
    // 嵌入时顶栏宽度紧张（还要放「面板 / 全屏」），徽标用短文案，完整说明留在 title
    const short = document.body.classList.contains('embedded');
    badge.textContent = ds.source === 'demo'
      ? (short ? '演示数据' : '演示数据（锚点=真实结果）')
      : (short ? '真实数据' : '已导入真实数据');
    badge.title = ds.label;
    badge.className = ds.source === 'demo' ? 'badge demo' : 'badge real';
    this.renderMetrics();
    this.renderTables();
    this.renderTimelineMarks();
    this.redrawCharts();
  }

  private onState(): void {
    $('btnPlay').textContent = store.playing ? '❚❚ 暂停' : '▶ 播放';
    $('btnColor').textContent = store.colorMode === 'voltage' ? '着色：电压' : '着色：电价';
    $('btnAblation').textContent = store.ablationMode === 'full' ? '机制：完整框架' : '机制：无网络约束';
    $('btnAblation').classList.toggle('danger', store.ablationMode === 'no_network');
    $('btnIsolate').textContent = store.isolate ? '聚焦：开' : '聚焦：关';
    $('btnIsolate').classList.toggle('danger', store.isolate);
    $('btnIsolate').title = store.isolate ? '已淡出无关网架；点击母线/VPP 切换聚焦对象' : '开启后点击母线/VPP，只保留其供电路径';
    const banner = $('ablBanner');
    if (store.ablationMode === 'no_network') {
      const ds = store.data;
      const row = ds.ablation.find((a) => a.mode === 'no_network' &&
        (ds.metrics ? a.scenario === ds.metrics.scenario : a.scenario === 'load_peak'));
      banner.textContent = row
        ? `消融对比 · 无网络约束：物理过载 ${row.daPhysicalOverloadHours}h，最大负载率 ${row.daMaxBranchLoading?.toFixed(2)}×（真实消融结果；红叉位置为示意）`
        : '消融对比 · 无网络约束（导入 ablation_compare.csv 查看真实数值）';
      banner.classList.remove('hidden');
    } else {
      banner.classList.add('hidden');
    }
  }

  private onStep(): void {
    const ds = store.data;
    const s = store.step;
    const d = ds.dispatch[s];
    const h = Math.min(23, Math.floor(s / 4));
    const c = ds.contract[h];
    $<HTMLInputElement>('timeline').value = String(s);
    $('timeLabel').textContent = d ? `${d.time} · 第 ${s}/95 步` : `第 ${s} 步`;
    if (d && c) {
      $('liveStats').innerHTML =
        `<span>碳价 <b>${d.carbonPrice.toFixed(2)}</b> 元/t</span>` +
        `<span>累计净收益 <b>${d.cumProfit.toFixed(0)}</b> 元</span>` +
        `<span>Vmin <b class="${d.vmin < V_LIMITS.min ? 'red' : ''}">${d.vmin.toFixed(4)}</b> p.u.</span>` +
        `<span>LMP均值 <b class="${c.lmpSpread > 0 ? 'red' : ''}">${c.lmpMean.toFixed(4)}</b> 元/kWh</span>` +
        (c.lmpSpread > 0 ? `<span class="red">⚠ 阻塞 · 价差 ${c.lmpSpread.toFixed(3)}</span>` : '');
    }
    this.redrawCharts();
    if (store.picked) this.onPick();
  }

  private renderMetrics(): void {
    const m = store.data.metrics;
    const el = $('metrics');
    if (!m) { el.innerHTML = '<div class="muted">未导入 metrics.json</div>'; return; }
    const row = (k: string, v: string, cls = '') => `<div class="mrow"><span>${k}</span><b class="${cls}">${v}</b></div>`;
    el.innerHTML =
      `<div class="mtitle">${m.scenarioCn} · seed ${m.seed} · ${m.policy}</div>` +
      row('净收益(含零售)', `${m.profitTotal.toFixed(1)} 元`) +
      row('市场现金流', `${m.profitMarket.toFixed(1)} 元`) +
      row('零售收入', `${m.retailRev.toFixed(1)} 元`) +
      row('LMP 均值 / 价差', `${m.lmpMean.toFixed(4)} / ${m.lmpSpread.toFixed(3)}`) +
      row('电压极值', `${m.vmin.toFixed(4)} ~ ${m.vmax.toFixed(4)}`) +
      row('越限步数', `${m.violSteps} / ${m.nSteps}`, m.violSteps > 0 ? 'red' : 'green') +
      row('日前出清', `${m.daSolved}/24 · 松弛 ${m.relaxTotal}`, m.daValid ? 'green' : 'red') +
      row('总排放', `${m.emission.toFixed(2)} tCO₂`) +
      row('碳缺额 / 惩罚', `${m.carbonShortfall.toFixed(2)} t / ${m.carbonPenalty.toFixed(0)} 元`, m.carbonShortfall > 0 ? 'red' : '') +
      row('单轮耗时', `${m.elapsed.toFixed(2)} s`);
  }

  private renderTables(): void {
    const ds = store.data;
    // 消融表
    const scenarios = [...new Set(ds.ablation.map((a) => a.scenarioCn))];
    let abl = '<table><tr><th>场景</th><th>完整:过载h</th><th>无网络:过载h</th><th>无网络:负载率</th></tr>';
    for (const sc of scenarios) {
      const full = ds.ablation.find((a) => a.scenarioCn === sc && a.mode === 'full');
      const non = ds.ablation.find((a) => a.scenarioCn === sc && a.mode === 'no_network');
      abl += `<tr><td>${sc}</td><td class="green">${full?.daPhysicalOverloadHours ?? '—'}</td>` +
        `<td class="red"><b>${non?.daPhysicalOverloadHours ?? '—'}</b></td>` +
        `<td class="red">${non?.daMaxBranchLoading?.toFixed(2) ?? '—'}×</td></tr>`;
    }
    abl += '</table><p class="note">忽略网络约束 → 五场景全部物理过载；完整框架全为 0。这是"计及网络约束"的核心价值。</p>';
    $('ablationTable').innerHTML = abl;
    // 蒙特卡洛表
    let mc = '<table><tr><th>场景</th><th>方法</th><th>平均成本</th><th>CVaR95</th></tr>';
    for (const r of ds.mc) {
      const best = ds.mc.filter((x) => x.scenarioCn === r.scenarioCn).reduce((a, b) => (a.meanCost < b.meanCost ? a : b));
      const isBest = r === best;
      mc += `<tr><td>${r.scenarioCn}</td><td>${r.method}</td>` +
        `<td class="${isBest ? 'green' : ''}">${isBest ? '<b>' : ''}${r.meanCost.toFixed(1)}${isBest ? '</b>' : ''}</td>` +
        `<td>${r.cvar95.toFixed(1)}</td></tr>`;
    }
    mc += '</table><p class="note">极端偏差日：均值鲁棒 3833.6 vs 确定性 3997.3（降本 4.1%，CVaR95 −13.5%）；正常日确定性更省——鲁棒优势分场景成立。</p>';
    $('mcTable').innerHTML = mc;
    // 敏感性
    const groups = [...new Set(ds.sens.map((s) => s.group))];
    let sens = '';
    for (const g of groups) {
      sens += `<div class="sgroup">${g}</div><table>`;
      for (const r of ds.sens.filter((x) => x.group === g)) {
        sens += `<tr><td>${r.level}</td><td>${r.primaryName}</td><td><b>${r.primary}</b></td>` +
          (r.secondary !== undefined ? `<td class="muted">${r.secondaryName}: ${r.secondary}</td>` : '<td></td>') + '</tr>';
      }
      sens += '</table>';
    }
    $('sensTable').innerHTML = sens || '<div class="muted">导入 sensitivity_results.csv 后展示</div>';
  }

  private renderTimelineMarks(): void {
    const marks = $('timelineMarks');
    marks.innerHTML = '';
    const add = (step: number, cls: string, title: string) => {
      const el = document.createElement('div');
      el.className = `mark ${cls}`;
      el.style.left = `${(step / (N_STEPS - 1)) * 100}%`;
      el.title = title;
      marks.appendChild(el);
    };
    for (const w of CARBON_WINDOW_STEPS) add(w, 'carbon', `碳窗口 ${w} 步`);
    store.data.contract.forEach((c) => {
      if (c.lmpSpread > 0) for (let k = 0; k < 4; k++) add(c.hour * 4 + k, 'block', `阻塞 ${c.hour} 时`);
    });
  }

  // ---------- 手绘图表 ----------

  private buildCharts(): void {
    const defs: [string, (ctx: CanvasRenderingContext2D, w: number, h: number, step: number) => void][] = [
      ['chartLmp', (ctx, w, h, step) => this.drawLmp(ctx, w, h, step)],
      ['chartProfit', (ctx, w, h, step) => this.drawProfit(ctx, w, h, step)],
      ['chartCarbon', (ctx, w, h, step) => this.drawCarbon(ctx, w, h, step)],
      ['chartVolt', (ctx, w, h, step) => this.drawVolt(ctx, w, h, step)],
    ];
    for (const [id, draw] of defs) {
      const canvas = $<HTMLCanvasElement>(id);
      this.charts.push({
        canvas,
        draw: (step: number) => {
          const dpr = window.devicePixelRatio || 1;
          const w = canvas.clientWidth, h = canvas.clientHeight;
          if (canvas.width !== w * dpr) { canvas.width = w * dpr; canvas.height = h * dpr; }
          const ctx = canvas.getContext('2d')!;
          ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
          ctx.clearRect(0, 0, w, h);
          draw(ctx, w, h, step);
        },
      });
    }
  }

  private redrawCharts(): void {
    for (const c of this.charts) c.draw(store.step);
  }

  private axes(ctx: CanvasRenderingContext2D, w: number, h: number, title: string, note = ''): { x0: number; y0: number; x1: number; y1: number } {
    const x0 = 34, x1 = w - 8, y1 = h - 20;
    const rnd = mulberry32(1234);
    // 标题与注记分两行画：原来把两者用「·」拼成一行、固定 13px，
    // 右侧面板只有 320px，长标题直接被画布右沿截掉（「…红点=阻塞」只剩「点高电」）。
    // 现在注记单独一行并用铅笔灰，且每行都按可用宽度自动缩字号，仍放不下才截断。
    const maxW = x1 - x0 - 4;
    const fit = (text: string, base: number, floor: number): string => {
      let size = base;
      ctx.font = `${size}px ${HAND_FONT}`;
      while (size > floor && ctx.measureText(text).width > maxW) {
        size -= 0.5;
        ctx.font = `${size}px ${HAND_FONT}`;
      }
      let t = text;
      while (t.length > 2 && ctx.measureText(t + '…').width > maxW) t = t.slice(0, -1);
      return t === text ? t : t + '…';
    };
    const titleText = fit(title, 13, 10);
    ctx.fillStyle = COLORS.inkCss;
    ctx.fillText(titleText, x0 + 4, 12);
    const y0 = note ? 30 : 18;
    if (note) {
      ctx.font = `11px ${NUM_FONT}`;
      ctx.fillStyle = COLORS.pencilCss;
      ctx.fillText(fit(note, 11, 9), x0 + 4, 25);
    }
    ctx.strokeStyle = COLORS.inkCss;
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    ctx.moveTo(x0 + (rnd() - 0.5) * 2, y0);
    ctx.lineTo(x0 + (rnd() - 0.5) * 2, y1);
    ctx.lineTo(x1, y1 + (rnd() - 0.5) * 2);
    ctx.stroke();
    return { x0, y0, x1, y1 };
  }

  private polyline(ctx: CanvasRenderingContext2D, pts: [number, number][], color: string, seed = 5): void {
    const rnd = mulberry32(seed);
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.8;
    ctx.beginPath();
    pts.forEach(([x, y], i) => {
      const jx = x + (rnd() - 0.5) * 1.4, jy = y + (rnd() - 0.5) * 1.4;
      if (i === 0) ctx.moveTo(jx, jy); else ctx.lineTo(jx, jy);
    });
    ctx.stroke();
  }

  private cursor(ctx: CanvasRenderingContext2D, x: number, y0: number, y1: number): void {
    ctx.strokeStyle = COLORS.redCss;
    ctx.lineWidth = 1.2;
    ctx.setLineDash([4, 3]);
    ctx.beginPath(); ctx.moveTo(x, y0); ctx.lineTo(x, y1); ctx.stroke();
    ctx.setLineDash([]);
  }

  private drawLmp(ctx: CanvasRenderingContext2D, w: number, h: number, step: number): void {
    const { x0, y0, x1, y1 } = this.axes(ctx, w, h, '日前 LMP 均值（元/kWh）', '红点 = 该时段阻塞');
    const ds = store.data;
    const lo = 0.4, hi = 0.65;
    const px = (i: number) => x0 + (i / 23) * (x1 - x0);
    const py = (v: number) => y1 - ((v - lo) / (hi - lo)) * (y1 - y0);
    this.polyline(ctx, ds.contract.map((c) => [px(c.hour), py(c.lmpMean)]), COLORS.inkCss, 21);
    for (const c of ds.contract) {
      if (c.lmpSpread > 0) {
        ctx.fillStyle = COLORS.redCss;
        ctx.beginPath(); ctx.arc(px(c.hour), py(c.lmpMean), 3.4, 0, Math.PI * 2); ctx.fill();
      }
    }
    ctx.fillStyle = '#8a8f98';
    ctx.font = `11px ${NUM_FONT}`;
    ctx.fillText('0.45', 4, py(0.45) + 4);
    ctx.fillText('0.60', 4, py(0.60) + 4);
    this.cursor(ctx, px(Math.min(23, step / 4)), y0, y1);
  }

  private drawProfit(ctx: CanvasRenderingContext2D, w: number, h: number, step: number): void {
    const { x0, y0, x1, y1 } = this.axes(ctx, w, h, '累计净收益（元）');
    const ds = store.data;
    const vals = ds.dispatch.map((d) => d.cumProfit);
    const lo = Math.min(0, ...vals), hi = Math.max(...vals) * 1.05;
    const px = (i: number) => x0 + (i / (N_STEPS - 1)) * (x1 - x0);
    const py = (v: number) => y1 - ((v - lo) / (hi - lo)) * (y1 - y0);
    this.polyline(ctx, vals.map((v, i) => [px(i), py(v)]), COLORS.inkCss, 22);
    ctx.fillStyle = '#8a8f98';
    ctx.font = `11px ${NUM_FONT}`;
    ctx.fillText(hi.toFixed(0), 2, y0 + 10);
    this.cursor(ctx, px(step), y0, y1);
  }

  private drawCarbon(ctx: CanvasRenderingContext2D, w: number, h: number, step: number): void {
    const { x0, y0, x1, y1 } = this.axes(ctx, w, h, '碳价（元/t）', '仅 3 个撮合窗口变化');
    const ds = store.data;
    const vals = ds.dispatch.map((d) => d.carbonPrice);
    const lo = Math.min(...vals) - 1, hi = Math.max(...vals) + 1;
    const px = (i: number) => x0 + (i / (N_STEPS - 1)) * (x1 - x0);
    const py = (v: number) => y1 - ((v - lo) / (hi - lo)) * (y1 - y0);
    this.polyline(ctx, vals.map((v, i) => [px(i), py(v)]), COLORS.redCss, 23);
    for (const wStep of CARBON_WINDOW_STEPS) {
      ctx.fillStyle = COLORS.redCss;
      ctx.beginPath(); ctx.arc(px(wStep), py(vals[wStep]), 3, 0, Math.PI * 2); ctx.fill();
    }
    this.cursor(ctx, px(step), y0, y1);
  }

  private drawVolt(ctx: CanvasRenderingContext2D, w: number, h: number, step: number): void {
    const { x0, y0, x1, y1 } = this.axes(ctx, w, h, '全网最低电压（p.u.）', '红线 = 0.93 下限');
    const ds = store.data;
    const lo = 0.90, hi = 1.0;
    const px = (i: number) => x0 + (i / (N_STEPS - 1)) * (x1 - x0);
    const py = (v: number) => y1 - ((v - lo) / (hi - lo)) * (y1 - y0);
    this.polyline(ctx, ds.dispatch.map((d) => [px(d.step), py(d.vmin)]), COLORS.inkCss, 24);
    ctx.strokeStyle = COLORS.redCss;
    ctx.setLineDash([5, 4]);
    ctx.beginPath(); ctx.moveTo(x0, py(V_LIMITS.min)); ctx.lineTo(x1, py(V_LIMITS.min)); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = '#8a8f98';
    ctx.font = `11px ${NUM_FONT}`;
    ctx.fillText('0.93', 4, py(0.93) + 4);
    ctx.fillText('1.00', 4, py(1.0) + 4);
    this.cursor(ctx, px(step), y0, y1);
  }

  // ---------- 弹窗 / 提示 ----------

  private showCarbonModal(w: number): void {
    const rows = store.data.carbon.filter((c) => c.t === w);
    if (rows.length === 0) return;
    const time = `${String(Math.floor(w / 4)).padStart(2, '0')}:00`;
    let html = `<div class="mtitle">碳交易窗口 · ${time}（第 ${w} 步）· 统一成交价 ${rows[0].price.toFixed(3)} 元/t</div>`;
    html += '<table><tr><th>VPP</th><th>买入(t)</th><th>卖出(t)</th><th>现金流(元)</th></tr>';
    for (const r of rows) {
      html += `<tr><td>VPP${r.vpp}</td><td>${r.buy.toFixed(4)}</td><td>${r.sell.toFixed(4)}</td>` +
        `<td class="${r.cash > 0 ? 'red' : 'green'}">${r.cash > 0 ? '+' : ''}${r.cash.toFixed(4)}</td></tr>`;
    }
    html += '</table><p class="note">正=买碳支出，负=卖碳收入。内部供给优先成交，外部供给与库存只补缺口。</p>';
    $('carbonBody').innerHTML = html;
    $('carbonModal').classList.remove('hidden');
    window.setTimeout(() => $('carbonModal').classList.add('hidden'), 9000);
  }

  private onPick(): void {
    const pop = $('infoPop');
    const p = store.picked;
    if (!p) { pop.classList.add('hidden'); return; }
    const ds = store.data;
    const s = store.step;
    const h = Math.min(23, Math.floor(s / 4));
    const d = ds.dispatch[s];
    const c = ds.contract[h];
    let html = '';
    if (p.kind === 'bus') {
      const v = p.id === 18 ? d.vBus18 : d.vmax - (d.vmax - d.vmin) * busDepthFactor(p.id);
      const price = ds.price.values[h]?.[p.id - 1];
      const isVpp = VPP_BUSES.includes(p.id);
      html = `<div class="mtitle">母线 ${p.id}${isVpp ? ` · VPP${VPP_BUSES.indexOf(p.id) + 1} 接入` : ''}${p.id === 1 ? ' · 根节点' : ''}</div>` +
        `<div class="mrow"><span>电压</span><b class="${v < V_LIMITS.min ? 'red' : ''}">${v.toFixed(4)} p.u.${p.id !== 18 ? '（插值示意）' : '（真实）'}</b></div>` +
        `<div class="mrow"><span>节点电价</span><b class="${c.lmpSpread > 0 ? 'red' : ''}">${price?.toFixed(4) ?? '—'} 元/kWh（真实）</b></div>` +
        `<div class="mrow"><span>电气距离比例</span><b>${busDepthFactor(p.id).toFixed(2)}</b></div>`;
    } else {
      const bus = VPP_BUSES[p.id - 1];
      const bid = c.bidsMW[p.id - 1];
      const carbonRows = ds.carbon.filter((r) => r.vpp === p.id);
      const cash = carbonRows.reduce((a, r) => a + r.cash, 0);
      html = `<div class="mtitle">VPP${p.id} · 接入 bus${bus}</div>` +
        `<div class="mrow"><span>日前申报</span><b>${bid !== undefined ? `${bid >= 0 ? '卖' : '买'} ${Math.abs(bid).toFixed(4)} MW（真实）` : '—（未导入）'}</b></div>` +
        `<div class="mrow"><span>聚合资源</span><b>光伏·风机·燃气·储能·可调负荷</b></div>` +
        `<div class="mrow"><span>碳交易净支出</span><b>${cash.toFixed(3)} 元（真实）</b></div>` +
        `<div class="mrow"><span>设备动画</span><b class="muted">示意（非逐设备真实出力）</b></div>`;
    }
    $('infoBody').innerHTML = html;
    pop.classList.remove('hidden');
  }

  private closeModals(): void {
    $('carbonModal').classList.add('hidden');
    $('helpOverlay').classList.add('hidden');
    store.setPicked(null);
  }

  toast(msg: string, kind: 'ok' | 'err', ms = 6000): void {
    const el = $('toast');
    el.textContent = msg;
    el.className = `toast ${kind}`;
    window.clearTimeout(this.toastTimer);
    this.toastTimer = window.setTimeout(() => el.classList.add('hidden'), ms);
    el.classList.remove('hidden');
  }
}

export type { Dataset };
