// 3D 场景：笔记本纸面上的 IEEE33 网架 + 4 个 VPP 分区 + 碳市场 + 能量流
// 渲染分两层：update(dt, animate) 中 animate=false 只刷新数据驱动 visuals（着色/标签/可见性），
// 不推进风机/烟雾/墨点等环境动画 —— 配合主循环的按需渲染，静止时整页停绘。
import * as THREE from 'three';
import { COLORS, V_LIMITS, VPP_BUSES, N_BUSES } from '../config';
import { BRANCHES, BUS_POS, PAPER_BOUNDS, VPP_DISTRICT_POS, busDepthFactor, pathToRoot } from './topology';
import {
  sketchLine, sketchRing, sketchBox, hatchShadow, paperTexture,
  labelSprite, DynamicLabel, redCross, inkDot, mulberry32, hatchTexture,
} from './doodle';
import { store } from '../data/store';

const INK = new THREE.Color(COLORS.ink);
const RED = new THREE.Color(COLORS.red);
const GREEN = new THREE.Color(COLORS.green);

interface BusVisual {
  id: number;
  ringMats: THREE.LineBasicMaterial[];
  violRing: THREE.Group;
}

interface BranchVisual {
  from: number; to: number;
  redOverlay: THREE.Group;
  cross: THREE.Group;
  dots: THREE.Mesh[];
  t: number[];
  dir: number;
  mag: number;
  isMainFeeder: boolean;
}

interface VppVisual {
  id: number; bus: number;
  rotor: THREE.Group;
  socFill: THREE.Mesh;
  smoke: THREE.Sprite[];
  smokeT: number[];
  bidLabel: DynamicLabel;
  sun: THREE.Sprite;
  fade: FadeEntry;
  accessDots: THREE.Mesh[];
  accessT: number[];
}

// ---- 聚焦淡出（isolate）----
type FadeTag =
  | { t: 'bus'; id: number }
  | { t: 'branch'; from: number; to: number }
  | { t: 'vpp'; id: number }
  | { t: 'root' } | { t: 'carbon' } | { t: 'decor' } | { t: 'paper' };

interface FadeMat { m: THREE.Material; base: number; baseDW: boolean; baseTr: boolean; tr: boolean }
interface FadeEntry { tag: FadeTag; mats: FadeMat[]; cur: number; target: number }

export class World {
  group = new THREE.Group();
  /** 仅 VPP 分区仍用面拾取（区域有意义）；母线改为屏幕空间拾取（见 main.ts） */
  vppPickables: { mesh: THREE.Mesh; id: number }[] = [];

  private buses: BusVisual[] = [];
  private branches: BranchVisual[] = [];
  private vpps: VppVisual[] = [];
  private rootPowerLabel!: DynamicLabel;
  private carbonPriceLabel!: DynamicLabel;
  private bus18Label!: DynamicLabel;
  private blockLabel!: DynamicLabel;
  private overloadLabel!: DynamicLabel;
  private carbonRing!: THREE.Group;
  private time = 0;
  private fades: FadeEntry[] = [];

  constructor() {
    this.buildPaper();
    this.buildRoot();
    this.buildBuses();
    this.buildBranches();
    this.buildVpps();
    this.buildCarbonMarket();
    this.buildDecor();
  }

  /** 注册一个可淡出对象：收集其材质并记录基准 opacity/depthWrite */
  private reg(obj: THREE.Object3D, tag: FadeTag, exclude: THREE.Material[] = []): FadeEntry {
    const mats: FadeMat[] = [];
    obj.traverse((o) => {
      const any = o as unknown as { material?: THREE.Material | THREE.Material[] };
      if (!any.material) return;
      const arr = Array.isArray(any.material) ? any.material : [any.material];
      for (const m of arr) {
        if (exclude.includes(m) || mats.some((x) => x.m === m)) continue;
        mats.push({ m, base: m.opacity, baseDW: m.depthWrite, baseTr: m.transparent, tr: m.transparent });
      }
    });
    const entry: FadeEntry = { tag, mats, cur: 1, target: 1 };
    this.fades.push(entry);
    return entry;
  }

