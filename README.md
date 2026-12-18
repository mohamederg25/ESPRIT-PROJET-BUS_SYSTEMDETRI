<!-- PORTFOLIO
{
  "title": "SmartSort: short, clear, easy to remember",
  "summary": "Embedded sorting system: two Arduino boards with colour and temperature sensors, NRF24L01 radio link, SD logging, LCD, servo, LEDs and buzzer, connected over USB serial to a local Flask live dashboard and debug console.",
  "image": "docs/screenshot.png",
  "tags": ["Arduino", "C++", "NRF24L01", "TCS34725", "DS1621", "SD Card", "Flask", "Python", "pyserial", "Vanilla JS"],
  "demo": null,
  "featured": true,
  "status": "completed"
}
-->
<div align="center">

# SmartSort: short, clear, easy to remember

**Embedded Colour Sorting & Telemetry System**

[![Arduino](https://img.shields.io/badge/Arduino-Uno-00979D?logo=arduino&logoColor=white)](https://www.arduino.cc)
[![C++](https://img.shields.io/badge/C%2B%2B-Embedded-00599C?logo=cplusplus&logoColor=white)](https://www.arduino.cc)
[![NRF24L01](https://img.shields.io/badge/NRF24L01-2.4GHz-010101?logo=wire&logoColor=white)](https://www.nordicsemi.com)
[![Flask](https://img.shields.io/badge/Flask-3-000000?logo=flask&logoColor=white)](https://flask.palletsprojects.com)
[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)](https://www.python.org)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)

**♻️ Système de tri intelligent** is an embedded sorting system built on two Arduino boards. A sender board reads the colour and temperature of each piece. A receiver board checks the result, sorts the piece with a servo, shows it on an LCD and logs the frame to an SD card. A Flask dashboard on the PC shows every detection in real time over USB serial.

> ⚡ **From sensor to screen: detect, classify, sort, log and display — in one pipeline.**



[✨ Features](#-features) • [🏗️ Architecture](#️-architecture) • [🛠️ Tech Stack](#️-tech-stack) • [🚀 Quick Start](#-quick-start) • [📡 Protocol](#-serial-protocol) • [📁 Structure](#-project-structure) • [🗺️ Roadmap](#️-roadmap) • [🤝 Contact](#-contact)

</div>

---

## 🎯 About

This is an embedded systems project. It has three parts:

- **Sender node** (Arduino + colour sensor + temperature sensor) detects a piece, classifies its colour, reads the temperature, and sends a frame over a 2.4 GHz radio link.
- **Receiver node** (Arduino + radio + LCD + servo + SD card + LEDs + buzzer) receives the frame, shows the decision, moves the servo to the right bin, signals with LEDs and buzzer, and writes the frame to the SD card.
- **PC dashboard** (Python + Flask) reads the receiver over USB serial, receives SD file snapshots, and shows live detections and diagnostics in a browser.

**Who it is for:** students, teachers and makers who work with embedded systems, sensor fusion, radio protocols and serial telemetry.

---

## ✨ Features

### 📡 Sender Node (Arduino Uno)
- **Colour classification** with the TCS34725 sensor (ROUGE, VERT, BLEU, JAUNE, ORANGE, VIOLET, BLANC, NOIR, GRIS)
- **Background calibration** at boot (20 samples) so small light changes do not cause false detections
- **Temperature reading** with the DS1621 sensor over I2C
- **Conformity rule** with a 25 °C threshold and an allowed colour set for each range
- **Stable detection** with a 150 ms debounce before classification
- **Compact radio frame** (`<id,temperature,color,status>`) that fits in the 32-byte NRF24L01 payload
- **Local serial log** at 9600 baud for debugging

### 📻 Receiver Node (Arduino Uno)
- **NRF24L01 reception** on channel 76, 250 kbps, 32-byte payload
- **Frame parser** that validates `<id,temp,color,status>`
- **Servo sorting**: 0° for CONFORME, 180° for NON_CONFORME, 90° neutral when no piece is present
- **LCD status** (16×2 I2C) with temperature, colour and verdict
- **Visual and sound signals**: green LED, red LED and 1000 Hz buzzer
- **SD card logging** to `TRAMES.TXT` (append per frame)
- **Automatic snapshot** of the SD root every 60 seconds over USB serial
- **Serial simulation** so you can test without the radio

### 🖥️ PC Dashboard (Flask + pyserial)
- **Live dashboard** (`/`) with the current verdict, KPI cards, temperature trace, verdict/colour/temperature charts and a filterable history
- **Debug console** (`/debug`) with a serial monitor, NRF frames, runtime state, errors, stored file inspection and the protocol reference
- **Automatic reconnect** to the serial port every 2 seconds
- **Persistent history** in `storage/detections.json` (last 500 detections) across restarts
- **File snapshots** received in hex chunks and stored in `storage/`
- **Test frames** sent to the serial port from the browser (with frame validation)
- **Light and dark themes** from the header switch

### 🔐 Safety and Limits
- **Frame size check**: a radio frame must stay under 32 bytes
- **Frame format check**: `<id,temperature,color,status>` only
- **Safe file names**: uploaded snapshot names are cleaned before saving
- **SPI arbitration**: the receiver stops radio listening while it writes or reads the SD card
- **Thread-safe state**: one lock protects the shared Flask state

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     SENDER NODE (Arduino)                   │
│  ┌──────────────┐  ┌──────────────┐  ┌───────────────────┐  │
│  │ TCS34725     │  │ DS1621       │  │  Classification   │  │
│  │ colour (I2C) │  │ temp (I2C)   │  │  + conformity     │  │
│  └──────┬───────┘  └──────┬───────┘  └─────────┬─────────┘  │
│         └─────────────────┴────────────────────┘            │
│                    NRF24L01 TX  <id,temp,color,status>      │
└────────────────────────────┬────────────────────────────────┘
                             │ 2.4 GHz · 250 kbps · channel 76
┌────────────────────────────▼────────────────────────────────┐
│                    RECEIVER NODE (Arduino)                  │
│  ┌──────────────┐  ┌──────────────┐  ┌───────────────────┐  │
│  │ NRF24L01 RX  │  │ Frame parser │  │ LCD + Servo +     │  │
│  │ 32 bytes     │  │ + decision   │  │ LEDs + Buzzer     │  │
│  └──────┬───────┘  └──────┬───────┘  └───────────────────┘  │
│         │                 └─► SD card  TRAMES.TXT           │
│         └─► USB serial (115200 baud)                        │
└────────────────────────────┬────────────────────────────────┘
                             │ sys lines: SYSTEM_START, SD_READY, NRF_READY,
                             │ NRF|<frame>, FILE|name|size, CHUNK|hex, SD_END
┌────────────────────────────▼────────────────────────────────┐
│                 PC (Flask + pyserial, port 5000)            │
│  ┌──────────────┐  ┌──────────────┐  ┌───────────────────┐  │
│  │ Serial worker│  │ Parser +     │  │ REST API + pages  │  │
│  │ auto-reconnect│ │ state store  │  │ /  /debug  /api/* │  │
│  └──────┬───────┘  └──────┬───────┘  └───────────────────┘  │
│         └─────────────────┴─► storage/ (snapshots, .json)   │
└─────────────────────────────────────────────────────────────┘
```

---

## 🛠️ Tech Stack

| Layer | Technology | Purpose |
|-------|-----------|---------|
| **Sender MCU** | Arduino Uno (AVR) | Colour and temperature detection, radio TX |
| **Receiver MCU** | Arduino Uno (AVR) | Radio RX, sorting, LCD, SD logging |
| **Radio** | NRF24L01 (RF24 library) | 2.4 GHz wireless link between boards |
| **Colour sensor** | Adafruit TCS34725 | RGB + clear light reading |
| **Temperature sensor** | DS1621 | I2C temperature reading |
| **Storage** | SD card module (SPI) | On-board log (`TRAMES.TXT`) |
| **Outputs** | 16×2 I2C LCD, servo, LEDs, buzzer | Status and sorting |
| **Backend** | Python 3.10+ · Flask 3 · pyserial | Serial reader, REST API, dashboard |
| **Frontend** | HTML, CSS, vanilla JS, hand-drawn SVG charts | Live dashboard and debug console |
| **Storage (PC)** | JSON + text files in `storage/` | Detection history and SD snapshots |

---

## 🚀 Quick Start

### Prerequisites
- **Arduino IDE** with the libraries: `RF24`, `Adafruit TCS34725`, `LiquidCrystal_I2C`, `Servo`, `DigitalIO`
- **Python** 3.10 or later
- **Two Arduino Uno boards** with the sensors and modules wired as below

### 1. Clone and install
```bash
git clone https://github.com/mohamederg25/ESPRIT-PROJET-BUS.git
cd ESPRIT-PROJET-BUS

pip install -r requirements.txt
```

### 2. Wire the boards

**Sender node**

| Module | Pin |
|--------|-----|
| TCS34725 | SDA, SCL (I2C) |
| DS1621 | SDA, SCL (I2C, address 0x48) |
| NRF24L01 | CE = D7, CSN = D8, MOSI = D11, MISO = D12, SCK = D13 |

**Receiver node**

| Module | Pin |
|--------|-----|
| SD card | CS = D4 |
| NRF24L01 | CE = D7, CSN = D8 |
| Servo | D6 |
| Green LED | D2 |
| Red LED | D3 |
| Buzzer | D5 |
| LCD 16×2 | I2C, address 0x27 |
| SPI MOSI / MISO / SCK | D11 / D12 / D13 |

### 3. Upload the sketches
1. Open `arduino_sender/arduino_sender.ino` in Arduino IDE and upload it to the **sender** board.
2. Open `arduino_receiver/arduino_receiver.ino` and upload it to the **receiver** board.
3. Keep both boards on the same radio settings: channel 76, 250 kbps, address `00001`.
4. Close the Arduino Serial Monitor. Only one app can use the COM port.

### 4. Start the dashboard
1. Open `app.py` and set your receiver port:
   ```python
   SERIAL_PORT = "COM4"  # change to your port
   ```
   Baud rate must stay `115200` for the receiver.
2. Run:
   ```bash
   python app.py
   ```
3. Open **http://127.0.0.1:5000** 🎉

### 🧪 Testing without the radio
Use the **Send test frame** box on the `/debug` page. It writes a frame to the open serial port:

```text
<43,27.0,VERT,CONFORME>
```

The receiver sketch treats it as a radio packet: it prints `NRF|<...>`, moves the servo, updates the LCD, and appends the frame to `TRAMES.TXT`. The dashboard updates within one second.

---

## 📡 Serial Protocol

### Frames
```text
<id,temperature,color,status>
```
Example: `<43,27.0,VERT,CONFORME>` (max 32 bytes, 4 fields).

### System lines (Arduino → PC)

| Line | Meaning |
|------|---------|
| `SYSTEM_START` | Receiver booted |
| `SD_READY` / `SD_ERROR` | SD card init result |
| `NRF_READY` / `NRF_ERROR` | Radio init result |
| `NRF|<frame>` | Frame received over radio or simulation |
| `DECISION|<status>` | Parsed verdict |
| `SD_BEGIN` / `SD_END` | Snapshot start and end |
| `FILE|<name>|<size>` | A file is about to be sent |
| `CHUNK|<hex>` | 32-byte hex chunk of the file |
| `FILE_END` | File complete |
| `INVALID_FRAME` | Bad frame format |

### API endpoints

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/` | Live detection dashboard |
| GET | `/debug` | Debug console |
| GET | `/api/status` | Current system state |
| GET | `/api/detections` | Detection history and file detections |
| GET | `/api/debug` | Full debug snapshot |
| POST | `/api/send` | Send a test frame over serial |
| GET | `/api/file/<name>` | Text preview and parsed data of a stored file |
| GET | `/download/<name>` | Download a stored snapshot |

---

## 📖 Scripts Reference

| Command | Action |
|---------|--------|
| `pip install -r requirements.txt` | Install Flask and pyserial |
| `python app.py` | Start the dashboard on port 5000 |
| `python app.py` (with wrong port) | Serial worker retries every 2 seconds |

---

## 📁 Project Structure

```text
ESPRIT-PROJET-BUS/
├── arduino_sender/
│   └── arduino_sender.ino      # Sender: colour + temperature + radio TX
├── arduino_receiver/
│   └── arduino_receiver.ino    # Receiver: radio RX, servo, LCD, SD, serial
├── templates/
│   ├── base.html               # Shared layout, theme system and styles
│   ├── index.html              # Live detection dashboard (/)
│   └── debug.html              # Debug console (/debug)
├── storage/
│   ├── detections.json         # Persistent detection history (last 500)
│   └── *.TXT / *.CSV           # Snapshots received from the SD card
├── app.py                      # Flask backend + serial worker
├── requirements.txt            # Python dependencies
└── README.md
```

---

## 🗺️ Roadmap

- [x] Sender node with colour and temperature sensing
- [x] NRF24L01 radio link between the two boards
- [x] Receiver node with servo sorting, LCD, LEDs and buzzer
- [x] SD card logging and periodic snapshots to the PC
- [x] Live Flask dashboard and debug console
- [x] Persistent detection history and test frame injection
- [ ] Recursive SD folder scan
- [ ] Export of detection history to CSV and PDF
- [ ] Mobile layout for the dashboard
- [ ] Automated tests for the frame parser

---

## 📝 Notes / Limitations

- The receiver scans only SD root-directory files.
- NRF reception is paused while an SD snapshot is transferred.
- `storage/` is temporary local storage on the PC. A new snapshot with the same name overwrites the old file.
- The detection history keeps the last 500 frames.
- The sender serial port runs at 9600 baud. The receiver serial port runs at 115200 baud.

---

## 🤝 Contributing

Contributions and suggestions are welcome.

1. Fork the repository
2. Create a branch: `git checkout -b feature/my-feature`
3. Commit your changes: `git commit -m "Add my feature"`
4. Push: `git push origin feature/my-feature`
5. Open a Pull Request

---

## 📬 Contact

<div align="center">

**ESPRIT-PROJET-BUS** · Built with ❤️ for embedded systems learning

📧 [mohamed.erguez@esprit.tn](mailto:mohamed.erguez@esprit.tn)
🐙 [@mohamederg25](https://github.com/mohamederg25)
📄 Released under the MIT License.

⭐ *If you find this project useful, please give it a star!*

</div>
