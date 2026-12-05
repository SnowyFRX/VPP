# -*- coding: utf-8 -*-
"""可复现实验导出包与报告模板生成（对应申报书 5.10 / 5.12 / 附录 D）。

导出 ZIP 包含：
    config_snapshot.json  参数快照（随机种子、场景、策略、四个 YAML 完整配置）
    contract.csv          24 时段日前合同与各 VPP 申报电量
    dispatch.csv          96 步日内电压、碳价、净收益轨迹
    price.csv             24×33 节点电价 LMP 矩阵（元/kWh）
    carbon.csv            碳窗口撮合成交明细
    metrics.json          统一口径核心指标字典
    report_template.md    自动填入本次实验数值的 Markdown 报告模板
"""
import csv
import io
import json
import zipfile
from datetime import datetime

import numpy as np


def _csv_bytes(headers, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    w.writerows(rows)
    return buf.getvalue().encode('utf-8-sig')


def build_report_markdown(res, cfg_net, cfg_vpp, cfg_carbon):
    """生成自动填充本次仿真结果的 Markdown 实验报告模板。"""
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    scn_cn = res.get('scenario_cn', res.get('scenario', ''))
    lmp_mean = res.get('lmp_mean')
    lmp_spread = res.get('lmp_spread')
    vmin = res.get('vmin')
    vmax = res.get('vmax')
    c_final = res['carbon_prices'][-1] if res.get('carbon_prices') else cfg_carbon.get('price_init', 80.0)
    da_status = '完整零松弛' if res.get('da_valid') else (
        '存在松弛或未全部求解（已解 %s 时段，松弛 %.2e）'
        % (res.get('da_solved', 0), res.get('relax_total', 0.0)))

    lines = [
        '# 多 VPP 电碳两阶段竞价仿真实验报告',
        '',
        '> 生成时间：%s · 算例：IEEE33 节点 4 VPP · 基准电压：%.2f kV'
        % (ts, float(cfg_net.get('base_kv', 12.66))),
        '',
        '## 1. 实验配置（可复现快照）',
        '',
        '| 参数 | 取值 |',
        '|---|---|',
        '| 场景 | %s (`%s`) |' % (scn_cn, res.get('scenario', '')),
        '| 日内策略 | `%s` |' % res.get('policy', 'rule'),
        '| 随机种子 | %s |' % res.get('seed', 42),
        '| 均值鲁棒半径 | %.2f |' % float(res.get('radius', 1.0)),
        '| 根节点电压 `v_root` | %.2f p.u. |' % float(cfg_net.get('v_root', 1.04)),
        '| 馈线降容系数 `smax_scale` | %.2f |' % float(cfg_net.get('smax_scale', 0.35)),
        '| 变电站容量 `pgrid_max_kw` | %.0f kW |' % float(cfg_net.get('pgrid_max_kw', 4000.0)),
        '| VPP 装机折算 `scale` | %.2f |' % float(cfg_vpp.get('scale', 0.25)),
        '| 碳价初值 / 上下限 | %.1f / [%.1f, %.1f] 元/t |' % (
            float(cfg_carbon.get('price_init', 80.0)),
            float(cfg_carbon.get('price_floor', 50.0)),
            float(cfg_carbon.get('price_cap', 150.0)),
        ),
        '',
        '## 2. 核心运行指标',
        '',
        '| 指标 | 数值 | 说明 |',
        '|---|---|---|',
        '| 日前出清状态 | %s | 24 时段线性化 DistFlow LP |' % da_status,
        '| 平均节点电价 LMP | %s | 元/kWh |' % ('--' if lmp_mean is None else '%.4f' % lmp_mean),
        '| 最大同时段节点价差 | %s | 元/kWh（阻塞指标） |' % ('--' if lmp_spread is None else '%.4f' % lmp_spread),
        '| 4 VPP 日内总净收益 | %.1f 元 | 市场净现金流 %.1f + 零售收入 %.1f |' % (
            float(res.get('profit_total', 0.0)),
            float(res.get('profit_market', 0.0)),
            float(res.get('retail_rev', 0.0)),
        ),
        '| 日内最低 / 最高电压 | %s / %s p.u. | GB/T 12325 限值 [0.93, 1.07] |' % (
            '--' if vmin is None else '%.4f' % vmin,
            '--' if vmax is None else '%.4f' % vmax,
        ),
        '| 电压越限步数 | %d / %d 步 | 每步 15 min |' % (
            int(res.get('viol_steps', 0)), int(res.get('n_steps', 0))),
        '| 日末碳价 | %.2f 元/t | 碳窗口 8:00 / 16:00 / 22:00 |' % float(c_final),
        '| 累计碳排放 | %.4f tCO₂ | 含燃气直接排放与购电间接排放 |' % float(res.get('emission', 0.0)),
        '| 日末碳缺额 / 惩罚 | %.4f t / %.2f 元 | 缺额罚价 %.0f 元/t |' % (
            float(res.get('carbon_shortfall', 0.0)),
            float(res.get('carbon_penalty', 0.0)),
            float(cfg_carbon.get('short_penalty', 300.0)),
        ),
        '| 单次全流程计算用时 | %.2f s | 日前 24h + 日内 %d 步 |' % (
            float(res.get('elapsed', 0.0)), int(res.get('n_steps', 0))),
        '',
        '## 3. 导出文件说明（附录 D 口径）',
        '',
        '- `config_snapshot.json`：完整参数与随机种子，用于一键复现。',
        '- `contract.csv`：24 小时日前出清与各 VPP 申报电量。',
        '- `dispatch.csv`：日内 96 步电压、碳价与累计净收益轨迹。',
        '- `price.csv`：24×33 节点电价矩阵（元/kWh）。',
        '- `carbon.csv`：三个碳交易窗口的撮合成交明细。',
        '- `metrics.json`：结构化核心指标，便于批量脚本汇总。',
        '',
    ]
    return '\n'.join(lines)


def _build_core_files(res, cfg_net, cfg_vpp, cfg_carbon, cfg_scn):
    """生成附录 D 的 7 个标准文件（文件名 → bytes）。

    ZIP 导出与 3D 沙盘实时数据包共用这一套生成逻辑，保证口径一致。
    """
    files = {}

    # 1) 参数快照
    snapshot = dict(
        generated_at=datetime.now().isoformat(timespec='seconds'),
        scenario=res.get('scenario'),
        scenario_cn=res.get('scenario_cn'),
        seed=res.get('seed'),
        radius=res.get('radius'),
        policy=res.get('policy'),
        cfg_net=cfg_net,
        cfg_vpp=cfg_vpp,
        cfg_carbon=cfg_carbon,
        cfg_scn=cfg_scn,
    )
    files['config_snapshot.json'] = json.dumps(
        snapshot, ensure_ascii=False, indent=2).encode('utf-8')

    # 2) contract.csv
    da_rows = res.get('da_rows') or []
    bids = np.asarray(res.get('bids')) if res.get('bids') is not None else np.zeros((0, 0))
    if da_rows:
        keys = list(da_rows[0].keys())
        extra = ['VPP%d_bid_MW' % (i + 1) for i in range(bids.shape[0])]
        c_rows = []
        for row in da_rows:
            t_idx = int(row.get('时段', 0))
            b_vals = [round(float(bids[i, t_idx]), 4)
                      if (bids.ndim == 2 and t_idx < bids.shape[1]) else ''
                      for i in range(bids.shape[0])]
            c_rows.append([row[k] for k in keys] + b_vals)
        files['contract.csv'] = _csv_bytes(keys + extra, c_rows)
    else:
        files['contract.csv'] = _csv_bytes(['时段'], [])

    # 3) dispatch.csv
    v_series = res.get('v_series') or []
    leaf_v = res.get('leaf_v') or []
    c_prices = res.get('carbon_prices') or []
    p_cum = res.get('profit_cum') or []
    d_rows = []
    for k, (vmin, vmax) in enumerate(v_series):
        d_rows.append([
            k,
            '%02d:%02d' % (k // 4, (k % 4) * 15),
            round(float(vmin), 5),
            round(float(vmax), 5),
            round(float(leaf_v[k]), 5) if k < len(leaf_v) else '',
            round(float(c_prices[k]), 3) if k < len(c_prices) else '',
            round(float(p_cum[k]), 2) if k < len(p_cum) else '',
        ])
    files['dispatch.csv'] = _csv_bytes(
        ['step', 'time', 'Vmin_pu', 'Vmax_pu', 'V_bus18_pu', 'carbon_price', 'cum_net_profit_yuan'],
        d_rows,
    )

    # 4) price.csv (24 x 33)
    lmp = np.asarray(res.get('lmp_curves')) if res.get('lmp_curves') is not None else np.zeros((0, 0))
    if lmp.ndim == 2 and lmp.size > 0:
        p_headers = ['hour'] + ['bus_%02d' % (b + 1) for b in range(lmp.shape[1])]
        p_rows = [[t] + ['' if np.isnan(x) else round(float(x), 6) for x in lmp[t]]
                  for t in range(lmp.shape[0])]
        files['price.csv'] = _csv_bytes(p_headers, p_rows)
    else:
        files['price.csv'] = _csv_bytes(['hour'], [])

    # 5) carbon.csv
    trades = res.get('carbon_trades') or []
    if trades:
        t_keys = list(trades[0].keys())
        files['carbon.csv'] = _csv_bytes(t_keys, [[tr[k] for k in t_keys] for tr in trades])
    else:
        files['carbon.csv'] = _csv_bytes(['t', 'vpp', 'price', 'buy', 'sell', 'cash'], [])

    # 6) metrics.json
    metric_keys = [
        'scenario', 'scenario_cn', 'seed', 'radius', 'policy',
        'da_solved', 'da_valid', 'relax_total', 'lmp_mean', 'lmp_spread',
        'profit_total', 'profit_market', 'retail_rev', 'profit_by_agent',
        'vmin', 'vmax', 'viol_steps', 'n_steps',
        'emission', 'carbon_cash_total', 'carbon_shortfall', 'carbon_penalty',
        'elapsed',
    ]
    m_dict = {k: res.get(k) for k in metric_keys}
    files['metrics.json'] = json.dumps(m_dict, ensure_ascii=False, indent=2).encode('utf-8')

    # 7) report_template.md
    md = build_report_markdown(res, cfg_net, cfg_vpp, cfg_carbon)
    files['report_template.md'] = md.encode('utf-8')

    return files


def build_experiment_zip(res, cfg_net, cfg_vpp, cfg_carbon, cfg_scn):
    """把一键演示结果打包成符合附录 D 规范的可复现 ZIP（bytes）。"""
    files = _build_core_files(res, cfg_net, cfg_vpp, cfg_carbon, cfg_scn)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buf.getvalue()


def build_live_bundle(res, cfg_net, cfg_vpp, cfg_carbon, cfg_scn, extras=None):
    """生成 3D 沙盘实时数据包（live_data.json 的内容，dict）。

    与附录 D 导出包共用 _build_core_files，沙盘导入器按数据字典严格校验。
    只带沙盘展示的 5 类核心文件；config_snapshot / report_template 不进实时包。
    extras：{文件名: bytes}，附加真实汇总表（消融 / 蒙特卡洛 / 敏感性 / 日前结果）。
    """
    core = _build_core_files(res, cfg_net, cfg_vpp, cfg_carbon, cfg_scn)
    keep = ['contract.csv', 'dispatch.csv', 'price.csv', 'carbon.csv', 'metrics.json']
    out = {k: core[k] for k in keep}
    if extras:
        out.update(extras)
    return dict(
        generated_at=datetime.now().isoformat(timespec='seconds'),
        scenario=res.get('scenario'),
        scenario_cn=res.get('scenario_cn'),
        seed=res.get('seed'),
        policy=res.get('policy'),
        files=[dict(name=k, content=v.decode('utf-8-sig')) for k, v in out.items()],
    )
