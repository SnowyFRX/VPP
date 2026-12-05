# 交接文档 · 多 VPP 电碳两阶段竞价仿真平台

> 面向接手的 AI（Gemini）与人类维护者。
> 交接时间：2026-12-01
> 本文件是**唯一权威说明**。`README.md` 与 `组员接入说明.md` 已于 2026-12-01 同步；若有冲突，以本文为准。

---

## 0. 三十秒速览

- **这是什么**：大创项目《计及网络约束的多虚拟电厂电碳两阶段竞价策略与仿真平台》的仿真部分。Python + Streamlit，无数据库、无登录。2026-12-04 起合并了 `frontend3d/` 手绘风 3D 沙盘，作为平台第 ⑤ 页嵌入（见 3.4 节）。
- **规模**：生产代码约 **7100 行** Python（核心模型、界面、脚本、测试），另有 `frontend3d/` 3D 沙盘与归档诊断脚本 1564 行（`scripts/archive/`）。
- **现在能不能跑**：能。57 项单元测试 + 139 项后端 + 33 项语义 + 48 项界面检查全绿。
- **跑起来**：
  ```bash
  cd D:\DSHSYBA\vpp_sim
  .\.venv\Scripts\python.exe -m streamlit run app/streamlit_app.py
  ```
  （**不要用 PATH 里的 `python`**，详见第 1.1 节）
- **最重要的一件事**：这个项目踩过的最大的坑是「**用假信号撑网络约束**」。第 6 节详述，动手前必读。

---

## 1. 环境

### 1.1 ★ 用哪个 Python（最容易踩的一步）

**必须用项目自己的虚拟环境，不要用 PATH 里的 `python`。**

| 解释器 | 能不能用 | 说明 |
|---|---|---|
| `D:\DSHSYBA\vpp_sim\.venv\Scripts\python.exe` | ✅ **用这个** | 本项目专用，依赖齐全 |
| `D:\DSHSYBA\Python312\python.exe` | ❌ 不要用 | 那是**另一个项目**的环境（PyQt5/onnxruntime/opencv 那套），没有 scipy/pandas/matplotlib/streamlit/pytest |
| `python` / `python3`（PATH） | ❌ 不要用 | 当前指向上面那个 Python312，会直接报 `No module named 'scipy'` |
| `C:\Users\黄尊鹏\.dsh\dsh-runtimes\...\python.exe` | ⚠️ 仅历史参考 | 开发时用过，但属于某工具的私有运行时，**不作为交接依赖** |

所有命令都应显式写出解释器，避免歧义：

```bash
cd D:\DSHSYBA\vpp_sim
.\.venv\Scripts\python.exe -m pytest tests -q
```

### 1.2 从零搭建（换了机器 / venv 丢失时）

