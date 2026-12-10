# Système de tri intelligent — Bus Telemetry Dashboard

This project connects an Arduino (SD card + NRF24L01 receiver) to a local Flask web dashboard over USB serial.

## What it does
- Reads structured serial data from the Arduino.
- Receives SD file snapshots and stores them temporarily in `storage/`.
- Parses detection frames such as `<43,27.0,VERT,CONFORME>`.
- Provides a browser dashboard at `http://127.0.0.1:5000`.
- Splits the UI into a detection board (`/`) and a debug console (`/debug`).
- Keeps detection history in `storage/detections.json` across restarts.
- Supports a light and a dark theme from the header switch.

## Pages
- **Système de tri intelligent** (`/`) - current verdict, temperature trace, KPI cards, verdict/color/temperature charts, filterable detection history, and the last frame found in each stored snapshot.
- **Debug** (`/debug`) - serial monitor, NRF frames, runtime state, errors, stored file inspection, and the protocol reference.

## Files
- `arduino_receiver.ino` - Arduino sketch (SD + NRF + serial protocol).
- `app.py` - Flask backend + serial reader.
- `templates/base.html` - shared layout and theme system.
- `templates/index.html` - detection board.
- `templates/debug.html` - debug console.
- `storage/` - temporary received files and detection history.

## Arduino setup
1. Open `arduino_receiver.ino` in Arduino IDE.
2. Confirm wiring:
   - SD CS = D4
   - NRF CE = D7
   - NRF CSN = D8
   - SPI MOSI = D11
   - SPI MISO = D12
   - SPI SCK = D13
3. Upload the sketch.
4. Close Arduino Serial Monitor (important: COM port can only be used by one app).

## PC setup
1. Install Python 3.10+.
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Open `app.py` and set your real Arduino port:
   ```python
   SERIAL_PORT = "COM5"  # change to your port
   ```
4. Run:
   ```bash
   python app.py
   ```
5. Open:
   `http://127.0.0.1:5000`

## Testing frames without the radio
The debug console has a **Send test frame** box. It writes a bare frame to the open serial port, for example:

```text
<43,27.0,VERT,CONFORME>
```

The receiver sketch's `simulateNRF()` treats it as a radio packet: it echoes `NRF|<...>` back, updates the LCD/servo, and appends it to the SD log. The detection board then updates within a second.

- Frames use the 4-field format `id,temperature,color,status` and must fit in 32 bytes.
- The serial link must be connected; the send button stays disabled while the port is offline.
- The sample buttons fill the box with a valid conforme or non-conforme frame.

## Expected terminal output (example)
When running `python app.py`, you should see something like:
```text
[APP] Starting Flask dashboard on http://127.0.0.1:5000
[APP] Storage directory: C:\...\project web\storage
[SERIAL] Connected to COM5 @ 115200
[SERIAL] SYSTEM_START
[SERIAL] SD_READY
[SERIAL] NRF_READY
[SERIAL] SD_BEGIN
[SERIAL] FILE|LOG.TXT|128
[SERIAL] CHUNK|48656C6C6F...
[SERIAL] FILE_END
[SERIAL] SD_END
[SERIAL] NRF|BUS:START
```

If the port is wrong or busy, you may see:
```text
[SERIAL] Connection error: could not open port 'COM5': ... Retrying in 2s...
```

## Notes / limitations
- This version scans only SD root-directory files.
- NRF reception is paused while an SD snapshot is being transferred.
- `storage/` is temporary local storage on the PC (files are overwritten by same name on next snapshot).
