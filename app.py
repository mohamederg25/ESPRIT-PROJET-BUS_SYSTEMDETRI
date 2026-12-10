from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_from_directory
import serial
from serial.serialutil import SerialException

# ================= CONFIG =================
SERIAL_PORT = "COM4"  # <-- change this to your Arduino port
BAUD_RATE = 115200
SERIAL_TIMEOUT = 1
MAX_NRF_MESSAGES = 200
MAX_DETECTIONS = 500
MAX_SERIAL_LOG = 300

BASE_DIR = Path(__file__).resolve().parent
STORAGE_DIR = BASE_DIR / "storage"
STORAGE_DIR.mkdir(exist_ok=True)
DETECTIONS_FILE = STORAGE_DIR / "detections.json"

app = Flask(__name__)

state_lock = threading.Lock()
serial_link = None
serial_link_lock = threading.Lock()
state = {
    "connected": False,
    "port": SERIAL_PORT,
    "baud": BAUD_RATE,
    "system_started": False,
    "sd_ready": None,
    "nrf_ready": None,
    "last_sd_begin": None,
    "last_sd_end": None,
    "last_nrf_message": None,
    "last_error": None,
    "last_serial_line": None,
    "files": {},  # name -> metadata
    "nrf_messages": [],  # newest first
    "latest_iot": None,  # latest parsed IoT reading (from NRF or file)
    "detections": [],  # newest first, parsed NRF frames
    "serial_log": [],  # newest first, raw serial traffic
}

current_file = None
current_file_handle = None
current_file_bytes = 0


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def safe_name(name: str) -> str:
    name = name.strip().replace("\\", "/").split("/")[-1]
    # keep it simple/safe for Windows filenames
    allowed = "-_.() abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    cleaned = "".join(ch if ch in allowed else "_" for ch in name).strip(" .")
    return cleaned or "unnamed_file"


def set_state(**updates):
    with state_lock:
        state.update(updates)


def detection_from_parsed(parsed: dict, source: str, when: str | None = None) -> dict | None:
    """Turn a parsed IoT frame into a compact detection record for the UI."""
    if not parsed:
        return None
    temperature = parsed.get("temperature")
    color = parsed.get("color")
    status = parsed.get("status")
    frame_id = parsed.get("id")
    if all(v is None or str(v).strip() == "" for v in (temperature, color, status)):
        return None
    return {
        "time": when or now_str(),
        "id": str(frame_id).strip() if frame_id is not None and str(frame_id).strip() else None,
        "temperature": str(temperature).strip() if temperature is not None and str(temperature).strip() else None,
        "color": str(color).strip() if color is not None and str(color).strip() else None,
        "color_display": str(parsed.get("color_display") or "").strip() or None,
        "status": str(status).strip() if status is not None and str(status).strip() else None,
        "source": source,
    }


def save_detections(detections: list[dict]):
    try:
        tmp = DETECTIONS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(detections, ensure_ascii=False), encoding="utf-8")
        tmp.replace(DETECTIONS_FILE)
    except Exception as e:
        print(f"[STORE] Could not persist detection history: {e}")


def load_detections():
    if not DETECTIONS_FILE.exists():
        return
    try:
        data = json.loads(DETECTIONS_FILE.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"[STORE] Could not read detection history: {e}")
        return
    if isinstance(data, list):
        clean = [d for d in data if isinstance(d, dict)][:MAX_DETECTIONS]
        with state_lock:
            state["detections"] = clean


def push_serial(line: str):
    """Keep a compact raw serial log for the debug console."""
    text = line.strip()
    if not text:
        return
    if text.startswith("CHUNK|"):
        payload = text[6:]
        text = f"CHUNK|{len(payload) // 2} bytes ({len(payload)} hex chars)"
    elif len(text) > 400:
        text = text[:400] + "..."
    entry = {"time": now_str(), "line": text}
    with state_lock:
        state["serial_log"].insert(0, entry)
        del state["serial_log"][MAX_SERIAL_LOG:]


def read_text_preview(path: Path, max_bytes: int = 262144) -> str:
    try:
        with open(path, "rb") as fh:
            data = fh.read(max_bytes)
    except Exception:
        return ""
    return data.decode("utf-8", errors="replace")


