# -*- coding: utf-8 -*-
"""扩展模块回归测试：机制消融基线、环境开关、附录 D 导出包。"""
import io
import json
import os
import sys
import zipfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from baselines.ablations import run_day_ahead_ablation, run_intraday_ablation
from envs import config as C
from envs.market_env import MarketEnv
from evaluation.export_bundle import (build_experiment_zip, build_live_bundle,
                                      build_report_markdown)


def test_env_no_carbon_freezes_price_and_skips_carbon_cash():
    """无碳耦合模式下碳价不变、碳现金流与碳惩罚为 0，但仍统计排放。"""
    env = MarketEnv(scenario='carbon_volatile', seed=42, enable_carbon=False)
    env.reset(seed=42)
    init_price = env.carbon.price
    zeros = np.zeros((env.n_agents, 7))
    for _ in range(env.T):
        _, _, term, _, info = env.step(zeros)
        assert info['carbon_price'] == init_price
        assert info['carbon_cash'] == 0.0
        assert info['carbon_penalty'] == 0.0
        if term:
            break
    assert env._carbon_cash_cum == 0.0
    assert env._carbon_penalty == 0.0
    assert sum(v.emission_cum for v in env.vpps) > 0.0


def test_env_no_network_clears_uniform_price_and_still_checks_ac_flow():
    """无网络约束模式下日内出清统一基准价，但仍执行 AC 潮流校验。"""
    env = MarketEnv(scenario='load_peak', seed=42, enable_network=False)
    env.reset(seed=42)
    zeros = np.zeros((env.n_agents, 7))
    _, _, _, _, info = env.step(zeros)
    c_grid = float(env.cfg_net.get('c_grid', 0.45))
    assert np.allclose(info['lambdaID'], c_grid)
    assert 0.8 < info['Vmin'] <= info['Vmax'] < 1.2


def test_day_ahead_ablation_no_network_exposes_physical_overload():
    """负荷高峰日下：完整框架零物理过载且有价差；无网络约束无价差但出现物理过载。"""
    full = run_day_ahead_ablation('load_peak', 'full', seed=42)
    no_net = run_day_ahead_ablation('load_peak', 'no_network', seed=42)
    assert full['n_periods_solved'] == 24
    assert full['da_relax_total'] <= 1e-5
    assert full['da_lmp_spread_max'] > 0.05
    assert full['da_physical_overload_hours'] == 0
    assert no_net['da_lmp_spread_max'] == 0.0
    assert no_net['da_physical_overload_hours'] > 0


def test_day_ahead_ablation_no_carbon_uses_bare_cgrid():
    """无碳耦合基线在日前应使用裸电价 c_grid，低于完整框架的含碳边际成本。"""
    full = run_day_ahead_ablation('normal', 'full', seed=42)
    no_carb = run_day_ahead_ablation('normal', 'no_carbon', seed=42)
    bare = float(C.load_network_cfg().get('c_grid', 0.45))
    assert abs(no_carb['da_lmp_mean'] - bare) < 1e-4
    assert full['da_lmp_mean'] > no_carb['da_lmp_mean'] + 0.02


def test_clearing_preserves_il_lmp_when_pgrid_cap_binds():
    """当支路宽松但变压器容量 pgrid_max_kw 触顶触发 IL 时，LMP 不应被误压回 c_grid。"""
    from day_ahead.clearing import clear_market
    from envs.ieee33 import load_network

    net = load_network(C.ROOT)
    cfg = dict(C.load_network_cfg())
    cfg['smax_scale'] = 1.0        # 支路很宽松（10000 kVA），不触发支路绑定
    cfg['pgrid_max_kw'] = 3000.0   # 变压器容量收紧，迫使调用 IL 0.60 档
    nodes = [v['node'] - 1 for v in C.load_vpp_cfg()['vpps']]
    r = clear_market(
        net, nodes, np.full(len(nodes), cfg['c_grid']),
        np.full(len(nodes), -10.0), np.full(len(nodes), 10.0),
        net.p_load * 1.0, net.q_load * 1.0, cfg,
    )
    assert r['ok']
    assert float(np.sum(r['il'])) > 1.0
    assert float(np.max(r['lmp'])) >= 0.59


