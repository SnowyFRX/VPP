# -*- coding: utf-8 -*-
"""MASAC 策略接入模板 —— 给负责算法的同学。

怎么用
------
1. 训练脚本（你自己的）训练出 4 个 VPP 的演员网络，保存权重到
   `policies/weights/masac_actor.pt`
2. 在本文件里把 `load_model()` 和 `masac_policy()` 的 TODO 补完
3. 重启平台，侧栏「策略」里选 `masac` 即可跑

注意
----
- 演员只用**本地观测**（obs[i]），不要用全局状态，否则不是分散执行
- 动作顺序必须是 ACTION_NAMES：p_bid, bid_inter, bid_slope, ess, dr,
  q_support, carbon
- 动作用 tanh 输出到 [-1,1]，平台会再按设备能力裁剪一次
- 训练时用集中式评论家（CTDE），执行时只保留演员
"""
import os

import numpy as np

from policies.registry import register

WEIGHTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'weights',
                       'masac_actor.pt')

_MODEL = None


def load_model():
    """加载演员网络。返回可调用的对象；没有权重时抛 NotImplementedError。"""
    global _MODEL
    if _MODEL is not None:
        return _MODEL
    if not os.path.exists(WEIGHTS):
        raise NotImplementedError(
            'MASAC 权重未就绪：请把训练好的模型放到 %s' % WEIGHTS)
    # TODO(算法同学)：在这里 torch.load 权重并构建演员网络
    #   import torch
    #   ckpt = torch.load(WEIGHTS, map_location='cpu')
    #   actor = ActorNet(obs_dim=env.obs_dim, act_dim=7)
    #   actor.load_state_dict(ckpt['actor'])
    #   actor.eval()
    #   _MODEL = actor
    raise NotImplementedError('MASAC 演员网络尚未实现（见 TODO）')


@register('masac', '多智能体 SAC（CTDE）— 需先放入训练权重', author='自动化同学')
def masac_policy(env):
    """用演员网络对每个 VPP 独立出动作（分散执行）。"""
    net = load_model()
    obs = env._obs()                       # (n_agents, obs_dim)
    acts = np.zeros((env.n_agents, 7))
    for i in range(env.n_agents):
        # TODO(算法同学)：单智能体前向
        #   with torch.no_grad():
        #       mu, _ = net(torch.as_tensor(obs[i], dtype=torch.float32))
        #       acts[i] = mu.numpy()
        acts[i] = np.zeros(7)
    return acts


# ── 注册时就如实反映状态，避免侧栏显示「就绪」但一跑就抛异常 ──
# registry.status() 只看 _REGISTRY[name]['error']；未调用过时它是 None，
# 会把尚未接入的 masac 误显示为「就绪」。这里在导入阶段就探一次：
#   权重文件不存在 → 直接把原因写进 error，侧栏显示「○」并给出提示。
def _probe():
    from policies import registry as _reg
    entry = _reg._REGISTRY.get('masac')          # noqa: SLF001  (同包内部)
    if entry is None:
        return
    if not os.path.exists(WEIGHTS):
        entry['error'] = ('MASAC 权重未就绪：等待自动化同学放入 %s'
                          '（当前策略会回退为零动作）' % WEIGHTS)
    else:
        entry['error'] = 'MASAC 权重已存在，但 load_model() 的 TODO 尚未补完'


_probe()
