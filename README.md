<div align="center">

# RS-232 串口快传 (SerialDrop)

**面向 Windows 双机的 USB 转 RS-232 串口直连文件传输与实时留言工具，提供类蓝牙配对与接收体验。**

[![Release](https://img.shields.io/github/v/release/jinlin-twin/SerialDrop?style=flat-square&color=2563EB)](https://github.com/jinlin-twin/SerialDrop/releases/latest)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-059669?style=flat-square)](https://github.com/jinlin-twin/SerialDrop/releases/latest)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square)](https://www.python.org/)
[![UI](https://img.shields.io/badge/UI-PyQt6-41CD52?style=flat-square)](https://pypi.org/project/PyQt6/)

**简体中文** | [English](README.en.md)

</div>

---

无需网络、Wi-Fi 或 U 盘，仅通过两根 USB 转 RS-232 串口线即可在两台 Windows 电脑之间高速、可靠地互传文件与文本。基于开源项目 [`HC08FileTransfer`](https://github.com/shuowang0217/HC08FileTransfer) 深度重构，移除蓝牙限速并采用现代双栏 PyQt6 界面。

![SerialDrop 界面预览](docs/preview.png)

## 核心特性

- **类蓝牙配对体验**：打开串口进入待命监听，任一方发起连接请求，对端弹窗一键同意/拒绝，支持实时心跳保活与 USB 拔线检测。
- **文件与文件夹互传**：支持拖放与多文件队列连传；接收端弹窗可自定义保存路径、开启本次连接自动接收；文件夹自动打包并在接收端自动解压还原。
- **高可靠串口协议**：COBS 帧定界 + CRC32 + 滑动窗口重传、低波特率自适应超时、断点续传（`.part`）与全文件 SHA-256 校验。
- **双机公共留言板**：走独立消息通道，可在文件传输中并发互发文本/命令；支持复制、单条删除与清空同步；纯内存暂存，重启自动清空。
- **应用内检查更新**：一键查询 GitHub Releases（内置免限流降级通道），打包版支持应用内下载并原地自动替换旧版 `SerialDrop.exe` 重启。

## 硬件接线说明

两台电脑的 USB 转 RS-232 线之间必须使用 **交叉串口线（Null-Modem / DB9 母对母交叉线）**，不可使用直连线：

| 电脑 A | 连接关系 | 电脑 B |
| :--- | :---: | :--- |
| **TXD** | ↔ | **RXD** |
| **RXD** | ↔ | **TXD** |
| **GND** | ↔ | **GND** |

> 两端串口参数需保持一致（默认推荐 `115200, 8, N, 1`）。

## 快速使用

1. **下载运行**：在 [GitHub Releases](https://github.com/jinlin-twin/SerialDrop/releases/latest) 下载 `SerialDrop-v2.2.1-win64.zip`，解压到两台电脑后双击 `SerialDrop.exe`。
2. **打开串口**：两端选择各自 COM 口与相同波特率，点击「打开串口（开启监听）」。
3. **配对连接**：任一方点击「发起连接请求」，另一台弹窗点击「同意连接」。
4. **开始互传**：拖放或选择文件/文件夹即可发送，也可在「公共留言板」实时互发文本。

## 源码运行与打包

```powershell
# 1. 初始化虚拟环境并运行测试
.\setup.ps1

# 2. 源码启动界面
.\run.ps1

# 3. 打包 Windows 免安装版与 Release 压缩包
.\build.ps1
```
