# -*- coding: utf-8 -*-
"""推送。

跟贴吧日报那套一个思路，但更简单：只推「变了」这一种事件。
没变化的时候一声不吭 —— 这是监控类工具最重要的品质。
"""
import json
import os
import smtplib
import urllib.parse
import urllib.request
from email.mime.text import MIMEText

# NOTIFY 可选：none / serverchan / webhook / email
CHANNEL = os.getenv("NOTIFY", "none").lower()
SERVERCHAN_KEY = os.getenv("SERVERCHAN_KEY", "")
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "")
EMAIL_TO = os.getenv("EMAIL_TO", "")
EMAIL_FROM = os.getenv("EMAIL_FROM", "")
EMAIL_PASS = os.getenv("EMAIL_PASS", "")
EMAIL_SMTP = os.getenv("EMAIL_SMTP", "smtp.qq.com")


def _serverchan(title, body):
    if not SERVERCHAN_KEY:
        return False, "SERVERCHAN_KEY 没配"
    url = f"https://sctapi.ftqq.com/{SERVERCHAN_KEY}.send"
    data = urllib.parse.urlencode({"title": title[:32], "desp": body}).encode()
    req = urllib.request.Request(url, data=data)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            j = json.loads(r.read().decode())
            return (j.get("code") == 0), j.get("message", "")
    except Exception as e:                            # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"


def _webhook(title, body):
    if not WEBHOOK_URL:
        return False, "WEBHOOK_URL 没配"
    data = json.dumps({"title": title, "text": body}, ensure_ascii=False).encode()
    req = urllib.request.Request(
        WEBHOOK_URL, data=data,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return (200 <= r.status < 300), f"HTTP {r.status}"
    except Exception as e:                            # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"


def _email(title, body):
    if not (EMAIL_TO and EMAIL_FROM and EMAIL_PASS):
        return False, "邮箱参数没配全"
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = title
    msg["From"] = EMAIL_FROM
    msg["To"] = EMAIL_TO
    try:
        with smtplib.SMTP_SSL(EMAIL_SMTP, 465, timeout=20) as s:
            s.login(EMAIL_FROM, EMAIL_PASS)
            s.sendmail(EMAIL_FROM, [EMAIL_TO], msg.as_string())
        return True, "ok"
    except Exception as e:                            # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"


def send(title, body):
    """发通知。返回 (成功, 说明)。永远不抛 —— 推送失败不该让监控挂掉。"""
    if CHANNEL == "none":
        return False, "NOTIFY=none，不推送（只打印）"
    if CHANNEL == "serverchan":
        return _serverchan(title, body)
    if CHANNEL == "webhook":
        return _webhook(title, body)
    if CHANNEL == "email":
        return _email(title, body)
    return False, f"不认识的 NOTIFY={CHANNEL}"
