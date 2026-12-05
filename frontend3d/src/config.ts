// 全局配置：手绘风配色与物理常量（口径与 vpp_sim 数据字典一致）
export const COLORS = {
  paper: 0xf7f2e7,        // 米白纸张
  paperDark: 0xefe8d8,
  rule: '#c9d8ef',        // 淡蓝横线
  margin: '#e8a0a0',      // 笔记本红色页边线
  ink: 0x2b4a9b,          // 蓝色圆珠笔
  inkCss: '#2b4a9b',
  inkLight: 0x6b83c4,
  red: 0xc0392b,          // 红笔（仅告警/碳/阻塞）
  redCss: '#c0392b',
  green: 0x2e7d4f,        // 少量绿笔（新能源）
  greenCss: '#2e7d4f',
  pencil: 0x8a8f98,       // 铅笔灰（辅助）
  pencilCss: '#8a8f98',
};

export const V_LIMITS = { min: 0.93, max: 1.07, root: 1.04 }; // p.u. GB/T 12325 ±7%
export const CARBON_WINDOW_STEPS = [32, 64, 88];              // 8:00 / 16:00 / 22:00
export const N_STEPS = 96;
export const N_HOURS = 24;
export const N_BUSES = 33;
export const VPP_BUSES = [8, 15, 24, 30];                     // 1-indexed，与数据字典一致

export const HAND_FONT = '"Kaiti SC","KaiTi","STKaiti","Segoe Print","Comic Sans MS","Xiaolai",cursive';

// 小字号数字/表格用：楷体在 11–12px 下笔画糊在一起，读数很吃力。
// 手写感留给标题和按钮，数值一律走等宽感更强的无衬线，保证逐格对账时看得清。
export const NUM_FONT = '"SF Mono","Cascadia Mono","Consolas","DejaVu Sans Mono","Menlo",monospace';
// 面板正文用：中文小字同样避开楷体
export const BODY_FONT = '"PingFang SC","Microsoft YaHei","Noto Sans CJK SC","Segoe UI",sans-serif';
