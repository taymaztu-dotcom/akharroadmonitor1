# -*- coding: utf-8 -*-
"""
پارس بسته‌های Teltonika پروتکل Codec 8 و 8 Extended
مرجع: https://wiki.teltonika-gps.com/view/Codec
"""
import struct
from datetime import datetime, timezone, timedelta

try:
    from zoneinfo import ZoneInfo
    TEHRAN_TZ = ZoneInfo("Asia/Tehran")
except Exception:
    TEHRAN_TZ = timezone(timedelta(hours=3, minutes=30))


def crc16_ibm(data: bytes) -> int:
    """محاسبه CRC-16/IBM (پلی‌نومیال 0xA001) مطابق استاندارد Teltonika"""
    crc = 0x0000
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x0001:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc


def parse_imei(data):
    """پارس بسته IMEI (اولین بسته وقتی ردیاب وصل می‌شود)"""
    if len(data) < 2:
        return None
    length = struct.unpack("!H", data[:2])[0]
    if length + 2 > len(data):
        return None
    imei = data[2:2 + length].decode("ascii", errors="ignore")
    return imei


def parse_avl_data(data):
    """
    پارس بسته AVL Data (شامل نقاط GPS)
    خروجی: dict شامل تعداد رکورد و لیست نقاط
    """
    result = {"records": [], "count": 0, "codec_id": 0}
    if len(data) < 20:
        return result

    try:
        # بررسی CRC-16/IBM (۴ بایت انتهایی بسته)
        expected_crc = struct.unpack("!I", data[-4:])[0]
        actual_crc = crc16_ibm(data[8:-4])
        if actual_crc != expected_crc:
            result["error"] = f"CRC mismatch: expected {expected_crc:#06x}, got {actual_crc:#06x}"
            return result

        # ۴ بایت اول: 0x00000000 (Preamble)
        # ۴ بایت بعد: طول Data
        # ۱ بایت Codec ID
        offset = 8  # skip preamble + data length
        codec_id = data[offset]
        result["codec_id"] = codec_id
        if codec_id not in (0x08, 0x8E):
            result["error"] = f"Unsupported codec: {hex(codec_id)}"
            return result
        offset += 1

        num_records = data[offset]
        if len(data) >= 13 and data[-5] != num_records:
            result["error"] = f"Record count mismatch: header={num_records}, footer={data[-5]}"
            return result
        result["count"] = num_records
        offset += 1

        for i in range(num_records):
            if offset + 24 > len(data):
                break
            record = {}

            # Timestamp (8 bytes, ms since 1970)
            ts_ms = struct.unpack("!Q", data[offset:offset + 8])[0]
            offset += 8
            record["timestamp_ms"] = ts_ms
            ts_dt = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc)
            if not (2020 <= ts_dt.year <= 2035):
                result["error"] = f"Invalid timestamp year: {ts_dt.year}"
                return result
            record["timestamp_utc"] = ts_dt
            record["timestamp_local"] = record["timestamp_utc"].astimezone(TEHRAN_TZ)
            record["timestamp_str"] = record["timestamp_local"].strftime("%Y-%m-%d %H:%M:%S")

            # Priority (1 byte)
            record["priority"] = data[offset]
            offset += 1

            # Longitude (4 bytes, signed int, /10000000)
            record["lng"] = struct.unpack("!i", data[offset:offset + 4])[0] / 10000000.0
            offset += 4

            # Latitude (4 bytes)
            record["lat"] = struct.unpack("!i", data[offset:offset + 4])[0] / 10000000.0
            offset += 4

            # Altitude (2 bytes)
            record["altitude"] = struct.unpack("!h", data[offset:offset + 2])[0]
            offset += 2

            # Angle (2 bytes)
            record["angle"] = struct.unpack("!H", data[offset:offset + 2])[0]
            offset += 2

            # Satellites (1 byte)
            record["satellites"] = data[offset]
            offset += 1

            # Speed (2 bytes, km/h)
            record["speed"] = struct.unpack("!H", data[offset:offset + 2])[0]
            offset += 2

            # IO Data
            # Event IO ID (1 byte for codec 8, 2 bytes for 8E)
            if codec_id == 0x8E:
                record["event_io_id"] = struct.unpack("!H", data[offset:offset + 2])[0]
                offset += 2
                n_total = struct.unpack("!H", data[offset:offset + 2])[0]
                offset += 2
            else:  # Codec 8
                record["event_io_id"] = data[offset]
                offset += 1
                n_total = data[offset]
                offset += 1

            io_data = {}

            # N1: 1-byte values
            if codec_id == 0x8E:
                n1 = struct.unpack("!H", data[offset:offset + 2])[0]
                offset += 2
            else:
                n1 = data[offset]
                offset += 1
            for _ in range(n1):
                if codec_id == 0x8E:
                    io_id = struct.unpack("!H", data[offset:offset + 2])[0]
                    offset += 2
                else:
                    io_id = data[offset]
                    offset += 1
                io_data[io_id] = data[offset]
                offset += 1

            # N2: 2-byte values
            if codec_id == 0x8E:
                n2 = struct.unpack("!H", data[offset:offset + 2])[0]
                offset += 2
            else:
                n2 = data[offset]
                offset += 1
            for _ in range(n2):
                if codec_id == 0x8E:
                    io_id = struct.unpack("!H", data[offset:offset + 2])[0]
                    offset += 2
                else:
                    io_id = data[offset]
                    offset += 1
                io_data[io_id] = struct.unpack("!H", data[offset:offset + 2])[0]
                offset += 2

            # N4: 4-byte values
            if codec_id == 0x8E:
                n4 = struct.unpack("!H", data[offset:offset + 2])[0]
                offset += 2
            else:
                n4 = data[offset]
                offset += 1
            for _ in range(n4):
                if codec_id == 0x8E:
                    io_id = struct.unpack("!H", data[offset:offset + 2])[0]
                    offset += 2
                else:
                    io_id = data[offset]
                    offset += 1
                io_data[io_id] = struct.unpack("!I", data[offset:offset + 4])[0]
                offset += 4

            # N8: 8-byte values
            if codec_id == 0x8E:
                n8 = struct.unpack("!H", data[offset:offset + 2])[0]
                offset += 2
            else:
                n8 = data[offset]
                offset += 1
            for _ in range(n8):
                if codec_id == 0x8E:
                    io_id = struct.unpack("!H", data[offset:offset + 2])[0]
                    offset += 2
                else:
                    io_id = data[offset]
                    offset += 1
                io_data[io_id] = struct.unpack("!Q", data[offset:offset + 8])[0]
                offset += 8

            # مقادیر معنادار Teltonika:
            record["ignition"] = io_data.get(239, 0)          # IO 239: Ignition
            record["movement"] = io_data.get(240, 0)          # IO 240: Movement
            record["gsm_signal"] = io_data.get(21, 0)         # IO 21: GSM Signal
            record["external_voltage"] = io_data.get(66, 0) / 1000.0  # mV → V
            record["battery_voltage"] = io_data.get(67, 0) / 1000.0
            record["odometer"] = io_data.get(199, 0)          # IO 199: Total odometer
            record["io_data"] = io_data

            result["records"].append(record)

        return result
    except Exception as e:
        result["error"] = str(e)
        return result


def build_response(count):
    """پاسخ سرور به Teltonika پس از دریافت رکوردها (4 بایت: تعداد پذیرفته‌شده)"""
    return struct.pack("!I", count)


def build_imei_ack(accept=True):
    """پاسخ به بسته IMEI: 01 = پذیرش، 00 = رد"""
    return b"\x01" if accept else b"\x00"