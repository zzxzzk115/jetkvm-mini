# JetKVM Mini W 网页直连 eduroam

社区测试版，仅用于无线版 **Mini W**。固件基于 [JetKVM Mini](https://github.com/jetkvm/mini) 的原生管理页面。为了在断网时也能首次配网，新增入口位于设备本机的「设置 → 网络」。厂商托管的 `jetkvm.com/wireless` 蓝牙网页保持原样。

## 更新固件

从原厂或早期社区版（含 `0.5.0-eduroam.5`）首次切换，请先备份，再按下文用 USB 安装 [Releases](https://github.com/zzxzzk115/jetkvm-mini/releases/latest) 中的 `JetKVM-Mini-W-…-USB.zip`。这一步会修改分区。原厂更新服务无法接收本分支的签名包。新固件已包含本地配网网页和 C5 无线镜像。

安装后，打开 **Settings → General → Check for Updates**，确认版本后安装并等待设备自行重启。设备需能通过 HTTPS 访问 `raw.githubusercontent.com`。更新请求只包含公共路径。自动更新沿用设备设置，首次初始化默认开启，可在 General 关闭。高级设置指定版本时填完整系统版本号，例如 `0.5.0-eduroam.7`，仅支持已发布到本通道的版本。首次发布为 `.7`，压缩包旧说明举例的 `.6` 未发布。手动指定旧版也会验签。除非确实要清除配置，请勿选重置选项。

固件只跟随本 Fork 的 [ota-feed](https://github.com/zzxzzk115/jetkvm-mini/tree/ota-feed)。预发布选项不会切换渠道或取消签名校验。设备检查版本、Mini W 型号、应用大小、分区与预设兼容标记、SHA-256 及 OpenPGP 签名。通过后才切换启动槽，沿用原厂启动确认和回滚。日常 OTA 保留分区表、出厂预设库和更新槽。回滚仅针对主控应用，不能恢复全部设置或保证无线芯片回退。设备无法启动时按下文 USB 恢复。

[固件任务](https://github.com/zzxzzk115/jetkvm-mini/actions/workflows/mini-w.yml) 在 `eduroam` 固件相关改动进入后或手动运行时编译，版本序号为工作流运行号加 5。构建在只读任务中完成。签名环境 `firmware-signing` 仅允许该分支使用专用签名子密钥。固件公钥主指纹为 `47C53CA04E6CDCC27ABC46D489133FBA242DB9F2`，与预设密钥独立。首次安装可先用 GnuPG 核对 `fork-release.asc` 主指纹，导入后用 `gpg --verify <USB.zip.sig> <USB.zip>` 验签。请从可信途径独立核对指纹。

## 更新预设库

仅更新预设库时，`0.5.0-eduroam.5` 已可使用网页更新。要启用固件 OTA，仍需按上文完成首次 USB 安装。更新学校预设和证书只需打开 Mini W 的 **设置 → 网络 → eduroam → 一键更新预设库**。日常操作无需安装 Python。

1. 浏览器从 [GitHub 更新分支](https://github.com/zzxzzk115/jetkvm-mini/tree/eduroam-feed) 下载签名文件。请使用已登录的设备本地管理页面，打开页面的电脑或手机需能同时访问 Mini W 和 GitHub。更新请求只下载相同的公共文件，不会把账号、密码或院校后缀发送给 GitHub。
2. 如果设备热点无法上网，先在能联网时保存 [latest.jkc](https://raw.githubusercontent.com/zzxzzk115/jetkvm-mini/eduroam-feed/latest.jkc)，连接热点后点 **导入 .jkc**。`.jkc` 只能在此处导入，请勿用刷机程序写入。
3. 看到“更新完成”后即可使用新预设。设备保留现有 Wi-Fi 连接和已保存的认证设置。要让某个账号使用新的证书或服务器，核对学校和服务器后重新输入密码，点击“连接”。更新不自动改写原来的账号记录。
4. 设备检查版本、出厂库标识、SHA-256 和 ECDSA P-256 签名，通过后只写备用分区，回读校验成功才提交。重复安装不会磨损闪存。旧版、损坏或签名不对的文件会被拒绝。重启后自动选择可验证的最高版本。若两份更新都无法使用，回到出厂库。GitHub 下载地址可能有数分钟缓存。

### 每日检查与发布

[GitHub Actions](https://github.com/zzxzzk115/jetkvm-mini/actions/workflows/eduroam-catalog.yml) 每天 UTC 04:23 计划运行。仓库默认分支为 `eduroam`，独立的 `eduroam-feed` 分支只存放更新文件与说明。发布流程不会刷写设备，设备仅在用户点击时检查更新。

- 每日检查官方目录、新增或变更归属的配置、30 天内到期的证书和优先检查的配置。仓库变量 `EDUROAM_PRIORITY` 接受以空格或逗号分隔的 CAT 配置号，当前为 University of Leeds 的 `13972`。其余配置按编号分成 14 组，每日轮查一组。任务失败或学校服务器不可用时更新可能延迟。可以在 Actions 中手动运行，默认仅检查新增、优先和临期配置。
- 已发布的配置下载失败时保留先前记录，遇到限流或大批异常会终止。无数据变化时不发新包。计划可能因 [GitHub 的调度和闲置规则](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) 延迟或停用。检查运行历史后可在 Actions 页面重新启用。
- 设备内置出厂库版本为 `2026121900.0`。每一份更新均可从出厂库直接安装，沿用的 CA 用出厂库索引引用，无需安装中间版本。普通预设更新不改固件。如果单包超过 608 KiB，发布会停止并保留原包。更换签名公钥、变更文件格式或扩展存储空间可能仍需升级固件。
- 签名私钥仅用于发布，存放在 GitHub Actions 加密 Secret `CATALOG_SIGNING_KEY`。源码的 `tools/eduroam/publisher.pub` 只包含公钥。请限制仓库写入权限，审核可接触密钥的工作流和依赖变更。不要在公开仓库、日志、固件或发布包中加入私钥。

## 已刷入本版时如何配网

1. 在 Mini W 屏幕进入 **Menu → Hotspot Mode**，按照屏幕提示长按开启。用电脑或手机连接屏幕显示的 `JetKVM_XXXXXX` 和热点密码，在浏览器打开 [http://192.168.4.1](http://192.168.4.1)。如已在自己信任的局域网内，也可用屏幕当前显示的设备 IP 直接登录。使用本地管理页面，完成必要的初始化和管理密码设置。
2. 打开 **Settings → Network → eduroam → Set up**。如果找到了附近的 eduroam，点网络名也会打开同一窗口。设备设置为中文时，入口是 **设置 → 网络 → eduroam → 设置**。
3. 输入账号所属学校的 eduroam 登录名。利兹大学通常为 `username@leeds.ac.uk`，即使在其他学校漫游也使用所属学校的账号。网页会在本地显示 University of Leeds、PEAP · MSCHAPv2 和 `radius.leeds.ac.uk`。核对后输入学校 Wi-Fi 密码并点「连接」。某些学校发放单独的 Wi-Fi 密码，联系邮箱也可能与登录名不同。
4. 设备接受配置后会关闭热点或离开原网络，页面断开是正常现象。查看设备屏幕，确认当前网络为 **eduroam** 并拿到 IP。认证成功和远程可访问是两件事，学校可能启用了客户端隔离。请遵守学校对远程控制设备的接入要求。
5. 默认仅在内存中保留凭据。断电重启后需要重新配网。如勾选「重启后保留账号密码」，账号、密码与配置将写入主控未加密的闪存。再次设置时取消勾选会移除原保存记录。可在热点模式下用网络列表的删除按钮移除最后一条 eduroam 记录。删除不保证物理擦除旧闪存页。

### 出厂院校目录和匹配规则

- 本版使用 [geteduroam discovery v3](https://discovery.eduroam.app/v3/discovery.json) 的 `2026121900` 快照。5,427 家机构共发布 6,623 个入口，其中 5,954 个提供公开通用配置，548 个通过 letswifi 授权，121 个进入网页流程。公开文件中 5,953 份已下载并检查。CICESE 的 8807 号公开配置多次返回 HTTP 500，标记为 missing。只有点击「查看官方配置」才会打开外部网站。设备和网页不需要向目录服务提交学校账号和密码。
- 在 82 个国家或地区的 4,419 家机构中，5,438 份配置有至少一种可用的密码认证方式，共生成 7,083 种认证和证书选择。去重后共 1,722 张 CA 证书。压缩预设库占 1,889,927 字节。其中 3,342 家机构至少有一个后缀可以自动选好配置和服务器，另外 1,077 家需要手选或补充信息。其余 1,008 家中，580 家没有通用下载入口，428 家没有拿到兼容且通过检查的预设。收录表示通过格式、身份和证书等离线检查，未逐校验证实际可用性。
- 共 4,884 个非空账号后缀，其中 3,752 个后缀可自动选好配置和服务器。按 @ 后完整域名匹配，忽略大小写，不会自动匹配子域名。优先采用该配置列出的第一种兼容认证方式。一个后缀对应多个配置时，选择学校或身份。出现多个服务器时，按学校说明选择。只有通配符时，按学校说明填写符合范围的完整域名。不会向设备发送通配符。
- 未公布后缀的机构可在「查找学校或导入配置」中按名称搜索。先填完整账号，再核对并手选所属机构。这种情况下网页无法验证后缀归属。更换后缀会清除手选项。可能需要登录授权、个人证书或特定客户端的机构无法单凭密码完成配网。请以学校说明为准。
- 支持 PEAP + EAP-MSCHAPv2、TTLS + PAP、TTLS + MSCHAPv2 和 TTLS + EAP-MSCHAPv2。设备一次最多接收 8192 字节的 PEM 证书。只使用该认证方式列出的有效 CA，排除过期、未生效和非 CA 证书。超限时保留根 CA，仍超限时需按学校说明选择 CA。没有可用 CA 或服务器信息的配置不能直接使用。不要猜测服务器或选择不明的 CA。
- 认证失败时核对电脑时间、Wi-Fi 登录名、密码和服务器。设备断电后只能以保存的配网时间作为离线时间下限。学校换证书后，可用官方的 `.eap-config` 文件在本地网页导入新配置。请在连接设备热点前从学校或 [eduroam CAT](https://cat.eduroam.org/) 下载，核对来源。请勿关闭证书验证或反复尝试错误密码。

### 刷机包附带的出厂版本离线清单

- `coverage.csv` 的每行对应一个官方入口，包含机构、配置 ID、核对结果和原始链接。`preset` 表示至少一种可用的认证配置。`letswifi` 和 `webview` 表示授权或网页流程。`ca` 表示缺少可用 CA，`server` 表示服务器信息不适用，`client-cert` 表示需要个人证书，`eap`、`identity`、`ssid`、`capacity` 分别表示认证方式、身份格式、网络名称、证书大小不适用。Checks 一栏同时列出被排除的备选项。
- `presets.csv` 列出设备内的全部可选项。同一配置 ID 可有多种认证方法和 CA。Default for realm 标记只输入登录名和密码就能选中的默认项。
- `public-settings.json.gz` 单独保留全部公开文件的网络参数供离线核对，包括未启用的认证方式、服务器及可解析的公开证书。此文件不可刷入。`public[].methods[].certificates` 的每个数字引用同文件 `certs` 表的零基序号。证书记录依次为 Base64 DER、生效时间和过期时间，时间以 Unix 秒表示。归档内的过期或不适用证书不会作为有效 CA 下发。

## 第一次安装或从旧版本升级

这版固件需要通过 USB 刷入一次。后续网页配网不需要 Python、浏览器插件或额外配网程序。早期 Leeds 专用固件缺少运行时服务器和证书参数，升级后需重新配置。此前的通用 v2 配网记录仍可读取。没有连接实体设备或在校园网实测，请在能现场恢复设备的情况下测试。

### 刷入前

- **默认只在内存中使用账号密码**，重启或掉电后需再次打开网页配网。Mini W [没有闪存加密和安全启动](https://jetkvm.com/docs/advanced-usage/security)。接触硬件的人能换固件。请勿在公共场所无人看管的设备上保存学校密码。
- 建议在可信网络完成设备初始化并设置独立的管理密码。Mini W 的本地管理网页使用 HTTP，请在设备自己的受控热点或可信网络上加载页面。学校凭据通过本地 WebRTC 数据通道提交。
- 本包是 USB 刷写用的多段镜像。刷写会覆盖引导程序、分区表、OTA 选择信息、一个应用分区以及新预设区。**本版改变闪存布局**。两个 6 MiB 应用槽和 NVS 的地址与大小不变，原预留的 LittleFS 分区缩小至 640 KiB，自 0xD00000 起的 3 MiB 分为 1,856 KiB 只读出厂库和两个 608 KiB 更新槽。如果已有固件在这片空间存放文件，刷入会破坏原文件系统。请先完成整片备份。必须将同一包内的分区表、主应用与 eduroam.bin 一起写入，单独 OTA 应用无法安装完整库。不要把单个 `jetkvm-mini.bin` 写到零地址，也不需要单独给 C5 刷机。先准备好[官方 Mini W 恢复镜像和步骤](https://jetkvm.com/docs/advanced-usage/factory-reset-mini)。

### 1. 准备 Windows 电脑

需要支持数据的 USB-C 线。解压本包，从 [Espressif 官方发布页](https://github.com/espressif/esptool/releases) 获取 Windows x86_64 版 esptool 5.x 预编译程序。将其完整解压到独立文件夹，无需安装 Python。以下命令在含 `firmware` 文件夹的包根目录 PowerShell 中运行。将示例路径换成实际路径。

```powershell
$tool = (Resolve-Path 'C:\Tools\esptool\esptool.exe').Path
& $tool version
```

### 2. 核对型号并备份

1. 拔掉 Mini W 两个 USB-C 口的线，完全断电。用回形针按住两按钮之间的小孔，通过 **EXT** 口连接电脑，然后松开。
2. 在设备管理器查看新增的串口。把下面的 `COM7` 换成实际端口。每次重新进入下载模式都核对一次。

```powershell
$port = 'COM7'
& $tool --chip esp32p4 --port $port flash-id
```

本构建针对 ESP32-P4 修订版 **v3.1 至 v3.99**、16 MB 闪存的 Mini W，内置无线芯片镜像支持 ESP32-C5 v1.0 至 v1.99。如果型号、芯片版本或容量不匹配，或设备启用了安全启动或闪存加密，请停止。确认匹配后可做主控整片备份，文件名请勿覆盖已有备份。

```powershell
& $tool --chip esp32p4 --port $port read-flash 0 0x1000000 .\mini-w-before.bin
(Get-Item .\mini-w-before.bin).Length
```

核对长度为 16777216 字节。此备份可能包含设备密钥、网络密码等，请单独安全保管，切勿上传或分享。它不包含 C5 的独立闪存。

### 3. 刷入测试固件

再次进入下载模式，确认 `$port` 仍正确。在同一个 PowerShell 窗口执行下列命令。保留 `"@flash_args"` 两边的引号。

```powershell
Push-Location .\firmware
try {
    & $tool --chip esp32p4 --port $port write-flash "@flash_args"
} finally {
    Pop-Location
}
```

确认所有分段均写入并校验成功。若仍停在下载模式，松开小孔后正常断电重启。首次启动主控会检查并更新无线芯片，期间保持供电。若无法启动，按文末恢复步骤处理。

出现异常请按 [JetKVM 官方恢复步骤](https://jetkvm.com/docs/advanced-usage/factory-reset-mini) 选择无线 Mini W 镜像并通过 EXT 口恢复。恢复可能丢失设置。请在回到官方固件前先从本机删除 eduroam 记录。

## 可选的蓝牙工具

如需使用自定义 JSON 或蓝牙，请在源码的 `tools/eduroam` 目录运行。仅此备用工具需要 Python。普通网页配网无需运行这一步。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\requirements.txt
.\.venv\Scripts\python.exe .\setup_eduroam.py --profile .\profiles\leeds.eap-config
```

蓝牙方式需要在设备菜单选择 Set up Wi-Fi，按提示输入六位配网码。可用 `--check` 做离线检查，也可以用 `--forget` 清除原有记录。

## 源码与复现

源码基于 [jetkvm/mini 的 8341fc9](https://github.com/jetkvm/mini/tree/8341fc93493d8d941c3b92edc9a6d523716b76bf)。从对应的固件发布标签检出源码，已包含 C5 压缩镜像。建议使用支持符号链接的检出环境，确保 `frontend/jetkvm-ui/public/sse.html` 正确指向实际网页。

主控使用 ESP-IDF 6.0.2。如果在 Windows 解压源码后发现 `frontend/jetkvm-ui/public/sse.html` 内容只有一行相对路径，请在构建前用 `frontend/internal/logging/sse.html` 的内容替换该文本文件。若已经是有效的符号链接则无需替换。在仓库根目录按上游说明先编译前端，以下为 Bash 示例。

```bash
(cd frontend/jetkvm-ui && HUSKY=0 npm ci && npm run build:device -- --outDir dist-p4)
idf.py -B build-wifi -DJETKVM_BOARD_VARIANT=wifi -DPROJECT_VER=0.5.0-eduroam.7 -DCMAKE_NINJA_FORCE_RESPONSE_FILE=ON build
python tools/eduroam/bundle_client.py artifacts/eduroam-update/client
python -m pip install -r tools/eduroam/requirements.txt
python tools/eduroam/test_setup.py
python components/web_app/tests/test_eduroam_slots.py
python components/jetkvm_c5_wifi/tests/test_eduroam_eap.py
```

首次配置如因上游 TinyUSB 补丁要求重新配置，请按构建提示重新执行。固件已包含适配后的 C5 应用。仅在要重新生成它时，先将 [ESP-Hosted 2.12.3 原始组件](https://components-file.espressif.com/components/espressif/esp_hosted/2.12.3/espressif__esp_hosted-v2.12.3.zip) 解压到同级目录 `esp-hosted-2.12.3`，确保里面直接包含 `slave` 和 `common`。在 **ESP-IDF 5.5.4** 环境从 Mini 仓库根目录执行下列命令，最后切回 6.0.2 重编主控。

```bash
python tools/eduroam/prepare_c5.py ../esp-hosted-2.12.3 ../c5-fresh
(cd ../c5-fresh/slave && idf.py -DIDF_TARGET=esp32c5 build)
python -m pip install zopfli==0.2.3.post1
python tools/eduroam/package_c5.py ../c5-fresh/slave/build
```

主机模拟测试覆盖网络列表、旧设置迁移、配置下发和 EAP 参数设置出错时中止。它们没有验证真实蓝牙链路、RADIUS 握手、校园 DHCP 或远程控制可达性。


### 维护出厂库和测试网页

`frontend/jetkvm-ui/src/eduroam/catalog.json` 已收录内置预设。ESP-IDF 在构建时生成压缩库和编入应用的 SHA-256 摘要。读取时摘要不匹配将禁用自动配网，官方文件导入仍可用。重编译无需联网更新预设。若维护者需要更换出厂库，选用新缓存目录，安装 tools/eduroam/requirements.txt 和支持 --rate 选项的 curl 后运行以下命令。下载器只向目录中的官方 CAT 接口顺序请求公开通用配置，每秒至多 3 份，遇到限流会停止。仅在服务允许时使用。中断后用同一缓存目录继续，生成器默认拒绝缺失的文件。核实某个文件确实无法下载后，可加 --allow-missing 和对应的配置 ID，在清单里保留缺失状态。本次使用 --allow-missing 8807。

```bash
python tools/eduroam/fetch_catalog.py ../cat-cache
python tools/eduroam/build_catalog.py ../cat-cache
python tools/eduroam/test_catalog.py
```

清单默认写入缓存目录中的 report 文件夹。请核对证书、清单与分区空间后重编。更换出厂库会改变基准摘要，必须同步更换匹配的签名更新源。一般院校更新请使用上方的每日发布流程。

在前端目录运行 `node tests/eduroam-web.mjs` 可以使用 Playwright 和模拟的 WebRTC 通道测试。使用 Playwright 安装的 Chromium，或通过环境变量 `EDGE_BIN` 指定本机浏览器。网页预览来自模拟设备，未使用真实学校账号。
