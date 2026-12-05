# -*- coding: utf-8 -*-
"""策略注册表：让不同组员的算法能插到同一个环境里。

约定
----
每个策略是一个函数：

    def policy(env) -> np.ndarray
        env : envs.market_env.MarketEnv 实例
        返回 : shape (n_agents, 7) 的动作数组，已裁剪到 [-1, 1]

7 类动作顺序固定为 ACTION_NAMES：
    ['p_bid', 'bid_inter', 'bid_slope', 'ess', 'dr', 'q_support', 'carbon']

接入方式（自动化同学）
--------------------
1. 在 policies/ 下新建一个文件，例如 `policies/masac.py`
2. 用 @register 装饰你的策略函数
3. 把训练好的模型权重放到 policies/weights/
4. 重启平台，侧栏「策略」下拉里就会出现你的名字

不需要改环境、不需要改界面。
"""
import traceback

_REGISTRY = {}


def register(name, desc, author=''):
    """注册一个策略。name 会出现在平台下拉框里。"""
    def deco(fn):
        _REGISTRY[name] = dict(fn=fn, desc=desc, author=author, error=None)
        return fn
    return deco


def names():
    return list(_REGISTRY.keys())


def describe(name):
    d = _REGISTRY.get(name)
    return '%s — %s' % (name, d['desc']) if d else name


def get(name):
    d = _REGISTRY.get(name)
    return d['fn'] if d else None


def status(name):
    """返回策略是否可用（能正常产出动作）。"""
    d = _REGISTRY.get(name)
    if not d:
        return False, '未注册'
    if d['error']:
        return False, d['error']
    return True, '就绪'


def invoke(name, env):
    """调用策略；失败时记录原因并回退到零动作，不中断整个回合。"""
    import numpy as np
    fn = get(name)
    if fn is None:
        return np.zeros((env.n_agents, 7)), '策略未注册：%s' % name
    try:
        acts = fn(env)
        acts = np.asarray(acts, dtype=float).reshape(env.n_agents, 7)
        return np.clip(acts, -1.0, 1.0), None
    except NotImplementedError as e:
        _REGISTRY[name]['error'] = str(e)
        return np.zeros((env.n_agents, 7)), str(e)
    except Exception as e:                                   # noqa: BLE001
        _REGISTRY[name]['error'] = '%s: %s' % (type(e).__name__, e)
        traceback.print_exc()
        return np.zeros((env.n_agents, 7)), _REGISTRY[name]['error']


# 导入时自动注册内置策略
from policies.builtin import rule_policy, random_policy   # noqa: E402,F401
