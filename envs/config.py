# -*- coding: utf-8 -*-
"""配置加载：把 configs/*.yaml 读成普通 dict，并统一路径基准。"""
import os

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CFG_DIR = os.path.join(ROOT, 'configs')


def _load(name):
    with open(os.path.join(_CFG_DIR, name), encoding='utf-8') as f:
        return yaml.safe_load(f)


def load_network_cfg():
    return _load('ieee33.yaml')


def load_vpp_cfg():
    return _load('vpps.yaml')


def load_carbon_cfg():
    return _load('carbon.yaml')


def load_scenario_cfg():
    return _load('scenario.yaml')


def data_path(*parts):
    return os.path.join(ROOT, 'data', *parts)


def out_path(*parts):
    p = os.path.join(ROOT, 'outputs', *parts)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p