```bash
cd D:\DSHSYBA\vpp_sim

# 1) 用系统里任意一个干净的 CPython 3.12 建 venv（Python312 可以当母体，
#    只会复制解释器骨架，不会污染那个环境）
D:\DSHSYBA\Python312\python.exe -m venv .venv

# 2) 装依赖（国内建议加清华镜像）
.\.venv\Scripts\python.exe -m pip install -U pip -i https://pypi.tuna.tsinghua.edu.cn/simple
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

`requirements.txt` 已放在项目根目录，包含必需项与可选项的注释说明。

### 1.3 实测版本（Windows 11，项目 `.venv` 当前使用）

| 包 | 版本 | 必需 |
|---|---|---|
| python | 3.12.10 | — |
| numpy | 2.5.5 | 是 |
| scipy | 1.18.1 | 是（出清用 `linprog` HiGHS） |
| pandas | 3.1.2 | 是 |
| matplotlib | 3.11.2 | 是 |
| streamlit | 1.67.0 | 是 |
| pyyaml | 6.0.4 | 是 |
| pytest | 9.2.0 | 是（跑验收） |
| gymnasium | 未装 | 否（缺失时环境自动降级，不会崩） |
| pandapower | 未装 | 否（仅 `scripts/verify_flow.py` 交叉验证用） |
| **torch** | **未装** | MASAC 训练需要，当前未接入 |

已在 `.venv` 内完整跑通 **43 / 139 / 32 / 40** 四组验收，五场景阻塞结论与开发机一致。

> 开发时另用过一组：python 3.12.14 / numpy 2.3.5 / pandas 2.3.3，同样全绿。
> pandas 3.x 与 2.x 是跨大版本，两组都验证过，可放心用 3.x。

### 1.4 Windows 控制台中文乱码

脚本输出中文时若出现乱码，是因为控制台编码是 GBK。加环境变量即可：

```bash
set PYTHONIOENCODING=utf-8
```

PowerShell：
```powershell
$env:PYTHONIOENCODING="utf-8"
```

**这只影响显示，不影响判定结果**——`通过 139 项 / 无失败项` 即使显示为乱码，退出码仍是 0。

---

## 2. 目录与职责

```
vpp_sim/
├── .venv/                 ★ 项目专用虚拟环境（用这里的 python.exe）
├── requirements.txt       依赖清单（含实测版本与镜像说明）
├── HANDOVER.md            本文件
├── app/
│   ├── streamlit_app.py   六页界面 + 全部绘图函数（改界面只动这里）
│   ├── theme.py           视觉主题（暖奶油底），图表配色常量在这里
│   └── static/sandbox/    3D 沙盘构建产物 + live_data.json（sync_sandbox.py 生成）
├── frontend3d/            3D 手绘沙盘（Vite+TS+Three.js，纯展示层，与 Streamlit 独立）
│   ├── src/               源码；data/importer.ts 为严格导入器，data/demo.ts 为真实锚点演示数据
│   ├── dist/              已构建静态成品（须经 http 服务器访问，不能双击打开）
│   ├── 使用说明.md / 设计文档.md
│   └── _raw/              原始交付包存档（两个 zip）
├── envs/
│   ├── ieee33.py          网架 + 前推回代交流潮流（AC，用于校验）
│   ├── distflow.py        线性化 DistFlow，电压统一用 V² 口径；VMIN/VMAX 常量在此
│   ├── vpp.py             VPP 内部资源：式(1)(5)(6)(7)(8)
│   ├── carbon_market.py   碳市场撮合 + 阻尼价格反馈
│   ├── market_env.py      日内 96 步 Gymnasium 环境（七类连续动作）
│   └── config.py          YAML 加载 + 输出路径
├── day_ahead/
│   ├── robust_bid.py      日前均值鲁棒申报（SAA）
│   └── clearing.py        ★ 上层出清 LP + LMP 提取（最关键的模型文件）
├── evaluation/
│   ├── settle.py          电碳结算（含防重复结算自检）
│   └── metrics.py         越限、过载、CVaR、排放
├── policies/
│   ├── registry.py        策略注册表（组员插算法只加文件）
│   ├── builtin.py         rule / random / zero 内置策略
│   └── masac.py           ★ 未完成的 MASAC 占位（两个 TODO）
├── configs/               四个 YAML，全部参数集中在此
├── data/                  IEEE33 节点表与支路表（CSV）
├── scripts/               验收与生产脚本；archive/ 为临时诊断（见第 5 节）
├── tests/                 49 项 pytest
├── figures/               11 张静态图（PNG + SVG）
├── frontend3d/            3D 沙盘源码（Vite + TS + Three.js，见 3.4 节）
└── outputs/               运行产物 CSV / JSON
```

---

## 3. 怎么跑

### 3.1 平台（主要入口）

```bash
cd D:\DSHSYBA\vpp_sim
.\.venv\Scripts\python.exe -m streamlit run app/streamlit_app.py
# 默认 http://127.0.0.1:8501
```

六页：`🏠 首页` / `① 数据导入` / `② 日前调度` / `③ 日内滚动` / `④ 结果分析` / `⑤ 3D沙盘`（沙盘见 3.4 节）。
首页点左侧「► 一键演示」跑完整流程（场景 → 日前 24 时段出清 → 96 步日内 → 指标并出图），约 1–3 秒。

### 3.2 命令行

```bash
.\.venv\Scripts\python.exe scripts/run_day_ahead.py      # 五场景 × 三方法，写 outputs/
.\.venv\Scripts\python.exe scripts/compare_methods.py    # 方法对比 + 10 日蒙特卡洛
.\.venv\Scripts\python.exe scripts/make_figures.py       # 静态结果图 figR1–R3
.\.venv\Scripts\python.exe scripts/make_figures_extra.py # 设计图 fig3–fig8（PNG + SVG）
```

### 3.3 验收（改动后必须全跑）

环境与基线一键自检（推荐先跑这个）：

```bash
.\.venv\Scripts\python.exe scripts/check_env.py
```

逐项跑（需要看细节时）：

```bash
.\.venv\Scripts\python.exe -m pytest tests -q        # 49 项：模型 + 图表 + 结算 + 导出回归
.\.venv\Scripts\python.exe scripts/audit_all.py      # 139 项：数据/潮流/出清/环境/结算
.\.venv\Scripts\python.exe scripts/audit_semantic.py # 32 项：经济语义是否说得通
.\.venv\Scripts\python.exe scripts/audit_ui.py       # 45 项：六页控件逐个点
```

**当前基线：49 / 139 / 32 / 45，全部 "无失败项"。任何一项变红都代表改坏了东西，不要跳过。**

### 3.4 3D 沙盘（⑤ 页，2026-12-04 合并）

`frontend3d/` 是 Vite + TypeScript + Three.js 的**纯展示层**（笔记本手绘风），不重写仿真内核。合并方式：

- **嵌入**：构建产物同步到 `app/static/sandbox/`，Streamlit 开启 `enableStaticServing`（`.streamlit/config.toml`），⑤ 页用 iframe 加载 `/app/static/sandbox/index.html`。
- **数据自动同步**：⑤ 页把 `run_pipeline` 结果经 `evaluation/export_bundle.py` 的 `build_live_bundle()`（与附录 D ZIP 共用 `_build_core_files`，口径同源）写成 `app/static/sandbox/live_data.json`，附带 outputs/ 的消融 / 蒙特卡洛 / 敏感性 / 日前结果 CSV。沙盘启动时 `src/data/live.ts` fetch 该文件，走与手动导入**完全相同的严格导入器**（BOM / 中文列名 / v2 开方），徽标变绿；文件不存在则回退演示数据。
- **缓存策略**：iframe URL 带内容哈希版本号，数据不变不重载，避免无关 rerun 重置沙盘画面。
- **改前端后重建同步**（需 node/npm）：

```bash
.\.venv\Scripts\python.exe scripts/sync_sandbox.py --build
```

- 沙盘仍可独立部署：`frontend3d/dist/` 是纯静态网页（vite `base:'./'`），无 live_data.json 时为演示数据（关键数值锚定真实结果）。
- 已验证：tsc + vite build 通过；无头浏览器实测嵌入页渲染、自动导入徽标变绿、96 步回放前进、零 JS 错误。
- **借鉴 anatomy（2026-12-04）**：参考 github.com/thebuggeddev/anatomy 的 three.js 工程手法落地四项——按需渲染（dirty+busyUntil，暂停/出视口/隐藏标签页停绘）、母线屏幕空间拾取+恒定屏幕尺寸聚焦环、信息卡跟随选中对象、isolate 聚焦（只保留供电路径其余淡出）。详见 `frontend3d/设计文档.md` 借鉴记录；无头 9 项验收全过。

---

## 4. 核心模型口径（改动前必须理解）

### 4.1 电压

- 交流潮流在 `envs/ieee33.py`（前推回代），**已与 `pandapower.networks.case33bw()` 逐位对齐**：v_root=1.0 时 Vmin=0.9131 @ bus18、网损 202.7 kW，偏差 0.00000 p.u.。这条不能改，是项目的正确性基石。
- 出清与优化用线性化 DistFlow，**电压一律用平方 V²（p.u.²）**，递推式 `v2_t = v2_f - 2(r·P + x·Q)`。
- 限值按 GB/T 12325 ±7%：`VMIN=0.93`、`VMAX=1.07`；对应 `V2MIN=0.8649`、`V2MAX=1.1449`。**旧的 0.95/1.05 与 0.9025/1.1025 已废弃**，若在别处看到属漏改。
- `v_root: 1.04` 模拟变电站 OLTC 升压。IEEE33 原始算例在 1.0 下末端 0.9131 本身就低于 0.93，不抬根电压出清会全程依赖松弛、LMP 失去经济含义。

### 4.2 出清与 LMP（`day_ahead/clearing.py`）

单时段 LP，变量：

```
[Pnet(n_vpp), Pgrid, Qgrid, Pbr(n_br), Qbr(n_br), v2(n_bus), sV(n_bus), sL(n_br), IL(n_iln×n_seg)]
```

- 约束：有功/无功 KCL、电压递推、根节点电压、电压限值（带 sV 松弛）、支路容量（带 sL 松弛）。
- **LMP = 有功平衡等式约束的对偶变量 / (base_mva × 1000)**。
- 单位：对偶是 元/(p.u.)，1 p.u. = base_mva×1000 kW，故 元/kW = 元/kWh。

### 4.3 网络阻塞定价（本项目的核心机制，务必理解）

**为什么需要它**：如果只给约束加"软松弛 + 大惩罚"，模型只有两种状态——约束不绑定时全网死平（现为含碳基准 0.4929）；一绑定价格立刻被惩罚项打成 1.13 甚至 75–379 元/kWh 的假值。**干净的阻塞电价不会自己出现**，必须引入真实的可切换边际手段。

**当前实现**（`configs/ieee33.yaml`）：

| 参数 | 值 | 含义 |
|---|---|---|
| `pgrid_max_kw` | 4000 | 变电站变压器容量，上级电网注入上限 |
| `smax_scale` | 0.35 | 馈线降容系数，主馈线可用 3500 kVA（模拟重载/N-1） |
| `il_segments` | `[300kW@0.60, 400kW@0.95, 500kW@1.35]` | 可中断负荷分段报价（必须递增） |

**价格形成**：
- 不阻塞 → 边际是**含碳**边际成本 λ = c_grid + η_grid·p_C/1000 = 0.4929（碳价 80 元/t），全网同价。
- 阻塞 → 主馈线/变压器到顶，必须削减负荷（IL），**IL 的边际报价就成为该时段节点电价**，随削减量在 0.60 / 0.95 / 1.35 之间切换，形成连续爬升。

**LMP 保护逻辑**（非常重要，勿删）：
1. 若电压/线路均未绑定且无松弛 → 强制 `lmp = c_grid`，避免求解器退化对偶画出一根针。
2. 若松弛量 > 1e-5 → 对偶含惩罚项、经济含义失效，用 IL 实际起的档位报价重建价格。

### 4.4 当前五场景实测结论（seed=42，rule 策略）

| 场景 | 阻塞时段 | 平均 LMP（含碳） | 最大节点价差 | 松弛 | 最低电压 |
|---|---|---|---:|---:|---:|
| 正常日 | 无 | 0.4929–0.4949 | 0.0000 | 0 | 0.9603 |
| 光伏大发日 | 无 | 0.4929–0.4949 | 0.0000 | 0 | 0.9623 |
| **负荷高峰日** | **t=9, 18, 19, 20** | **0.4929→0.5968** | **0.1064** | 0 | 0.9533 |
| 碳价波动日 | 无 | **0.4929–0.4973** | 0.0000 | 0 | 0.9603 |
| **极端偏差日** | **t=18, 19, 20** | **0.4929→0.5968** | **0.1049** | 0 | 0.9556 |

> 注 1：`0.5968` 是"0.60 档位部分启用 + 边际混合"的对偶结果，不是 0.60 整。属分段报价正常表现，不要"修"成 0.60。
> 注 2：基准 0.4929 是**含碳**边际成本，不是 0.45（见 4.7）。
> 注 3：碳价波动日上限 0.4973 **高于**正常日 0.4949——碳价确实传导进了电价（改造前两者完全相同）。

### 4.5 碳市场（`envs/carbon_market.py`）

- 只在 **8:00 / 16:00 / 22:00** 撮合，96 步 0 起索引即 **`windows: [32, 64, 88]`**。申报书伪代码写的 `{8,16,22}` 若直接当步索引用会在凌晨撮合，这是已修正的坑。
- 撮合规则：内部供给优先成交，**外部供给与历史库存只补足内部成交后的缺口**；内部未成交配额留在 VPP 持仓，**不得再计入市场库存**（否则下一窗口重复出售）。
- 现金流：买入正、卖出负，即 `cash = price × (buy − sell)`，计入净利润与训练奖励。
- 日末排放超过持仓的部分按 `short_penalty=300 元/t` 结算，计入 `_carbon_penalty`。

### 4.6 日内环境（`envs/market_env.py`）

```python
from envs.market_env import MarketEnv, ACTION_NAMES
env = MarketEnv(scenario='normal', seed=0)
obs, _ = env.reset(seed=0)                    # obs: (4, 14)
obs, rew, term, trunc, info = env.step(actions)  # actions: (4, 7)
```

- `ACTION_NAMES = ['p_bid','bid_inter','bid_slope','ess','dr','q_support','carbon']`，动作裁剪到 [-1,1]。
- `reset()` **会重建碳市场**（价格/库存/历史清零），不再跨回合泄漏。
- `info` 字段（与申报书 2.13 对齐）：`time, vppid, nodeid, Pnet_MW, lambdaDA, lambdaID, carbon_price, Chold, SOC, emission, Vmin, Vmax, violationflag, relax_v, carbon_shortfall_total, carbon_penalty, carbon_cash, reward_electricity, profit_total`。
- 奖励 = 本地净收益 − 电压/线路越限惩罚 − 碳现金流 − 日末碳缺额惩罚 − DR 成本（单位 千元）。

### 4.7 ★ 碳成本传导（2026-12-04 新增，改动影响全局）

**改动前的问题**：碳价只进结算（碳市场现金流、缺额惩罚），**完全不影响报价与电价**。
后果是「碳价波动日」与「正常日」的 LMP 一模一样——项目标题是"电碳两阶段竞价"，
但碳价对电价零影响，答辩最容易被戳穿的一点。

**现做法**：把碳成本计入边际成本，见 `envs/carbon_market.py`：

```python
def carbon_adjusted_price(c_grid, eta_grid, carbon_price):
    """含碳边际成本（元/kWh）= 购电基准 + 碳成本"""
    return c_grid + eta_grid * carbon_price / 1000.0
