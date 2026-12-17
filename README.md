# AirDrop for KDE Plasma

Send files and folders to nearby AirDrop devices and receive files on Linux. The desktop app brings device discovery, transfer progress, and incoming approvals into one KDE window, with [Owly](https://github.com/t4t5/owly) handling the radio and transfers.

![AirDrop Send view with a file and folder queue, two nearby devices, and a radio-buoy illustration](docs/screenshots/send.jpg)

[Install](#install) · [Send and receive](#send-and-receive) · [Compatibility](#compatibility) · [Troubleshooting](#troubleshooting) · [Development](#development)

For the Windows x64 client and its radio requirements, see the [Windows setup guide](windows/README.md).

## Install

These instructions target **CachyOS and Arch Linux with KDE Plasma**. You need a supported Wi-Fi adapter, NetworkManager, systemd, a local Polkit session, and PySide6 for the system Python. A Bluetooth LE adapter with BlueZ helps wake nearby Apple receivers. Check the [Owly hardware table](https://github.com/t4t5/owly#supported-hardware) for your driver, chipset, and operating mode before installing.

### 1. Build the backend

On an up-to-date Arch-based system, install the build and runtime dependencies. If you already use Rust through rustup, keep that toolchain and omit `rust` from the package command. The build requires **Rust 1.88 or newer**.

```sh
sudo pacman -S --needed base-devel git rust pyside6 networkmanager polkit bluez iproute2 iputils
git clone https://github.com/hipstereclipse/Airdrop-KDE-Plasma.git
cd Airdrop-KDE-Plasma
./scripts/build-owly.sh
```

The build script checks out [Owly 0.4.2 at a pinned commit](https://github.com/t4t5/owly/commit/0f2ca4087e6d938d823e76c856fcd04d0a0162b6) and applies the [discovery](third-party/owly/desktop-discovery.patch) and [receive progress](third-party/owly/receive-progress.patch) patches. The first build downloads Rust dependencies.

### 2. Install the radio service

For a fresh installation without an Owly package installed, use Owly's upstream installer. This step installs system files, so it requires administrator access. The daemon starts on demand over D-Bus.

```sh
sudo ./build/owly/packaging/install.sh owly
sudo systemctl daemon-reload
sudo nmcli general reload conf
```

If you already have a package-managed Owly 0.4.2 installation with the standard Arch paths, keep it and skip this step. The next step installs the patched discovery and transfer helper for your user. If Bluetooth is off, turn it on in Plasma and make sure `bluetooth.service` is running. Some Wi-Fi cards also need `hostapd` for exclusive mode. `owly doctor` reports what your card needs.

### 3. Install the desktop app

Run this as your desktop user.

```sh
./integration/install-user.sh
```

Open **AirDrop** from Plasma's application launcher. The installer also adds **Send with AirDrop** to Dolphin's context menu. You can launch the app directly with `~/.local/bin/airdrop-desktop`.

## Send and receive

**Send.** Drop files or folders into the queue, or use the file and folder pickers. On the Apple device, turn on Wi-Fi and Bluetooth, unlock it, and set AirDrop to **Everyone for 10 Minutes**. Click **Find devices**, select the recipient, choose **Send to selected**, and accept the offer on the receiving device. You can also enter a known device name manually. [Apple's AirDrop setup instructions](https://support.apple.com/en-am/119857)

**Receive.** Open **Receive**, choose a device name and save folder if needed, then click **Start receiving**. Select the PC in the Apple device's AirDrop share sheet. Approve the request on the PC within 12 seconds. The status bar shows how much data has arrived, with a percentage when the sender reports file sizes. The default destination is the desktop's Downloads directory, inside its **AirDrop** folder.

![AirDrop Receive view with device and download settings, a live byte count, and a transfer progress bar](docs/screenshots/receive.jpg)

**Review activity.** Open **Activity** for the last 50 recorded entries, or select **Diagnostics** to run a hardware check and copy the current session log. History is stored in the app's local user settings and can be cleared from that view. Failed sends keep the outgoing queue ready for another attempt.

![AirDrop Activity view showing example sent, received, and declined entries](docs/screenshots/activity.jpg)

*Screenshots use sample devices, files, and transfer activity.*

## Compatibility

| Area | What to expect |
| --- | --- |
| Wi-Fi adapter | Support depends on the chipset, driver, and operating mode. Intel AX200 is an example of a card that uses exclusive mode. |
| Wi-Fi availability | Exclusive mode pauses regular Wi-Fi. The app releases the radio after a send, after 90 seconds of idle discovery results, or when you stop or close the app. |
| Apple discovery | Use **Everyone for 10 Minutes**. Contacts Only and AirDrop requests that require entering a pairing code are outside the current desktop flow. |
| Scope of testing | Desktop flows are covered with simulated devices and transfers. A physical iPhone transfer for this desktop build is still unverified. |

See the [Owly hardware notes](https://github.com/t4t5/owly#supported-hardware) and [Apple's current AirDrop requirements](https://support.apple.com/en-am/119857) for device-specific details.

To stay online with an exclusive-mode adapter, connect the PC via Ethernet, or assign a second supported Wi-Fi adapter to AirDrop and keep the primary adapter on your router. Owly's shared mode also keeps Wi-Fi connected on supported hardware when the router uses channel 6, 44, or 149. [Owly radio modes and adapter selection](https://github.com/t4t5/owly#modes)

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| **Find devices** finds nothing | Unlock the recipient, confirm **Everyone for 10 Minutes** is still active, and check Wi-Fi and Bluetooth on both sides. Try **Search again**. |
| **Setup incomplete** or the radio fails to start | Open **Activity → Diagnostics** and run **Check hardware**. Check `owly doctor` and `journalctl -u owlyd -b` if the system service fails. |
| The phone cannot find the PC | Leave **Start receiving** active and open the phone's AirDrop share sheet. If a firewall is enabled, check that it permits IPv6 link-local traffic on `awdl0` for UDP 5353 and TCP 8771. |
| A search paused regular Wi-Fi | Click **Stop AirDrop** to give the adapter back to NetworkManager. |

### Uninstall

Close AirDrop first. To remove the desktop integration, remove `~/.local/bin/airdrop-desktop` and `~/.local/libexec/airdrop/`. From your XDG data directory (usually `~/.local/share`), remove `applications/airdrop.desktop`, `kio/servicemenus/airdrop-send.desktop`, and `icons/hicolor/128x128/apps/airdrop-desktop.png`. Received files are stored separately.

If Owly was installed through your package manager, use that manager to remove it when no other app needs it. For a source installation, `./build/owly/packaging/install.sh --list owly` lists the installed system files.

## Development

The Qt desktop client and its simulated-process tests are in `integration/`. The installer keeps system radio management in Owly and runs the desktop and transfer processes as your user.

```sh
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s integration -v
```

## License and credits

The desktop project uses the [Apache License 2.0](LICENSE). The radio and transfer backend is [Owly by T4T5](https://github.com/t4t5/owly), and its [MIT license notice](third-party/owly/LICENSE) accompanies the patches. The radio-buoy illustration was created for this app with ImageGen. [Artwork prompt](integration/assets/signal-buoy-prompt.txt)
