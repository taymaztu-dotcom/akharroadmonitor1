# -*- coding: utf-8 -*-
"""
ماژول ارسال پیامک (SMS) با پشتیبانی از ۳ روش:
1. سامانه پیامکی آنلاین (کاوه‌نگار / پنل HTTP)
2. گوشی اندرویدی در شبکه داخلی (Android SMS Gateway / Traccar)
3. مودم سیم‌کارت‌خور USB (دستورات AT روی پورت سریال)
"""
import json
import urllib.request
import urllib.parse
import time


def send_sms_panel(api_key: str, sender: str, receptor: str, message: str, provider: str = "kavenegar", timeout: int = 15):
    """روش ۱: ارسال پیامک از طریق سامانه پیامکی آنلاین"""
    if not api_key or not receptor or not message:
        return {"ok": False, "error": "تنظیمات سامانه پیامکی ناقص است"}
    try:
        if provider == "kavenegar":
            url = f"https://api.kavenegar.com/v1/{api_key}/sms/send.json"
            data = urllib.parse.urlencode({
                "receptor": receptor,
                "sender": sender or "",
                "message": message,
            }).encode("utf-8")
            req = urllib.request.Request(url, data=data, method="POST")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = json.loads(resp.read().decode("utf-8", errors="ignore"))
                return {"ok": body.get("return", {}).get("status") == 200, "result": body}
        else:
            # پنل عمومی HTTP
            url = api_key  # در حالت عمومی می‌تواند URL کامل وب‌سرویس باشد
            data = urllib.parse.urlencode({
                "to": receptor,
                "from": sender or "",
                "text": message,
            }).encode("utf-8")
            req = urllib.request.Request(url, data=data, method="POST")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return {"ok": resp.status == 200, "status": resp.status}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def send_sms_android_gateway(gateway_url: str, token: str, phone: str, message: str, timeout: int = 10):
    """روش ۲: ارسال پیامک از طریق گوشی اندرویدی در شبکه داخلی (بدون نیاز به اینترنت)"""
    if not gateway_url or not phone or not message:
        return {"ok": False, "error": "آدرس گوشی یا شماره گیرنده مشخص نیست"}
    try:
        payload = json.dumps({"to": phone, "message": message}).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = token
        req = urllib.request.Request(gateway_url, data=payload, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return {"ok": 200 <= resp.status < 300, "status": resp.status}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def send_sms_gsm_modem(com_port: str, phone: str, message: str, baudrate: int = 9600):
    """روش ۳: ارسال پیامک مستقیم از طریق مودم USB سیم‌کارت‌خور (دستورات AT)"""
    if not com_port or not phone or not message:
        return {"ok": False, "error": "پورت COM یا شماره گیرنده مشخص نیست"}
    try:
        import serial  # نیازمند پکیج pyserial
    except ImportError:
        return {"ok": False, "error": "پکیج pyserial نصب نیست (py -m pip install pyserial)"}
    try:
        with serial.Serial(com_port, baudrate, timeout=5) as ser:
            ser.write(b"AT+CMGF=1\r")
            time.sleep(0.5)
            ser.write(f'AT+CMGS="{phone}"\r'.encode("ascii"))
            time.sleep(0.5)
            ser.write(message.encode("utf-8", errors="ignore") + b"\x1A")
            time.sleep(2.0)
            resp = ser.read_all().decode("utf-8", errors="ignore")
            ok = "OK" in resp or "+CMGS:" in resp
            return {"ok": ok, "response": resp.strip()}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def send_sms_auto(mode: str, phone: str, message: str, **kwargs):
    """انتخاب خودکار روش ارسال بر اساس تنظیمات: panel | android | modem"""
    if mode == "panel":
        return send_sms_panel(kwargs.get("api_key", ""), kwargs.get("sender", ""), phone, message, kwargs.get("provider", "kavenegar"))
    elif mode == "android":
        return send_sms_android_gateway(kwargs.get("gateway_url", ""), kwargs.get("token", ""), phone, message)
    elif mode == "modem":
        return send_sms_gsm_modem(kwargs.get("com_port", ""), phone, message, int(kwargs.get("baudrate", 9600)))
    return {"ok": False, "error": f"روش نامعتبر: {mode}"}