  // ---------- 建造 ----------

  private buildPaper(): void {
    const w = PAPER_BOUNDS.maxX - PAPER_BOUNDS.minX + 30;
    const d = PAPER_BOUNDS.maxZ - PAPER_BOUNDS.minZ + 30;
    const tex = paperTexture();
    tex.repeat.set(w / 60, d / 60);
    const geo = new THREE.PlaneGeometry(w, d);
    const mat = new THREE.MeshBasicMaterial({ map: tex });
    const paper = new THREE.Mesh(geo, mat);
    paper.rotation.x = -Math.PI / 2;
    paper.position.set((PAPER_BOUNDS.minX + PAPER_BOUNDS.maxX) / 2, 0, (PAPER_BOUNDS.minZ + PAPER_BOUNDS.maxZ) / 2);
    this.group.add(paper);
    this.reg(paper, { t: 'paper' });

    const title = labelSprite('IEEE 33 节点配电网 · 4 VPP 电碳竞价沙盘', { size: 56 });
    title.position.set(-52, 1, -72);
    this.group.add(title);
    this.reg(title, { t: 'paper' });
    const sub = labelSprite('—— 画在作业本上的新型电力系统 ——', { size: 34, color: '#6b83c4' });
    sub.position.set(-52, 1, -66);
    this.group.add(sub);
    this.reg(sub, { t: 'paper' });
  }

  private buildRoot(): void {
    const g = new THREE.Group();
    const p = BUS_POS[1];
    const st = sketchBox(7, 5, 5, { seed: 21 });
    st.position.set(p.x - 12, 0, p.z - 6);
    g.add(st);
    g.add(hatchShadow(6, 4).translateX(p.x - 12).translateZ(p.z - 6));
    const bolt = sketchLine([
      new THREE.Vector3(-0.8, 5.2, 0), new THREE.Vector3(0.4, 3.4, 0),
      new THREE.Vector3(-0.3, 3.2, 0), new THREE.Vector3(0.9, 1.2, 0),
    ], { color: COLORS.red, amp: 0.15, seed: 33, y: 0 });
    bolt.position.set(p.x - 12, 1.2, p.z - 3.4);
    g.add(bolt);
    const lbl = labelSprite('上级电网', { size: 40 });
    lbl.position.set(p.x - 12, 8.4, p.z - 6);
    g.add(lbl);
    this.rootPowerLabel = new DynamicLabel('购电 ---- kW', { size: 34 });
    this.rootPowerLabel.sprite.position.set(p.x - 12, 6.6, p.z - 6);
    g.add(this.rootPowerLabel.sprite);
    g.add(sketchLine([
      new THREE.Vector3(p.x - 8.5, 0, p.z - 6), new THREE.Vector3(p.x - 2, 0, p.z),
    ], { seed: 41 }));
    this.group.add(g);
    this.reg(g, { t: 'root' });
  }

  private buildBuses(): void {
    for (let b = 1; b <= N_BUSES; b++) {
      const p = BUS_POS[b];
      const isVpp = VPP_BUSES.includes(b);
      const ring = sketchRing(p, isVpp ? 1.7 : 1.15, { seed: b * 7, passes: 2 });
      this.group.add(ring);
      this.reg(ring, { t: 'bus', id: b });
      const mats: THREE.LineBasicMaterial[] = [];
      ring.traverse((o) => {
        const line = o as THREE.Line;
        if (line.isLine) mats.push(line.material as THREE.LineBasicMaterial);
      });
      const num = labelSprite(String(b), { size: b === 18 ? 38 : 32, color: b === 18 ? COLORS.redCss : COLORS.inkCss });
      num.position.set(p.x, 2.4, p.z + (isVpp ? 2.8 : 2.1));
      this.group.add(num);
      this.reg(num, { t: 'bus', id: b });
      const violRing = sketchRing(p, 2.4, { color: COLORS.red, seed: b * 13, passes: 2 });
      violRing.visible = false;
      this.group.add(violRing);
      this.reg(violRing, { t: 'bus', id: b });
      this.buses.push({ id: b, ringMats: mats, violRing });
    }
    this.bus18Label = new DynamicLabel('bus18 -.-- p.u.', { size: 30, color: COLORS.redCss });
    this.bus18Label.sprite.position.set(BUS_POS[18].x + 5, 3.4, BUS_POS[18].z);
    this.group.add(this.bus18Label.sprite);
    this.reg(this.bus18Label.sprite, { t: 'bus', id: 18 });
  }

