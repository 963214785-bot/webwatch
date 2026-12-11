# -*- coding: utf-8 -*-
"""从 HTML 里抠出「要盯的那块」，并归一化成可比较的纯文本。

这个模块是整个项目的地基。
判断「变没变」的准确率，八成取决于这里归一化做得好不好。

一句话原则：**只留人有意义的内容，抹掉一切每次刷新都会变的东西。**
"""
import json
import re

try:
    from bs4 import BeautifulSoup
except ImportError:                                  # pragma: no cover
    BeautifulSoup = None


class ExtractError(Exception):
    """选择器没选中东西。多半是页面改版了 —— 这要告警，不是「没变化」。"""


# 默认抹掉的东西。这些即使没配 ignore 也不该触发通知。
DEFAULT_IGNORE = [
    r"\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?",           # 各种日期写法
    r"\d{1,2}:\d{2}(:\d{2})?",                       # 时间
    # 计数有两种写法，方向不一样，必须分开写：
    #   「阅读 1234 次」—— 中文习惯，词在前
    #   「1234 阅读」  —— 有些站把数字放前面
    # 第一版只写了后一种，结果「阅读 1234 次」漏网，
    # 每轮都拿它当变化，误报。自测抓到的。
    r"(阅读|浏览|围观|点击|点赞|评论|收藏|分享)\s*[:：]?\s*\d+\s*(次|人|万)?",
    r"\d+\s*(次|人|万)?\s*(阅读|浏览|围观|点击|点赞|评论|收藏|分享)",
    r"\d+\s*秒前|\d+\s*分钟前|\d+\s*小时前|\d+\s*天前",  # 相对时间
    r"[\s\u3000]+",                                  # 所有空白（最后一步做）
]


def _strip_scripts(soup):
    """去掉不可能有意义的标签。

    script/style/noscript 里的内容既不是给人看的，
    还经常带随机 token（每次刷新都变），必须干掉。
    """
    for tag in soup(["script", "style", "noscript", "svg", "iframe"]):
        tag.decompose()
    return soup


def _normalize(text, ignore=None):
    """归一化：先把 ignore 里的东西全抹成空，再压空白。"""
    if not text:
        return ""
    for pat in DEFAULT_IGNORE[:-1]:                  # 空白留到最后单独压
        text = re.sub(pat, "", text)
    for pat in (ignore or []):
        try:
            text = re.sub(pat, "", text)
        except re.error:
            # 用户写错正则不该让整个监控挂掉
            pass
    # 统一换行 + 去掉首尾空行
    lines = [ln.strip() for ln in text.splitlines()]
    lines = [ln for ln in lines if ln]
    return "\n".join(lines)


def extract(html, selector=None, ignore=None, mode="text"):
    """从 HTML 里取出要比较的内容。

    selector 为空   -> 取整页 body 文本（适合接口返回、纯文本页）
    selector 有值   -> 取所有匹配元素的文本，按顺序拼
    mode=json       -> 不走 HTML 解析，直接按 JSON 规范化
    """
    if mode == "json":
        return _extract_json(html, ignore)

    if BeautifulSoup is None:
        raise ExtractError(
            "缺 beautifulsoup4。装一下：pip install beautifulsoup4"
        )

    soup = BeautifulSoup(html, "html.parser")
    _strip_scripts(soup)

    if not selector:
        root = soup.body or soup
        return _normalize(root.get_text("\n"), ignore)

    try:
        nodes = soup.select(selector)
    except Exception as e:                            # noqa: BLE001
        raise ExtractError(f"选择器写错了: {selector!r} -> {e}") from e

    if not nodes:
        raise ExtractError(
            f"选择器 {selector!r} 一个元素都没选中 —— 页面可能改版了。"
            f"（整页长度 {len(html)} 字节）"
        )

    parts = []
    for n in nodes:
        # 先跑一遍默认清理，再取文本
        _strip_scripts(n) if hasattr(n, "select") else None
        t = n.get_text("\n") if hasattr(n, "get_text") else str(n)
        t = _normalize(t, ignore)
        if t:
            parts.append(t)

    return "\n".join(parts)


def _extract_json(text, ignore):
    """JSON 模式：解析后按 key 排序重新序列化。

    为什么要重新序列化而不是直接比原文 ——
    接口返回的字段顺序、缩进、空格可能变，但内容没变。
    重新序列化能抹掉这层噪声。
    """
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ExtractError(f"返回的不是合法 JSON: {e}") from e

    # 抹掉常见的时间戳字段（否则每次都算「变了」）
    def scrub(obj):
        if isinstance(obj, dict):
            return {k: scrub(v) for k, v in sorted(obj.items())
                    if not re.search(r"time|date|timestamp|ts$", k, re.I)}
        if isinstance(obj, list):
            return [scrub(x) for x in obj]
        return obj

    clean = json.dumps(scrub(data), ensure_ascii=False, sort_keys=True, indent=1)
    return _normalize(clean, ignore)


def preview(text, limit=300):
    """给通知用的短预览。太长的话微信里看不完。"""
    t = text.strip()
    if len(t) <= limit:
        return t
    return t[:limit] + "…"
