// 手绘渲染基元：抖动线条、双重描边、排线阴影、手写标签、纸面纹理
// 全部用确定性伪随机，保证每次加载画面一致（"同一页纸"）。
import * as THREE from 'three';
import { COLORS, HAND_FONT } from '../config';

export function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a |= 0; a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** 把折线细分并抖动，生成"手绘抖线"顶点 */
function jitterPolyline(pts: THREE.Vector3[], rnd: () => number, amp: number, segLen = 2.2): THREE.Vector3[] {
  const out: THREE.Vector3[] = [];
  for (let i = 0; i < pts.length - 1; i++) {
    const a = pts[i], b = pts[i + 1];
    const len = a.distanceTo(b);
    const n = Math.max(2, Math.ceil(len / segLen));
    for (let k = 0; k < n; k++) {
      const t = k / n;
      const p = a.clone().lerp(b, t);
      if (!(i === 0 && k === 0)) {
        p.x += (rnd() - 0.5) * amp;
        p.y += (rnd() - 0.5) * amp * 0.4;
        p.z += (rnd() - 0.5) * amp;
      }
      out.push(p);
    }
  }
  out.push(pts[pts.length - 1].clone());
  return out;
}

export interface SketchLineOpts {
  color?: number; amp?: number; passes?: number; seed?: number; opacity?: number; y?: number;
}

/** 手绘线条组：1-3 遍轻微错位的描边，模拟圆珠笔重复勾勒 */
export function sketchLine(pts: THREE.Vector3[], opts: SketchLineOpts = {}): THREE.Group {
  const { color = COLORS.ink, amp = 0.35, passes = 2, seed = 7, opacity = 1, y = 0.12 } = opts;
  const g = new THREE.Group();
  for (let p = 0; p < passes; p++) {
    const rnd = mulberry32(seed * 131 + p * 17);
    const jp = jitterPolyline(pts, rnd, amp * (p === 0 ? 1 : 1.6));
    jp.forEach((v) => { v.y += y + p * 0.015; });
    const geo = new THREE.BufferGeometry().setFromPoints(jp);
    const mat = new THREE.LineBasicMaterial({
      color, transparent: opacity < 1, opacity: p === 0 ? opacity : opacity * 0.45,
    });
    g.add(new THREE.Line(geo, mat));
  }
  return g;
}

/** 手绘闭合环（母线圆圈） */
export function sketchRing(center: THREE.Vector3, radius: number, opts: SketchLineOpts = {}): THREE.Group {
  const rnd = mulberry32((opts.seed ?? 3) * 977);
  const pts: THREE.Vector3[] = [];
  const n = 26;
  for (let i = 0; i <= n; i++) {
    const a = (i / n) * Math.PI * 2;
    const r = radius * (1 + (rnd() - 0.5) * 0.14);
    pts.push(new THREE.Vector3(center.x + Math.cos(a) * r, 0, center.z + Math.sin(a) * r));
  }
  return sketchLine(pts, { ...opts, amp: 0.12 });
}

/** 手绘立方体：纸色填充 + 抖动棱线 */
export function sketchBox(
  w: number, h: number, d: number,
  opts: { fill?: number; ink?: number; seed?: number; amp?: number } = {},
): THREE.Group {
  const { fill = COLORS.paper, ink = COLORS.ink, seed = 11, amp = 0.18 } = opts;
  const g = new THREE.Group();
  const geo = new THREE.BoxGeometry(w, h, d);
  const mesh = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: fill, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 }));
  mesh.position.y = h / 2;
  g.add(mesh);
  const edges = new THREE.EdgesGeometry(geo);
  const pos = edges.attributes.position as THREE.BufferAttribute;
  const rnd = mulberry32(seed * 389);
  for (let pass = 0; pass < 2; pass++) {
    const verts: number[] = [];
    for (let i = 0; i < pos.count; i += 2) {
      const a = new THREE.Vector3().fromBufferAttribute(pos, i);
      const b = new THREE.Vector3().fromBufferAttribute(pos, i + 1);
      const jp = jitterPolyline([a, b], rnd, amp * (pass === 0 ? 1 : 1.5), 1.4);
      for (let k = 0; k < jp.length - 1; k++) {
        verts.push(jp[k].x, jp[k].y + h / 2, jp[k].z, jp[k + 1].x, jp[k + 1].y + h / 2, jp[k + 1].z);
      }
    }
    const lg = new THREE.BufferGeometry();
    lg.setAttribute('position', new THREE.Float32BufferAttribute(verts, 3));
    g.add(new THREE.LineSegments(lg, new THREE.LineBasicMaterial({ color: ink, transparent: pass > 0, opacity: pass === 0 ? 1 : 0.4 })));
  }
  return g;
}

