# -*- coding: utf-8 -*-
"""
سرور TCP دریافت داده از ردیاب‌های Teltonika
اجرا: python teltonika_server.py
"""
import socket
import threading
import sqlite3
import os
import datetime

try:
    from zoneinfo import ZoneInfo
    _TEHRAN_TZ = ZoneInfo("Asia/Tehran")
except Exception:
    _TEHRAN_TZ = datetime.timezone(datetime.timedelta(hours=3, minutes=30))

def now_tehran():
    return datetime.datetime.now(_TEHRAN_TZ).replace(tzinfo=None)

import math
from teltonika_parser import parse_imei, parse_avl_data, build_response, build_imei_ack

DB_PATH = os.environ.get("ROADMONITOR_DB_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "roadmonitor.db"))
HOST = os.environ.get("ROADMONITOR_TELTONIKA_HOST", "0.0.0.0")
PORT = int(os.environ.get("ROADMONITOR_TELTONIKA_PORT", "5027"))
_CONN_SEMAPHORE = threading.BoundedSemaphore(100)
_IP_CONNS = {}
_IP_LOCK = threading.Lock()
_MAX_PER_IP = int(os.environ.get("ROADMONITOR_MAX_CONNS_PER_IP", "100"))
MAX_PACKET_BYTES = int(os.environ.get("ROADMONITOR_MAX_TELTONIKA_PACKET", 2 * 1024 * 1024))


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


def recv_exact(sock, n):
    """خواندن دقیق n بایت از سوکت TCP حتی اگر تکه‌تکه برسد"""
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def log(msg):
    ts = now_tehran().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}")