def test_intraday_ablation_runs_cleanly():
    """日内消融接口应返回统一口径指标且不抛异常。"""
    res = run_intraday_ablation('normal', 'no_carbon', policy='rule', seed=42)
    assert res['id_carbon_cash_yuan'] == 0.0
    assert res['id_carbon_penalty_yuan'] == 0.0
    assert res['id_emission_t'] > 0.0


def _fake_pipeline_res():
    """构造与 run_pipeline 同构的最小结果，供导出类测试共用。"""
    return dict(
        scenario='load_peak', scenario_cn='负荷高峰日', seed=42, radius=1.0,
        policy='rule', da_solved=24, da_valid=True, relax_total=0.0,
        lmp_mean=0.4742, lmp_spread=0.1500,
        bids=np.zeros((4, 24)),
        lmp_curves=np.full((24, 33), 0.45),
        da_rows=[{'时段': t, '平均电价': 0.45, '最大价差': 0.0} for t in range(24)],
        v_series=[(0.96, 1.04) for _ in range(96)],
        leaf_v=[0.96 for _ in range(96)],
        carbon_prices=[80.0 for _ in range(96)],
        carbon_trades=[{'t': 32, 'vpp': 1, 'price': 80.5, 'buy': 0.1, 'sell': 0.0, 'cash': 8.05}],
        profit_cum=[float(k) for k in range(96)],
        profit_total=1234.5, profit_market=-200.0, retail_rev=1434.5,
        profit_by_agent=[-50.0, -50.0, -50.0, -50.0],
        vmin=0.96, vmax=1.04, viol_steps=0, n_steps=96,
        emission=1.23, carbon_cash_total=8.05, carbon_shortfall=0.0,
        carbon_penalty=0.0, elapsed=1.2,
    )


def test_export_bundle_contains_all_appendix_d_files():
    """附录 D 导出 ZIP 应包含 7 个标准文件且 JSON 可解析。"""
    cfg_net = C.load_network_cfg()
    cfg_vpp = C.load_vpp_cfg()
    cfg_carbon = C.load_carbon_cfg()
    cfg_scn = C.load_scenario_cfg()
    fake_res = _fake_pipeline_res()
    md = build_report_markdown(fake_res, cfg_net, cfg_vpp, cfg_carbon)
    assert '负荷高峰日' in md and '0.4742' in md

    zbytes = build_experiment_zip(fake_res, cfg_net, cfg_vpp, cfg_carbon, cfg_scn)
    with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
        names = set(zf.namelist())
        expected = {
            'config_snapshot.json', 'contract.csv', 'dispatch.csv',
            'price.csv', 'carbon.csv', 'metrics.json', 'report_template.md',
        }
        assert expected.issubset(names)
        snap = json.loads(zf.read('config_snapshot.json').decode('utf-8'))
        assert snap['seed'] == 42 and snap['scenario'] == 'load_peak'


def test_live_bundle_reuses_appendix_d_files_and_adds_extras():
    """沙盘实时包与附录 D 同源：5 个核心文件内容逐字一致，附加汇总表原样带入。"""
    cfg_net = C.load_network_cfg()
    cfg_vpp = C.load_vpp_cfg()
    cfg_carbon = C.load_carbon_cfg()
    cfg_scn = C.load_scenario_cfg()
    res = _fake_pipeline_res()
    extras = {'ablation_compare.csv':
              'scenario,mode\nload_peak,full\n'.encode('utf-8-sig')}
    bundle = build_live_bundle(res, cfg_net, cfg_vpp, cfg_carbon, cfg_scn,
                               extras=extras)
    files = {f['name']: f['content'] for f in bundle['files']}
    core = {'contract.csv', 'dispatch.csv', 'price.csv', 'carbon.csv', 'metrics.json'}
    assert set(files) == core | {'ablation_compare.csv'}
    assert bundle['scenario'] == 'load_peak' and bundle['seed'] == 42

    zbytes = build_experiment_zip(res, cfg_net, cfg_vpp, cfg_carbon, cfg_scn)
    with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
        for name in core:
            assert files[name] == zf.read(name).decode('utf-8-sig'), name

    m = json.loads(files['metrics.json'])
    assert m['profit_total'] == 1234.5
    # 沙盘导入器按行数硬校验：dispatch 96 行、contract/price 24 行
    assert len(files['dispatch.csv'].strip().splitlines()) == 97
    assert len(files['contract.csv'].strip().splitlines()) == 25
    assert len(files['price.csv'].strip().splitlines()) == 25
