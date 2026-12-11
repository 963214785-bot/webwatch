# -*- coding: utf-8 -*-
"""选择器探测器 —— 给一个网址，帮你找出该盯哪一块。

为什么需要这个工具：
    配监控最难的一步不是写代码，是「这个页面的哪一块才是我要的」。
    自己翻 F12 也行，但你得懂 CSS 选择器。
    这个工具把候选全列出来，你挑一个就行。

用法：
    python probe.py https://example.com/news
"""
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import fetch
from bs4 import BeautifulSoup


# 这些标签基本不可能是「要监控的内容」
SKIP_TAGS = {"html", "body", "head", "script", "style", "nav", "footer",
             "header", "aside", "meta", "link", "noscript", "svg", "form"}


def _stable_classes(tag):
    """只保留看起来稳定的 class。

    带数字/哈希的 class（col-md-6、css-1x2y3z）多半是框架生成的，
    改版就变，选它做监控等于给自己埋雷。
    """
    out = []
    for c in (tag.get("class") or []):
        if len(c) < 3 or len(c) > 40:
            continue
        # 纯哈希风格（css-abc123 / _1a2b3c / sc-bdVaJa）
        if any(c.startswith(p) for p in ("css-", "sc-", "_", "jsx-")):
            continue
        # col-md-6 / row-3 这类栅格类
        if c.split("-")[0] in ("col", "row", "grid", "container"):
            continue
        out.append(c)
    return out


def _is_chrome(tag):
    """导航/页脚/侧栏这类「页面骨架」，不是内容。"""
    word = " ".join([str(tag.get("id") or "")] + [str(c) for c in (tag.get("class") or [])])
    word = word.lower()
    for bad in ("nav", "footer", "header", "menu", "breadcrumb", "copyright",
                "sidebar", "topbar", "toolbar", "pagination", "share"):
        if bad in word:
            return True
    return False


def _score(tag, text_len):
    """猜这块像不像「我们要盯的内容列表」。

    两个信号：
      同构度  直接子元素里同一种标签占多少 —— 列表页都是「一堆同样的条目」
      链占比  链接文字占总文字的多少 —— 导航区几乎全是链接，内容是标题+摘要

    只有同构度是不够的：<ul><li><a> 也是同构的，那就是导航。
    所以要用「链占比」把纯链接区压下去。
    """
    kids = tag.find_all(True, recursive=False)
    if len(kids) < 2:
        return 0.0, 0, 0.0

    from collections import Counter
    names = Counter(k.name for k in kids)
    _, top_n = names.most_common(1)[0]
    homogeneity = top_n / len(kids)

    link_len = sum(len(a.get_text(" ", strip=True)) for a in tag.find_all("a"))
    link_ratio = link_len / max(text_len, 1)

    # 同构条目越多越像列表；链接占比越高越像导航
    raw = homogeneity * min(len(kids), 40)
    penalty = link_ratio ** 2
    return raw * (1 - penalty), len(kids), link_ratio


def _selector_of(tag):
    """给一个标签编一个尽量稳定的选择器。"""
    # id 最稳，但带数字的 id 多半也是生成的
    tid = tag.get("id")
    if tid and len(tid) < 40 and not tid.isdigit():
        return f"#{tid}"

    for c in _stable_classes(tag):
        return f".{c}"

    # 兜底：用标签名 + 某个能定位的父级
    parent = tag.parent
    if parent and parent.name not in SKIP_TAGS:
        pid = parent.get("id")
        if pid:
            return f"#{pid} > {tag.name}"
        for c in _stable_classes(parent):
            return f".{c} {tag.name}"

    return tag.name


COLORS = [
    "#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4",
    "#008080", "#9a6324", "#800000", "#808000", "#000075",
    "#e6a8d7", "#46f0f0",
]