  private buildBranches(): void {
    const rnd = mulberry32(999);
    for (const br of BRANCHES) {
      const a = BUS_POS[br.from], b = BUS_POS[br.to];
      const mid = a.clone().lerp(b, 0.5).add(new THREE.Vector3((rnd() - 0.5) * 1.6, 0, (rnd() - 0.5) * 1.6));
      const pts = [a.clone(), mid, b.clone()];
      const base = sketchLine(pts, { seed: br.from * 31 + br.to, amp: 0.3 });
      this.group.add(base);
      this.reg(base, { t: 'branch', from: br.from, to: br.to });
      const redOverlay = sketchLine(pts, { color: COLORS.red, seed: br.from * 31 + br.to + 5, amp: 0.4, passes: 2, y: 0.18 });
      redOverlay.visible = false;
      this.group.add(redOverlay);
      this.reg(redOverlay, { t: 'branch', from: br.from, to: br.to });
      const cross = redCross(2.6);
      cross.position.copy(mid);
      cross.visible = false;
      this.group.add(cross);
      this.reg(cross, { t: 'branch', from: br.from, to: br.to });
      const dots: THREE.Mesh[] = [];
      const t: number[] = [];
      for (let k = 0; k < 3; k++) {
        const dot = inkDot();
        this.group.add(dot);
        this.reg(dot, { t: 'branch', from: br.from, to: br.to });
        dots.push(dot);
        t.push(k / 3);
      }
      this.branches.push({
        from: br.from, to: br.to, redOverlay, cross, dots, t,
        dir: 1, mag: 0.5, isMainFeeder: br.from <= 18 && br.to <= 18,
      });
    }
    this.blockLabel = new DynamicLabel('', { size: 36, color: COLORS.redCss });
    this.blockLabel.sprite.position.set(BUS_POS[9].x, 5, BUS_POS[9].z - 6);
    this.blockLabel.sprite.visible = false;
    this.group.add(this.blockLabel.sprite);
    this.reg(this.blockLabel.sprite, { t: 'paper' });
    this.overloadLabel = new DynamicLabel('', { size: 36, color: COLORS.redCss });
    this.overloadLabel.sprite.position.set(BUS_POS[4].x, 6.5, BUS_POS[4].z - 7);
    this.overloadLabel.sprite.visible = false;
    this.group.add(this.overloadLabel.sprite);
    this.reg(this.overloadLabel.sprite, { t: 'paper' });
  }

