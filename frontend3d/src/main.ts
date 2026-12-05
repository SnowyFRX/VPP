// 装配：渲染器 / 世界 / 视角 / HUD / 按需渲染主循环 / 屏幕空间拾取 / 气泡跟随
import * as THREE from 'three';
import { COLORS, N_BUSES, VPP_BUSES } from './config';
import { BUS_POS, VPP_DISTRICT_POS } from './world/topology';
import { World } from './world/scene';
import { FocusRing } from './world/markers';
import { ViewManager } from './camera/controls';
import { Hud } from './ui/hud';
import { store } from './data/store';
import { loadLiveData } from './data/live';

const container = document.getElementById('scene')!;
// 嵌入判定：Streamlit 用同源 iframe 嵌进来（实测 frameElement 可访问、父文档同源）。
// 嵌入时可用宽度只有约 980px，且每次 Streamlit rerun 都会重建 iframe，
// 所以嵌入模式要跳过主菜单（否则每次进来都得先点一次「进入沙盘」）。
const EMBEDDED = (() => { try { return window.self !== window.top; } catch { return true; } })();
document.body.classList.toggle('embedded', EMBEDDED);
// 低配设备一次性判定（借鉴 anatomy：不做动态分辨率调节，vsync 量化会让降档后升不回来）
const lowPower = (navigator.hardwareConcurrency ?? 8) < 6 || window.matchMedia('(max-width: 780px)').matches;
const renderer = new THREE.WebGLRenderer({ antialias: !lowPower });
// 嵌入时把像素比上限压到 1.5：980×860 的画布在 2× 下是 337 万像素 + 520 次 draw call，
// 集显上填充率会成为拖拽掉帧的隐性来源；1.5× 观感差异很小。
renderer.setPixelRatio(Math.min(window.devicePixelRatio, lowPower || EMBEDDED ? 1.5 : 2));
renderer.setSize(container.clientWidth, container.clientHeight);
renderer.setClearColor(COLORS.paper);
container.appendChild(renderer.domElement);

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(55, container.clientWidth / container.clientHeight, 0.1, 800);

const world = new World();
scene.add(world.group);

const hoverRing = new FocusRing('#8a8f98', false);
const selectRing = new FocusRing('#c0392b', true);
scene.add(hoverRing.sprite, selectRing.sprite);

const views = new ViewManager(camera, renderer.domElement);
new Hud();

// 嵌入模式：直接进沙盘，不挡主菜单。独立部署仍保留菜单（那里有导入入口与说明）。
if (EMBEDDED) document.getElementById('menu')?.classList.add('hidden');
// 进来就能用空格：iframe 默认没有键盘焦点，点一下才拿到。加载完主动要一次焦点。
window.focus();
window.setTimeout(() => window.focus(), 300);

// ── 嵌入时把 iframe 高度贴合到父视口 ──
// theme.py 里的 CSS 兜底是按固定 chrome 高度估的（calc(100vh - 138px)），
// 但实际顶部占用会随字号、换行、Streamlit 版本变化——实测真实间隙是 166px，
// 估算值偏小导致底部仍有 28px 掉在折线外。同源可访问父文档，直接量真实间隙，
// 用带 !important 的内联高度压过样式表兜底值。
if (EMBEDDED) {
  const fe = window.frameElement as HTMLIFrameElement | null;
  if (fe) {
    const fit = (): void => {
      try {
        const main = window.parent.document.querySelector('[data-testid="stMain"]');
        if ((main && main.scrollTop > 0) || window.parent.scrollY > 0) return; // 用户已手动滚动，别动
        const top = fe.getBoundingClientRect().top;
        const avail = window.parent.innerHeight - top - 14;
        if (avail > 420) fe.style.setProperty('height', `${Math.floor(avail)}px`, 'important');
      } catch { /* 跨源或父文档不可达：保留 CSS 兜底 */ }
    };
    fit();
    window.addEventListener('load', fit);
    window.parent.addEventListener('resize', fit);
    // Streamlit rerun 会重建 iframe，也可能改写高度属性，晚点再量一次
    window.setTimeout(fit, 400);
    window.setTimeout(fit, 1200);
  }
}

// 嵌入仿真平台时自动加载真实结果（live_data.json）；独立部署无此文件则保持演示数据
void loadLiveData();

