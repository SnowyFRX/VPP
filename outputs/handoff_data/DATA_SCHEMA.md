# 数据文件字段说明（给前端/导入器用）

> 本文件配套 `handoff_data/` 目录内的真实数据。
> 所有数值均来自当前代码实跑（load_peak 场景，seed=42，rule 策略），**不是申报书里的示意图**。
> 编码：CSV 均为 **UTF-8 with BOM**；JSON 为 UTF-8。时间基准见各文件说明。

---

## 1. 附录 D 标准导出包

### 1.1 `export_bundle_load_peak.zip`
解压后 7 个文件，是"一次完整实验"的标准存档，字段与界面完全一致。

---

### 1.2 `contract.csv` —— 日前合同（24 行）

**时间基准**：日前 24 个 1 小时时段，`时段` = 0–23 点。

| 字段 | 类型 | 单位 | 含义 | 示例 |
|---|---|---|---|---|
| `时段` | int | 小时 | 0–23 | 9 |
| `上级购电_kW` | float | kW | 该时段从上级电网购电功率 | 5000.0 |
| `平均电价` | float | 元/kWh | 全网 33 节点 LMP 均值 | 0.5968 |
| `最大价差` | float | 元/kWh | 同一时段内节点电价 max−min | 0.1064 |
| `最低电压` | float | p.u. | 该时段全网最低节点电压 | 0.9514 |
| `VPP1_bid_MW` … `VPP4_bid_MW` | float | MW | 各 VPP 日前申报净出力（正=卖，负=买） | -0.42 |

> 阻塞时段识别：`最大价差 > 0` 即为阻塞，本场景为 t=9, 18, 19, 20。

---

### 1.3 `dispatch.csv` —— 日内调度轨迹（96 行）

**时间基准**：日内 96 个 15 分钟步，`step` = 0–95，`time` = "HH:MM"。

| 字段 | 类型 | 单位 | 含义 | 示例 |
|---|---|---|---|---|
| `step` | int | 步 | 0–95 | 38 |
| `time` | str | — | 对应钟点 "HH:MM" | "09:30" |
| `Vmin_pu` | float | p.u. | 该步全网最低电压 | 0.9533 |
| `Vmax_pu` | float | p.u. | 该步全网最高电压 | 1.0400 |
| `V_bus18_pu` | float | p.u. | 末端节点 bus18 电压 | 0.9601 |
| `carbon_price` | float | 元/t | 该步碳价（仅 3 个窗口变化） | 80.0 |
| `cum_net_profit_yuan` | float | 元 | 累计净收益（**含内部零售 + 市场现金流 − 碳成本**） | 15832.4 |

> 碳窗口在 step = **32 / 64 / 88**（即 8:00 / 16:00 / 22:00），其余步碳价不变。

---

### 1.4 `price.csv` —— 节点电价矩阵（24 行 × 33 列）

**时间基准**：同 `contract.csv`，1 行 = 1 小时。

| 字段 | 类型 | 单位 | 含义 |
|---|---|---|---|
| `hour` | int | 小时 | 0–23 |
| `bus_01` … `bus_33` | float | 元/kWh | 该时段各节点电价 |

> 无阻塞时段 33 列全相等（0.4929）；阻塞时段下游节点高于近根节点，最大价差 0.1064。

---

### 1.5 `carbon.csv` —— 碳交易明细（12 行）

**时间基准**：3 个碳窗口 × 4 个 VPP = 12 行。

| 字段 | 类型 | 单位 | 含义 | 示例 |
|---|---|---|---|---|
| `t` | int | 步 | 窗口步索引（32 / 64 / 88） | 32 |
| `vpp` | int | — | VPP 编号 1–4 | 1 |
| `price` | float | 元/t | 该窗口统一成交价 | 80.35 |
| `buy` | float | t | 买入量 | 0.41 |
| `sell` | float | t | 卖出量 | 0.28 |
| `cash` | float | 元 | 现金流 = price×(buy−sell)，正=支出 | 10.4 |

---

### 1.6 `metrics.json` —— 单次实验汇总（23 个键）

| 字段 | 单位 | 含义 |
|---|---|---|
| `scenario` / `scenario_cn` | — | 场景英文名 / 中文名 |
| `seed` / `radius` / `policy` | — | 随机种子 / 不确定集半径 / 日内策略 |
| `da_solved` / `da_valid` | 个 / bool | 日前成功出清时段数 / 是否为"24 完整且零松弛"的有效结果 |
| `relax_total` | — | 出清松弛总量（应为 0） |
| `lmp_mean` / `lmp_spread` | 元/kWh | 平均节点电价 / 最大节点价差 |
| `profit_total` | 元 | 净收益（含零售） |
| `profit_market` / `retail_rev` | 元 | 市场净现金流 / 内部零售收入 |
| `profit_by_agent` | 元[] | 四个 VPP 各自净收益 |
| `vmin` / `vmax` | p.u. | 日内电压极值 |
| `viol_steps` / `n_steps` | 步 | 越限步数 / 总步数 |
| `emission` | tCO₂ | 系统总排放 |
| `carbon_cash_total` | 元 | 碳交易净支出 |
| `carbon_shortfall` / `carbon_penalty` | tCO₂ / 元 | 日末碳缺额 / 缺额惩罚 |
| `elapsed` | s | 日均计算耗时 |

