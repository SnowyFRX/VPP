# 归档：临时诊断脚本

这些脚本**不是生产代码**，是 2026-12-01 调参「网络阻塞定价」时留下的推导过程记录。
保留它们的原因：评审若追问「`smax_scale=0.35`、`il_segments` 这几个数凭什么这么定」，
这里能给出可复现的依据。

## 它们当初回答了什么

| 脚本 | 回答的问题 |
|---|---|
| `diag_binding.py` | t=19 到底是电压还是线路约束绑定？（结论：都不是，是容量口径错） |
| `diag_marginal.py` | 那根针的价格究竟是谁的边际？（结论：人为 λ 正弦在 t=19 的值） |
| `diag_lmp_numeric.py` | 负荷微扰重解算数值 LMP，与对偶法交叉验证（结论：对偶法本身没算错，是退化点产物） |
| `diag_lambda.py` | λ 用常数 vs 正弦，五场景形态差异 |
| `diag_hard_v.py` | 电压惩罚提到近硬约束能否消除污染（结论：不能，必须补可切换边际） |
| `diag_rho.py` | rho × λ 组合矩阵 |
| `diag_smax.py` | 线路容量收紧到什么程度会真正阻塞 |
| `diag_vroot.py` | 提高根电压是否影响价格（结论：不影响，证明与电压无关） |
| `diag_normal_load.py` | 正常日负荷乘子对最低电压/抬升的影响 |
| `diag_matrix.py` | 定论矩阵：容量修正后 rho × λ 的完整对照 |
| `diag_lmp_spike.py` / `diagnose_charts.py` | 早期图表诊断 |
| `spike_blocking.py` | 首次引入 IL 变量（曾因 KCL 符号写反导致 nan） |
| `spike_seg_il.py` | 分段 IL 报价，得到连续抬升而非阶跃 |
| `spike_nodal_il.py` | IL 下放到各节点，检查空间价差 |
| `spike_sweep_smax.py` | 扫线路容量系数，找到 `smax_scale` 的可用区间 |
| `spike_inspect.py` | 细看阻塞时段的节点电价分布 |
| `spike_tune.py` | 最终定参：正常日留裕度、高峰日阻塞 |

## 使用注意

- 这些脚本**会修改内存中的 cfg**（monkeypatch），不写文件，可安全重跑。
- 依赖 `envs/` 与 `day_ahead/`，从 `scripts/archive/` 直接跑需要把 `ROOT` 上溯两层；
  若报导入错误，在项目根目录执行（注意用项目 venv）：
  ```bash
  .\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0,'scripts/archive'); import diag_matrix; diag_matrix.main()"
  ```
- `spike_sweep_smax.py`、`spike_inspect.py`、`spike_tune.py` 引用 `spike_blocking`/`spike_nodal_il`，**移动时须整组移动**。

## 生产脚本（不要动）

`run_day_ahead.py`、`compare_methods.py`、`make_figures.py`、`make_figures_extra.py`、
`make_data.py`、`verify_flow.py`、`audit_all.py`、`audit_semantic.py`、`audit_ui.py`、
`export_blocking_check.py`、`test_app.py`