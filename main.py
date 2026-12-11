# -*- coding: utf-8 -*-
"""网页变化监控 —— 盯住网页上的一小块，变了就通知你。

用法：
    python main.py                # 跑一轮（cron 里就这么调）
    python main.py --dry          # 只看现在什么样，不写状态、不推送
    python main.py --verbose      # 打印每个监控项的完整内容

配置文件：watch.json
第一次跑只建立基线，不会推送。
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import extract
import fetch
import notify
import state

WATCH_FILE = os.getenv("WATCH_FILE", "watch.json")
# 两个监控项之间歇多久。不是为了绕过限制，是不想给对方服务器添压力。
GAP_SECONDS = float(os.getenv("GAP_SECONDS", "3"))


def log(msg):
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def _strip_comments(text):
    """剥掉整行的 # 注释。

    标准 JSON 不支持注释，但配置文件没注释就是天书 ——
    谁都得猜 selector 是干啥的。

    只剥「整行以 # 开头」的，行尾注释不支持：
    因为字符串里也可能有 #，区分起来容易出错，
    不如定个简单规矩。要写注释就单独占一行。
    """
    keep = []
    for ln in text.splitlines():
        if ln.lstrip().startswith("#"):
            continue
        keep.append(ln)
    return "\n".join(keep)


def load_watches(path=WATCH_FILE):
    if not os.path.exists(path):
        raise SystemExit(f"找不到配置文件 {path}")
    with open(path, "r", encoding="utf-8") as f:
        raw = f.read()
    try:
        cfg = json.loads(_strip_comments(raw))
    except json.JSONDecodeError as e:
        # 把出错位置说清楚 —— 「期待值 line 1 column 1」这种提示等于没说
        lines = raw.splitlines()
        ln = e.lineno
        hint = ""
        if 1 <= ln <= len(lines):
            hint = f"\n  第 {ln} 行: {lines[ln - 1][:90]}"
        raise SystemExit(
            f"{path} 不是合法 JSON：{e.msg}{hint}\n"
            f"  常见原因：少了逗号、多了尾逗号、用了单引号、"
            f"或者写成了 YAML（那需要冒号后面加引号和大括号）"
        ) from e

    ws = cfg.get("watches", [])
    if not ws:
        raise SystemExit(f"{path} 里没有 watches")
    return ws


def check_one(w, dry=False, verbose=False):
    """检查一个监控项。返回 dict 描述结果。

    绝不抛异常 —— 一个项挂了不能影响其他的。
    """
    name = w.get("name") or w.get("url", "?")
    url = w.get("url", "")
    selector = w.get("selector") or None
    ignore = w.get("ignore") or []
    mode = w.get("mode", "text")
    must_have = w.get("must_have")

    out = {"name": name, "url": url, "status": "ok", "changed": False,
           "detail": "", "error": ""}

    # ---- 抓 ----
    try:
        r = fetch.fetch(url, log=log)
    except fetch.FetchError as e:
        out["status"] = "fetch_fail"
        out["error"] = str(e)
        return out

    # 被重定向到首页了？（宁可达不到也不误报）
    if r.final_url.rstrip("/") != url.rstrip("/"):
        out.setdefault("notes", []).append(f"被重定向到 {r.final_url}")

    if must_have and must_have not in r.html:
        out["status"] = "guard_fail"
        out["error"] = f"页面里找不到约定内容 {must_have!r}（可能改版或被重定向）"
        return out

    # ---- 提取 ----
    try:
        text = extract.extract(r.html, selector=selector,
                               ignore=ignore, mode=mode)
    except extract.ExtractError as e:
        out["status"] = "extract_fail"
        out["error"] = str(e)
        return out

    if not text.strip():
        out["status"] = "extract_fail"
        out["error"] = "提取出来的内容是空的"
        return out

    out["length"] = len(text)
    if verbose:
        out["preview_all"] = text

    # ---- 比 ----
    prev = state.load(name)
    if prev is None:
        out["status"] = "baseline"
        out["detail"] = f"第一次抓，建立基线（{len(text)} 字）"
        if not dry:
            state.save(name, text)
        return out

    old = prev.get("text", "")
    if state.digest(old) == state.digest(text):
        out["detail"] = "没变化"
        if not dry:
            # 时间戳还是要更新 —— 这样能看出来「最后确认还在」是啥时候
            state.save(name, text)
        return out

    changed, detail = state.diff(old, text)
    out["changed"] = True
    out["detail"] = detail or "内容变了（但没看出具体差异）"
    out["old_len"] = len(old)
    if not dry:
        state.save(name, text)
    return out


def build_message(results):
    """把这一轮的「变了」拼成一条通知。

    一条消息说完全部 —— 十个监控项各推一条会把人烦死。
    """
    changed = [r for r in results if r["changed"]]
    bad = [r for r in results if r["status"] in
           ("fetch_fail", "extract_fail", "guard_fail")]

    if not changed and not bad:
        return None, None

    if changed:
        title = f"🔔 {len(changed)} 个监控项有更新"
    else:
        title = f"⚠️ {len(bad)} 个监控项检查失败"

    lines = []
    for r in changed:
        lines.append(f"### {r['name']}")
        lines.append(f"{r['url']}")
        lines.append("")
        lines.append(r["detail"])
        lines.append("")

    if bad:
        lines.append("---")
        lines.append("**检查失败**（不是没变化，是没查成）：")
        for r in bad:
            lines.append(f"- {r['name']}：{r['error']}")

    return title, "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true", help="只看现在什么样，不写状态不推送")
    ap.add_argument("--verbose", action="store_true", help="打印完整内容")
    ap.add_argument("--only", help="只跑名字匹配这个的项")
    args = ap.parse_args()

    watches = [w for w in load_watches() if w.get("enabled", True)]
    if args.only:
        watches = [w for w in watches if args.only in (w.get("name") or "")]

    if not watches:
        log("没有启用的监控项（watch.json 里 enabled 都是 false？）")
        return 0

    log(f"开始检查 {len(watches)} 个监控项")
    results = []
    for i, w in enumerate(watches):
        name = w.get("name") or w.get("url", "?")
        log(f"  [{i + 1}/{len(watches)}] {name}")
        r = check_one(w, dry=args.dry, verbose=args.verbose)
        results.append(r)

        icon = {"ok": "✓", "baseline": "○", "fetch_fail": "✗",
                "extract_fail": "✗", "guard_fail": "✗"}.get(r["status"], "?")
        if r["changed"]:
            log(f"      {icon} 变了！{r['detail'].splitlines()[0] if r['detail'] else ''}")
        elif r["error"]:
            log(f"      {icon} {r['error']}")
        else:
            log(f"      {icon} {r['detail']}")

        if args.verbose and r.get("preview_all"):
            for ln in r["preview_all"].splitlines()[:20]:
                log(f"        | {ln[:80]}")

        if i < len(watches) - 1:
            time.sleep(GAP_SECONDS)

    # 汇总
    changed = sum(1 for r in results if r["changed"])
    bad = sum(1 for r in results if r["status"] in
              ("fetch_fail", "extract_fail", "guard_fail"))
    base = sum(1 for r in results if r["status"] == "baseline")
    log(f"完成：{changed} 个变化 / {bad} 个失败 / {base} 个新建基线 / "
        f"共 {len(results)} 个")

    title, body = build_message(results)
    if title:
        if args.dry:
            log("（--dry 模式，不推送）")
            print()
            print(title)
            print(body)
        else:
            ok, msg = notify.send(title, body)
            log(f"推送{'成功' if ok else '失败'}：{msg}")

    # 有失败就用非 0 退出码，cron 那层能看出来
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
