# 多 VPP 电碳两阶段竞价仿真平台

对应大创项目《计及网络约束的多虚拟电厂电碳两阶段竞价策略与仿真平台》的仿真模拟部分。

> **⚠️ 交接提示**：本文已于 2026-12-01 按 HANDOVER.md 同步；若两者冲突，以 HANDOVER.md 为准。
> **权威说明请先读 [HANDOVER.md](HANDOVER.md)**——那里有完整的环境、模型口径、踩过的坑与当前未完成项。
> 本文件保留作项目背景与申报书修订清单参考。
>
> **跑任何命令前先确认解释器**：必须用项目虚拟环境
> `.\.venv\Scripts\python.exe`，**不要用 PATH 里的 `python`**（那指向另一个项目的环境，缺依赖）。
> 接手第一件事：`.\.venv\Scripts\python.exe scripts/check_env.py`

## 快速开始

```bash
# 依赖（项目已带 .venv，通常无需重装；重建见 HANDOVER.md 1.2 节）
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 1. 生成算例数据
.\.venv\Scripts\python.exe scripts/make_data.py

# 2. 正确性测试（49 项）
.\.venv\Scripts\python.exe -m pytest tests -q

# 3. 与 pandapower 标准算例交叉验证（需 pandapower）
.\.venv\Scripts\python.exe scripts/verify_flow.py

# 4. 日前全流程（5 场景 × 3 方法）
.\.venv\Scripts\python.exe scripts/run_day_ahead.py

# 5. 出图
.\.venv\Scripts\python.exe scripts/make_figures.py
```

## 目录

```
.venv/        项目专用虚拟环境（一律用这里的 python.exe）
app/
  streamlit_app.py 六页界面 + 全部绘图函数
  theme.py        视觉主题与图表配色
  static/sandbox/ 3D 沙盘构建产物 + live_data.json（由 sync_sandbox.py 同步）
configs/      ieee33.yaml / vpps.yaml / carbon.yaml / scenario.yaml
data/         ieee33_bus.csv / ieee33_branch.csv（由 make_data.py 生成）
envs/
  ieee33.py       网架 + 前推回代交流潮流（支持 OLTC 根电压）
  distflow.py     线性化 DistFlow，电压统一用 V²（p.u.²）口径
  vpp.py          VPP 资源模型：式(1)(5)(6)(7)(8)
  carbon_market.py 碳市场撮合(15) + 阻尼价格反馈(16)
  market_env.py   日内 96 步 Gymnasium 环境（七类连续动作）
day_ahead/
  robust_bid.py   日前均值鲁棒申报（式10，SAA）
  clearing.py     上层出清 LP（式11）+ 节点电价 LMP 提取
evaluation/
  settle.py       电碳结算（式13/14），含防重复结算自检
  metrics.py      指标：越限、过载、CVaR、排放
policies/
  registry.py     策略注册表（组员插算法只加文件）
  builtin.py      rule / random / zero 内置策略
  masac.py        MASAC 占位（两个 TODO，待接入）
scripts/      生产、验收脚本（check_env / audit_* / sync_sandbox 等）；archive/ 为调参诊断证据
tests/        49 项 pytest（模型 + 图表 + 结算 + 导出回归）
figures/      fig1–fig8 设计图 + figR1–R3 结果图（PNG + SVG）
frontend3d/   3D 沙盘源码（Vite + TS + Three.js，嵌入平台⑤页，也可独立静态部署）
outputs/      日前结果 CSV / JSON
```

## 已验证的正确性（不是"应该对"，是跑过对过）

