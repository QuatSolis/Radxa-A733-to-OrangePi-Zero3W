# Radxa A733 to Orange Pi Zero 3W

**香橙派 Zero 3W（LPDDR4 版）· Debian 13 R9 KDE 桌面系统** · [English](docs/README.en.md) · [构建指南](docs/BUILD.md) · [显示与故障排查](docs/DISPLAY.md)

沿用瑞莎 [A733 统一系统镜像 R9](https://github.com/radxa-build/radxa-a733/releases/tag/rsdk-r9) 的 Debian 13 用户空间和 KDE Plasma 桌面，使用 Orange Pi Zero 3W 的引导程序、设备树、内核和 SDIO 无线驱动。

> [!IMPORTANT]
> 本镜像适用于 **Orange Pi Zero 3W（全志 A733，LPDDR4 版）**，从 microSD / TF 卡启动。**LPDDR4X 等其他内存版本尚未验证**，写卡前请确认主板的内存类型。
>
> 此为社区移植版，不适用于 Radxa Cubie A7Z、Orange Pi Zero 3 或其他板型，也不提供 UFS、eMMC 安装镜像。

## 下载 R9 KDE（LPDDR4 版）

| 系统 | 目标介质 | 下载 |
| --- | --- | --- |
| Debian 13 Trixie · KDE Plasma 6.3.6 · arm64 | TF 卡，512 字节逻辑扇区 | [下载固件 ZIP](https://github.com/QuatSolis/Radxa-A733-to-OrangePi-Zero3W/releases/download/rsdk-r9/orangepi-zero3w_trixie_kde_r9.output_512.img.zip) |
| 完整性校验 | ZIP 与解压后的 IMG | [SHA-256](https://github.com/QuatSolis/Radxa-A733-to-OrangePi-Zero3W/releases/download/rsdk-r9/SHA256SUMS) · [SHA-512](https://github.com/QuatSolis/Radxa-A733-to-OrangePi-Zero3W/releases/download/rsdk-r9/SHA512SUMS) |

[查看完整发布说明](https://github.com/QuatSolis/Radxa-A733-to-OrangePi-Zero3W/releases/tag/rsdk-r9)。在 Assets 中选择文件名以 `.img.zip` 结尾的附件。GitHub 自动生成的 `Source code (zip)` 只包含项目代码。

## 写卡与登录

1. 下载固件和校验文件，按下方命令核对 ZIP。使用支持 ZIP64 的工具解压一次，得到 **7 GiB** 的 `.img`。解压目录所在文件系统必须支持大于 4 GiB 的单文件。
2. 准备一张建议 16 GB 或以上的 TF 卡，用整盘写入工具选择解压后的 IMG，核对目标卡，写入并校验。**写入会清空目标卡。** Windows 提示格式化 Linux 分区时选择取消。
3. 板子断电后装卡，插紧显示线，接好键盘、鼠标和电源。使用全功能 Type-C 转 HDMI 时，建议板子从独立电源口供电。串口调试参数为 `115200 8N1`。
4. 在 SDDM 或串口用下方账号登录。桌面会话选 Plasma (X11)。进入系统后运行 `passwd` 修改密码，再配置网络。需要远程登录时可运行 `sudo systemctl start ssh` 临时开启 SSH。

| 账号 | 初始密码 | 权限 |
| --- | --- | --- |
| `radxa` | `radxa` | 可使用 sudo |

登录信息与[瑞莎 A7Z 快速上手](https://docs.radxa.com/cubie/a7z/getting-started/quickly-start)一致。SSH 和 Samba 默认关闭，root 密码登录锁定。公开镜像不含开发板的 Wi-Fi 配置、SSH 主机密钥或个人登录密码。

**Windows PowerShell 校验 ZIP**

```powershell
Get-FileHash -Algorithm SHA256 .\orangepi-zero3w_trixie_kde_r9.output_512.img.zip
```

将结果与 `SHA256SUMS` 中同名 ZIP 的那一行比对。Linux 用户将校验文件、ZIP 和 IMG 放到同一目录后可运行 `sha256sum -c SHA256SUMS`。

## 适配情况

下表区分了开发阶段的实机观察与发布包的离线检查。实测使用两块 Zero 3W，开发卡在两块板之间移动。此次公开发布包从原始镜像重新构建，还需用该包另做整卡启动验收。

| 项目 | 状态与限制 |
| --- | --- |
| TF 启动、桌面 | 开发卡已启动至 Debian 13、SDDM 和 KDE Plasma X11。内核为 `6.6.98-sun60iw2`。 |
| Wi-Fi、USB | 开发卡实测 SDIO Wi-Fi 联网和 USB 存储设备 5000M 协商。 |
| Type-C DP 转 HDMI | 包含 DP 与 USB 并用时的 PLL1 修复。实测一套扩展坞和 DIY 显示器可显示 1280×720 60 Hz，真实热插拔可自动恢复。 |
| 其他屏幕 | 720p 恢复仅作用于匹配的 EDID，板载 HDMI 同接时跳过。其他屏幕沿用系统显示设置。高分辨率、板载 Mini HDMI 和各类扩展坞仍需实测。 |
| 图形和内存 | 默认软件渲染、zstd zram，保留原厂 DRAM 检测。未启用 PowerVR 硬件加速。 |
| 其他硬件 | 蓝牙、音频、eMMC、UFS、NPU、硬件编解码和休眠尚未完整验证。 |

运行 `zero3w-check` 查看当前系统和显示状态。根分区不会自动占满大容量 TF 卡。请保留当前板级引导和内核，避免用其他板型的更新工具替换。

## 工程资料

- [重建和验证](docs/BUILD.md) 包括上游镜像链接、输入摘要、构建依赖和完整命令。
- [显示适配记录](docs/DISPLAY.md) 包括 PLL1 补丁、热插拔策略、串口排查和回退说明。
- [来源及许可](NOTICE.md) 记录上游项目和组件边界。本仓库原创代码采用 [GPL-2.0-only](LICENSE)。
