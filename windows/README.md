# AirDrop on Windows

The x64 Windows client keeps the project's Send, Receive, and Activity views. It uses the separately installed NekoDrop 3.2.0 AirDrop engine to transfer files through the native Apple AirDrop menu. The iPhone or iPad uses its built-in AirDrop.

## Set up

1. Check your Windows PC's Wi-Fi adapter. NekoDrop requires a supported adapter and Bluetooth. Its hardware table lists the Intel AX200 as supported in user reports. [Supported adapters](https://github.com/zheznanohana/nekodrop/blob/v3.2.0/docs/CARDS.md)
2. Install the official NekoDrop 3.2.0 release to its default Program Files location. Its installer sets up the Windows radio service and driver and requires administrator access. [NekoDrop 3.2.0](https://github.com/zheznanohana/nekodrop/releases/tag/v3.2.0)
3. In the NekoDrop tray app, select your preferred radio mode and quit its tray app. Open this project's AirDrop app from Start after running **AirDrop-Setup-x64.exe**.
4. In **Send**, add files and choose **Find devices**. In **Receive**, choose **Start receiving** before opening the Apple share sheet. On the Apple device, turn on Wi-Fi and Bluetooth and choose **Everyone for 10 Minutes**. [Apple AirDrop settings](https://support.apple.com/en-am/119857)

**Activity → Check hardware** queries the NekoDrop service. NekoDrop manages Wi-Fi and may pause router access in on-demand mode. Concurrent mode is available on compatible adapters. The installer for this desktop app is unsigned and installs into your user account. [NekoDrop radio modes](https://github.com/zheznanohana/nekodrop/blob/v3.2.0/docs/USAGE.md#modes)

## Build

On x64 Windows, install Python 3.12 and Inno Setup 6, then run `./windows/build.ps1` from PowerShell. The setup executable and SHA-256 checksum are written to `dist/`. The Windows GitHub Actions job builds the installer and checks that the packaged window starts.

The desktop package uses Qt for Python 6.8.3 and shiboken 6.8.3 as separately loaded libraries. [Qt for Python source](https://code.qt.io/cgit/pyside/pyside-setup.git/tag/?h=v6.8.3) · [Qt 6.8.3 source](https://download.qt.io/archive/qt/6.8/6.8.3/single/)
