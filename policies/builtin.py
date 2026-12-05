# -*- coding: utf-8 -*-
"""内置策略：规则基线与随机基线（不依赖任何训练）。"""
import numpy as np

from policies.registry import register


@register('rule', '规则基线：内部自平衡 + 储能低充高放 + 小幅 DR', author='平台内置')
def rule_policy(env):
    """不追求套利，只保证不把电压推坏。用作 MASAC 的对照基线。"""
    acts = np.zeros((env.n_agents, 7))
    for i, v in enumerate(env.vpps):
        avail = (env._avail_pv[i, env.t] + env._avail_wt[i, env.t]
                 - env._avail_load[i, env.t])
        span = max(v.pv_cap + v.wt_cap + v.mt_cap, 1e-6)
        acts[i, 0] = float(np.clip(0.5 * avail / span, -0.3, 0.3))
        acts[i, 3] = -0.4 if v.soc < 0.45 else (0.4 if v.soc > 0.65 else 0.0)
        acts[i, 4] = 0.15
        acts[i, 5] = 0.2
    return acts


@register('random', '随机策略：仅用于冒烟测试，不代表任何方法', author='平台内置')
def random_policy(env):
    rng = getattr(env, '_rng_policy', None)
    if rng is None:
        rng = np.random.default_rng(0)
        env._rng_policy = rng
    return rng.uniform(-0.6, 0.6, size=(env.n_agents, 7))


@register('zero', '零动作：全部申报为 0，用于核对环境基线', author='平台内置')
def zero_policy(env):
    return np.zeros((env.n_agents, 7))