| 项目 | 结果 | 判定 |
|---|---|---|
| 基态交流潮流 | Vmin = 0.9131 p.u. @ bus18，网损 202.7 kW | 与 pandapower case33bw **逐位一致**（电压偏差 0.00000） |
| 支路与负荷参数 | 32 条支路 + 33 个节点 | 与标准算例偏差 0/32，负荷偏差 0.0000 kW |
| 线性化 DistFlow | 与 AC 潮流电压平方相对偏差 | 0.62%（<2% 门槛） |
| 矩阵法与递推法 | 两种实现互相校验 | 偏差 1.1e-16 |
| 上层出清 | 可行、松弛量 = 0 | LMP = 0.4929 元/kWh = 含碳边际成本 ✓ |
| 节点电价提取 | 平衡约束对偶 / (base_mva×1000) | 无阻塞时全网统一，重负荷场景出现价差 |
| VPP 功率平衡 | 含 DR 项 | 残差 < 1e-9 |
| 储能能量递推 | η_ch / η_dis 位置 | 残差 < 1e-9 |
| 结算防重复 | 三价相同时总现金流 = 按实际电量单次结算 | 通过 |
| 96 步环境 | 4 个 VPP × 96 步 | 0.4–1.0 s/回合（目标 2 s） |
| 单元测试 | 49 项 | 全通过 |
| 网络阻塞定价 | 负荷高峰日 t=9,18–20 连续阻塞，0.4929→0.5968，节点价差 0.1064，零松弛 | 见 HANDOVER 第 4.3 节 |

## 算例设计中的三处关键修正

写代码时发现的、会直接让结论作废的问题，配置里已改并注明：

**1. 装机容量与馈线负荷不匹配。** 申报书附录 B 的 23 MW 装机是 IEEE33 全馈线负荷（3.715 MW）的 6.2 倍。`vpps.yaml` 用 `scale: 0.25` 折算（新能源渗透率约 90%）。折算太小（如 0.1）会让线路与变压器约束永不绑定，"计及网络约束"这一研究点就空了。当前算例的阻塞主因是**主馈线容量**（`smax_scale=0.35`）与**变电站容量**（`pgrid_max_kw=4000`），而不是电压上限——各场景最低电压 0.9533，始终在 0.93 以上（详见 HANDOVER 第 4.3–4.4 节）。

**2. IEEE33 基态末端电压 0.9131 本身就低于 0.93 限值**（GB/T 12325 ±7%，旧的 0.95 已废弃）。不处理的话出清全程靠电压松弛，LMP 被惩罚项支配、失去经济含义。`ieee33.yaml` 设 `v_root: 1.04`（模拟变电站 OLTC 升压），末端抬到约 0.959 p.u.。

**3. 碳窗口索引换算。** 申报书伪代码写 `if t in {8,16,22}`，但 96 个 15 分钟步里那是凌晨 2:00/4:00/5:30。正确值是 `windows: [32, 64, 88]`，已写进配置并由 `test_carbon_windows_index` 守住。

## 申报书需要同步修改的地方

> 完整版（13 条，含代码证据与勾选状态）见 [申报书待同步清单.md](申报书待同步清单.md)。下面是摘要。

1. **式(1) 漏了需求响应项**。应为 `P_PV+P_WT+P_MT+P_dis+P_DR+P_buy = P_load+P_ch+P_sell+P_curt`，否则 DR 一动电量账就对不上（差额恰为 P_DR·Δt，见 `test_vpp_power_balance`）。
2. **式(3) 的 U 未定义口径**。线性化 DistFlow 严格形式是电压平方递推，本实现全程用 V²，限值 **0.8649 / 1.1449**（即 0.93² / 1.07²，对应 GB/T 12325 ±7%）。
3. **式(4) 的 `|P| ≤ S_max` 丢了无功**。代码里 P 与 Q 分别受限，收紧时会同时体现。
4. **2.12 出现"节点 18"**，但 VPP 接在 8/15/24/30，需统一。
5. **2.8 "每个 VPP 有独立演员" 与 "共享演员参数" 矛盾**，需选定一种（建议共享 + identity 编码）。
6. **式(12) 加权惩罚与"约束评论家"重复**，建议改 RCPO / PID-Lagrangian。
7. **基准电压 12.66 kV 而非 10 kV**（正文多处写 10 kV）。
8. **附录 B 装机容量需按折算后数值重写**。

## 尚未完成（交给队友 / 后续）

