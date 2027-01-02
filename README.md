# Radxa A733 to Orange Pi Zero 3W

**R2 · Debian 13 Trixie arm64 · CLI v8（R2）与 KDE v7（R1）**

[English](docs/README.en.md) · [下载 R2（CLI v8）](https://github.com/QuatSolis/Radxa-A733-to-OrangePi-Zero3W/releases/tag/R2) · [R2 构建与验证](r2/README.md) · [下载 R1（含 KDE v7）](https://github.com/QuatSolis/Radxa-A733-to-OrangePi-Zero3W/releases/tag/R1) · [R1 构建说明](r1/README.md) · [旧版 rsdk-r9](https://github.com/QuatSolis/Radxa-A733-to-OrangePi-Zero3W/releases/tag/rsdk-r9)

本项目将 [Radxa A733 R9](https://github.com/radxa-build/radxa-a733/releases/tag/rsdk-r9) 的用户空间移植到 **Orange Pi Zero 3W（全志 A733）**。两版使用相同的香橙派 `6.6.98-sun60iw2` 内核基线与 BOOT0 内存识别代码，支持从 microSD / TF 卡启动，并可通过 `rsetup` 将当前系统安装到板载 eMMC。**R2 仅发布 CLI v8 命令行版**（基于 R1 CLI v7 离线构建），新增 TF 卡自动扩容、ComboPHY PLL1 补丁、`kmscon` 命令行 DRM 显示及 Type-C/DP 自动识别与热插拔重训；KDE 桌面版继续沿用 R1（`v7`）。

适用范围为 Zero 3W 的 LPDDR4 版及符合下述条件的 LPDDR4X 扩容板。LPDDR5 等其他内存版本尚未实板验证。请勿用于 Orange Pi Zero 3、Radxa Cubie A7Z 或其他板型。此为社区移植版。

## 选择镜像

| 版本 | 适合用途 | 压缩包 | 解压后 |
|---|---|---|---|
| [CLI v8 命令行版（R2）](https://github.com/QuatSolis/Radxa-A733-to-OrangePi-Zero3W/releases/download/R2/Zero3W_R9_CLI_LPDDR_Auto_v8.img.xz) | 串口、SSH、命令行 DRM/Type-C 显示、自动扩容 | 709 MiB | 4 GiB |
| [KDE v7 桌面版（R1）](https://github.com/QuatSolis/Radxa-A733-to-OrangePi-Zero3W/releases/download/R1/Zero3W_R9_KDE_LPDDR_Auto_v7.img.xz) | Plasma X11、SDDM、本地显示器 | 1.39 GiB | 7 GiB |

R2 校验：[SHA256SUMS](r2/SHA256SUMS) · [SHA512SUMS](r2/SHA512SUMS)（仅 CLI v8）；R1 校验：[r1/SHA256SUMS](r1/SHA256SUMS) · [r1/SHA512SUMS](r1/SHA512SUMS)（含 KDE v7 与旧版 CLI v7）。`R2` / `R1` 是 GitHub 发布标签，系统中 `VERSION=v8` / `v7` 是镜像版本，`rsdk-r9` 表示上游系统基线。

> [!WARNING]
> **CLI 默认开启 SSH，允许用 root 密码登录。** 第一次启动请使用串口或本地终端，先断开不可信网络。用 `radxa` 登录后依次执行 `passwd` 和 `sudo passwd root`，修改两个初始密码后再联网。KDE 首次登录后也应修改 `radxa` 密码。

| 版本 | 用户名 | 初始密码 | 默认状态 |
|---|---|---|---|
| KDE | `radxa` | `radxa` | 可使用 sudo，SSH 关闭，root 密码登录锁定 |
| CLI | `radxa` | `radxa` | 可使用 sudo，SSH 开启 |
| CLI | `root` | `1234` | 允许 SSH 密码登录 |

## R2 CLI v8 新增功能

- **自动扩展 TF 卡剩余容量**：新增 `zero3w-grow-rootfs.service` 与 `/usr/local/sbin/zero3w-grow-rootfs`。仅在根盘为单分区 `mmcblkNp1`、`start=65536`、MBR 且为 `ext4` 时调用 `growpart` + `resize2fs` 自动扩容，保留 `32 MiB` 引导区和 `PARTUUID`；已扩满时快速无写入跳过，兼容 `rsetup` 迁移 eMMC。
- **ComboPHY PLL1 内核补丁**：在 `6.6.98-sun60iw2` 原厂内核上应用 [0001-combophy-pll1.patch](patches/0001-combophy-pll1.patch)（原厂内核保留于 `/boot/uImage.pre-dp-pll1`），修复 `STATE_DP_D`（2-lane DP + USB）下缺少 PLL1 时钟使能导致的 `combophy0 dp wait pll enable timeout`。
- **命令行 DRM 显示（`kmscon`）**：解除 `a733-kmscon-hotplug.{path,service}` 与 `80-a733-kmscon-hotplug.rules` 的屏蔽，停用 `getty@tty1.service` 并启用 `kmsconvt@tty1.service`，保留 `console=serial`。
- **Type-C 一线通与扩展坞自动识别/热插拔重训**：
  - `zero3w-typec-dr-swap`：当反向供电一线通显示器协商为 `sink` + `device` 且对端声明 `dual_role_data=1` 时，自动执行 `data_role` → `host` 切换以发起 DP Alt Mode（不改动供电角色）。
  - `zero3w-kmscon-dp-retrain`：当 `tty1` 在前台、`DP-1 connected`、`DP=1` 且 `VIDEO-OUT=0` 时自动触发 CRTC 重训恢复画面，不重启 `kmscon`。
- 详见 [R2 构建、回退与实板验证范围](r2/README.md)。

## 写卡与首次启动

1. 下载上表中的一个 `.img.xz` 文件。GitHub 自动生成的 Source code 压缩包只包含项目代码。建议使用 16 GB 或更大的备用 TF 卡。
2. 核对压缩包的 SHA-256。用支持 XZ 的工具写整张卡，或先解压为 IMG 再写入。**写卡会清空目标卡**，请核对盘符并开启写后校验。
3. 插卡并接好稳定的独立电源。串口为 `115200 8N1`，无流控。首次启动建议从上电前开始记录。KDE 可在 SDDM 选择 Plasma (X11)。
4. 登录并修改初始密码。运行 `cat /etc/zero3w-release`、`findmnt -no SOURCE,UUID /` 和 `free -h` 核对版本、根分区和内存。内核和设备会保留部分物理内存。

在 Windows PowerShell 中可按文件名核对 SHA-256。

```powershell
Get-FileHash -Algorithm SHA256 .\Zero3W_R9_CLI_LPDDR_Auto_v8.img.xz
```

也可以用仓库的校验工具检查单个压缩包及其中的完整 IMG，全程无需写卡或解压到磁盘。

```sh
python3 r2/check_image.py Zero3W_R9_CLI_LPDDR_Auto_v8.img.xz
```

（若验证 R1 镜像，改用 `python3 r1/check_image.py <R1 文件名>`。）

## 内存识别与实测范围

1、2、3、4、8 GB 是本版的目标容量。对原厂扫描结果相同的双 Rank 3 GB 和 4 GB 颗粒，BOOT0 会在最终训练前后读取 MR8。两次检查各读取两个通道、两个片选，每个片选读两遍。未绑定板号或颗粒厂商。

| 容量 | 处理方式 | 当前证据 |
|---|---|---|
| 1 GB | 原厂判定，符合条件时追加训练后诊断 | 单、双 Rank 模拟均为 1024 MiB |
| 2 GB | 原厂扫描 | 单、双 Rank 模拟均为 2048 MiB |
| 3 GB | 双通道、每通道 x16、双 Rank 的指定组织，MR8 一致为 `0x0C` 时启用 3/4 容量模式 | 模拟 3072 MiB，P1 原型曾在一块 3 GB LPDDR4X 扩容板上从 eMMC 热重启成功 |
| 4 GB | 同组织 MR8 一致为 `0x10` 时保留完整容量，其他组织按原厂流程 | 单、双 Rank 模拟均为 4096 MiB，尚需同组织 4 GB 实板对照 |
| 8 GB | 原厂扫描 | 双 Rank 模拟为 8192 MiB，高地址读写待实测 |

**本次 R1 两份整盘镜像均完成离线检查，尚未用发布包实板冷启动。** 原厂需要能驱动对应的内存。单 Rank 3 GB、混合密度及其他位宽未验证。若出现 `Z3P1 STOP`、训练反复失败或容量矛盾，请暂停安装，保留从 `HELLO! BOOT0` 开始的串口输出。详见 [内存判断和核对命令](r1/README.md#内存判断和核对命令)。

## 从 TF 安装到 eMMC

> [!CAUTION]
> **确认安装后会重新分区并清空目标 eMMC。** 先备份 eMMC，确认从 TF 启动且运行稳定。只测试内存无需迁移。

1. 关闭正在写入数据的应用，卸载 eMMC 上已挂载的分区。只读预检可以运行 `sudo python3 -I -B /usr/lib/rsetup/zero3w/install.py --check`。
2. 运行 `sudo rsetup`，进入 **System → Bootloader Management → Install current TF system to eMMC**。核对源卡、目标 eMMC、容量和分区后按提示确认。`Update eMMC Boot partition` 只做引导维护。
3. 复制和校验期间保持供电。看到 `Installation verified` 后记下新 UUID，执行 `sudo poweroff`，断电拔卡后上电。用 `findmnt -no SOURCE,UUID /` 和 `grep -H . /sys/block/mmcblk*/device/type` 核对新根分区和 `MMC` 类型。
4. 如拔卡后未启动，先断电插回 TF 卡，再检查串口。请保留原 TF 卡以便恢复。安装入口面向板载 eMMC，不支持 UFS、USB 存储或 NVMe。

## 版本区别与项目资料

- R2 CLI v8 在原厂 `6.6.98-sun60iw2` 内核上应用了 PLL1 补丁（原厂备份 `/boot/uImage.pre-dp-pll1`），并启用 `kmscon`、自动 Type-C `DR_Swap`、热插拔 DP 重训和 TF 卡自动扩容。R1 KDE v7（以及归档的 R1 CLI v7）使用原厂内核，KDE 保留针对特定显示器的 720p 恢复脚本和软件渲染。USB-C 转接、蓝牙、音频、GPU、NPU 和休眠的表现还需结合实物验证。
- [R2 构建与验证](r2/README.md) · [R1 构建、内存源码和验证工具](r1/README.md) · [显示排查与 PLL1 补丁](docs/DISPLAY.md) · [旧版构建指南](docs/BUILD.md) · [上游与许可](NOTICE.md)
- 发布问题时请注明板型、内存颗粒、KDE 或 CLI、启动介质和复现步骤。公开日志前请去掉序列号、网络凭据和个人信息。
