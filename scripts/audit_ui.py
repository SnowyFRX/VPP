# -*- coding: utf-8 -*-
"""界面全量验收：六个页面 × 所有按钮 × 所有下拉选项，逐个点。

检查：无异常、图表数量、关键指标是否出现、下拉选项是否齐全。

运行：python scripts/audit_ui.py
"""
import json
import os
import sys

from streamlit.testing.v1 import AppTest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, 'app', 'streamlit_app.py')

PAGES = ['🏠 首页', '① 数据导入', '② 日前调度', '③ 日内滚动', '④ 结果分析', '⑤ 3D沙盘']
FAIL = []
OK = 0


def check(name, cond, detail=''):
    global OK
    if cond:
        OK += 1
        print('  [OK]   %s' % name)
    else:
        FAIL.append('%s %s' % (name, detail))
        print('  [FAIL] %s %s' % (name, detail))


def no_exc(at, tag):
    if at.exception:
        for e in at.exception:
            check(tag, False, '%s' % getattr(e, 'value', e))
        return False
    check(tag, True)
    return True


def n_charts(at):
    """统计页面上的图表数量。

    兼容两种呈现：交互版 Plotly 图记作 type='plotly_chart'，
    无 plotly 时回退的静态 matplotlib 图记作 type='image'。
    """
    try:
        return sum(1 for e in at.main
                   if getattr(e, 'type', '') in ('image', 'plotly_chart'))
    except Exception:                                            # noqa: BLE001
        return -1


def main():
    at = AppTest.from_file(APP, default_timeout=900)
    at.run()
    no_exc(at, '启动')

    # ── 首页：默认态 ──
    print('\n=== 首页（默认态）===')
    at.sidebar.radio[0].set_value(PAGES[0]).run()
    no_exc(at, '首页 渲染')
    check('首页 有统计条', len(at.markdown) > 0, str(len(at.markdown)))

    # ── 首页：一键演示（4 种策略各跑一次）──
    print('\n=== 首页：一键演示 × 4 策略 ===')
    pol_opts = [o for o in at.sidebar.selectbox[2].options] if len(at.sidebar.selectbox) > 2 else []
    print('  可选策略：', pol_opts)
    for pol in pol_opts:
        at.sidebar.selectbox[2].set_value(pol).run()
        at.sidebar.button[0].click().run()
        ok = no_exc(at, '一键演示 [%s]' % pol)
        if ok:
            c = n_charts(at)
            check('  [%s] 出图数 ≥5' % pol, c >= 5, '实际 %d 张' % c)
            labels = [m.label for m in at.metric]
            check('  [%s] 四个指标齐全' % pol, len(labels) >= 4, str(labels[:6]))
            if pol == 'masac':
                check('  [%s] 有降级提示' % pol,
                      any('未能正常出动作' in w.value for w in at.warning),
                      str([w.value[:40] for w in at.warning]))

    # ── ① 数据导入 ──
    print('\n=== ① 数据导入 ===')
    at.sidebar.radio[0].set_value(PAGES[1]).run()
    no_exc(at, '① 渲染')
    check('① 有数据校验表', len(at.dataframe) >= 1, str(len(at.dataframe)))
    check('① 有指标卡', len(at.metric) >= 4, str(len(at.metric)))

    # ── ② 日前调度：3 种方法 ──
    print('\n=== ② 日前调度 × 3 方法 ===')
    at.sidebar.radio[0].set_value(PAGES[2]).run()
    no_exc(at, '② 渲染')
    methods = list(at.selectbox[0].options)
    print('  可选方法：', methods)
    for m in methods:
        at.selectbox[0].set_value(m).run()
        at.button[0].click().run()
        ok = no_exc(at, '② 运行 [%s]' % m)
        if ok:
            check('  [%s] 出图数 ≥2' % m, n_charts(at) >= 2, '实际 %d' % n_charts(at))
            check('  [%s] 指标 ≥3' % m, len(at.metric) >= 3, str(len(at.metric)))

    # ── ③ 日内滚动：2 种策略 × 2 档步数 ──
    print('\n=== ③ 日内滚动 ===')
    at.sidebar.radio[0].set_value(PAGES[3]).run()
    no_exc(at, '③ 渲染')
    pols = list(at.selectbox[0].options)
    print('  可选策略：', pols)
    for p in pols:
        at.selectbox[0].set_value(p).run()
        at.button[0].click().run()
        ok = no_exc(at, '③ 运行 [%s]' % p)
        if ok:
            check('  [%s] 出图数 ≥2' % p, n_charts(at) >= 2, '实际 %d' % n_charts(at))
            check('  [%s] 指标 4 个' % p, len(at.metric) >= 4, str(len(at.metric)))

    # ── ④ 结果分析 ──
    print('\n=== ④ 结果分析 ===')
    at.sidebar.radio[0].set_value(PAGES[4]).run()
    no_exc(at, '④ 渲染')
    check('④ 有汇总表或方法对比表', len(at.dataframe) >= 1, str(len(at.dataframe)))
    check('④ 有 CVaR 指标', any('CVaR' in m.label for m in at.metric),
          str([m.label for m in at.metric][:3]))
    # 调置信水平
    at.slider[-1].set_value(0.99).run()
    no_exc(at, '④ 调 α=0.99')

    # ── ⑤ 3D沙盘 ──
    print('\n=== ⑤ 3D沙盘 ===')
    at.sidebar.radio[0].set_value(PAGES[5]).run()
    no_exc(at, '⑤ 渲染')
    has_btn = any('同步到沙盘' in b.label for b in at.button)
    check('⑤ 有同步按钮（沙盘产物已就位）', has_btn,
          '缺失时先跑 scripts/sync_sandbox.py --build')
    if has_btn:
        at.button[0].click().run()
        ok = no_exc(at, '⑤ 跑仿真并同步')
        if ok:
            live = os.path.join(ROOT, 'app', 'static', 'sandbox', 'live_data.json')
            check('⑤ live_data.json 已生成', os.path.isfile(live))
            if os.path.isfile(live):
                with open(live, encoding='utf-8') as fh:
                    bundle = json.load(fh)
                names = {f['name'] for f in bundle['files']}
                core = {'contract.csv', 'dispatch.csv', 'price.csv',
                        'carbon.csv', 'metrics.json'}
                check('⑤ 核心 5 文件齐全', core.issubset(names), str(sorted(names)))

    # ── 侧栏交互 ──
    print('\n=== 侧栏参数 ===')
    at.sidebar.selectbox[0].set_value('load_peak').run()
    no_exc(at, '切换场景=负荷高峰日')
    at.sidebar.number_input[0].set_value(7).run()
    no_exc(at, '改随机种子=7')
    at.sidebar.slider[0].set_value(2.0).run()
    no_exc(at, '不确定集半径=2.0')
    at.sidebar.button[0].click().run()
    no_exc(at, '新参数下再次一键演示')
    # 图表只在首页渲染，切回首页再数
    at.sidebar.radio[0].set_value(PAGES[0]).run()
    no_exc(at, '切回首页查看结果')
    check('新参数下出图 ≥5', n_charts(at) >= 5, str(n_charts(at)))
    check('新参数下指标 4 个', len(at.metric) >= 4, str(len(at.metric)))

    # ── 汇总 ──
    print('\n' + '=' * 70)
    print('通过 %d 项' % OK)
    if FAIL:
        print('失败 %d 项：' % len(FAIL))
        for f in FAIL:
            print('   X ' + f)
    else:
        print('无失败项')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())