---

### 1.7 `config_snapshot.json` —— 配置快照

顶层键：`generated_at, scenario, scenario_cn, seed, radius, policy, cfg_net, cfg_vpp, cfg_carbon, cfg_scn`。
`cfg_*` 是四个 YAML 的完整内容，可据此复现实验。

---

## 2. 对比与敏感性数据

### 2.1 `ablation_compare.csv` —— 机制消融（5 场景 × 5 模式 = 25 行）

| 字段组 | 含义 |
|---|---|
| `scenario` / `scenario_cn` | 场景 |
| `mode` / `mode_cn` | 模式：`full` / `no_network` / `no_carbon` / `det` / `box` |
| `enable_network` / `enable_carbon` | 该模式是否启用网络约束 / 碳耦合（bool） |
| `da_*` | 日前指标：`da_lmp_mean`、`da_lmp_spread_max`、`da_blocking_hours`、**`da_physical_overload_hours`**、`da_max_branch_loading`、`da_vmin/vmax`、`da_relax_total` 等 |
| `id_*` | 日内指标：`id_net_profit_yuan`、`id_market_profit_yuan`、`id_carbon_cash_yuan`、`id_carbon_penalty_yuan`、`id_carbon_shortfall_t`、`id_emission_t`、`id_v_viol_hours`、`id_max_loading`、`id_overload_steps` 等 |

**最关键的对比**（答辩核心证据）：

| 场景 | full 过载h | no_network 过载h | no_network 最大负载率 |
|---|---|---|---|
| 正常日 | 0 | **3** | 1.12 |
| 光伏大发日 | 0 | **1** | 1.02 |
| 负荷高峰日 | 0 | **7** | 1.37 |
| 碳价波动日 | 0 | **3** | 1.12 |
| 极端偏差日 | 0 | **3** | 1.27 |

---

### 2.2 `method_mc.csv` —— 方法对比·10 日蒙特卡洛（15 行）

| 字段 | 单位 | 含义 |
|---|---|---|
| `场景` | — | 五场景中文名 |
| `方法` | — | 确定性 / 传统鲁棒 / 均值鲁棒 |
| `平均成本_元` | 元 | 10 个随机日的平均结算成本 |
| `标准差_元` | 元 | 波动 |
| `最差日_元` / `CVaR95_元` | 元 | 最差单日 / 尾部风险（10 样本时二者相等） |
| `样本数` | — | 固定为 10 |

---

### 2.3 `method_compare.csv` —— 单次实现明细（15 行）

字段：`场景, 方法, 合同电费, 偏差电费, 合计, 少报MWh`。
**仅供查看，不足以下结论**（单次随机实现，结论请看 `method_mc.csv`）。

---

### 2.4 `sensitivity_results.csv` —— 附录 E 敏感性（15 行）

| 字段 | 含义 |
|---|---|
| `group` | 五组之一：碳价水平 / 新能源渗透率 / 线路容量 / 预测误差幅度 / 储能与DR容量 |
| `scenario` / `level` / `param` | 场景 / 档位名 / 该档参数值 |
| `primary_metric_name` / `primary_metric` | 主指标名与数值（如"日内净收益(元)"） |
| `secondary_metric_name` / `secondary_metric` | 次指标名与数值 |

---

### 2.5 `day_ahead_results_*.csv` —— 各场景日前结果（每个 24 行）

字段：`t, pgrid_kw, lmp_root, lmp_mean, lmp_spread, v2_min, v2_max, carbon_price, carbon_volume`。
注意 `v2_min/v2_max` 是电压**平方**（p.u.²），转电压需开方。

---

## 3. 给导入器的三条硬约束

1. **CSV 带 UTF-8 BOM**，读的时候用 `encoding='utf-8-sig'`，否则首列名会带 `\ufeff`。
2. **中文列名是原名**，不要翻译或猜测；缺字段直接报错，不要填默认值。
3. **单位不要混**：`v2_*` 是电压平方，`*_pu` 是电压；`*_kw` 是千瓦，`*_MW` 是兆瓦；`*_yuan` 是元。

---

## 4. 演示可直接引用的结论（均来自上述真实数据）

| 指标 | 值 | 出处 |
|---|---|---|
| 负荷高峰日阻塞时段 | t = 9, 18, 19, 20 | `ablation_compare.csv` / `contract.csv` |
| 阻塞时平均电价 | 0.4929 → 0.5968 元/kWh | 同上 |
| 最大节点价差 | 0.1064 元/kWh | `price.csv` |
| 完整框架物理过载 | 五场景均为 0 h | `ablation_compare.csv` |
| 无网络约束物理过载 | 五场景 1–7 h（高峰 1.37 倍） | 同上 |
| 极端偏差日鲁棒降本 | 2.3%（3821→3734 元），CVaR95 −10.0% | `method_mc.csv` |
| 正常日谁更省 | 确定性更省（1269 vs 1855 元） | 同上 |
