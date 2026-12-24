<div align="center">

# SerialDrop (RS-232 File Transfer)

**AirDrop-like file transfer & live message board between two Windows PCs over a USB-to-RS232 serial cable.**

[![Release](https://img.shields.io/github/v/release/jinlin-twin/SerialDrop?style=flat-square&color=2563EB)](https://github.com/jinlin-twin/SerialDrop/releases/latest)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-059669?style=flat-square)](https://github.com/jinlin-twin/SerialDrop/releases/latest)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square)](https://www.python.org/)
[![UI](https://img.shields.io/badge/UI-PyQt6-41CD52?style=flat-square)](https://pypi.org/project/PyQt6/)

[简体中文](README.md) | **English**

</div>

---

SerialDrop is a lightweight, offline Windows desktop tool for **air-gapped or dual-PC file sharing over RS-232 / USB-to-Serial cables** — no network, Wi-Fi, or USB flash drive required. Built on top of [`HC08FileTransfer`](https://github.com/shuowang0217/HC08FileTransfer) with Bluetooth BLE limits removed and redesigned for high-speed RS-232 reliability.

![SerialDrop UI Preview](docs/preview.png)

## Features

- **Bluetooth-like Pairing**: Open COM port to listen, send a 1-click connection request, accept/reject on the peer PC, with live keepalive and hot-unplug detection.
- **Interactive File & Folder Transfer**: Drag-and-drop multi-file queue, receiver confirmation dialog with custom save path, session auto-accept, and automatic folder zip/unzip.
- **Reliable Serial Protocol**: COBS framing + CRC32 + sliding-window retransmission, adaptive low-baudrate timeouts, resume support (`.part`), and end-to-end SHA-256 verification.
- **Shared Ephemeral Message Board**: Send text, commands, or snippets concurrently during file transfers; synced delete/clear across both PCs; memory-only (auto-clears on restart).
- **In-App GitHub Auto-Updater**: Check for new releases directly from the UI (with rate-limit-free fallback) and perform safe in-place updates for packaged `.exe` builds.

## Hardware Wiring (Important)

Connect two Windows PCs using two USB-to-RS232 adapters joined by a **Null-Modem (crossover) cable** — do **not** use a straight-through cable:

| PC A | Connection | PC B |
| :--- | :---: | :--- |
| **TXD** | ↔ | **RXD** |
| **RXD** | ↔ | **TXD** |
| **GND** | ↔ | **GND** |

> Both PCs must use the same serial settings (default: `115200, 8, N, 1`).

## Quick Start

1. **Download**: Grab `SerialDrop-v2.2.1-win64.zip` from [GitHub Releases](https://github.com/jinlin-twin/SerialDrop/releases/latest), unzip on both PCs, and run `SerialDrop.exe`.
2. **Open Port**: Select each PC's COM port and matching baudrate, then click **Open Port**.
3. **Pair**: Click **Request Connection** on one PC and click **Accept** on the other.
4. **Transfer**: Drag and drop files/folders to send, or switch to the **Message Board** tab for live text exchange.

## Build from Source

```powershell
# 1. Setup virtual environment & run tests
.\setup.ps1

# 2. Run GUI from source
.\run.ps1

# 3. Build standalone Windows executable & release zip
.\build.ps1
```
