# -*- coding: utf-8 -*-
"""抓页面。

只管「把 HTML 拿回来」这一件事 —— 重试、编码、超时都在这里，
上层不用关心。
"""
import gzip
import socket
import ssl
import time
import urllib.error
import urllib.request
import zlib

# 不用浏览器 UA 会有一半站点直接拒绝。
# 但也别伪装成 Chrome 加一堆假 header —— 那是对抗的姿态。
# 我们要的是「一个正常的、单线程的、低频的客户端」。
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

DEFAULT_TIMEOUT = 20
MAX_BYTES = 8 * 1024 * 1024      # 单页上限 8MB，防止抓到巨型文件


def _ssl_context():
    """建 SSL 上下文。

    坑：Windows 上打包的 python 没有系统 CA，直接用 create_default_context()
    会对一半站点报 CERTIFICATE_VERIFY_FAILED（Linux 上没事，所以部署到
    服务器才发现不了）。装了 certifi 就用它的证书，没装就退回默认。

    **不能为了跑通就把验证关掉** —— 那等于谁都能中间人劫持你这台机器。
    """
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


class FetchError(Exception):
    """抓取失败。跟「内容没变」是两回事 —— 这个要告警。"""


class Result:
    __slots__ = ("html", "final_url", "status", "elapsed")

    def __init__(self, html, final_url, status, elapsed):
        self.html = html
        self.final_url = final_url
        self.status = status
        self.elapsed = elapsed

    def __repr__(self):
        return f"<Result {self.status} {len(self.html)}b {self.elapsed:.2f}s>"


def _decode(raw, content_type):
    """猜编码。

    中文站点常见三种坑：
      1. header 里 charset=gbk，但正文其实是 gb18030（超集）
      2. header 没写，要靠 <meta> 里的 charset
      3. 写着 utf-8，实际有非法字节
    """
    cands = []
    if content_type:
        ct = content_type.lower()
        for enc in ("utf-8", "gbk", "gb2312", "gb18030"):
            if enc in ct:
                cands.append(enc)
                break

    # 从 <meta> 里再摸一个候选
    head = raw[:2048].lower()
    for enc in (b"utf-8", b"gbk", b"gb2312", b"gb18030"):
        if enc in head:
            cands.append(enc.decode())
            break

    cands += ["utf-8", "gb18030"]

    for enc in cands:
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    # 全都失败 —— 用 replace 硬解，至少别崩
    return raw.decode("utf-8", errors="replace")


def fetch(url, timeout=DEFAULT_TIMEOUT, retries=2, headers=None, log=print):
    """抓一个 URL，返回 Result。失败抛 FetchError。

    重试只针对「可能是临时的」错误：
      连接超时、5xx、429。
    4xx（除了 429）不重试 —— 404 重试三次还是 404，除了给对方添堵没别的用。
    """
    hdrs = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.5",
        "Accept-Encoding": "gzip, deflate",
        "Connection": "close",       # 不复用连接，单次任务用不上
    }
    if headers:
        hdrs.update(headers)

    last_err = None
    for attempt in range(retries + 1):
        started = time.time()
        try:
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout,
                                        context=_ssl_context()) as resp:
                raw = resp.read(MAX_BYTES)
                ctype = resp.headers.get("Content-Type", "")
                # 手动解压（urlopen 遇到 Content-Encoding 不会自动解）
                enc = (resp.headers.get("Content-Encoding") or "").lower()
                if "gzip" in enc:
                    try:
                        raw = gzip.decompress(raw)
                    except OSError:
                        pass
                elif "deflate" in enc:
                    try:
                        raw = zlib.decompress(raw, -zlib.MAX_WBITS)
                    except zlib.error:
                        pass

                return Result(
                    html=_decode(raw, ctype),
                    final_url=resp.geturl(),
                    status=resp.status,
                    elapsed=time.time() - started,
                )

        except urllib.error.HTTPError as e:
            last_err = f"HTTP {e.code}"
            # 404/403 这类重试没用
            if e.code < 500 and e.code != 429:
                raise FetchError(f"{url} -> {last_err}")
        except (urllib.error.URLError, socket.timeout, TimeoutError) as e:
            last_err = f"{type(e).__name__}: {e}"
        except ssl.SSLError as e:
            # 证书问题重试也没用
            raise FetchError(f"{url} -> 证书错误: {e}")
        except Exception as e:                      # noqa: BLE001
            last_err = f"{type(e).__name__}: {e}"

        if attempt < retries:
            wait = 2 ** attempt                    # 2s, 4s
            log(f"    [fetch] {last_err}，{wait}s 后重试 ({attempt + 1}/{retries})")
            time.sleep(wait)

    raise FetchError(f"{url} -> 重试 {retries} 次仍失败: {last_err}")
