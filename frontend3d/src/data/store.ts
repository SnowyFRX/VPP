// 全局状态与事件：数据、回放步、播放状态、着色模式、消融模式、视角
import type { Dataset } from './types';
import { buildDemoDataset } from './demo';
import { N_STEPS } from '../config';

export type ColorMode = 'voltage' | 'lmp';
export type AblationMode = 'full' | 'no_network';

type Event = 'step' | 'data' | 'state' | 'carbonWindow' | 'pick';

class Store {
  data: Dataset = buildDemoDataset();
  step = 0;
  playing = false;
  speed = 4;                 // 步/秒
  colorMode: ColorMode = 'voltage';
  ablationMode: AblationMode = 'full';
  picked: { kind: 'bus' | 'vpp'; id: number } | null = null;
  isolate = false;          // 聚焦模式：淡出与选中对象无关的网架/分区

  private listeners: Map<Event, Set<(payload?: unknown) => void>> = new Map();
  private acc = 0;

  on(ev: Event, fn: (payload?: unknown) => void): void {
    if (!this.listeners.has(ev)) this.listeners.set(ev, new Set());
    this.listeners.get(ev)!.add(fn);
  }

  emit(ev: Event, payload?: unknown): void {
    this.listeners.get(ev)?.forEach((fn) => fn(payload));
  }

  setStep(s: number, fromTick = false): void {
    const prev = this.step;
    this.step = Math.max(0, Math.min(N_STEPS - 1, Math.round(s)));
    if (this.step !== prev || !fromTick) {
      // 播放中跨过碳窗口 → 触发弹窗
      if (fromTick && this.step !== prev) {
        for (const w of [32, 64, 88]) {
          if (prev < w && this.step >= w) this.emit('carbonWindow', w);
        }
      }
      this.emit('step');
    }
  }

  tick(dt: number): void {
    if (!this.playing) return;
    this.acc += dt * this.speed;
    if (this.acc >= 1) {
      const adv = Math.floor(this.acc);
      this.acc -= adv;
      let next = this.step + adv;
      if (next >= N_STEPS) { next = N_STEPS - 1; this.playing = false; this.emit('state'); }
      this.setStep(next, true);
    }
  }

  togglePlay(): void {
    if (!this.playing && this.step >= N_STEPS - 1) this.setStep(0);
    this.playing = !this.playing;
    this.emit('state');
  }

  setData(d: Dataset): void {
    this.data = d;
    this.emit('data');
    this.emit('step');
  }

  setColorMode(m: ColorMode): void { this.colorMode = m; this.emit('state'); this.emit('step'); }
  setAblationMode(m: AblationMode): void { this.ablationMode = m; this.emit('state'); this.emit('step'); }
  setPicked(p: { kind: 'bus' | 'vpp'; id: number } | null): void { this.picked = p; this.emit('pick'); }
  setIsolate(b: boolean): void { this.isolate = b; this.emit('state'); }
}

export const store = new Store();