/** 排线（cross-hatching）纹理：用于阴影与填充 */
export function hatchTexture(color = '#2b4a9b', spacing = 7, alpha = 0.5, cross = false): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = c.height = 64;
  const ctx = c.getContext('2d')!;
  ctx.clearRect(0, 0, 64, 64);
  ctx.strokeStyle = color;
  ctx.globalAlpha = alpha;
  ctx.lineWidth = 1.1;
  for (let i = -64; i < 128; i += spacing) {
    ctx.beginPath();
    ctx.moveTo(i + (Math.random() - 0.5) * 1.5, 0);
    ctx.lineTo(i + 64 + (Math.random() - 0.5) * 1.5, 64);
    ctx.stroke();
    if (cross) {
      ctx.beginPath();
      ctx.moveTo(i + 64, 0);
      ctx.lineTo(i, 64);
      ctx.stroke();
    }
  }
  const tex = new THREE.CanvasTexture(c);
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  return tex;
}

/** 手绘阴影：物体脚下的排线椭圆 */
export function hatchShadow(rx: number, rz: number, seed = 5): THREE.Mesh {
  const tex = hatchTexture('#2b4a9b', 6, 0.35);
  tex.repeat.set(rx / 3, rz / 3);
  const geo = new THREE.CircleGeometry(1, 24);
  const mat = new THREE.MeshBasicMaterial({ map: tex, transparent: true, opacity: 0.55, depthWrite: false });
  const m = new THREE.Mesh(geo, mat);
  m.rotation.x = -Math.PI / 2;
  m.scale.set(rx, rz, 1);
  m.position.y = 0.06 + (seed % 3) * 0.005;
  return m;
}

/** 笔记本纸面纹理：米白底 + 淡蓝横线 + 红色页边线 + 轻微纸纹 */
export function paperTexture(): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 1024; c.height = 1024;
  const ctx = c.getContext('2d')!;
  ctx.fillStyle = '#f7f2e7';
  ctx.fillRect(0, 0, 1024, 1024);
  // 纸纹噪点
  const rnd = mulberry32(42);
  for (let i = 0; i < 2600; i++) {
    ctx.fillStyle = `rgba(120,110,90,${0.02 + rnd() * 0.04})`;
    ctx.fillRect(rnd() * 1024, rnd() * 1024, 1.4, 1.4);
  }
  // 横线
  ctx.strokeStyle = COLORS.rule;
  ctx.lineWidth = 1.6;
  for (let y = 40; y < 1024; y += 42) {
    ctx.beginPath();
    ctx.moveTo(0, y + (rnd() - 0.5) * 2);
    ctx.lineTo(1024, y + (rnd() - 0.5) * 2);
    ctx.stroke();
  }
  // 红色页边线
  ctx.strokeStyle = COLORS.margin;
  ctx.lineWidth = 2;
  ctx.beginPath(); ctx.moveTo(70, 0); ctx.lineTo(70, 1024); ctx.stroke();
  const tex = new THREE.CanvasTexture(c);
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.anisotropy = 4;
  return tex;
}

export interface LabelOpts { size?: number; color?: string; bg?: boolean; seed?: number; }

