<!-- PORTFOLIO
{
  "title": "Système de tri intelligent",
  "summary": "IoT sorting-system dashboard: an Arduino with an NRF24L01 radio and SD card streams detection frames over USB serial to a Flask web app with live charts, history and a debug console.",
  "image": "docs/screenshot.png",
  "tags": ["Arduino", "C++", "Python", "Flask", "NRF24L01", "Serial", "IoT", "Dashboard"],
  "demo": null,
  "featured": true,
  "status": "completed"
}
-->

<div align="center">

# ♻️ Système de tri intelligent

**Real-time telemetry dashboard for an Arduino-based sorting system**

![Arduino](https://img.shields.io/badge/Arduino-C++-00979D?logo=arduino&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-Web_App-000000?logo=flask&logoColor=white)
![NRF24L01](https://img.shields.io/badge/NRF24L01-Radio-orange)
![License](https://img.shields.io/badge/License-MIT-green)

An Arduino with an SD card and an NRF24L01 receiver sends detection data over USB serial to a local Flask dashboard. The dashboard shows the live verdict, temperature trace, statistics and full detection history.

![Dashboard](docs/screenshot.png)

[✨ Features](#-features) • [🏗️ Architecture](#️-architecture) • [🔌 Hardware](#-hardware-setup) • [🚀 Quick Start](#-quick-start) • [📡 Protocol](#-serial-protocol) • [🧪 Testing](#-testing-without-the-radio) • [🛠️ Troubleshooting](#️-troubleshooting)

</div>

---

## ✨ Features

- **Live detection board** with the current verdict, temperature trace and KPI cards
- **Charts** for verdicts, colors and temperature
- **Filterable history** of all detections, saved in `storage/detections.json` and kept across restarts
- **SD snapshots** received over serial and shown as the last frame found in each file
- **Debug console** with serial monitor, NRF frames, runtime state, errors, stored file inspection and protocol reference
- **Light and dark themes** from the header switch
- **Test frame sender** to try the whole pipeline without the radio

## 📄 Pages

| Page | URL | Content |
|------|-----|---------|
| **Système de tri intelligent** | `/` | Current verdict, temperature trace, KPI cards, charts, filterable history, last frame per snapshot |
| **Debug** | `/debug` | Serial monitor, NRF frames, runtime state, errors, stored files, protocol reference |

---

## 🏗️ Architecture

```
┌──────────────┐   NRF24L01   ┌───────────────────────┐
│ Sorting unit │ ───────────▶ │        Arduino        │
│ (transmitter)│  <id,t,c,s>  │  NRF + SD + LCD/servo │
└──────────────┘              └───────────┬───────────┘
                                          │ USB serial, 115200 baud
                              ┌───────────▼───────────┐
                              │   Flask app (app.py)  │
                              │   serial reader       │
                              │   storage/ (files +   │
                              │   detections.json)    │
                              └───────────┬───────────┘
                                          │ HTTP
                              ┌───────────▼───────────┐
                              │   Browser dashboard   │
                              │   /  and  /debug      │
                              └───────────────────────┘
```

## 📁 Project Structure

```
.
├── arduino_receiver.ino     # Arduino sketch (SD + NRF + serial protocol)
├── app.py                   # Flask backend + serial reader
├── requirements.txt         # Python dependencies
├── templates/
│   ├── base.html            # Shared layout and theme system
│   ├── index.html           # Detection board
│   └── debug.html           # Debug console
├── storage/                 # Received files and detection history
└── docs/                    # Screenshots used in this README
```

---

## 🔌 Hardware Setup

| Component | Pin |
|-----------|-----|
| SD card CS | D4 |
| NRF24L01 CE | D7 |
| NRF24L01 CSN | D8 |
| SPI MOSI | D11 |
| SPI MISO | D12 |
| SPI SCK | D13 |

---

## 🚀 Quick Start

### 1. Arduino

1. Open `arduino_receiver.ino` in the Arduino IDE.
2. Check the wiring against the table above.
3. Upload the sketch.
4. **Close the Arduino Serial Monitor.** The COM port can only be used by one app at a time.

### 2. PC

1. Install **Python 3.10 or later**.
2. Install the dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Open `app.py` and set your Arduino port:
   ```python
   SERIAL_PORT = "COM5"  # change to your port
   ```
4. Start the app:
   ```bash
   python app.py
   ```
5. Open **http://127.0.0.1:5000**

### Expected terminal output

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

---

## 📡 Serial Protocol

### Detection frame

```text
<43,27.0,VERT,CONFORME>
```

| Field | Example | Meaning |
|-------|---------|---------|
| `id` | `43` | Detection number |
| `temperature` | `27.0` | Measured temperature |
| `color` | `VERT` | Detected color |
| `status` | `CONFORME` | Verdict |

Frames must fit in **32 bytes** (NRF24L01 payload limit).

### Serial messages

| Message | Meaning |
|---------|---------|
| `SYSTEM_START` | Arduino booted |
| `SD_READY` / `NRF_READY` | SD card and radio initialised |
| `SD_BEGIN` / `SD_END` | Start and end of an SD snapshot |
| `FILE\|<name>\|<size>` | Start of a file in the snapshot |
| `CHUNK\|<hex>` | A piece of file data, hex-encoded |
| `FILE_END` | End of the current file |
| `NRF\|<frame>` | A frame received over the radio |

---

## 🧪 Testing Without the Radio

The debug console has a **Send test frame** box. It writes a bare frame to the open serial port:

```text
<43,27.0,VERT,CONFORME>
```

The receiver sketch's `simulateNRF()` treats it as a radio packet. It echoes `NRF|<...>` back, updates the LCD and servo, and appends the frame to the SD log. The detection board updates within a second.

- Frames use the 4-field format `id,temperature,color,status` and must fit in 32 bytes.
- The serial link must be connected. The send button stays disabled while the port is offline.
- The sample buttons fill the box with a valid conforme or non-conforme frame.

---

## 🛠️ Troubleshooting

If the port is wrong or busy, you will see:

```text
[SERIAL] Connection error: could not open port 'COM5': ... Retrying in 2s...
```

| Problem | Fix |
|---------|-----|
| Port busy or access denied | Close the Arduino Serial Monitor and any other program using the port |
| Wrong port | Check the port in Arduino IDE under Tools > Port, then update `SERIAL_PORT` in `app.py` |
| No data on the dashboard | Check that the sketch is uploaded and the baud rate is 115200 |
| Send button disabled | The serial link is offline. Check the terminal for connection errors |

---

## ⚠️ Notes & Limitations

- Only SD **root-directory** files are scanned.
- NRF reception is paused while an SD snapshot is being transferred.
- `storage/` is temporary local storage on the PC. Files with the same name are overwritten on the next snapshot.

---

## 🗺️ Roadmap

- [x] Serial protocol with SD snapshots and NRF frames
- [x] Detection board and debug console
- [x] Persistent history and light/dark themes
- [ ] Scan SD subdirectories
- [ ] CSV export of detection history
- [ ] Buffer NRF frames during SD transfers

---

## 📬 Contact

Built by **YOUR NAME**
📧 your.email@example.com
🐙 [@your-github-username](https://github.com/your-github-username)

📄 Released under the MIT License.