def attach_file_detection(name: str):
    """Parse the last detection frame inside a stored file."""
    path = STORAGE_DIR / name
    if not path.exists():
        return
    parsed = parse_iot_content(read_text_preview(path))
    stamped = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    detection = detection_from_parsed(parsed, f"file:{name}", stamped)
    with state_lock:
        record = state["files"].get(name)
        if record is not None:
            record["detection"] = detection


def push_nrf(message: str):
    entry = {"time": now_str(), "message": message}
    parsed = parse_iot_content(message)
    detection = detection_from_parsed(parsed, "NRF", entry["time"])
    history = None
    with state_lock:
        state["nrf_messages"].insert(0, entry)
        del state["nrf_messages"][MAX_NRF_MESSAGES:]
        state["last_nrf_message"] = entry["time"]
        # If the NRF frame contains IoT-like data, expose it as the latest live reading.
        if parsed or any(k in parsed for k in ("temperature", "color", "humidity")):
            state["latest_iot"] = {
                "source": "nrf",
                "time": entry["time"],
                "raw": message,
                "parsed": parsed,
            }
        if detection:
            state["detections"].insert(0, detection)
            del state["detections"][MAX_DETECTIONS:]
            history = list(state["detections"])
    if history is not None:
        save_detections(history)


def update_file_record(name: str, size: int | None = None, status: str = "pending", bytes_received: int | None = None):
    path = STORAGE_DIR / name
    exists = path.exists()
    actual_size = path.stat().st_size if exists else 0
    with state_lock:
        record = state["files"].get(name, {})
        record.update(
            {
                "name": name,
                "size": size if size is not None else record.get("size"),
                "status": status,
                "bytes_received": bytes_received if bytes_received is not None else record.get("bytes_received", actual_size),
                "updated_at": now_str(),
                "download_url": f"/download/{name}" if exists else None,
                "stored": exists,
            }
        )
        state["files"][name] = record


def close_current_file(status: str = "complete"):
    global current_file, current_file_handle, current_file_bytes
    if current_file_handle:
        try:
            current_file_handle.flush()
            current_file_handle.close()
        except Exception:
            pass
    if current_file:
        final_bytes = current_file_bytes
        name = current_file
        update_file_record(name, status=status, bytes_received=final_bytes)
        attach_file_detection(name)
    current_file = None
    current_file_handle = None
    current_file_bytes = 0


def begin_file(name: str, size: int):
    global current_file, current_file_handle, current_file_bytes
    close_current_file(status="interrupted")
    safe = safe_name(name)
    file_path = STORAGE_DIR / safe
    current_file_handle = open(file_path, "wb")
    current_file = safe
    current_file_bytes = 0
    update_file_record(safe, size=size, status="receiving", bytes_received=0)
    set_state(last_error=None)


def handle_chunk(hex_payload: str):
    global current_file, current_file_handle, current_file_bytes
    if not current_file_handle or not current_file:
        set_state(last_error="Received CHUNK but no file is open")
        return
    payload = hex_payload.strip()
    if len(payload) % 2 != 0:
        set_state(last_error=f"Invalid CHUNK length for {current_file}")
        return
    try:
        data = bytes.fromhex(payload)
    except ValueError:
        set_state(last_error=f"Invalid HEX in CHUNK for {current_file}")
        return
    current_file_handle.write(data)
    current_file_bytes += len(data)
    # update occasionally to reduce lock churn? keep simple: update each chunk
    update_file_record(current_file, status="receiving", bytes_received=current_file_bytes)


def parse_line(line: str):
    line = line.strip()
    if not line:
        return

    set_state(last_serial_line=line)
    push_serial(line)

    if line == "SYSTEM_START":
        set_state(system_started=True, last_error=None)
        return

    if line == "SD_READY":
        set_state(sd_ready=True)
        return

    if line == "SD_ERROR":
        set_state(sd_ready=False, last_error="SD initialization failed on Arduino")
        return

    if line == "NRF_READY":
        set_state(nrf_ready=True)
        return

    if line == "NRF_ERROR":
        set_state(nrf_ready=False, last_error="NRF initialization failed on Arduino")
        return

    if line == "SD_BEGIN":
        set_state(last_sd_begin=now_str())
        return

    if line == "SD_END":
        close_current_file(status="complete")
        set_state(last_sd_end=now_str())
        return

    if line == "FILE_END":
        close_current_file(status="complete")
        return

    if line.startswith("NRF|"):
        push_nrf(line[4:])
        return

    if line.startswith("FILE|"):
        parts = line.split("|", 2)
        if len(parts) != 3:
            set_state(last_error=f"Malformed FILE line: {line}")
            return
        _, name, size_str = parts
        try:
            size = int(size_str.strip())
        except ValueError:
            size = 0
        begin_file(name, size)
        return

    if line.startswith("CHUNK|"):
        handle_chunk(line[6:])
        return

    # Unknown lines are kept as last_serial_line for visibility.


