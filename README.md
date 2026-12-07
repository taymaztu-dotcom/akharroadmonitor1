# RoadMonitorB

سامانه کنترل و پایش عملکرد ماشین‌آلات، GPS، حضور و غیاب و ANPR.

## راه‌اندازی امن

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
# مقادیر Secret و رمز اولیه را تنظیم کنید
python setup_database.py
python run.py
```

فایل‌های داده عملیاتی، دیتابیس، Backup، گزارش و تصویر عمداً در این بسته قرار داده نشده‌اند و نباید در Git commit شوند.

برای چک‌لیست امنیت استقرار، فایل `SECURITY_DEPLOYMENT.md` را بخوانید.