  private buildVpps(): void {
    VPP_BUSES.forEach((bus, i) => {
      const id = i + 1;
      const c = VPP_DISTRICT_POS[bus];
      const g = new THREE.Group();
      g.position.copy(c);
      const hw = 9.5, hd = 7.5;
      const border = sketchLine([
        new THREE.Vector3(-hw, 0, -hd), new THREE.Vector3(hw, 0, -hd),
        new THREE.Vector3(hw, 0, hd), new THREE.Vector3(-hw, 0, hd),
        new THREE.Vector3(-hw, 0, -hd),
      ], { color: COLORS.inkLight, amp: 0.4, seed: 100 + id, opacity: 0.75, y: 0.1 });
      g.add(border);
      const title = labelSprite(`VPP${id} · bus${bus}`, { size: 40 });
      title.position.set(0, 10.5, -hd);
      g.add(title);
      const access = sketchLine([BUS_POS[bus].clone(), c.clone()], { color: COLORS.inkLight, seed: 200 + id, opacity: 0.7 });
      this.group.add(access);
      this.reg(access, { t: 'vpp', id });
      // 接入线能量流墨点（卖电分区→母线绿、买电母线→分区蓝）
      const accessDots: THREE.Mesh[] = [];
      const accessT: number[] = [];
      for (let k = 0; k < 3; k++) {
        const dot = inkDot();
        this.group.add(dot);
        this.reg(dot, { t: 'vpp', id });
        accessDots.push(dot);
        accessT.push(k / 3);
      }

      const pv = new THREE.Group();
      for (let r = 0; r < 2; r++) for (let k = 0; k < 3; k++) {
        const panel = sketchBox(1.9, 0.14, 1.3, { seed: 300 + id * 10 + r * 3 + k, amp: 0.1 });
        panel.rotation.x = -0.42;
        panel.position.set(-6.4 + k * 2.3, 0.7, -4.6 + r * 2.1);
        pv.add(panel);
      }
      g.add(pv);
      const pvLbl = labelSprite('光伏', { size: 26, color: COLORS.greenCss });
      pvLbl.position.set(-4.2, 3.1, -3.6);
      g.add(pvLbl);
      const sun = this.makeSun();
      sun.position.set(-4.2, 6.2, -4.6);
      g.add(sun);

      const wt = new THREE.Group();
      const pole = sketchBox(0.45, 6.4, 0.45, { seed: 400 + id });
      wt.add(pole);
      const rotor = new THREE.Group();
      rotor.position.set(0, 6.6, 0.4);
      for (let k = 0; k < 3; k++) {
        const blade = sketchLine([
          new THREE.Vector3(0, 0, 0),
          new THREE.Vector3(Math.cos((k * 2 * Math.PI) / 3) * 2.6, Math.sin((k * 2 * Math.PI) / 3) * 2.6, 0),
        ], { seed: 410 + id * 3 + k, amp: 0.12, y: 0 });
        rotor.add(blade);
      }
      wt.add(rotor);
      wt.position.set(5.6, 0, -4.2);
      g.add(wt);
      const wtLbl = labelSprite('风机', { size: 26, color: COLORS.greenCss });
      wtLbl.position.set(5.6, 9.6, -4.2);
      g.add(wtLbl);

      const mt = sketchBox(3.4, 2.6, 2.6, { seed: 500 + id });
      mt.position.set(-5.8, 0, 3.8);
      g.add(mt);
      const chimney = sketchBox(0.7, 2.4, 0.7, { seed: 510 + id });
      chimney.position.set(-6.6, 2.6, 3.2);
      g.add(chimney);
      const mtLbl = labelSprite('燃气', { size: 26 });
      mtLbl.position.set(-5.8, 4.4, 3.8);
      g.add(mtLbl);
      const smoke: THREE.Sprite[] = [];
      const smokeT: number[] = [];
      for (let k = 0; k < 3; k++) {
        const sp = this.makeSmoke();
        sp.position.set(-6.6, 5.4, 3.2);
        g.add(sp);
        smoke.push(sp);
        smokeT.push(k / 3);
      }

      const ess = sketchBox(3.2, 1.9, 1.9, { seed: 600 + id });
      ess.position.set(-0.4, 0, 4.2);
      g.add(ess);
      const socFrame = sketchLine([
        new THREE.Vector3(-1.3, 0.5, 0.98), new THREE.Vector3(1.3, 0.5, 0.98),
        new THREE.Vector3(1.3, 1.4, 0.98), new THREE.Vector3(-1.3, 1.4, 0.98),
        new THREE.Vector3(-1.3, 0.5, 0.98),
      ], { seed: 610 + id, amp: 0.06, y: 0 });
      socFrame.position.set(-0.4, 0, 4.2);
      g.add(socFrame);
      const socFill = new THREE.Mesh(
        new THREE.PlaneGeometry(2.4, 0.74),
        new THREE.MeshBasicMaterial({ color: COLORS.ink, transparent: true, opacity: 0.55 }),
      );
      socFill.position.set(-0.4 - 1.2 + 1.2, 0.95, 4.2 + 1.0);
      g.add(socFill);
      const essLbl = labelSprite('储能', { size: 26 });
      essLbl.position.set(-0.4, 3.4, 4.2);
      g.add(essLbl);

      const dr = sketchBox(2.6, 2.1, 2.2, { seed: 700 + id });
      dr.position.set(5.4, 0, 3.9);
      g.add(dr);
      const drLbl = labelSprite('可调负荷', { size: 26 });
      drLbl.position.set(5.4, 3.8, 3.9);
      g.add(drLbl);

      const bidLabel = new DynamicLabel('申报 --', { size: 30 });
      bidLabel.sprite.position.set(0, 8.6, hd - 1);
      g.add(bidLabel.sprite);

      g.add(hatchShadow(10, 8, id));

      // 太阳/烟雾的 opacity 每帧由 update 写入，排除在淡出材质外，改在 update 里乘 fade.cur
      const fade = this.reg(g, { t: 'vpp', id }, [sun.material as THREE.Material, ...smoke.map((s) => s.material as THREE.Material)]);

      const pick = new THREE.Mesh(
        new THREE.PlaneGeometry(hw * 2, hd * 2),
        new THREE.MeshBasicMaterial({ visible: false }),
      );
      pick.rotation.x = -Math.PI / 2;
      pick.position.set(c.x, 0.15, c.z);
      this.group.add(pick);
      this.vppPickables.push({ mesh: pick, id });

      this.group.add(g);
      this.vpps.push({ id, bus, rotor, socFill, smoke, smokeT, bidLabel, sun, fade, accessDots, accessT });
    });
  }

