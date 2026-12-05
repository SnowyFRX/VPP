# -*- coding: utf-8 -*-
"""对比基线与机制消融包（对应申报书 2.10）。

包含：
    full        完整电碳+网络约束+均值鲁棒框架
    no_network  无网络约束基线（铜板市场，事后 AC 潮流核验真实过载/越限）
    no_carbon   无碳耦合基线（关闭碳窗口撮合与缺额惩罚，事后仍统计排放与缺额）
    det         确定性日前申报基线
    box         传统箱式鲁棒日前申报基线
"""
from baselines.ablations import (
    ABLATION_MODES,
    MODE_CN,
    run_all_ablations,
    run_day_ahead_ablation,
    run_intraday_ablation,
)

__all__ = [
    'ABLATION_MODES',
    'MODE_CN',
    'run_day_ahead_ablation',
    'run_intraday_ablation',
    'run_all_ablations',
]