FRAME_PATTERN = re.compile(r"^<[^,<>]+,-?\d+(?:\.\d+)?,[^,<>]+,[^,<>]+>$")


def normalize_frame(raw) -> tuple[str | None, str | None]:
    """Clean a test frame typed in the dashboard before writing it to serial."""
    text = str(raw or "").strip()
    if text.upper().startswith("NRF|"):
        text = text[4:].strip()
    if not text:
        return None, "Type a frame first."
    text = re.sub(r"\s*,\s*", ",", text)
    if len(text.encode("utf-8")) > 32:
        return None, "Frames are limited to 32 bytes by the radio payload."
    if not FRAME_PATTERN.match(text):
        return None, "Expected <id,temperature,color,status>, for example <43,27.0,VERT,CONFORME>."
    return text, None


def write_serial_frame(frame: str) -> tuple[bool, str | None]:
    """Write one line to the currently open serial port."""
    with serial_link_lock:
        link = serial_link
        if link is None or not getattr(link, "is_open", False):
            return False, f"{SERIAL_PORT} is not connected."
        try:
            link.write((frame + "\n").encode("ascii", errors="replace"))
            link.flush()
        except Exception as e:
            return False, f"Serial write failed: {e}"
    return True, None


def serial_worker():
    global serial_link
    while True:
        try:
            with serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=SERIAL_TIMEOUT) as ser:
                with serial_link_lock:
                    serial_link = ser
                set_state(connected=True, last_error=None)
                print(f"[SERIAL] Connected to {SERIAL_PORT} @ {BAUD_RATE}")
                try:
                    while True:
                        raw = ser.readline()
                        if not raw:
                            continue
                        try:
                            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                        except Exception:
                            line = str(raw)
                        print(f"[SERIAL] {line}")
                        parse_line(line)
                finally:
                    with serial_link_lock:
                        serial_link = None
        except SerialException as e:
            set_state(connected=False, last_error=str(e))
            close_current_file(status="interrupted")
            print(f"[SERIAL] Connection error: {e}. Retrying in 2s...")
            time.sleep(2)
        except Exception as e:
            set_state(connected=False, last_error=f"Unexpected error: {e}")
            close_current_file(status="interrupted")
            print(f"[SERIAL] Unexpected error: {e}. Retrying in 2s...")
            time.sleep(2)


