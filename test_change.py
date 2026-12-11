# -*- coding: utf-8 -*-
"""验证「变化能被检出」以及「通知写出来长什么样」。

方法：直接改状态文件里的文本（模拟页面真的变了），
再跑一轮，看它能不能检出、能不能说清楚多了什么。

不测这一半的后果：监控永远安静，你以为没问题，
真出事时才发现它压根不报警。
"""
import json
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import main
import state


def main_test():
    watches = [w for w in main.load_watches() if w.get("enabled", True)]
    if not watches:
        print("没有启用的监控项")
        return 1
    w = watches[0]
    name = w["name"]

    prev = state.load(name)
    if prev is None:
        print("先跑一次 main.py 建立基线")
        return 1

    old = prev["text"]
    print(f"当前基线: {len(old)} 字")
    print()

    # ---- 模拟变化：在开头插两行新内容，删掉一行旧的 ----
    lines = old.splitlines()
    fake_new = (
        ["【这是一条新公告】国务院办公厅关于某某某的通知",
         "【这是第二条新公告】关于某某工作的指导意见"]
        + lines[3:]          # 删掉原来的前 3 行，模拟内容更新
    )
    new_text = "\n".join(fake_new)
    print(f"模拟变化后: {len(new_text)} 字")
    print()

    # 先把「假的新内容」写进状态，再还原成旧的 → 这样下一轮就会检出变化
    state.save(name, new_text)
    # 但要让它以为上次是旧的，所以直接改回旧内容
    p = state._path(name)
    with open(p, "r", encoding="utf-8") as f:
        d = json.load(f)
    d["text"] = old
    d["digest"] = state.digest(old)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)

    # ---- 现在把页面本身换成新内容来跑 ----
    # 直接跑 check_one 用的还是真页面（没变），所以手工走一遍 diff
    changed, detail = state.diff(old, new_text)
    print("=== 变化检测 ===")
    print(f"  检出变化: {changed}")
    print(f"  说明:")
    for ln in detail.splitlines():
        print(f"    {ln}")

    if not changed:
        print("\n✗ 没检出变化 —— 这是严重 bug")
        return 1

    # ---- 验证通知文案 ----
    fake_results = [{
        "name": name, "url": w["url"], "status": "ok",
        "changed": True, "detail": detail, "error": "",
    }]
    title, body = main.build_message(fake_results)
    print()
    print("=== 推送出去会是这样 ===")
    print(f"  标题: {title}")
    print(f"  正文:")
    for ln in (body or "").splitlines():
        print(f"    {ln}")

    print()
    print("✓ 变化检出 + 通知生成 都正常")
    return 0


if __name__ == "__main__":
    sys.exit(main_test())
