# R2 构建与验证（CLI v8）

[中文使用说明](../README.md) · [English quick start](../docs/README.en.md) · [R2 下载页](https://github.com/QuatSolis/Radxa-A733-to-OrangePi-Zero3W/releases/tag/R2) · [上一版 R1](../r1/README.md)

本次 **R2 仅发布 CLI v8 命令行版**，基于 R1 的 [CLI v7 镜像](../r1/README.md) 离线构建（未从实机系统盘克隆，不包含个人配置、Wi-Fi 凭据、SSH 主机密钥或历史日志）。KDE 桌面版继续沿用 R1（`v7`）。

> [!WARNING]
> **CLI 默认开启 SSH，并允许使用初始密码登录 `root`（`1234`）和 `radxa`（`radxa`）。** 首次启动请先离线通过串口或本地终端登录 `radxa`，执行 `passwd` 与 `sudo passwd root` 修改两个默认密码后再联网。

## 相对 R1 CLI v7 的新增与修改

| 模块 | 文件 | 作用 |
|---|---|---|
| 自动扩展 TF 卡剩余容量 | `/usr/local/sbin/zero3w-grow-rootfs`、`zero3w-grow-rootfs.service` | 仅当根盘为单分区 `mmcblkNp1`、`start=65536`、MBR 且为 `ext4` 时，用 `growpart` + `resize2fs` 自动扩展到整卡剩余空间；保留 `32 MiB` 引导区和 `PARTUUID`，兼容 `rsetup` 迁移 eMMC；已扩满时快速无写入跳过 |
| 内核 ComboPHY PLL1 补丁 | `/boot/uImage`（保留 `/boot/uImage.pre-dp-pll1`） | 在 `6.6.98-sun60iw2` 原厂内核上应用 [0001-combophy-pll1.patch](../patches/0001-combophy-pll1.patch)，修复 `STATE_DP_D`（2-lane DP + USB）路径缺少 PLL1 时钟使能导致的 `combophy0 dp wait pll enable timeout` |
| 命令行 DRM 终端 | `kmsconvt@tty1.service`、`a733-kmscon-hotplug.{path,service}`、`80-a733-kmscon-hotplug.rules` | 解除 CLI 镜像对 `kmscon` 热插拔恢复的屏蔽，停用 `getty@tty1.service` 并启用 `kmsconvt@tty1.service`，保留 `console=serial` |
| Type-C 自动 `DR_Swap` | `/usr/local/sbin/zero3w-typec-dr-swap`、`zero3w-typec-dr-swap.service`、`85-zero3w-typec-dr-swap.rules` | 开机或 `port0-partner` 接入时，若 `port0` 处于 `power_role=sink` + `data_role=device` 且对端 PD PDO 声明 `dual_role_data=1`，自动请求 `data_role=host`（不改动供电角色、不干扰纯 PD 充电器）以发起 DP Alt Mode 协商 |
| 热插拔 DP 自动重训 | `/usr/local/sbin/zero3w-kmscon-dp-retrain`、`a733-kmscon-hotplug.service.d/10-zero3w-dp-retrain.conf` | 当 `tty1` 在前台、`DP-1 connected`、`DP=1` 且 `VIDEO-OUT=0` 时，借用空闲 VT 调用 `drmModeSetCrtc(crtc_id, 0)` 关掉残留 CRTC 后切回 `tty1`，触发同分辨率热插拔后的 DP 链路重训（不重启 `kmscon`、不丢会话）；`VIDEO-OUT=1` 时直接跳过 |
| 版本标识 | `/etc/zero3w-release` | 更新为 `VERSION=v8` |

BOOT0（LBA 16，`258048` 字节，SHA-256 `230cb3879a89e074c644045d8f659929bb6106e8a347078da6b55a3a3cfa8794`）、U-Boot、设备树、initramfs 和 `rsetup` eMMC 安装工具与 R1 CLI v7 完全一致。

## 校验下载镜像

在仓库根目录执行（仅依赖 Python 3.9+ 标准库，无需挂载或写卡）：

```sh
python3 r2/check_image.py Zero3W_R9_CLI_LPDDR_Auto_v8.img.xz
```

命令会对照 [SHA256SUMS](SHA256SUMS) 与 [SHA512SUMS](SHA512SUMS) 校验压缩包及解压后的完整 4 GiB 镜像、MBR 分区表、BOOT0 摘要与 eGON 校验和。

## 从 R1 CLI v7 离线复现

在安装了 `losetup`、`mount`、`e2fsck`、`xz`、`openssl` 与 Python 3 的 Linux 主机上，以 root 运行：

```sh
sudo python3 -B r2/build_v8_from_v7.py Zero3W_R9_CLI_LPDDR_Auto_v7.img.xz Zero3W_R9_CLI_LPDDR_Auto_v8.img
```

构建脚本会校验输入的 `v7` 压缩包/整盘与前 `32 MiB` 引导区摘要，完成修改后执行 `e2fsck -fn`、只读隐私/凭据/脚本/服务审计，并输出最终 SHA-256 和 SHA-512。

## 回退与停用方法

- **停用自动 Type-C `DR_Swap` 和热插拔 DP 重训**：
  ```sh
  sudo systemctl disable --now zero3w-typec-dr-swap.service
  sudo rm -f /etc/udev/rules.d/85-zero3w-typec-dr-swap.rules \
             /etc/systemd/system/a733-kmscon-hotplug.service.d/10-zero3w-dp-retrain.conf
  sudo udevadm control --reload-rules && sudo systemctl daemon-reload
  ```
- **停用开机自动扩展 TF 卡**：
  ```sh
  sudo systemctl disable zero3w-grow-rootfs.service
  ```
- **恢复原厂内核**（重启生效）：
  ```sh
  sudo cp -a /boot/uImage.pre-dp-pll1 /boot/uImage && sync
  ```

## 实板验证范围

- 已在 Orange Pi Zero 3W 实板上验证：
  - PLL1 补丁（`STATE_DP_D` 下不再报 `combophy0 dp wait pll enable timeout`）
  - `kmsconvt@tty1.service` 命令行 DRM 显示与热插拔恢复
  - 反向供电一线通显示器（`0bda:2555`）热插拔自动 `DR_Swap` + DP 重训（`1920×1200@60`，`DPCD 0x202=0x77`、`0x204=0x01`、`0x205=0x01`、`0x210..0x213=00 80 00 80`）
  - Type-C 转 HDMI 扩展坞热插拔自动输出（`1920×1080@60`，`5.4 Gbps × 2 lane`，`DPCD 0x202=0x77`、`0x204=0x81`、`0x205=0x01`、误码为 0）
  - `zero3w-grow-rootfs` 在 29.1 GiB TF 卡上将 `mmcblk1p1` 从 `4G` 在线扩展至 `29.1G`（`28.56 GiB` 文件系统，`start=65536` 不变）及幂等跳过
- 离线校验：`Zero3W_R9_CLI_LPDDR_Auto_v8.img` 通过 `e2fsck -fn` 以及完整性/隐私/默认密码/脚本/服务只读审计。
- 尚未单独对 R2 整盘发布包再次执行冷启动、真 4 GB / 8 GB 内存对照及 eMMC 迁移验收。
