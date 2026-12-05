# -*- coding: utf-8 -*-
"""把 3D 沙盘构建产物同步到 Streamlit 静态目录（app/static/sandbox/）。

仿真平台「⑤ 3D沙盘」页通过 iframe 嵌入该目录下的 index.html。
修改 frontend3d 源码后重新构建并同步：

    cd frontend3d
    npm install          # 首次
    npm run build
    cd ..
    .\\.venv\\Scripts\\python.exe scripts/sync_sandbox.py

或一步完成（需要 node/npm 在 PATH 中）：

    .\\.venv\\Scripts\\python.exe scripts/sync_sandbox.py --build

同步只替换 index.html 与 assets/，保留平台写入的 live_data.json。
"""
import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'frontend3d', 'dist')
DEST = os.path.join(ROOT, 'app', 'static', 'sandbox')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', action='store_true',
                    help='先在 frontend3d 里执行 npm run build')
    args = ap.parse_args()

    if args.build:
        fe = os.path.join(ROOT, 'frontend3d')
        if not os.path.isdir(os.path.join(fe, 'node_modules')):
            print('[1/2] npm install …')
            subprocess.run('npm install --no-audit --no-fund', cwd=fe,
                           shell=True, check=True)
        print('[2/2] npm run build …')
        subprocess.run('npm run build', cwd=fe, shell=True, check=True)

    if not os.path.isfile(os.path.join(SRC, 'index.html')):
        print('错误：frontend3d/dist/index.html 不存在。'
              '先执行 npm run build，或加 --build。')
        return 1

    os.makedirs(DEST, exist_ok=True)
    # 只替换构建产物本身，保留 live_data.json 等运行时文件
    old_assets = os.path.join(DEST, 'assets')
    if os.path.isdir(old_assets):
        shutil.rmtree(old_assets)
    shutil.copytree(os.path.join(SRC, 'assets'), old_assets)
    shutil.copy2(os.path.join(SRC, 'index.html'),
                 os.path.join(DEST, 'index.html'))
    n = sum(len(fs) for _, _, fs in os.walk(DEST))
    print('完成：%s（%d 个文件）' % (DEST, n))
    return 0


if __name__ == '__main__':
    sys.exit(main())