# -*- coding: utf-8 -*-
"""自测：不联网也能跑，验证核心逻辑没坏。

    python test_core.py

测的是三件事：
  1. 归一化能不能把「每次都变的东西」抹干净（决定会不会误报）
  2. diff 能不能说清楚变了什么（决定通知有没有用）
  3. 状态存取是不是原子的、坏了能不能自愈
"""
import json
import os
import shutil
import sys
import tempfile

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# 用临时目录做状态，别污染真的
_TMP = tempfile.mkdtemp()
os.environ["STATE_DIR"] = _TMP

import extract
import state


def check(cond, msg, ok_list, ng_list):
    if cond:
        ok_list.append(msg)
        print(f"  ✓ {msg}")
    else:
        ng_list.append(msg)
        print(f"  ✗ {msg}")


def main():
    ok, ng = [], []

    # ---------- 1. 归一化 ----------
    print("=== 归一化（会不会误报就看这里）===")

    html1 = """<html><body>
      <div class="list">
        <p>关于某某工作的通知</p>
        <p>2026-12-11 10:30</p>
        <p>阅读 1234 次</p>
        <script>var token="abc123";</script>
      </div>
    </body></html>"""

    # 同样的内容，只有日期、时间、浏览数、随机 token 变了
    html2 = """<html><body>
      <div class="list">
        <p>关于某某工作的通知</p>
        <p>2026-12-12 09:05</p>
        <p>阅读 8899 次</p>
        <script>var token="zzz999";</script>
      </div>
    </body></html>"""

    t1 = extract.extract(html1, selector=".list")
    t2 = extract.extract(html2, selector=".list")
    check(t1 == t2, f"日期/时间/浏览数/script 都被抹掉了（{t1!r}）", ok, ng)
    check("abc123" not in t1, "script 里的内容没混进来", ok, ng)

    # 真内容变了，必须能看出来
    html3 = html1.replace("关于某某工作的通知", "关于某某工作的通知（修订）")
    t3 = extract.extract(html3, selector=".list")
    check(t3 != t1, "真内容变了能看出来", ok, ng)

    # ignore 正则生效
    html4 = '<div class="x">广告位 A77 正文内容</div>'
    t4 = extract.extract(html4, selector=".x", ignore=[r"A\d+"])
    check("A77" not in t4 and "正文内容" in t4, "自定义 ignore 正则生效", ok, ng)

    # 选择器选不中 -> 必须报错，不能静默返回空（否则会被当成「没变化」）
    try:
        extract.extract("<div>hi</div>", selector=".nope")
        check(False, "选择器选不中要抛错", ok, ng)
    except extract.ExtractError:
        check(True, "选择器选不中会抛错（不会静默当没变化）", ok, ng)

    # ---------- 2. diff ----------
    print()
    print("=== diff（通知里说清变了什么）===")
    old = "第一条公告\n第二条公告\n第三条公告"
    new = "第一条公告\n第二条公告\n【新】第四条公告"
    changed, detail = state.diff(old, new)
    check(changed, "有变化时 changed=True", ok, ng)
    check("第四条公告" in detail, "新增内容出现在说明里", ok, ng)
    check("第三条公告" in detail, "消失的内容也报出来", ok, ng)

    same_c, _ = state.diff("a\nb", "a\nb")
    check(not same_c, "完全一样时 changed=False", ok, ng)

    # 行序变了但内容一样 -> 不该算变化（列表页排序抖动不该报警）
    order_c, _ = state.diff("a\nb\nc", "c\nb\na")
    check(not order_c, "只是顺序变了不算变化", ok, ng)

    # ---------- 3. 状态存取 ----------
    print()
    print("=== 状态存取 ===")
    state.save("测试项", "内容是 A")
    got = state.load("测试项")
    check(got and got["text"] == "内容是 A", "存了能读回来", ok, ng)

    check(state.load("从来没存过的") is None, "没存过返回 None（等于第一次跑）", ok, ng)

    # 状态文件写坏了要能自愈，不能整轮挂掉
    p = state._path("测试项")
    with open(p, "w", encoding="utf-8") as f:
        f.write("{这不是合法JSON")
    check(state.load("测试项") is None, "状态文件坏了当第一次处理（不崩）", ok, ng)

    # 名字里有特殊字符也不能出目录
    state.save("../../etc/passwd", "x")
    files = os.listdir(_TMP)
    check(all(".." not in f for f in files), "监控项名字不会穿越出状态目录", ok, ng)

    # ---------- 汇总 ----------
    print()
    print(f"结果: {len(ok)} 过 / {len(ng)} 挂")
    shutil.rmtree(_TMP, ignore_errors=True)
    return 0 if not ng else 1


if __name__ == "__main__":
    sys.exit(main())
