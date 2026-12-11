# -*- coding: utf-8 -*-
"""抓+提取的冒烟测试 —— 拿几个真实站点试，看归一化干不干净。"""
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import fetch
import extract


CASES = [
    # (名字, url, selector, 说明)
    ("国务院最新政策", "https://www.gov.cn/zhengce/zuixin/home.htm", ".news_box",
     "政府公告类，最可能是真实需求"),
    ("山西省政府", "https://www.shanxi.gov.cn/", None, "整页模式"),
    ("example.com", "https://example.com/", None, "最基础的对照"),
    ("中国政府采购网", "http://www.ccgp.gov.cn/", ".vT-srch-result-list-bid",
     "招标类，接单常见需求"),
]


def main():
    print("bs4 可用:", extract.BeautifulSoup is not None)
    print()

    ok = 0
    for name, url, sel, note in CASES:
        print(f"===== {name} =====")
        print(f"  {url}")
        print(f"  说明: {note}")
        try:
            r = fetch.fetch(url, timeout=20, retries=1)
            print(f"  抓取: HTTP {r.status}  {len(r.html)} 字节  {r.elapsed:.2f}s")
            if r.final_url != url:
                print(f"  ⚠ 被重定向到: {r.final_url}")

            text = extract.extract(r.html, selector=sel)
            lines = text.splitlines()
            print(f"  提取: {len(text)} 字 / {len(lines)} 行")
            print("  --- 前 6 行 ---")
            for ln in lines[:6]:
                print(f"    {ln[:70]}")
            if len(lines) > 6:
                print(f"    …（还有 {len(lines) - 6} 行）")
            ok += 1

        except fetch.FetchError as e:
            print(f"  ✗ 抓取失败: {e}")
        except extract.ExtractError as e:
            print(f"  ✗ 提取失败: {e}")
        print()

    print(f"结果: {ok}/{len(CASES)} 可用")
    return 0


if __name__ == "__main__":
    sys.exit(main())
