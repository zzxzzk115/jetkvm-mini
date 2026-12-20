# JetKVM Mini W · eduroam

[下载 Mini W 固件](https://github.com/zzxzzk115/jetkvm-mini/releases/latest) · [固件构建与签名](https://github.com/zzxzzk115/jetkvm-mini/actions/workflows/mini-w.yml)

[每周同步上游](https://github.com/zzxzzk115/jetkvm-mini/actions/workflows/sync-upstream.yml) 每周一 UTC 03:37 检查 `jetkvm/mini`，将本仓库的 `main` 快进至上游版本。若有待合入的更新，CI 在临时目录试合并到 `eduroam` 并测试，不接触发布密钥。维护者通过[比较页面](https://github.com/zzxzzk115/jetkvm-mini/compare/eduroam...main?expand=1)审核工作流、分区、C5 镜像和代码变更，解决冲突后合入 `eduroam`，触发编译、验签和发布。

首次从原厂或早期社区版（含 `0.5.0-eduroam.5`）切换时，请先备份，再使用 USB 安装包。之后用原厂网页的 **Settings → General → Check for Updates** 更新本分支固件。设备会验证 Fork 独立签名。社区构建尚未实机验证。

[安装与配网说明](tools/eduroam/README.md) · [每日更新任务](https://github.com/zzxzzk115/jetkvm-mini/actions/workflows/eduroam-catalog.yml) · [下载签名预设库](https://raw.githubusercontent.com/zzxzzk115/jetkvm-mini/eduroam-feed/latest.jkc)

这个社区分支为无线版 Mini W 增加了 eduroam 配网和预设更新。首次安装需要 USB 刷机。以后打开设备本地网页的 **设置 → 网络 → eduroam** 即可更新预设或离线导入签名包。更新后重新配网才能让已有连接使用新证书。

Community firmware for Mini W with password-based eduroam setup and signed catalog updates. The local Web UI can update the catalog independently of firmware. The screenshot shows a simulated device. Physical device testing is still required. This fork is independent of JetKVM and eduroam.

![Mini W eduroam update preview](docs/eduroam-update.png)

---

<div align="center">

![JetKVM Mini](docs/assets/banner.png)

Firmware for the JetKVM Mini, a KVM-over-IP device built on the ESP32-P4.

[![Tests](https://img.shields.io/github/actions/workflow/status/jetkvm/mini/tests.yml?branch=main&style=flat-square&label=tests)](https://github.com/jetkvm/mini/actions/workflows/tests.yml)
[![License](https://img.shields.io/github/license/jetkvm/mini?style=flat-square)](LICENSE)

[Website](https://jetkvm.com) &bull;
[Docs](https://jetkvm.com/docs/devices/jetkvm-mini) &bull;
[Hardware](#hardware) &bull;
[Build](#build-and-flash) &bull;
[Testing](docs/testing.md) &bull;
[Security](SECURITY.md)

</div>

---

Plug the Mini into a computer's HDMI and USB ports, and control that computer from a browser: see its screen, type, click and boot it from a disk image, from anywhere on your network or through JetKVM Cloud.

## Features

- **Video and sound**: HDMI capture up to 1080p30 or 720p60 and the computer's audio, streamed to the browser over WebRTC.
- **Keyboard and mouse**: the Mini is a USB keyboard and mouse to the computer, so it works in the BIOS and before any OS starts.
- **Virtual media**: mount a disk or CD-ROM image from the TF card or from a URL, and boot the computer from it.
- **The JetKVM web UI**: the same UI as [JetKVM](https://github.com/jetkvm/kvm), served from the device.
- **Remote access**: JetKVM Cloud, Tailscale and WireGuard, plus MQTT for home automation.
- **Hotspot mode** (Mini W): where there is no network to join, the Mini W hosts its own Wi-Fi network.
- **Local discovery**: the Mini answers to `<hostname>.local` and advertises itself as `_jetkvm._tcp` (Bonjour/DNS-SD), with TXT records for its device ID, setup state and firmware version.
- **OS Services**: with the OS Services companion installed on the computer, the Mini can show its desktop at higher resolutions and share a terminal, the clipboard and file drops.
- **Signed updates**: firmware updates over the air, verified against a GPG signature.

## Hardware

<table>
<tr>
<td align="center"><img src="docs/assets/jetkvm-mini-back.webp" alt="Back of the JetKVM Mini: Ethernet, HDMI and two USB-C ports" width="400"><br><b>JetKVM Mini</b>: wired, IP101 Ethernet</td>
<td align="center"><img src="docs/assets/jetkvm-mini-w-back.webp" alt="Back of the JetKVM Mini W: two USB-C ports and HDMI" width="400"><br><b>JetKVM Mini W</b>: Wi-Fi, an ESP32-C5 over SDIO</td>
</tr>
</table>

Both have a full-size HDMI input (TC358743, up to 1080p30 or 720p60), a 240×240 display and a TF card slot. The USB-C port marked with a monitor goes to the computer for keyboard, mouse and virtual media; the EXT port takes power or an extension. Either port can power the Mini. See [hardware variants](docs/hardware-variants.md) for wiring and Wi-Fi setup, and the [JetKVM Mini docs](https://jetkvm.com/docs/devices/jetkvm-mini) for using it.

## Build and flash

Requires [ESP-IDF 6.0.2](https://docs.espressif.com/projects/esp-idf/en/v6.0.2/esp32p4/get-started/) and Node.js 22.

Build the web UI:

```sh
cd frontend/jetkvm-ui
HUSKY=0 npm ci
npm run build:device -- --outDir dist-p4
cd ../..
```

Build and flash the firmware for your variant:

```sh
# Ethernet
idf.py -B build-ethernet -DJETKVM_BOARD_VARIANT=ethernet build
idf.py -B build-ethernet -p /dev/ttyACM0 flash monitor

# Wi-Fi
idf.py -B build-wifi -DJETKVM_BOARD_VARIANT=wifi build
idf.py -B build-wifi -p /dev/ttyACM0 flash monitor
```

Once it boots, open the address shown on the device's display in a browser.

## Tests

```sh
tools/run_all_tests.sh
```

Runs the host tests after `idf.py reconfigure`. See [testing](docs/testing.md) for the device test suites.

## License

JetKVM's code is licensed under [MIT](LICENSE). Third-party notices are in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