| 模块 | 状态 | 说明 |
|---|---|---|
| 日前均值鲁棒申报 | ✅ 已完成（SAA 版） | 对偶化版本可后补 |
| 上层 LP 出清 + LMP | ✅ 已完成 | — |
| 碳市场撮合 + 价格反馈 | ✅ 已完成 | — |
| 96 步 Gym 环境 | ✅ 已完成 | 接口按 2.13 字段表 |
| 结算 + 指标 | ✅ 已完成 | — |
| 基线 | ⚠️ 3 条（确定性 / 传统鲁棒 / 均值鲁棒） | 缺"无对抗""无碳耦合""无网络约束"三条 |
| Streamlit 六页平台 | ✅ 已完成 | 首页 + 四个功能页 + ⑤ 3D沙盘均连通后端，`audit_ui.py` 45 项通过 |
| MASAC 训练 | ❌ 未做 | **属自动化同学**：env 已就绪，`envs/market_env.py` |
| 自然智能体（对抗训练） | ❌ 未做 | 同上 |
| 69/123 节点扩展 | ❌ 未做 | 接口已留（网架类可替换），实际不实现 |
| 8 张图 | ✅ 11 张已完成 | fig1–fig8 设计图 + figR1–R3 结果图，PNG/SVG 双份 |
| 网络阻塞定价 | ✅ 已完成 | 变压器容量 + 可中断负荷（IL）分段报价，详见 HANDOVER 4.3 |

## 平台（六页）

```bash
cd D:\DSHSYBA\vpp_sim
.\.venv\Scripts\python.exe -m streamlit run app/streamlit_app.py
```

| 页面 | 已连通的后端 | 验证结果 |
|---|---|---|
| 🏠 首页 | 「► 一键演示」：场景 → 日前 24 时段出清 → 96 步日内 → 指标与出图 | 约 1–3 秒跑完全流程 |
| ① 数据导入 | 网架参数、VPP 参数、碳参数、基态潮流 | 33 节点 / 32 支路 / 4 VPP，5 项校验全通过 |
| ② 日前调度 | 均值鲁棒申报 + 24 时段**LP** 出清 + LMP | 出清成功、零松弛；正常日 0.4929 同价（碳价波动日上限 0.4973 略高于正常日 0.4949），负荷高峰日阻塞抬升至 0.5968，可导出 CSV |
| ③ 日内滚动 | 96 步环境（随机 / 规则策略） | 48 步 <1 s，展示电压、碳价、利润轨迹 |
| ④ 结果分析 | 汇总 outputs/ 全部结果 + CVaR 口径 | 多方法对比、导出汇总表 |
| ⑤ 3D沙盘 | 嵌入 frontend3d 手绘风沙盘，仿真结果自动同步（live_data.json） | 无头浏览器实测：自动导入徽标变绿、96 步回放正常、零 JS 错误 |

⑤ 页数据链路：`run_pipeline` 结果 → `build_live_bundle()`（与附录 D 导出包同源）→ `app/static/sandbox/live_data.json` → 沙盘严格导入器。修改 frontend3d 源码后重建同步：`.\.venv\Scripts\python.exe scripts/sync_sandbox.py --build`（需 node/npm）。

`.\.venv\Scripts\python.exe scripts/audit_ui.py` 用 Streamlit 官方 AppTest 逐个点击六页控件（45 项）；`scripts/test_app.py` 是轻量版逐页冒烟检查（切页 + 点按钮 + 抓异常）。

## 环境接口（交给算法同学）

```python
from envs.market_env import MarketEnv, ACTION_NAMES

env = MarketEnv(scenario='normal', seed=0)
obs, _ = env.reset(seed=0)                # obs: (4, 14)；reset 会重建碳市场
actions = {i: env.action_space.sample() for i in range(4)}   # 或 (4, 7) 数组
obs, reward, terminated, truncated, info = env.step(actions)

# ACTION_NAMES = ['p_bid','bid_inter','bid_slope','ess','dr','q_support','carbon']
# info 字段与申报书 2.13 的 JSON 字段表一致：
#   time, vppid, nodeid, Pnet_MW, lambdaDA, lambdaID, carbon_price,
#   Chold, SOC, emission, Vmin, Vmax, violationflag, relax_v,
#   carbon_shortfall_total, carbon_penalty, carbon_cash,
#   reward_electricity, profit_total
```