// ── 滚轮穿透拦截 ──
// 实测：在左面板上滚滚轮，外层 Streamlit 容器被从 0 带到 530px——
// 面板内容明明没得滚，整页却跳走，沙盘顶栏跟着滚出视野。
// 规则：可滚动的面板滚到头就不再往父页面传；其余位置（画布由 OrbitControls 处理缩放）一律不传。
document.addEventListener('wheel', (e) => {
  const t = e.target as HTMLElement | null;
  const sc = t?.closest<HTMLElement>('.panel, .modalCard');
  if (sc && sc.scrollHeight > sc.clientHeight + 1) {
    const atTop = sc.scrollTop <= 0 && e.deltaY < 0;
    const atBottom = sc.scrollTop + sc.clientHeight >= sc.scrollHeight - 1 && e.deltaY > 0;
    if (atTop || atBottom) e.preventDefault();
    return;
  }
  e.preventDefault();
}, { passive: false });

// ---------- 锚点 / 拾取 ----------
const busAnchor = (b: number): THREE.Vector3 => BUS_POS[b].clone().setY(1.2);
const vppAnchor = (id: number): THREE.Vector3 => VPP_DISTRICT_POS[VPP_BUSES[id - 1]].clone().setY(2.5);
const anchorOf = (p: { kind: 'bus' | 'vpp'; id: number }): THREE.Vector3 =>
  p.kind === 'bus' ? busAnchor(p.id) : vppAnchor(p.id);

const raycaster = new THREE.Raycaster();
const pointer = new THREE.Vector2();
const proj = new THREE.Vector3();
const BUS_PICK_PX = 26;   // 母线恒定像素拾取半径，缩放不变

/** 母线=屏幕空间投影拾取（便宜且缩放稳健）；VPP=保留面拾取（区域有意义） */
function screenPick(px: number, py: number): { kind: 'bus' | 'vpp'; id: number } | null {
  const w = container.clientWidth, h = container.clientHeight;
  let best: { kind: 'bus' | 'vpp'; id: number } | null = null;
  let bestD = BUS_PICK_PX;
  for (let b = 1; b <= N_BUSES; b++) {
    proj.copy(BUS_POS[b]).setY(1.2).project(camera);
    if (proj.z > 1) continue;
    const sx = (proj.x * 0.5 + 0.5) * w, sy = (-proj.y * 0.5 + 0.5) * h;
    const d = Math.hypot(sx - px, sy - py);
    if (d < bestD) { bestD = d; best = { kind: 'bus', id: b }; }
  }
  if (best) return best;
  pointer.set((px / w) * 2 - 1, -(py / h) * 2 + 1);
  raycaster.setFromCamera(pointer, camera);
  const hits = raycaster.intersectObjects(world.vppPickables.map((p) => p.mesh));
  if (hits.length > 0) {
    const f = world.vppPickables.find((p) => p.mesh === hits[0].object)!;
    return { kind: 'vpp', id: f.id };
  }
  return null;
}

let downPos: [number, number] | null = null;
let canvasRect = renderer.domElement.getBoundingClientRect();
// 悬停拾取挪进帧循环：原来每次 pointermove 都同步做 33 个母线投影 + 射线检测并强制重绘，
// 鼠标在空白处划过也会一直满帧渲染。现在只记坐标，每帧最多拾取一次，且命中目标变了才重绘。
let hoverPos: [number, number] | null = null;
let hoverKey = '';
renderer.domElement.addEventListener('pointerdown', (e) => { downPos = [e.clientX, e.clientY]; });
renderer.domElement.addEventListener('pointerup', (e) => {
  if (!downPos) return;
  const dx = e.clientX - downPos[0], dy = e.clientY - downPos[1];
  downPos = null;
  if (dx * dx + dy * dy > 25) return; // 拖拽不算点击
  store.setPicked(screenPick(e.clientX - canvasRect.left, e.clientY - canvasRect.top));
});
renderer.domElement.addEventListener('pointermove', (e) => {
  if (downPos) return;
  hoverPos = [e.clientX - canvasRect.left, e.clientY - canvasRect.top];
});
renderer.domElement.addEventListener('pointerleave', () => {
  hoverPos = null;
  if (hoverKey !== '') {
    hoverKey = '';
    renderer.domElement.style.cursor = '';
    hoverRing.setTarget(null, performance.now() / 1000);
    dirty = true;
  }
});
/** 每帧调用一次：只有悬停目标变化时才更新光标 / 聚焦环并重绘 */
function updateHover(): void {
  if (!hoverPos) return;
  const hit = screenPick(hoverPos[0], hoverPos[1]);
  hoverPos = null;
  const key = hit ? `${hit.kind}${hit.id}` : '';
  if (key === hoverKey) return;
  hoverKey = key;
  renderer.domElement.style.cursor = hit ? 'pointer' : '';
  hoverRing.setTarget(hit && hit.kind === 'bus' ? busAnchor(hit.id) : null, performance.now() / 1000);
  dirty = true;
}
// ---------- 气泡跟随 ----------
const infoPop = document.getElementById('infoPop')!;
function positionCallout(): void {
  const p = store.picked;
  if (!p || infoPop.classList.contains('hidden')) return;
  const w = container.clientWidth, h = container.clientHeight;
  proj.copy(anchorOf(p)).project(camera);
  const px = (proj.x * 0.5 + 0.5) * w, py = (-proj.y * 0.5 + 0.5) * h;
  const pw = infoPop.offsetWidth, ph = infoPop.offsetHeight;
  let x = px + 20;
  if (px > w * 0.6) x = px - pw - 20;   // 右半区翻转到左侧
  let y = py - ph / 2;
  x = THREE.MathUtils.clamp(x, 8, Math.max(8, w - pw - 8));
  y = THREE.MathUtils.clamp(y, 70, Math.max(70, h - ph - 90));
  infoPop.style.transform = `translate3d(${Math.round(x)}px, ${Math.round(y)}px, 0) rotate(-0.5deg)`;
}

