// 视角管理：上帝沙盘（OrbitControls）。
// 第一人称漫游已移除：Streamlit iframe 嵌入不支持 pointer lock，漫游会报错；仅保留沙盘视角。
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';

export class ViewManager {
  orbit: OrbitControls;

  constructor(camera: THREE.PerspectiveCamera, dom: HTMLElement) {
    this.orbit = new OrbitControls(camera, dom);
    this.orbit.target.set(-12, 0, 2);
    camera.position.set(0, 118, 128);
    // 阻尼关掉：原来 dampingFactor=0.08，相机始终慢指针一拍，松手后还会继续漂一段，
    // 嵌入小窗口里这种拖尾被放大成"操作不跟手"。1:1 跟手优先于顺滑感。
    this.orbit.enableDamping = false;
    this.orbit.rotateSpeed = 1.15;
    this.orbit.zoomSpeed = 1.25;
    this.orbit.panSpeed = 1.0;
    // 滚轮朝指针所指位置缩放，而不是朝画面中心
    this.orbit.zoomToCursor = true;
    this.orbit.maxPolarAngle = Math.PI * 0.49;
    this.orbit.minDistance = 18;
    this.orbit.maxDistance = 320;
    this.orbit.update();
  }

  /** 返回相机本帧是否发生变化（按需渲染用） */
  update(_dt: number): boolean {
    return this.orbit.update();
  }
}
