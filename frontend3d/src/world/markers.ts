// 聚焦/悬停标记：恒定屏幕尺寸的手绘圆环 Sprite。
// 借鉴 anatomy 的 HotspotLayer：sizeAttenuation:false + 按 fov/视口高度换算像素尺寸，
// 缩放时标记不缩成芝麻；选中环脉冲数秒后自动停歇，配合按需渲染让画面真正静下来。
import * as THREE from 'three';

const PULSE_SECONDS = 4.5;

function ringTexture(hex: string): THREE.CanvasTexture {
  const size = 128;
  const c = document.createElement('canvas');
  c.width = c.height = size;
  const ctx = c.getContext('2d')!;
  const cx = size / 2;
  ctx.strokeStyle = hex;
  ctx.lineCap = 'round';
  // 双重描边模拟圆珠笔重复勾勒
  for (let pass = 0; pass < 2; pass++) {
    ctx.lineWidth = pass === 0 ? 5 : 2.5;
    ctx.globalAlpha = pass === 0 ? 0.95 : 0.4;
    ctx.beginPath();
    const r = size * 0.40 + pass * 2;
    for (let i = 0; i <= 40; i++) {
      const a = (i / 40) * Math.PI * 2;
      const rr = r * (1 + Math.sin(i * 3.1 + pass) * 0.02);
      const x = cx + Math.cos(a) * rr, y = cx + Math.sin(a) * rr;
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    }
    ctx.stroke();
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

export class FocusRing {
  readonly sprite: THREE.Sprite;
  private target = new THREE.Vector3();
  private cur = new THREE.Vector3();
  private hasTarget = false;
  private opacity = 0;
  private targetOpacity = 0;
  private selectedAt = -PULSE_SECONDS;
  private pixelScale = 0.02;
  private readonly pulse: boolean;

  constructor(hex: string, pulse: boolean) {
    this.pulse = pulse;
    this.sprite = new THREE.Sprite(new THREE.SpriteMaterial({
      map: ringTexture(hex), transparent: true, opacity: 0,
      depthTest: false, depthWrite: false, sizeAttenuation: false, toneMapped: false,
    }));
    this.sprite.renderOrder = 12;
    this.sprite.visible = false;
  }

  /** 设定跟踪目标（世界坐标）；null 表示淡出隐藏 */
  setTarget(v: THREE.Vector3 | null, time: number): void {
    if (!v) { this.targetOpacity = 0; this.hasTarget = false; return; }
    if (!this.hasTarget || this.target.distanceToSquared(v) > 1e-6) this.selectedAt = time;
    this.target.copy(v);
    if (!this.hasTarget) this.cur.copy(v);
    this.hasTarget = true;
    this.targetOpacity = 1;
  }

  setPixelSize(pixels: number, viewportHeight: number, fovDegrees: number): void {
    const fov = THREE.MathUtils.degToRad(fovDegrees);
    this.pixelScale = 2 * (pixels / Math.max(viewportHeight, 1)) * Math.tan(fov / 2);
  }

  /** 缓动位置/透明度并动画脉冲；返回是否已收敛 */
  update(dt: number, time: number): boolean {
    const ease = 1 - Math.exp(-dt * 12);
    let settled = true;
    if (Math.abs(this.targetOpacity - this.opacity) > 0.002) settled = false;
    this.opacity += (this.targetOpacity - this.opacity) * ease;
    if (this.hasTarget) {
      if (this.cur.distanceToSquared(this.target) > 1e-4) settled = false;
      this.cur.lerp(this.target, ease);
    }
    this.sprite.position.copy(this.cur);
    this.sprite.visible = this.opacity > 0.01;
    const mat = this.sprite.material as THREE.SpriteMaterial;
    mat.opacity = this.opacity;
    let scale = this.pixelScale;
    if (this.pulse && this.opacity > 0.01) {
      const beating = time - this.selectedAt < PULSE_SECONDS;
      if (beating) {
        const beat = (time * 0.75) % 1;
        scale = this.pixelScale * (1.15 + beat * 1.5);
        mat.opacity = this.opacity * (1 - beat * 0.6);
        settled = false;
      } else {
        scale = this.pixelScale * 1.6;
        mat.opacity = this.opacity * 0.5;
      }
    }
    this.sprite.scale.setScalar(scale);
    return settled;
  }

  dispose(): void {
    (this.sprite.material as THREE.SpriteMaterial).map?.dispose();
    this.sprite.material.dispose();
  }
}