def find_machine_by_imei(imei):
    """پیدا کردن ماشین از روی IMEI"""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id, code, name, project_id FROM machines WHERE imei = ? LIMIT 1", (imei,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def save_point(machine, record, imei, raw_hex=""):
    """ذخیره یک نقطه GPS در دیتابیس. خروجی: True اگر ذخیره یا تکراری/نامعتبرِ قابل‌رد باشد، False در خطای دیتابیس"""
    lat, lng, speed = record.get("lat"), record.get("lng"), record.get("speed", 0)
    satellites = record.get("satellites", 0)
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (lat, lng, speed)):
        return True
    if not (-90 <= lat <= 90 and -180 <= lng <= 180 and 0 <= speed <= 300):
        return True
    has_fix = not ((lat == 0 and lng == 0) or satellites == 0)
    ingest_status = "accepted" if has_fix else "no_fix" 
    conn = get_db()
    cur = conn.cursor()

    now = now_tehran().strftime("%Y-%m-%d %H:%M:%S")

    if machine:
        pid = machine["project_id"]
        code = machine["code"]
    else:
        pid = 1  # پروژه پیش‌فرض
        code = f"UNKNOWN_{imei}"

    source_event_id = f"teltonika:{imei}:{record.get('timestamp_ms', record.get('timestamp_str', ''))}"
    dup = cur.execute("SELECT id FROM gps_points WHERE source_event_id = ? LIMIT 1", (source_event_id,)).fetchone()
    if dup:
        conn.close()
        return True
    cur.execute("""
        INSERT INTO gps_points (
            project_id, machine_code, imei, lat, lng, speed, altitude, angle,
            satellites, ignition, movement, gsm_signal, external_voltage,
            battery_voltage, odometer, priority, raw_data, recorded_at, server_received_at,
            source_event_id, data_layer, ingest_status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        pid, code, imei,
        record["lat"], record["lng"], record["speed"],
        record["altitude"], record["angle"], record["satellites"],
        record.get("ignition", 0), record.get("movement", 0), record.get("gsm_signal", 0),
        record.get("external_voltage", 0), record.get("battery_voltage", 0),
        record.get("odometer", 0), record.get("priority", 0),
        raw_hex[:200], record["timestamp_str"], now, source_event_id, "raw", ingest_status
    ))

    # به‌روزرسانی آخرین موقعیت ماشین فقط اگر فیکس معتبر دارد
    if machine and has_fix:
        cur.execute("UPDATE machines SET lat = ?, lng = ? WHERE id = ?",
                    (record["lat"], record["lng"], machine["id"]))

    conn.commit()
    conn.close()
    return True


def log_connection(imei, ip, packets, event="connect"):
    conn = get_db()
    cur = conn.cursor()
    now = now_tehran().strftime("%Y-%m-%d %H:%M:%S")
    if event == "connect":
        cur.execute("""
            INSERT INTO tracker_connections (imei, ip_address, connected_at, packets_received, status)
            VALUES (?, ?, ?, ?, 'connected')
        """, (imei, ip, now, 0))
    elif event == "update":
        cur.execute("""
            UPDATE tracker_connections
            SET packets_received = packets_received + ?, last_packet_at = ?
            WHERE imei = ? AND status = 'connected'
        """, (packets, now, imei))
    elif event == "disconnect":
        cur.execute("""
            UPDATE tracker_connections SET disconnected_at = ?, status = 'disconnected'
            WHERE imei = ? AND status = 'connected'
        """, (now, imei))
    conn.commit()
    conn.close()


def handle_client(sock, addr):
    ip = addr[0]
    imei = None
    machine = None
    total_packets = 0
    try:
        log(f"🔌 اتصال جدید از {ip}:{addr[1]}")
        sock.settimeout(120)

        # ── مرحله ۱: دریافت IMEI ──
        imei_len_bytes = recv_exact(sock, 2)
        if not imei_len_bytes:
            log(f"❌ ارتباط بدون داده از {ip}")
            return
        imei_len = int.from_bytes(imei_len_bytes, "big")
        if imei_len <= 0 or imei_len > 64:
            log(f"❌ طول IMEI نامعتبر از {ip}: {imei_len}")
            sock.sendall(build_imei_ack(False))
            return
        imei_body = recv_exact(sock, imei_len)
        if not imei_body:
            log(f"❌ دریافت ناقص IMEI از {ip}")
            return
        imei_data = imei_len_bytes + imei_body

        imei = parse_imei(imei_data)
        if not imei or not imei.isdigit() or not (10 <= len(imei) <= 20):
            log(f"❌ IMEI نامعتبر از {ip}")
            sock.sendall(build_imei_ack(False))
            return

        log(f"📱 IMEI دریافت شد: {imei}")

        machine = find_machine_by_imei(imei)
        if not machine:
            # Never accept unauthenticated/unknown devices into operational data.
            log(f"⚠️ IMEI ناشناخته — اتصال رد شد: {imei}")
            sock.sendall(build_imei_ack(False))
            return
        log(f"✅ ماشین شناسایی شد: {machine['name']} ({machine['code']})")

        sock.sendall(build_imei_ack(True))
        log_connection(imei, ip, 0, "connect")

        # ── مرحله ۲: دریافت داده AVL ──
        while True:
            header = recv_exact(sock, 8)
            if not header:
                break

            data_length = int.from_bytes(header[4:8], "big")
            if data_length <= 0 or data_length + 12 > MAX_PACKET_BYTES:
                log(f"⚠️ بسته بزرگ/نامعتبر از {imei}: {data_length} bytes")
                break
            payload = recv_exact(sock, data_length + 4)  # + 4 bytes CRC
            if not payload:
                break

            full_packet = header + payload
            parsed = parse_avl_data(full_packet)

            if parsed.get("error"):
                log(f"⚠️ خطای پارس/CRC از {imei}: {parsed['error']}")
                sock.sendall(build_response(0))
                continue

            if parsed["records"]:
                log(f"📦 {len(parsed['records'])} رکورد از {imei} (Codec {hex(parsed['codec_id'])})")
                saved_count = 0
                for rec in parsed["records"]:
                    try:
                        if save_point(machine, rec, imei, full_packet.hex()[:200]):
                            saved_count += 1
                    except Exception as e:
                        log(f"⚠️ خطای ذخیره: {e}")

                total_packets += saved_count
                if saved_count > 0:
                    log_connection(imei, ip, saved_count, "update")

                # تأیید دقیق به اندازه رکوردهای ذخیره‌شده
                sock.sendall(build_response(saved_count))
            else:
                sock.sendall(build_response(0))

    except socket.timeout:
        log(f"⏱️ Timeout برای {imei or ip}")
    except ConnectionResetError:
        log(f"🔌 اتصال قطع شد: {imei or ip}")
    except Exception as e:
        log(f"❌ خطا در {imei or ip}: {e}")
    finally:
        if imei:
            log_connection(imei, ip, 0, "disconnect")
            log(f"👋 قطع ارتباط با {imei} — مجموع {total_packets} رکورد")
        try:
            sock.close()
        except:
            pass


def start_server():
    print("=" * 60)
    print("🚀 Teltonika TCP Server")
    print("=" * 60)
    print(f"📡 گوش دادن روی {HOST}:{PORT}")
    print(f"💾 دیتابیس: {DB_PATH}")
    print("⏸  برای توقف Ctrl+C بزنید")
    print("=" * 60)

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        server.bind((HOST, PORT))
    except OSError as e:
        log(f"❌ خطای بحرانی: پورت {PORT} اشغال است یا قابل باز شدن نیست ({e})")
        return
    server.listen(50)

    try:
        while True:
            try:
                client_sock, addr = server.accept()
            except OSError as e:
                log(f"⚠️ خطای سوکت در accept: {e}")
                continue
            if not _CONN_SEMAPHORE.acquire(blocking=False):
                log(f"⚠️ سقف اتصال هم‌زمان پر شد؛ رد اتصال از {addr[0]}")
                client_sock.close()
                continue
            ip_addr = addr[0]
            with _IP_LOCK:
                if _IP_CONNS.get(ip_addr, 0) >= _MAX_PER_IP:
                    log(f"⚠️ سقف اتصال از IP {ip_addr} پر شد؛ رد شد")
                    _CONN_SEMAPHORE.release()
                    client_sock.close()
                    continue
                _IP_CONNS[ip_addr] = _IP_CONNS.get(ip_addr, 0) + 1
            def _runner(cs, ad):
                try:
                    handle_client(cs, ad)
                finally:
                    with _IP_LOCK:
                        _IP_CONNS[ad[0]] = max(0, _IP_CONNS.get(ad[0], 1) - 1)
                        if _IP_CONNS[ad[0]] == 0:
                            _IP_CONNS.pop(ad[0], None)
                    _CONN_SEMAPHORE.release()
            t = threading.Thread(target=_runner, args=(client_sock, addr), daemon=True)
            t.start()
    except KeyboardInterrupt:
        print("\n🛑 خاموش شدن سرور...")
    finally:
        server.close()
        print("✅ سرور بسته شد")


if __name__ == "__main__":
    start_server()