def parse_iot_content(text: str) -> dict:
    """Extract common IoT fields (temperature, color, humidity, etc.) from text."""
    result: dict[str, object] = {}

    # 1) Project-specific frame format: <id,temperature,color,status>
    #    Example: <43,27.0,VERT,CONFORME>
    frame_re = re.compile(
        r"<\s*([^,<>]+)\s*,\s*(-?\d+(?:\.\d+)?)\s*,\s*([^,<>]+)\s*,\s*([^,<>]+)\s*>"
    )
    last_frame = None
    for m in frame_re.finditer(text):
        last_frame = m
    if last_frame:
        result["id"] = last_frame.group(1).strip()
        result["temperature"] = last_frame.group(2).strip()
        result["color"] = last_frame.group(3).strip()
        result["status"] = last_frame.group(4).strip()
        # also expose a clean normalized frame
        result["frame"] = f"<{result['id']},{result['temperature']},{result['color']},{result['status']}>"

    # 2) Try JSON (if present)
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            for k, v in obj.items():
                result.setdefault(str(k).strip().lower(), v)
        elif isinstance(obj, list) and obj:
            # use last record if it's a list of readings
            last = obj[-1]
            if isinstance(last, dict):
                for k, v in last.items():
                    result.setdefault(str(k).strip().lower(), v)
    except Exception:
        pass

    # 3) Key-value lines (temperature: 25, color=red) and pipe logs
    #    e.g. "Cycle: 224 | Temperature: 26.0 C | Couleur: INCONNUE | Etat: NON_CONFORME"
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        segments = [seg.strip() for seg in line.split("|")] if "|" in line else [line]
        for segment in segments:
            m = re.match(r"^([A-Za-z_][A-Za-z0-9_ \-]{0,40})\s*[:=]\s*(.+)$", segment)
            if m:
                key = m.group(1).strip().lower().replace(" ", "_")
                val = m.group(2).strip().strip('"').strip("'")
                if key and val:
                    # later lines win, so a log file exposes its newest reading
                    result[key] = val

    # 4) CSV (header + value rows) - take last data row
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) >= 2 and "," in lines[0] and not lines[0].startswith("<"):
        headers = [h.strip().lower().replace(" ", "_") for h in lines[0].split(",")]
        # pick last non-header row that looks like data
        for row in reversed(lines[1:]):
            cols = [c.strip() for c in row.split(",")]
            if len(cols) == len(headers) and any(c for c in cols):
                for h, c in zip(headers, cols):
                    if h:
                        result.setdefault(h, c)
                break

    # 5) Regex fallbacks for common fields
    def find_num(patterns: list[str]) -> str | None:
        for pat in patterns:
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                return m.group(1)
        return None

    if not any(k in result for k in ("temperature", "temp", "temperature_c", "temp_c")):
        v = find_num([r"\b(?:temperature|temp(?:erature)?|t)\s*[:=]?\s*(-?\d+(?:\.\d+)?)\s*°?\s*c?\b"])
        if v is not None:
            result["temperature"] = v

    if not any(k in result for k in ("humidity", "hum", "rh")):
        v = find_num([r"\b(?:humidity|hum|rh)\s*[:=]?\s*(-?\d+(?:\.\d+)?)\s*%?\b"])
        if v is not None:
            result["humidity"] = v

    if not any(k in result for k in ("color", "colour")):
        m = re.search(r"\b(?:color|colour)\s*[:=]\s*([A-Za-z][A-Za-z0-9 ()#,%.-]{0,30})", text, re.IGNORECASE)
        if m:
            result["color"] = m.group(1).strip()

    # Normalize common aliases for the UI
    normalized: dict[str, object] = dict(result)
    alias_map = {
        "temp": "temperature",
        "temperature_c": "temperature",
        "temp_c": "temperature",
        "hum": "humidity",
        "rh": "humidity",
        "colour": "color",
        "couleur": "color",
        "etat": "status",
        "state": "status",
        "cycle": "id",
    }
    for src, dst in alias_map.items():
        if src in normalized and dst not in normalized:
            normalized[dst] = normalized[src]

    # Friendly display color name mapping (keeps original too)
    color_map = {
        "VERT": "green",
        "ROUGE": "red",
        "BLEU": "blue",
        "JAUNE": "yellow",
        "ORANGE": "orange",
        "BLANC": "white",
        "NOIR": "black",
        "INCONNUE": "gray",
        "INCONNU": "gray",
    }
    if "color" in normalized and isinstance(normalized["color"], str):
        raw = normalized["color"].strip()
        normalized["color_raw"] = raw
        normalized["color_display"] = color_map.get(raw.upper(), raw)

    return normalized


def snapshot_state():
    with state_lock:
        files = list(state["files"].values())
        # sort by updated_at desc, then name
        files.sort(key=lambda x: (x.get("updated_at") or "", x.get("name") or ""), reverse=True)
        latest_name = files[0]["name"] if files else None
        latest_detection = state["detections"][0] if state["detections"] else None
        return {
            "connected": state["connected"],
            "port": state["port"],
            "baud": state["baud"],
            "system_started": state["system_started"],
            "sd_ready": state["sd_ready"],
            "nrf_ready": state["nrf_ready"],
            "last_sd_begin": state["last_sd_begin"],
            "last_sd_end": state["last_sd_end"],
            "last_nrf_message": state["last_nrf_message"],
            "last_error": state["last_error"],
            "last_serial_line": state["last_serial_line"],
            "file_count": len(files),
            "latest_file": latest_name,
            "nrf_count": len(state["nrf_messages"]),
            "detection_count": len(state["detections"]),
            "latest_detection": latest_detection,
            "latest_iot": state["latest_iot"],
            "storage_dir": str(STORAGE_DIR),
            "server_time": now_str(),
        }


