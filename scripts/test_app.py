# -*- coding: utf-8 -*-
"""用 Streamlit 官方 AppTest 逐页验证：切页面 + 点按钮 + 抓异常。

运行：python scripts/test_app.py
"""
import os
import sys

from streamlit.testing.v1 import AppTest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, 'app', 'streamlit_app.py')

PAGES = ['🏠 首页', '① 数据导入', '② 日前调度', '③ 日内滚动', '④ 结果分析']


def check(at, tag):
    if at.exception:
        print('[FAIL] %s 异常：' % tag)
        for e in at.exception:
            print('   ', e.value)
        return False
    print('[ OK ] %s' % tag)
    return True


def main():
    ok = True
    at = AppTest.from_file(APP, default_timeout=600)
    at.run()
    ok &= check(at, '首页渲染')
    print('     指标：', [m.label for m in at.metric][:4])

    # 首页的一键演示（侧栏第一个按钮）
    at.sidebar.button[0].click().run()
    ok &= check(at, '首页 · 一键演示')
    if at.metric:
        print('     结果：', [(m.label, m.value) for m in at.metric][:6])

    for p in PAGES[1:3]:
        at.sidebar.radio[0].set_value(p).run()
        ok &= check(at, p + '（渲染）')

    # ② 日前调度：点运行
    at.sidebar.radio[0].set_value(PAGES[2]).run()
    if len(at.button) > 0:
        at.button[0].click().run()
        ok &= check(at, '② 日前调度（点击运行）')
        print('     指标：', [(m.label, m.value) for m in at.metric][:3])

    # ③ 日内滚动：点开始
    at.sidebar.radio[0].set_value(PAGES[3]).run()
    ok &= check(at, '③ 日内滚动（渲染）')
    if len(at.button) > 0:
        at.button[0].click().run()
        ok &= check(at, '③ 日内滚动（点击开始）')
        print('     指标：', [(m.label, m.value) for m in at.metric][:4])

    # ④ 结果分析
    at.sidebar.radio[0].set_value(PAGES[4]).run()
    ok &= check(at, '④ 结果分析')
    print('     指标：', [(m.label, m.value) for m in at.metric][:2])

    print('\n结论：', '全部通过' if ok else '存在失败项')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