/** 手写体标签（Sprite，始终面向相机） */
export function labelSprite(text: string, opts: LabelOpts = {}): THREE.Sprite {
  const { size = 40, color = COLORS.inkCss, bg = false } = opts;
  const pad = 14;
  const c = document.createElement('canvas');
  const ctx = c.getContext('2d')!;
  const font = `${size}px ${HAND_FONT}`;
  ctx.font = font;
  const w = Math.ceil(ctx.measureText(text).width) + pad * 2;
  const h = size + pad * 2;
  c.width = w; c.height = h;
  const ctx2 = c.getContext('2d')!;
  if (bg) {
    ctx2.fillStyle = 'rgba(247,242,231,0.88)';
    ctx2.fillRect(0, 0, w, h);
  }
  ctx2.font = font;
  ctx2.fillStyle = color;
  ctx2.textBaseline = 'middle';
  // 手写感：轻微旋转
  ctx2.translate(w / 2, h / 2);
  ctx2.rotate(-0.015);
  ctx2.fillText(text, -w / 2 + pad, 2);
  const tex = new THREE.CanvasTexture(c);
  tex.anisotropy = 4;
  const mat = new THREE.SpriteMaterial({ map: tex, transparent: true, depthTest: false });
  const sp = new THREE.Sprite(mat);
  const scale = 0.055;
  sp.scale.set(w * scale, h * scale, 1);
  sp.renderOrder = 10;
  return sp;
}

/** 可更新文字的标签（复用 canvas） */
export class DynamicLabel {
  sprite: THREE.Sprite;
  private canvas: HTMLCanvasElement;
  private tex: THREE.CanvasTexture;
  private size: number;
  private color: string;
  private last = '';

  constructor(text: string, opts: LabelOpts = {}) {
    this.size = opts.size ?? 36;
    this.color = opts.color ?? COLORS.inkCss;
    this.canvas = document.createElement('canvas');
    this.tex = new THREE.CanvasTexture(this.canvas);
    this.tex.anisotropy = 4;
    this.sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: this.tex, transparent: true, depthTest: false }));
    this.sprite.renderOrder = 11;
    this.set(text);
  }

  set(text: string, color?: string): void {
    if (text === this.last && !color) return;
    this.last = text;
    if (color) this.color = color;
    const pad = 12;
    const font = `${this.size}px ${HAND_FONT}`;
    let ctx = this.canvas.getContext('2d')!;
    ctx.font = font;
    const w = Math.ceil(ctx.measureText(text).width) + pad * 2;
    const h = this.size + pad * 2;
    this.canvas.width = w; this.canvas.height = h;
    ctx = this.canvas.getContext('2d')!;
    ctx.fillStyle = 'rgba(247,242,231,0.85)';
    ctx.fillRect(0, 0, w, h);
    ctx.font = font;
    ctx.fillStyle = this.color;
    ctx.textBaseline = 'middle';
    ctx.fillText(text, pad, h / 2 + 2);
    this.tex.needsUpdate = true;
    const scale = 0.055;
    this.sprite.scale.set(w * scale, h * scale, 1);
  }
}

/** 红笔叉号（过载标记） */
export function redCross(size = 3): THREE.Group {
  const g = new THREE.Group();
  const s = size / 2;
  g.add(sketchLine([new THREE.Vector3(-s, 0, -s), new THREE.Vector3(s, 0, s)], { color: COLORS.red, amp: 0.2, passes: 2, seed: 91, y: 0.2 }));
  g.add(sketchLine([new THREE.Vector3(-s, 0, s), new THREE.Vector3(s, 0, -s)], { color: COLORS.red, amp: 0.2, passes: 2, seed: 92, y: 0.2 }));
  return g;
}

/** 墨点（能量流粒子） */
export function inkDot(color = COLORS.ink, r = 0.55): THREE.Mesh {
  const geo = new THREE.CircleGeometry(r, 10);
  const mat = new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.9, depthWrite: false });
  const m = new THREE.Mesh(geo, mat);
  m.rotation.x = -Math.PI / 2;
  m.position.y = 0.22;
  return m;
}
