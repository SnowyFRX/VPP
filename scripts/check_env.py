r"""环境自检：确认用的是项目 .venv，且依赖齐全，再跑一遍基线检查。

用法（必须在项目根目录，用 .venv 的解释器）：
    .\.venv\Scripts\python.exe scripts/check_env.py

退出码：0 = 环境与基线都正常；1 = 有问题。
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXPECTED_VENV = os.path.join(ROOT, '.venv')

REQUIRED = [
    ('numpy', '1.26'),
    ('scipy', '1.11'),
    ('pandas', '2.0'),
    ('matplotlib', '3.7'),
    ('yaml', '6.0'),
    ('streamlit', '1.30'),
    ('pytest', '7.4'),
]
OPTIONAL = ['gymnasium', 'pandapower', 'torch']

ok = True


def line(msg):
    print(msg)


line('=' * 66)
line('环境自检')
line('=' * 66)

# ── 1. 解释器是否正确 ────────────────────────────────
exe = sys.executable
line('\n[1] 解释器')
line('    当前: %s' % exe)
line('    版本: %s' % sys.version.split()[0])
if os.path.normcase(os.path.abspath(exe)).startswith(
        os.path.normcase(os.path.abspath(EXPECTED_VENV))):
    line('    [OK] 正在使用项目 .venv')
else:
    ok = False
    line('    [FAIL] 不是项目 .venv！请改用：')
    line('           %s' % os.path.join(EXPECTED_VENV, 'Scripts', 'python.exe'))
    line('           若 .venv 不存在，见 HANDOVER.md 第 1.2 节重建。')

# ── 2. 依赖 ─────────────────────────────────────────
line('\n[2] 依赖')
for mod, min_ver in REQUIRED:
    try:
        m = __import__(mod)
        ver = getattr(m, '__version__', '?')
        line('    [OK]   %-12s %s' % (mod, ver))
    except Exception as e:                                   # noqa: BLE001
        ok = False
        line('    [FAIL] %-12s 缺失 (%s) — 需要 >= %s' % (mod, type(e).__name__, min_ver))

line('\n    [可选] 缺失不影响运行：')
for mod in OPTIONAL:
    try:
        m = __import__(mod)
        line('    -      %-12s %s' % (mod, getattr(m, '__version__', '?')))
    except Exception:                                        # noqa: BLE001
        line('    -      %-12s 未安装' % mod)

if not ok:
    line('\n依赖不全，停止。请先按 HANDOVER.md 第 1.2 节装齐依赖。')
    sys.exit(1)

# ── 3. 基线检查 ─────────────────────────────────────
line('\n[3] 基线检查（可能要 1-2 分钟）')
env = dict(os.environ, PYTHONIOENCODING='utf-8')
checks = [
    ('单元测试', [exe, '-m', 'pytest', 'tests', '-q'], 'passed'),
    ('audit_all', [exe, 'scripts/audit_all.py'], '无失败项'),
    ('audit_semantic', [exe, 'scripts/audit_semantic.py'], '无失败项'),
    ('audit_ui', [exe, 'scripts/audit_ui.py'], '无失败项'),
]
for name, cmd, expect in checks:
    r = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True,
                       encoding='utf-8', errors='replace')
    out = (r.stdout or '') + (r.stderr or '')
    good = (r.returncode == 0) and (expect in out)
    line('    %s %-14s %s' % ('[OK]  ' if good else '[FAIL]', name,
                             '通过' if good else '未通过，见下方输出'))
    if not good:
        ok = False
        tail = [x for x in out.splitlines() if x.strip()][-8:]
        for t in tail:
            line('           ' + t)

line('\n' + '=' * 66)
if ok:
    line('结论：环境与基线都正常，可以开始工作。')
    line('提醒：先读 HANDOVER.md 第 6 节「踩过的坑」再改代码。')
else:
    line('结论：有问题，先解决再改代码。')
line('=' * 66)
sys.exit(0 if ok else 1)