  private makeSun(): THREE.Sprite {
    const c = document.createElement('canvas');
    c.width = c.height = 96;
    const ctx = c.getContext('2d')!;
    ctx.strokeStyle = '#c0392b';
    ctx.lineWidth = 3;
    ctx.beginPath(); ctx.arc(48, 48, 17, 0, Math.PI * 2); ctx.stroke();
    for (let k = 0; k < 8; k++) {
      const a = (k / 8) * Math.PI * 2;
      ctx.beginPath();
      ctx.moveTo(48 + Math.cos(a) * 24, 48 + Math.sin(a) * 24);
      ctx.lineTo(48 + Math.cos(a) * 34, 48 + Math.sin(a) * 34);
      ctx.stroke();
    }
    const tex = new THREE.CanvasTexture(c);
    const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthTest: false }));
    sp.scale.set(3.4, 3.4, 1);
    return sp;
  }

  private makeSmoke(): THREE.Sprite {
    const c = document.createElement('canvas');
    c.width = c.height = 64;
    const ctx = c.getContext('2d')!;
    ctx.strokeStyle = 'rgba(90,95,105,0.8)';
    ctx.lineWidth = 2.4;
    ctx.beginPath();
    ctx.arc(24, 36, 10, 0.3, Math.PI * 1.7);
    ctx.arc(38, 28, 11, Math.PI * 0.8, Math.PI * 2.3);
    ctx.stroke();
    const tex = new THREE.CanvasTexture(c);
    const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, opacity: 0.5, depthTest: false }));
    sp.scale.set(2.4, 2.4, 1);
    return sp;
  }

  private buildCarbonMarket(): void {
    const g = new THREE.Group();
    const pos = new THREE.Vector3(58, 0, -58);
    const board = sketchBox(10, 6.4, 1.2, { seed: 801 });
    board.position.copy(pos);
    g.add(board);
    g.add(hatchShadow(7, 3).translateX(pos.x).translateZ(pos.z));
    const lbl = labelSprite('碳市场', { size: 44, color: COLORS.redCss });
    lbl.position.set(pos.x, 9.2, pos.z);
    g.add(lbl);
    this.carbonPriceLabel = new DynamicLabel('碳价 -- 元/t', { size: 34, color: COLORS.redCss });
    this.carbonPriceLabel.sprite.position.set(pos.x, 7.2, pos.z + 1);
    g.add(this.carbonPriceLabel.sprite);
    const win = labelSprite('窗口 8:00 / 16:00 / 22:00', { size: 26, color: '#8a8f98' });
    win.position.set(pos.x, 5.6, pos.z + 1);
    g.add(win);
    this.carbonRing = sketchRing(new THREE.Vector3(pos.x, 0, pos.z), 8.4, { color: COLORS.red, seed: 802, passes: 2 });
    this.carbonRing.visible = false;
    g.add(this.carbonRing);
    g.add(sketchLine([
      new THREE.Vector3(pos.x - 6, 0, pos.z + 2), new THREE.Vector3(BUS_POS[16].x + 3, 0, BUS_POS[16].z - 3),
    ], { color: COLORS.red, opacity: 0.4, seed: 803, amp: 0.5 }));
    this.group.add(g);
    this.reg(g, { t: 'carbon' });
  }

  private buildDecor(): void {
    const g = new THREE.Group();
    const legend: [string, string][] = [
      ['蓝墨水 = 正常运行', COLORS.inkCss],
      ['红笔 = 阻塞 / 越限 / 碳', COLORS.redCss],
      ['✕ = 物理过载（消融对比）', COLORS.redCss],
      ['流动墨点 = 能量流（示意）', '#8a8f98'],
    ];
    legend.forEach(([txt, col], i) => {
      const sp = labelSprite(txt, { size: 28, color: col });
      sp.position.set(52, 1, 40 + i * 4.4);
      g.add(sp);
    });
    const cloud = sketchLine([
      new THREE.Vector3(0, 0, 0), new THREE.Vector3(3, 1.4, 0), new THREE.Vector3(6.4, 0.6, 0),
      new THREE.Vector3(8.6, 1.8, 0), new THREE.Vector3(11, 0.4, 0), new THREE.Vector3(12.4, 0, 0),
    ], { color: COLORS.inkLight, amp: 0.3, seed: 900, opacity: 0.6, y: 0.1 });
    cloud.position.set(20, 0, -70);
    g.add(cloud);
    const tex = hatchTexture('#2b4a9b', 8, 0.25, true);
    tex.repeat.set(4, 4);
    const patch = new THREE.Mesh(new THREE.PlaneGeometry(14, 10), new THREE.MeshBasicMaterial({ map: tex, transparent: true, opacity: 0.4, depthWrite: false }));
    patch.rotation.x = -Math.PI / 2;
    patch.position.set(-95, 0.05, 70);
    g.add(patch);
    this.group.add(g);
    this.reg(g, { t: 'decor' });
  }

  // ---------- 聚焦淡出 ----------

  /** 设定聚焦目标：null=全部恢复；否则只保留选中母线/VPP 的供电路径，其余淡出 */
  setIsolate(p: { kind: 'bus' | 'vpp'; id: number } | null): void {
    if (!p) { for (const f of this.fades) f.target = 1; return; }
    const bus = p.kind === 'bus' ? p.id : VPP_BUSES[p.id - 1];
    const path = pathToRoot(bus);
    const keepBus = new Set(path);
    const keepBranch = new Set<string>();
    for (const br of BRANCHES) if (keepBus.has(br.from) && keepBus.has(br.to)) keepBranch.add(`${br.from}-${br.to}`);
    const keepVpp = new Set<number>();
    VPP_BUSES.forEach((b, i) => { if (keepBus.has(b)) keepVpp.add(i + 1); });
    if (p.kind === 'vpp') keepVpp.add(p.id);
    for (const f of this.fades) {
      let keep = true;
      switch (f.tag.t) {
        case 'paper': case 'root': keep = true; break;
        case 'decor': case 'carbon': keep = false; break;
        case 'bus': keep = keepBus.has(f.tag.id); break;
        case 'branch': keep = keepBranch.has(`${f.tag.from}-${f.tag.to}`); break;
        case 'vpp': keep = keepVpp.has(f.tag.id); break;
      }
      f.target = keep ? 1 : 0.12;
    }
  }

  /** 缓动淡出并写回材质 opacity；返回是否已收敛（供按需渲染） */
  updateFades(dt: number): boolean {
    const ease = 1 - Math.exp(-dt * 10);
    let settled = true;
    for (const f of this.fades) {
      if (Math.abs(f.target - f.cur) > 0.002) settled = false;
      f.cur += (f.target - f.cur) * ease;
      for (const fm of f.mats) {
        const op = fm.base * f.cur;
        fm.m.opacity = op;
        // 保留材质原本的 transparent（手写标签靠贴图 alpha 透明，opacity=1 也须 transparent），
        // 仅在淡出时额外开启；否则透明区会渲染成黑块。
        const tr = fm.baseTr || op < 0.999;
        if (tr !== fm.tr) { fm.m.transparent = tr; fm.m.needsUpdate = true; fm.tr = tr; }
        const dw = fm.baseDW && f.cur > 0.5;
        if (fm.m.depthWrite !== dw) fm.m.depthWrite = dw;
      }
    }
    return settled;
  }

  // ---------- 每帧 / 每步更新 ----------

  update(dt: number, animate: boolean): void {
    if (animate) this.time += dt;
    const ds = store.data;
    const step = store.step;
    const hour = Math.min(23, Math.floor(step / 4));
    const contract = ds.contract[hour];
    const dispatch = ds.dispatch[step];
    if (!contract || !dispatch) return;

    const noNet = store.ablationMode === 'no_network';
    const blocking = contract.lmpSpread > 0 && !noNet;

    // 母线着色
    const priceRow = ds.price.values[hour];
    for (const bv of this.buses) {
      let t = 0;
      let v = 1.04;
      if (store.colorMode === 'voltage') {
        v = bv.id === 18 ? dispatch.vBus18
          : dispatch.vmax - (dispatch.vmax - dispatch.vmin) * busDepthFactor(bv.id);
        t = THREE.MathUtils.clamp((V_LIMITS.root - v) / (V_LIMITS.root - V_LIMITS.min), 0, 1);
      } else {
        const p = priceRow ? priceRow[bv.id - 1] : 0.45;
        t = THREE.MathUtils.clamp((p - 0.45) / 0.15, 0, 1);
      }
      const col = INK.clone().lerp(RED, t * t);
      for (const m of bv.ringMats) m.color.copy(col);
      bv.violRing.visible = store.colorMode === 'voltage' && (v < V_LIMITS.min || v > V_LIMITS.max);
    }

    // 阻塞红笔 / 消融红叉
    const abl = ds.ablation.find((a) => a.mode === 'no_network' &&
      (ds.metrics ? a.scenario === ds.metrics.scenario : a.scenario === 'load_peak'));
    for (const brv of this.branches) {
      brv.redOverlay.visible = blocking && brv.isMainFeeder;
      brv.cross.visible = noNet && brv.isMainFeeder && brv.from <= 6;
    }
    this.blockLabel.sprite.visible = blocking;
    if (blocking) {
      this.blockLabel.set(`阻塞! ${contract.lmpMean.toFixed(4)} 元/kWh · 价差 ${contract.lmpSpread.toFixed(3)}`);
    }
    this.overloadLabel.sprite.visible = noNet;
    if (noNet && abl) {
      this.overloadLabel.set(
        `无网络约束：物理过载 ${abl.daPhysicalOverloadHours ?? '?'}h · 最大负载率 ${abl.daMaxBranchLoading?.toFixed(2) ?? '?'}×（真实消融）`,
      );
    }

    // 能量流（示意：方向与强度由合同购电 + VPP 申报驱动）
    const pgridN = THREE.MathUtils.clamp(contract.pgridKw / 4000, 0.05, 1);
    const vppSign = new Map<number, number>();
    VPP_BUSES.forEach((bus, i) => {
      const bid = contract.bidsMW[i] ?? 0;
      if (bid > 0.02) for (const b of pathToRoot(bus)) vppSign.set(b, (vppSign.get(b) ?? 0) - 1);
    });
    for (const brv of this.branches) {
      const reverse = (vppSign.get(brv.to) ?? 0) < 0;
      brv.dir = reverse ? -1 : 1;
      brv.mag = reverse ? 0.55 : pgridN;
      const a = BUS_POS[brv.from], b = BUS_POS[brv.to];
      const speed = 0.12 + brv.mag * 0.35;
      for (let k = 0; k < brv.dots.length; k++) {
        if (animate) {
          brv.t[k] = (brv.t[k] + dt * speed * brv.dir + 1) % 1;
          const p = a.clone().lerp(b, brv.t[k]);
          brv.dots[k].position.set(p.x, 0.22, p.z);
        }
        const s = 0.6 + brv.mag * 0.8;
        brv.dots[k].scale.set(s, s, 1);
        (brv.dots[k].material as THREE.MeshBasicMaterial).color.copy(reverse ? GREEN : INK);
      }
    }

    // VPP 设备动画（示意）
    const dayF = Math.max(0, Math.sin(((hour - 6) / 12) * Math.PI));
    const windF = 0.45 + 0.4 * Math.sin(step * 0.16 + 1);
    const gasF = blocking ? 1 : 0.25 + 0.2 * Math.sin(step * 0.1);
    const soc = THREE.MathUtils.clamp(0.55 + 0.32 * Math.cos(((step - 16) / 96) * Math.PI * 2), 0.08, 0.95);
    for (const vv of this.vpps) {
      if (animate) vv.rotor.rotation.z += dt * (0.6 + windF * 2.4);
      vv.sun.material.opacity = (0.15 + dayF * 0.85) * vv.fade.cur;
      vv.socFill.scale.x = Math.max(0.03, soc);
      vv.socFill.position.x = -0.4 - 1.2 + (2.4 * soc) / 2;
      (vv.socFill.material as THREE.MeshBasicMaterial).color.copy(soc < 0.25 ? RED : INK);
      for (let k = 0; k < vv.smoke.length; k++) {
        if (animate) {
          vv.smokeT[k] = (vv.smokeT[k] + dt * (0.12 + gasF * 0.25)) % 1;
          const t = vv.smokeT[k];
          vv.smoke[k].position.set(-6.6 + Math.sin(t * 6 + k) * 0.7, 5.4 + t * 4.2, 3.2);
          const s = 1.6 + t * 2.4;
          vv.smoke[k].scale.set(s, s, 1);
        }
        vv.smoke[k].material.opacity = (1 - vv.smokeT[k]) * 0.55 * gasF * vv.fade.cur;
      }
      const bid = contract.bidsMW[vv.id - 1];
      // 接入线能量流：t 从母线(a)→分区(b)；卖电反向（分区→母线）
      const bidN = bid ?? 0;
      const sell = bidN >= 0;
      const aMag = THREE.MathUtils.clamp(Math.abs(bidN) / 1.5, 0.05, 1);
      const aSpeed = 0.12 + aMag * 0.35;
      const a = BUS_POS[vv.bus], b = VPP_DISTRICT_POS[vv.bus];
      for (let k = 0; k < vv.accessDots.length; k++) {
        if (animate) {
          vv.accessT[k] = (vv.accessT[k] + dt * aSpeed * (sell ? -1 : 1) + 1) % 1;
          const p = a.clone().lerp(b, vv.accessT[k]);
          vv.accessDots[k].position.set(p.x, 0.22, p.z);
        }
        const s = 0.6 + aMag * 0.8;
        vv.accessDots[k].scale.set(s, s, 1);
        (vv.accessDots[k].material as THREE.MeshBasicMaterial).color.copy(sell ? GREEN : INK);
      }
      if (bid !== undefined) {
        const sell = bid >= 0;
        vv.bidLabel.set(
          `${sell ? '卖' : '买'} ${Math.abs(bid).toFixed(2)} MW`,
          sell ? COLORS.greenCss : COLORS.inkCss,
        );
      } else {
        vv.bidLabel.set('申报 —（未导入）', '#8a8f98');
      }
    }

    // 标签
    this.rootPowerLabel.set(`购电 ${contract.pgridKw.toFixed(0)} kW`);
    this.bus18Label.set(`bus18 ${dispatch.vBus18.toFixed(4)} p.u.`,
      dispatch.vBus18 < V_LIMITS.min ? COLORS.redCss : COLORS.inkCss);
    this.carbonPriceLabel.set(`碳价 ${dispatch.carbonPrice.toFixed(2)} 元/t`);
    const nearWindow = [32, 64, 88].some((w) => step >= w && step < w + 4);
    this.carbonRing.visible = nearWindow;
    if (nearWindow && animate) {
      const pulse = 1 + Math.sin(this.time * 5) * 0.05;
      this.carbonRing.scale.set(pulse, 1, pulse);
    }
  }
}