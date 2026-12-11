# -*- coding: utf-8 -*-
"""存上次看到的什么样，并说清楚「这次哪里不一样」。

判断「变了」很容易：比个 hash 就行。
难的是两件事：
  1. 别误报 —— 页面上那些每次都变的东西（日期、浏览数、广告位）不能算变化
  2. 别只说「变了」—— 要说「多了哪几条」，不然收到通知还得自己去找
"""
import hashlib
import json
import os
import re
from datetime import datetime

STATE_DIR = os.getenv("STATE_DIR", "state")


def _path(name):
    safe = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", name)[:80]
    return os.path.join(STATE_DIR, f"{safe}.json")


def digest(text):
    """内容指纹。换行符统一，避免 CRLF/LF 差异造成假变化。"""
    norm = text.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def load(name):
    """读上次的状态。没有就返回 None（第一次跑）。"""
    p = _path(name)
    if not os.path.exists(p):
        return None
    try:
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        # 状态文件坏了就当第一次 —— 总比整个监控挂掉好
        return None


def save(name, text, extra=None):
    """存这次的状态。原子写，中途断电不会写坏。"""
    os.makedirs(STATE_DIR, exist_ok=True)
    p = _path(name)
    data = {
        "name": name,
        "digest": digest(text),
        "text": text,
        "seen_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    if extra:
        data.update(extra)

    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, p)
    return data["digest"]


def _lines(text):
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def diff(old_text, new_text, max_items=8):
    """说清楚变了什么。

    返回 (变了没, 说明文字)。

    只报「新增行」和「消失行」，不报「修改行」——
    对列表类页面（公告、招标），新增行就是最有用的信息；
    而「修改行」在归一化之后本来就少见。
    """
    old_set = set(_lines(old_text))
    new_set = set(_lines(new_text))

    added = [ln for ln in _lines(new_text) if ln not in old_set]
    removed = [ln for ln in _lines(old_text) if ln not in new_set]

    if not added and not removed:
        return False, ""

    parts = []
    if added:
        parts.append(f"新增 {len(added)} 行")
    if removed:
        parts.append(f"消失 {len(removed)} 行")

    detail = []
    for ln in added[:max_items]:
        detail.append(f"+ {ln[:100]}")
    if len(added) > max_items:
        detail.append(f"+ …（还有 {len(added) - max_items} 行新增）")

    for ln in removed[:max(0, max_items - len(added))]:
        detail.append(f"- {ln[:100]}")

    return True, " · ".join(parts) + "\n\n" + "\n".join(detail)


def history(name, limit=20):
    """看某个监控项的历史变化次数。

    状态文件只存最新一次 —— 要完整历史得靠日志。
    这里给个轻量版的「变了多少次」。
    """
    p = _path(name)
    if not os.path.exists(p):
        return []
    with open(p, "r", encoding="utf-8") as f:
        d = json.load(f)
    return [{"seen_at": d.get("seen_at"), "digest": d.get("digest")}][:limit]
