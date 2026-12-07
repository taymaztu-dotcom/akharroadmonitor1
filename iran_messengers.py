# -*- coding: utf-8 -*-
"""
ارسال پیام و گزارش به پیام‌رسان‌های داخلی (ایتا و روبیکا)
بدون نیاز به فیلترشکن
"""
import urllib.request
import urllib.parse
import json
import os


def send_eitaa_message(token: str, chat_id: str, text: str, timeout: int = 15):
    """ارسال پیام متنی به ایتا (سرویس eitaayar.ir)"""
    if not token or not chat_id or not text:
        return {"ok": False, "error": "تنظیمات ایتا ناقص است"}
    url = f"https://eitaayar.ir/api/{token}/sendMessage"
    data = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": text,
    }).encode("utf-8")
    try:
        req = urllib.request.Request(url, data=data, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="ignore"))
            return {"ok": bool(body.get("ok")), "result": body}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def send_rubika_message(token: str, chat_id: str, text: str, timeout: int = 15):
    """ارسال پیام متنی به روبیکا (Rubika Bot API)"""
    if not token or not chat_id or not text:
        return {"ok": False, "error": "تنظیمات روبیکا ناقص است"}
    url = f"https://botapi.rubika.ir/v3/{token}/sendMessage"
    payload = json.dumps({
        "chat_id": chat_id,
        "text": text,
    }).encode("utf-8")
    try:
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="ignore"))
            ok = body.get("status") == "OK" or bool(body.get("ok"))
            return {"ok": ok, "result": body}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def send_to_all_messengers(text: str, eitaa_token="", eitaa_chat_id="", rubika_token="", rubika_chat_id=""):
    """ارسال هم‌زمان به ایتا و روبیکا در صورت تنظیم بودن"""
    results = {}
    if eitaa_token and eitaa_chat_id:
        results["eitaa"] = send_eitaa_message(eitaa_token, eitaa_chat_id, text)
    if rubika_token and rubika_chat_id:
        results["rubika"] = send_rubika_message(rubika_token, rubika_chat_id, text)
    return results
