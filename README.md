# HC08FileTransfer

一个面向 Windows 的双电脑文件传输上位机，支持通过 HC-08 等蓝牙模块进行串口透明传输，也支持 BLE GATT 模式。

## 功能特性

- 串口模式与 BLE GATT 模式
- 双电脑文件发送与接收
- 文件与文件夹传输
- 文件夹自动 ZIP 打包
- COBS 帧编码
- CRC32 数据校验
- SHA-256 文件完整性校验
- 断点续传
- 传输进度、速度和状态显示
- 支持 PyInstaller 打包为 Windows 程序

## 环境要求

- Windows 10/11
- Python 3.10 或更高版本
- HC-08 或兼容串口蓝牙模块；BLE 模式需要 Windows BLE 支持

## 安装

在 PowerShell 中执行：

```powershell
./setup.ps1
```

也可以手动创建虚拟环境并安装依赖：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 运行

```powershell
./run.ps1
```

或者：

```powershell
.\.venv\Scripts\python.exe main.py
```

## 打包

```powershell
./build.ps1
```

生成的程序位于 `dist/HC08FileTransfer/`，打包目录不会提交到源码仓库。

## 使用说明

### 串口模式

1. 两台电脑分别连接蓝牙串口模块。
2. 在软件中选择串口模式。
3. 选择对应 COM 端口和波特率。
4. 建立连接后，一端选择文件或文件夹并开始发送。
5. 接收端选择保存目录并等待接收。

### BLE 模式

1. 打开 BLE 模块并确保其可被扫描。
2. 在软件中选择 BLE 模式。
3. 扫描并选择目标设备。
4. 配置或确认服务 UUID、写特征 UUID 和通知特征 UUID。
5. 连接后进行文件传输。

## 项目结构

```text
app/
├── protocol/      # 数据帧、COBS、协议解析与协议引擎
├── transfer/      # 文件发送、接收、续传和 ZIP 处理
├── transports/    # 串口与 BLE 通信接口
├── ui/            # PySide6 用户界面
├── constants.py
├── models.py
└── settings.py
main.py
requirements.txt
setup.ps1
run.ps1
build.ps1
```

## 版本

当前版本：`1.1.3`

详细变更记录见 [CHANGELOG.md](CHANGELOG.md)。