```

单位推导：`eta_grid` 是 tCO₂/MWh，`carbon_price` 是 元/t，
相乘得 元/MWh，`/1000` 得 元/kWh。

**关键设计（易错）**：**上级电网购电本身也带隐含排放**，所以 `c_grid` 也要加碳成本，
不能只给 VPP 报价加。否则会出现「VPP 报价含碳、电网报价不含碳」的模型不一致，
`clearing.py` 里"无网络绑定时 LMP = cfg['c_grid']"的保护还会把含碳价又压回 0.45。

实现方式：出清前把 `cfg['c_grid']` 覆盖为含碳值，同时用它作 `bid_price`：

```python
cfg_t = dict(cfg_net)
cfg_t['c_grid'] = carbon_adjusted_price(cfg_net['c_grid'], eta_grid, carbon.price)
lam = cfg_t['c_grid']
r = clear_market(net, nodes, np.full(nA, lam), lb, ub, pl, ql, cfg_t)
```

**已统一的调用点**（改一处必须全改，否则口径分裂）：
`scripts/run_day_ahead.py`、`app/streamlit_app.py`（`run_pipeline` / `_compare_scenarios` / ② 日前调度页）、
`envs/market_env.py`（`_clear`）、`scripts/compare_methods.py`、`baselines/ablations.py`、`scripts/run_sensitivity.py`。

**数值**（碳价 80 元/t）：0.45 + 0.5366×80/1000 = **0.4929 元/kWh**；150 元/t 时 0.5305。

**同时修掉的隐藏 bug**：`market_env._lambda_series` 返回的是 **元/MWh**（~450），
但 `_clear` 直接把它当 **元/kWh** 传给出清，差 1000 倍——之前一直被上述 LMP 保护掩盖成 0.45，
没人发现。现已改为由含碳基准价计算，并去掉那条人为正弦曲线。

**验证**：`audit_semantic.py` 新增两项检查——
「正常日电价 = 含碳边际成本」「碳价波动日 LMP ≥ 正常日（碳成本已传导）」。

### 4.8 Regret 鲁棒（2026-12-04 新增，第四种申报方法）

`day_ahead/robust_bid.py` 新增 `regret_robust_bid()`，`day_ahead_bid(method='regret')` 可调用。
**不改变 `det / box / mean_robust` 的任何行为**。

**定义**：完美信息下申报等于真实值，偏差成本为 0，故遗憾 `regret(s,x) = cost(x,s) − 0 = cost(x,s)`；
Regret 鲁棒即 `min_x max_s cost(x,s)`。成本对申报量是凸分段线性、时段间可分离，
故逐时段在 `[min_s 实际, max_s 实际]` 上做一维网格搜索（默认 300 点）。

**四种方法在极端偏差日的实测**（含碳口径，10 随机日平均，正=成本）：

| 方法 | 平均成本 | 定位 |
|---|---:|---|
| 确定性 `det` | 4116 | 不设防 |
| 均值鲁棒 `mean_robust` | **3963** | 本项目主方法，最省 |
| 遗憾鲁棒 `regret` | 4515 | 比均值鲁棒保守，比传统鲁棒省 |
| 传统鲁棒 `box` | 4878 | 全样本最坏，最保守 |

> 注意：`regret` 的**最坏成本**常低于 `mean_robust`（因为它直接优化最坏成本），
> 但按**申报量级**排序稳定为 `box ≤ regret ≤ mean_robust ≤ det`。
> 这两个度量结论不同，引用时要说明用的是哪一个。

**测试**：`tests/test_regret.py`（6 项），含「无不确定性退化为预测值」「最坏成本不劣于 box/det」
「申报量级排序」「不确定性加倍时偏离不减」等。

**未做**：把报价作为决策变量（真竞价）。评估结论见 `申报书待同步清单` 之外——
需改 `clearing.py` 变量布局 + 结算基准价，轻量版约 2–3 天，完整双层竞价约 1 周，
且单层实现会让报价退化到极端值（报 0 抢量或报上限），风险高。

### 4.9 ★ 交易边界的建模张力（2026-12-04 查明，务必知道）

**现象**：日前出清里 VPP 的 `pnet` 上下界目前是**申报量 ± 10 kW**（写死，无物理依据）。
曾尝试改成"物理容量包络" `(PV+WT+MT)×scale×1000`，结果**阻塞全部消失**。实测对比（load_peak）：

| 边界方案 | LMP 范围 | 阻塞时段 | 最大价差 |
|---|---|---|---|
| 现状 ±10 kW | 0.4929–**0.5968** | **[9,18,19,20]** | 0.1071 |
| 物理容量包络（±1500 kW 级） | 0.4929 平 | 无 | 0.0000 |
| 申报量 ±20% | 0.4929 平 | 无 | 0.0000 |
| 设备裕度上限 | 0.4929 平 | 无 | 0.0000 |

**根因（关键认知）**：
1. VPP 各容量包络合计 **5750 kW**，是全网红线负荷（3715 kW）的 1.55 倍；而申报量中位数只有 **144–232 kW**。
2. 峰值时段（t=18）VPP 申报为**买电 −396 kW**，加重主馈线潮流；±10 kW 把它锁死在 −396 附近，潮流超限 → 触发 IL → 阻塞定价。
3. **一旦给 VPP 任何可观调节空间，它就会自己把潮流调回来**（少买/多卖），阻塞随之消失。

**因此**："网络约束定价"在当前模型中，**很大程度上是由"VPP 必须按申报合同执行"这一约束撑起来的**。
这不是 bug，而是日前/日内的分工决定的：
- **日前出清** = 按申报合同执行 → ±10 kW 应理解为"**合同执行偏差允许带**"，不是装机能力
- **真正调设备**发生在**日内 96 步**（`MarketEnv` 里才有 PV/WT/MT/ESS/DR 的完整设备模型）

**结论：保留 ±10 kW，但要改说法。** 不要再说"占位/拍脑袋"，而是：
> 日前出清为合同复核，VPP 按申报量执行，±10 kW 为执行偏差允许带；
> 设备的实际灵活性在日内滚动中体现（储能、DR、燃气爬坡）。

**若要做"VPP 主动影响潮流"的实验**：应改日内 `MarketEnv`（那里有设备约束），
或在日前侧引入 VPP 内部可行域（见 `ruikelyu/Approximating-Feasible-Region-of-VPP`），
**而不是简单放宽 pnet 边界**——放宽边界等价于假设"VPP 是无限灵活电源"。

---

## 5. `scripts/` 里的脚本要分清

**保留（生产用）**：`run_day_ahead.py`、`compare_methods.py`、`make_figures.py`、`make_figures_extra.py`、`make_data.py`、`verify_flow.py`、`audit_all.py`、`audit_semantic.py`、`audit_ui.py`、`export_blocking_check.py`、`diagnose_charts.py`、`test_app.py`、`check_env.py`（环境与基线自检，接手先跑）

**临时诊断（本次调参产物，已归档到 `scripts/archive/`）**：
17 个 `diag_*` / `spike_*` 脚本，记录了「为什么这样定参」的推导过程。
**不要删除**——评审追问 `smax_scale=0.35`、`il_segments` 的依据时，这里是可复现的证据。
详见 `scripts/archive/README.md`（每个脚本回答了什么问题）。

---

## 6. ★ 踩过的坑（动手前必读）

这些是本次开发中**真实发生过、且会直接让结论作废**的问题：

### 坑 1：用假信号撑"网络约束"（最严重）

现象：正常日只有 t=19 一根针跳到 0.4751。
根因有三层，逐层查出来的：
1. 出清里线路容量用了 `cfg['smax_kva']=5000`，而 IEEE33 真实每支路是 **10000 kVA**（`net.smax`）——容量被砍半，主馈线在一个时段顶到假上限，触发退化对偶。
2. LMP 那个值恰好等于代码里写死的人为报价曲线 `λ=0.45+0.10·sin((t−8)/24·2π)` 在 t=19 的取值。
3. 用"负荷微扰重解"独立算数值 LMP，与对偶法一致 → 证明是退化点产物，不是物理阻塞。

**已修**：出清改用 `net.smax` 逐支路真实容量；λ 改为常数 `c_grid`；加第 4.3 节的 LMP 保护；并引入变压器容量 + IL 让阻塞真实发生。

**教训**：看到"一根针"不要先调参数，要先问「这个价是谁的边际」。用独立方法（数值微扰）交叉验证对偶值。

### 坑 2：软约束 + 大惩罚 ⇒ 两种坏状态

调参时验证过：`rho_v` 从 5000 提到 1e7（近硬约束）也救不了——不绑定则全网平 0.45，一绑定价格被惩罚支配（实测可达 75–379 元/kWh）。**必须补可切换的贵边际手段（IL），而不是加惩罚**。

### 坑 3：IL 的 KCL 符号

IL（削减负荷）在 KCL 里应**加在左侧**（等效注入），写成减号会让 IL 越用越缺电、求解器只能设 0 然后不可行（表现为一堆 `nan`）。

### 坑 4：碳库存重复计算

内部供给大于需求时，未卖出的配额仍留在 VPP 持仓，却又被计入市场库存 → 下一窗口重复出售。市场库存只能保存外部供给及其历史结余。

### 坑 5：时间轴错位

日前某些时段出清失败时，早期实现用 `list.append` 只存成功项，导致后续时段左移、不同场景长度不一。**已改为预分配 `(T, n_bus)` 的 `np.full(..., np.nan)` 按位写入**，并且只有「24 时段完整且零松弛」才允许作为 LMP 证据。

### 坑 6：UI 与 CSV 数据不一致

界面用 iid `standard_normal`，脚本用 AR(1)，同 seed 下两者不是同一批数据。**已统一走 `scripts/run_day_ahead.make_error_samples`**（AR(1)）。新增采样必须复用这个函数。

### 坑 7：热力图方向

`imshow` 第一维是纵轴，LMP 矩阵是 `(T, n_bus)`，必须 `.T` 才是「横轴时段、纵轴节点」。曾画出过晚高峰横条带的错图。

### 坑 8：收益口径不一致

首页曾显示盈利、日内页显示亏损，因为日内页没算内部零售收入。**已抽成 `retail_revenue(env, step)` 共用**。改收益口径必须两处同改。

### 坑 9：旧会话崩溃

新版字段（如 `累计净收益`）在旧 session_state 里不存在会 KeyError。已加兼容分支与提示；**新增字段时记得给旧数据留退路**。

### 坑 10：静态图与图件口径

- 静态结果图也必须过滤"松弛/不完整"结果（`summary_is_valid`），否则和界面结论打架。
- 图8 曾写"69/123 节点""单步/暂停/回放"等**尚未实现**的功能，已改为如实描述。**不要在图上承诺没做的东西**。

### 坑 11：用错解释器（交接时真实踩到）

第一次把项目交给接手 AI 时，它用了 PATH 里的 `python`，指向 `D:\DSHSYBA\Python312\python.exe`——那是**另一个项目**的环境（PyQt5/onnxruntime/opencv），没有 scipy/pandas/matplotlib/streamlit/pytest，于是所有检查都报 `No module named 'scipy'`，看起来像项目坏了。

**根因是交接文档只写了版本号、没写解释器绝对路径。**

**现在的规矩**：
- 一律用 `D:\DSHSYBA\vpp_sim\.venv\Scripts\python.exe`。
- 接手第一件事跑 `scripts/check_env.py`，它会明确告诉你「不是项目 .venv」并给出正确路径。
- 不要依赖任何助手私有的运行时路径（如 `.dsh/dsh-runtimes/...`）作为交接依赖。

**顺带记住**：Windows 控制台是 GBK，脚本中文输出会乱码，加 `PYTHONIOENCODING=utf-8` 即可；乱码不影响退出码与判定。

---

## 7. 当前未完成 / 建议下一步

按优先级：

1. **MASAC 训练（最大缺口）**
   `envs/market_env.py` 接口已就绪，`policies/masac.py` 有两个 `TODO`（`load_model()` / `masac_policy()`）。torch 未安装。权重约定放 `policies/weights/masac_actor.pt`，放好即自动出现在侧栏下拉。
   约束：演员只能看本地观测 `obs[i]`（CTDE 分散执行），否则答辩会被问穿。

2. **基线扩展（2026-12-01 机制消融部分已完成）**
   - `baselines/ablations.py` 与 `scripts/run_baselines.py` 已实现「完整框架 / 无网络约束 / 无碳耦合 / 确定性 / 传统鲁棒」五条基线对比（`MarketEnv` 增加可选开关 `enable_network` / `enable_carbon`，默认均为 `True` 不影响原有基线），结果写入 `outputs/ablation_compare.csv/.json` 并在「④ 结果分析」页展示。
   - 仅剩「无对抗（普通 MARL）」需待 MASAC 训练接入后补齐。
   - 另已新增附录 E 五组敏感性分析脚本 `scripts/run_sensitivity.py`（输出 `outputs/sensitivity/`），以及附录 D 标准实验导出包与 Markdown 报告模板（`evaluation/export_bundle.py`，已接入首页）。

3. **69/123 节点扩展**
   仅接口预留，未实现。`IEEE33` 类可替换，但 `clearing.py` 依赖拓扑与支路表结构。

4. **~~同步两份旧文档~~（2026-12-01 已完成）**
   - `README.md`：测试数、目录、五页平台、电压限值 0.93、阻塞主因、`info` 字段已同步。
   - `组员接入说明.md`：电价数字、碳撮合规则描述、自检命令已同步。
   - `configs/scenario.yaml` / `configs/vpps.yaml` / `configs/ieee33.yaml` 注释已与当前口径一致。

5. **申报书待同步项**：已整理成 [`申报书待同步清单.md`](申报书待同步清单.md)（13 条，每条附代码证据与勾选状态），统稿时逐条改。

---

## 8. 给接手者的操作建议

**改模型前**：
1. 先跑 `.\.venv\Scripts\python.exe scripts/check_env.py`，确认输出「环境与基线都正常」。
2. 任何"图看起来不对"，先查数据再查绘图：`scripts/export_blocking_check.py` 会打印五场景 LMP 区间、抬升时段、价差、松弛、电压上限，并导出图组到 `outputs/blocking_check/`。
3. 看到异常价格，先问「这是谁的边际」，再用 `scripts/archive/diag_lmp_numeric.py` 的微扰法交叉验证对偶。

**改完必须**：四组验收全跑 + 打开平台点一次「一键演示」肉眼确认，缺一不可。历史上多次出现"测试全绿但图是错的"。

**不要做的事**：
- 不要改 `envs/ieee33.py` 的潮流算法（它与 pandapower 逐位一致，是正确性基石）。
- 不要为了图好看把价格吸附到整档（0.5968 是有意义的边际混合）。
- 不要在图上标注未实现的功能。
- 不要删第 4.3 节的 LMP 保护逻辑。
- 不要在 `audit_*.py` 里放宽断言来让检查通过——断言变红通常说明模型真的变了。

---

## 9. 关键文件速查

| 想知道 | 看哪里 |
|---|---|
| 参数全部取值 | `configs/*.yaml` |
| 出清模型与 LMP | `day_ahead/clearing.py` |
| 阻塞定价机制 | `configs/ieee33.yaml` 的 `pgrid_max_kw` / `smax_scale` / `il_segments` |
| 环境接口 | `envs/market_env.py` 顶部 docstring |
| 策略怎么接 | `policies/registry.py` 顶部 docstring |
| 界面与所有图表 | `app/streamlit_app.py` |
| 验收断言 | `tests/`、`scripts/audit_*.py` |
## 10. 给接手 AI 的第一条指令（可直接粘贴）

把下面这段连同 `HANDOVER.md` 一起交给 Gemini：

```
你接手一个已完成的 Python 仿真项目：D:\DSHSYBA\vpp_sim
（大创项目《计及网络约束的多虚拟电厂电碳两阶段竞价策略与仿真平台》的仿真部分）

【最重要】用项目自己的虚拟环境解释器，不要用 PATH 里的 python：
    D:\DSHSYBA\vpp_sim\.venv\Scripts\python.exe
PATH 里的 python 指向 D:\DSHSYBA\Python312\python.exe，那是另一个项目的环境，
没有 scipy/pandas/matplotlib/streamlit/pytest，直接用它所有检查都会报
"No module named ..."。若 .venv 不存在或损坏，按 HANDOVER.md 第 1.2 节重建。

第一步：完整读 HANDOVER.md，它是唯一权威说明。

第二步：跑环境自检（会同时验证解释器、依赖和四组基线）：
    cd /d D:\DSHSYBA\vpp_sim
    .\.venv\Scripts\python.exe scripts/check_env.py

期望输出末尾是：
    结论：环境与基线都正常，可以开始工作。
    单元测试 / audit_all / audit_semantic / audit_ui 四项均 [OK]

若报「不是项目 .venv」或依赖缺失，**不要改代码**，先按本文第 1.2 节重建环境。
绝对不要用 PATH 里的 python（那是 D:\DSHSYBA\Python312，另一个项目的环境）。

第三步：读 HANDOVER.md 第 6 节「踩过的坑」再动手。这个项目最大的教训是
曾经用假信号撑「网络约束」（人为电价正弦 + 线路容量口径错导致一根伪尖峰），
现在是由变压器容量 + 可中断负荷（IL）分段报价产生的真实阻塞定价，
不要为了「图好看」把它改回假信号。

平台启动：
    .\.venv\Scripts\python.exe -m streamlit run app/streamlit_app.py

当前最大缺口是 MASAC 训练（policies/masac.py 里两个 TODO，torch 未安装），
其次是把 README.md / 组员接入说明.md 里剩余描述与申报书待同步项处理掉。
```