def file_rows() -> list[dict]:
    with state_lock:
        files = list(state["files"].values())
    files.sort(key=lambda x: (x.get("updated_at") or "", x.get("name") or ""), reverse=True)
    rows = []
    for f in files:
        rows.append(
            {
                "name": f.get("name"),
                "size": f.get("size"),
                "bytes_received": f.get("bytes_received"),
                "status": f.get("status"),
                "updated_at": f.get("updated_at"),
                "download_url": f.get("download_url"),
                "stored": f.get("stored"),
                "detection": f.get("detection"),
            }
        )
    return rows


def detections_snapshot():
    with state_lock:
        detections = list(state["detections"])
    return {
        "detections": detections,
        "files": [f for f in file_rows() if f.get("detection")],
        "count": len(detections),
        "server_time": now_str(),
    }


def debug_snapshot():
    data = snapshot_state()
    with state_lock:
        data["nrf_messages"] = list(state["nrf_messages"])
        data["serial_log"] = list(state["serial_log"])
    data["files"] = file_rows()
    return data


def scan_storage():
    """Register files already on disk so old snapshots have detection summaries too."""
    records = []
    for path in sorted(STORAGE_DIR.iterdir()):
        if not path.is_file() or path == DETECTIONS_FILE or path.suffix.lower() == ".tmp":
            continue
        parsed = parse_iot_content(read_text_preview(path))
        stat = path.stat()
        stamped = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        detection = detection_from_parsed(parsed, f"file:{path.name}", stamped)
        records.append(
            {
                "name": path.name,
                "size": stat.st_size,
                "status": "stored",
                "bytes_received": stat.st_size,
                "updated_at": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                "download_url": f"/download/{path.name}",
                "stored": True,
                "detection": detection,
            }
        )
    with state_lock:
        for record in records:
            state["files"].setdefault(record["name"], record)


@app.route("/")
def index():
    return render_template("index.html", page="detect")


@app.route("/debug")
def debug_page():
    return render_template("debug.html", page="debug")


@app.route("/api/status")
def api_status():
    return jsonify(snapshot_state())


@app.route("/api/detections")
def api_detections():
    return jsonify(detections_snapshot())


@app.route("/api/debug")
def api_debug():
    return jsonify(debug_snapshot())


@app.route("/api/send", methods=["POST"])
def api_send():
    payload = request.get_json(silent=True) or {}
    frame, error = normalize_frame(payload.get("frame") or payload.get("line"))
    if error:
        return jsonify({"ok": False, "error": error}), 400
    ok, error = write_serial_frame(frame)
    if not ok:
        return jsonify({"ok": False, "error": error}), 409
    print(f"[SERIAL] Sent test frame: {frame}")
    return jsonify({"ok": True, "frame": frame, "port": SERIAL_PORT, "sent_at": now_str()})


@app.route("/api/file/<path:name>")
def api_file(name: str):
    safe = safe_name(name)
    path = STORAGE_DIR / safe
    if not path.exists() or not path.is_file():
        return jsonify({"error": "File not found", "name": safe}), 404
    data = path.read_bytes()
    max_bytes = 65536
    truncated = len(data) > max_bytes
    preview = data[:max_bytes]
    text = preview.decode("utf-8", errors="replace")
    parsed = parse_iot_content(text)
    return jsonify({
        "name": safe,
        "size": len(data),
        "truncated": truncated,
        "content": text,
        "parsed": parsed,
        "updated_at": datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
    })


@app.route("/download/<path:name>")
def download(name: str):
    safe = safe_name(name)
    return send_from_directory(STORAGE_DIR, safe, as_attachment=True)


if __name__ == "__main__":
    load_detections()
    scan_storage()
    thread = threading.Thread(target=serial_worker, daemon=True)
    thread.start()
    print("[APP] Starting Flask dashboard on http://127.0.0.1:5000")
    print(f"[APP] Storage directory: {STORAGE_DIR}")
    app.run(host="127.0.0.1", port=5000, debug=False)