// ---------- 聚焦 / 选中环 ----------
function applyIsolate(): void {
  world.setIsolate(store.isolate ? store.picked : null);
  busy(0.6);
}
function updateSelectRing(): void {
  selectRing.setTarget(store.picked ? anchorOf(store.picked) : null, performance.now() / 1000);
}

// ---------- 按需渲染 ----------
const clock = new THREE.Clock();
let dirty = true;
let busyUntil = 0;
// 关阻尼后 OrbitControls 会在 pointermove 内部直接 update() 消费掉相机变化，
// 主循环再调 update() 已返回 false，按需渲染会漏掉拖拽/缩放帧（画面冻住）。
// 监听 change 事件补 dirty：任何真实相机变化（内部或主循环触发）都重绘。
views.orbit.addEventListener('change', () => { dirty = true; });
const dbg = { cam: 0, play: 0, fade: 0, ambient: 0, hover: 0, select: 0 };
let isVisible = true;
let isPageVisible = !document.hidden;
function busy(seconds: number): void {
  busyUntil = Math.max(busyUntil, performance.now() + seconds * 1000);
  dirty = true;
}

store.on('step', () => { dirty = true; busy(0.5); });
store.on('data', () => { dirty = true; busy(0.8); });
store.on('state', () => { dirty = true; busy(0.5); applyIsolate(); });
store.on('pick', () => { dirty = true; busy(0.5); applyIsolate(); updateSelectRing(); });
store.on('carbonWindow', () => { dirty = true; busy(1); });

const io = new IntersectionObserver(([entry]) => {
  isVisible = entry.isIntersecting;
  if (isVisible) dirty = true;
}, { rootMargin: '120px' });
io.observe(renderer.domElement);
document.addEventListener('visibilitychange', () => {
  isPageVisible = !document.hidden;
  if (isPageVisible) { clock.getDelta(); dirty = true; }
});

function resize(): void {
  const w = container.clientWidth, h = container.clientHeight;
  if (w === 0 || h === 0) return;
  renderer.setSize(w, h);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  hoverRing.setPixelSize(40, h, camera.fov);
  selectRing.setPixelSize(46, h, camera.fov);
  canvasRect = renderer.domElement.getBoundingClientRect();
  dirty = true;
}
window.addEventListener('resize', resize);
// iframe 高度被父页面 CSS 改动时，iframe 内的 window resize 不一定及时触发，
// 用 ResizeObserver 盯住容器，尺寸一变就重排相机。
new ResizeObserver(() => resize()).observe(container);
resize();

function frame(): void {
  requestAnimationFrame(frame);
  if (!isVisible || !isPageVisible) return;
  const dt = Math.min(clock.getDelta(), 0.05);
  const t = performance.now() / 1000;
  const nowMs = performance.now();
  if (views.update(dt)) { dirty = true; dbg.cam++; }
  updateHover();
  if (store.playing) { store.tick(dt); dirty = true; dbg.play++; }
  if (!world.updateFades(dt)) { dirty = true; dbg.fade++; }
  const ambient = store.playing || nowMs < busyUntil;
  if (ambient) { world.update(dt, true); dirty = true; dbg.ambient++; }
  else if (dirty) { world.update(0, false); }
  if (!hoverRing.update(dt, t)) { dirty = true; dbg.hover++; }
  if (!selectRing.update(dt, t)) { dirty = true; dbg.select++; }
  if (!dirty) return;
  dirty = false;
  positionCallout();
  renderer.render(scene, camera);
}
busy(1.2);
requestAnimationFrame(frame);

// 无头验收/调试钩子：renderer.info.render.frame 为累计渲染次数（空闲停绘验证用）
(window as unknown as Record<string, unknown>).__doodle = { renderer, store, world, camera, BUS_POS, dbg, selectRing, hoverRing };