def save_highlighted(r_html, cands, out_path, url, top):
    """存一份「每一块都标了号」的网页。

    为什么要这个：结构启发式猜不准。
    政府网首页我猜出来第一名是页脚链接 —— 机器不知道你要看什么，
    但你自己一眼就认得出来。

    所以别让程序替你选，让它把选项画出来。
    """
    soup = BeautifulSoup(r_html, "html.parser")
    for t in soup(["script", "style", "noscript", "svg"]):
        t.decompose()

    picked = cands[:top]
    for i, c in enumerate(picked, 1):
        try:
            el = soup.select_one(c["sel"])
        except Exception:                             # noqa: BLE001
            continue
        if el is None:
            continue
        color = COLORS[(i - 1) % len(COLORS)]
        el["style"] = (f"outline:3px solid {color} !important;"
                       f"outline-offset:-3px !important;"
                       f"position:relative !important;")
        badge = soup.new_tag("span")
        badge.string = f" [{i}] "
        badge["style"] = (
            f"position:absolute !important;top:0;left:0;z-index:99999;"
            f"background:{color};color:#fff;font:bold 14px/1.4 sans-serif;"
            f"padding:1px 5px;border-radius:0 0 4px 0;"
        )
        el.insert(0, badge)

    legend = " | ".join(
        f'<span style="color:{COLORS[(i - 1) % len(COLORS)]};font-weight:bold">'
        f'[{i}] {c["sel"]}</span>'
        for i, c in enumerate(picked, 1)
    )
    if soup.body is None:
        return None

    # 踩过的坑：一开始用 banner.string = legend 来塞这段 HTML，
    # BeautifulSoup 会把 <span> 当纯文本转义掉 —— 打开页面看到的是
    # 一堆 "<span style=..." 源码。要塞 HTML 就得用 .append(片段)。
    from html import escape as _esc
    banner_html = (
        '<div style="position:fixed;top:0;left:0;right:0;z-index:999999;'
        'background:#111;color:#eee;font:13px/1.7 monospace;'
        'padding:8px 12px;max-height:45%;overflow:auto;'
        'white-space:pre-wrap;word-break:break-all">'
        f'目标页: {_esc(url)}<br><br>{legend}'
        '</div>'
    )
    banner_el = BeautifulSoup(banner_html, "html.parser").div
    soup.body.insert(0, banner_el)

    html = str(soup)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    return out_path


def probe(url, top=12, out_html=None):
    print(f"抓取: {url}")
    r = fetch.fetch(url, timeout=25, retries=1)
    print(f"  HTTP {r.status}  {len(r.html)} 字节  {r.elapsed:.2f}s")
    if r.final_url.rstrip("/") != url.rstrip("/"):
        print(f"  ⚠ 被重定向到: {r.final_url}")
        print(f"    （配置里的 must_have 就是防这个的）")
    print()

    soup = BeautifulSoup(r.html, "html.parser")
    for t in soup(["script", "style", "noscript", "svg"]):
        t.decompose()

    # 候选 = 有实际文本内容、不是整页容器的元素
    cands = []
    seen_sel = set()
    for tag in soup.find_all(True):
        if tag.name in SKIP_TAGS:
            continue
        if _is_chrome(tag):
            continue
        text = tag.get_text(" ", strip=True)
        n = len(text)
        if n < 30:                       # 太短的没意义
            continue
        sel = _selector_of(tag)
        if sel in seen_sel:              # 同一个选择器只报一次
            continue

        score, kid_n, link_ratio = _score(tag, n)
        if score <= 0:
            continue
        seen_sel.add(sel)

        cands.append({
            "sel": sel,
            "tag": tag.name,
            "text": n,
            "score": score,
            "kids": kid_n,
            "link": link_ratio,
            "sample": text[:46],
        })

    # 按「像不像一个内容列表」排序
    cands.sort(key=lambda x: x["score"], reverse=True)

    print(f"候选选择器（共 {len(cands)} 个，按「像不像内容列表」排序）：")
    print()
    for i, c in enumerate(cands[:top], 1):
        hint = "列表" if c["kids"] >= 3 else "单块"
        print(f"  [{i:2d}] {c['sel']}")
        print(f"       {c['tag']}  {c['text']} 字  子元素 {c['kids']} 个  "
              f"链接占比 {c['link']:.0%}  得分 {c['score']:.1f}  [{hint}]")
        print(f"       例: {c['sample']}")
        print()

    # 直接给出可粘贴的配置
    if cands:
        best = cands[0]["sel"]
        print("=" * 62)
        print("直接粘进 watch.json（挑一个改）：")
        print()
        print("  - name: 换个你能认出的名字")
        print(f"    url: {url}")
        print(f"    selector: \"{best}\"")
        print("    must_have: \"页面上一定有的一句话\"   # 防被重定向")
        print("    enabled: true")
        print()

    # 存一份带高亮的页面 —— 排序可能不准，你自己看最准
    if out_html:
        try:
            save_highlighted(r.html, cands, out_html, url, top)
            print(f"已经存了一份带标记的页面：{out_html}")
            print("用浏览器打开，每个候选块都有彩框和编号，看哪个是你要的。")
        except Exception as e:                        # noqa: BLE001
            print(f"高亮页生成失败（不影响上面的结果）：{e}")

    return 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if not args:
        print(__doc__)
        sys.exit(1)

    url = args[0]
    # 默认存到当前目录，文件名带上域名
    from urllib.parse import urlparse
    host = urlparse(url).netloc.replace(":", "_") or "page"
    out = f"probe-{host}.html"

    try:
        sys.exit(probe(url, out_html=out))
    except fetch.FetchError as e:
        print(f"抓取失败: {e}")
        sys.exit(1)
