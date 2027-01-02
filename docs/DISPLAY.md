# Zero 3W 显示与热插拔

> [!NOTE]
> 下文的 PLL1 补丁、回退步骤与实测记录最初整理自 `rsdk-r9`，**R2 CLI v8** 已再次集成该 PLL1 补丁（原厂备份 `/boot/uImage.pre-dp-pll1`），并启用了 `kmscon` 命令行 DRM 显示、Type-C 自动 `DR_Swap` 与热插拔 DP 重训（见文末及 [R2 说明](../r2/README.md)）。R1 的 KDE v7 与旧版 CLI v7 直接使用原厂内核，KDE 保留特定屏幕的 720p 恢复脚本。版本差异见 [主页说明](../README.md)。

## 先区分三个环节

多口扩展坞的 HDMI 输出走 Type-C 的 DisplayPort Alt Mode，Linux 一般将它列为 `DP-1`。板载 Mini HDMI 是独立的 `HDMI-A-1`。USB 存储能协商到 5000M 并不能证明视频链路已建立。

| 现象 | 检查重点 |
| --- | --- |
| 没有 Type-C partner，或者方向一直为 unknown | 核对是否使用全功能口，确认线材支持视频，并检查插头、供电与扩展坞。 |
| 已协商到 `STATE_DP_D`，但 `HPD=0`、EDID 为 0 字节 | 扩展坞尚未上报屏幕接入。先检查显示器供电、输入选择和 HDMI、Type-C 两端的接触。 |
| EDID 可读，DP-1 显示 connected 但 disabled | 检查桌面输出选择、SDDM 和用户会话的恢复服务。 |
| DP-1 显示 enabled 仍然无信号 | 检查 DP 链路训练、PLL 超时、显示器支持的时序与实际输入源。 |

开发阶段遇到过线材未插紧的情况。重新接好后约三秒，系统自动输出 720p60。两块板各有一次在不同方向出画面的记录，尚不能据此判断插头必须朝向哪一面。

## 在串口检查

```bash
zero3w-check
cat /sys/class/drm/card0-DP-1/{status,enabled,modes}
wc -c /sys/class/drm/card0-DP-1/edid
sha256sum /sys/class/drm/card0-DP-1/edid
grep -H . /sys/bus/typec/devices/*/displayport/{configuration,hpd,pin_assignment}
grep -H . /sys/class/extcon/*/{name,state}
journalctl --user -b -u zero3w-dp-session.service -u zero3w-dp-session.path
sudo journalctl -b -u zero3w-dp-greeter.service
sudo dmesg | grep -Ei 'STATE_DP|dp wait pll|EDP_ERR|training|orientation:'
```

某些路径只在扩展坞已识别时出现。已登录 KDE 且屏幕已接入时，可以用 `systemctl --user start zero3w-dp-session.service` 手动触发检查。服务处理结束会退出，监听热插拔事件的 `.path` 单元应保持 active。

在已登录的 KDE X11 桌面终端中，使用 `xrandr --query` 查看模式。仅在 DP-1 提供下列时序时，可临时尝试以下命令。

```sh
xrandr --output DP-1 --mode 1280x720 --rate 60 --primary
```

## 镜像中的改动

- 使用香橙派 6.6.98-sun60iw2 的原始 `uImage`。参考 [Orange Pi PR 139](https://github.com/orangepi-xunlong/linux-orangepi/pull/139) 和 [Armbian PR 11211](https://github.com/armbian/build/pull/11211)，修复两条 DP 通道与 USB 并用时缺少 PLL1 时钟使能的问题。
- [构建脚本](../kernel_patch.py)对特定厂商内核做等长 ARM64 指令替换。它检查原始 SHA-256、指令序列和 uImage CRC，再验证输出。对应的[源码补丁](../patches/0001-combophy-pll1.patch)与[汇编](../patches/pll1.S)一并提供。不要在其他版本上复用固定偏移。
- [显示脚本](../display/zero3w-dp-greeter)只对开发时实测的一组 256 字节 EDID 的 SHA-256 匹配值应用 720p60，同时要求板载 HDMI 未连接。新显示器通常不会命中规则，直接使用 KDE 的显示设置。脚本不假定所有 DIY 屏幕支持相同时序。
- SDDM 和用户图形会话分别执行同一个脚本。DRM 热插拔通过 udev 更新 `/run/zero3w-dp-hotplug`，用户的 systemd path 单元据此执行检查。已有正常 720p60 输出时不会重复切换。
- PowerDevil 的用户配置关闭了 DDC/CI 亮度探测，减少在板级 I²C 总线上出现的探测报错。此设置也会影响其他显示器通过 KDE 调整硬件亮度。音频和独立的 I²C 硬件问题仍需单独排查。

## 回退

若要停止用户会话中针对已知 EDID 的选屏，在 `radxa` 账户下执行 `systemctl --user disable --now zero3w-dp-session.path zero3w-dp-session.service`。恢复时执行相同命令并将 `disable` 换为 `enable`。

如需恢复亮度探测，将 `~/.config/systemd/user/plasma-powerdevil.service.d/88-zero3w-disable-ddc-scan.conf` 改为以 `.disabled` 结尾的文件名，运行 `systemctl --user daemon-reload` 和 `systemctl --user restart plasma-powerdevil.service`。

原厂内核备份为 `/boot/uImage.pre-dp-pll1`。如需回退，先备份 TF 卡，在 Linux 主机上挂载该卡的 ext4 分区并核对以下摘要。仅在备份正确且确实需要原厂内核时，保留当前 `uImage` 副本并将原厂备份复制为 `uImage`。安全卸载后装卡开机。回退可能导致扩展坞重新出现 PLL 超时。

| 内核 | SHA-256 |
| --- | --- |
| 原厂 | `dc593eb32c485864c65a66280a967c55218c577759bf54a5a7b01142ef872246` |
| PLL1 修复版 | `acc2248685b362860396c5871246c504c736f4bc357bd886b6e51f8825db4221` |

## R2 CLI v8 命令行 Type-C / DP 自动识别

R2 CLI v8 在 `6.6.98-sun60iw2` 原厂内核上应用了上述 PLL1 补丁，并启用了命令行 DRM 终端和热插拔自动恢复（详情与停用方法见 [r2/README.md](../r2/README.md)）：

- `kmsconvt@tty1.service` + `a733-kmscon-hotplug.{path,service}`：解除 CLI 屏蔽，停用 `getty@tty1.service`，保留 `console=serial`。
- `zero3w-typec-dr-swap`（`85-zero3w-typec-dr-swap.rules`）：检测到对端声明 `dual_role_data=1` 且本机处于 `sink` + `device` 时自动切换 `data_role` → `host`，适配反向供电的 USB-C 一线通显示器，不改动供电角色。
- `zero3w-kmscon-dp-retrain`（`a733-kmscon-hotplug.service.d/10-zero3w-dp-retrain.conf`）：同分辨率热插拔出现 `DP-1 connected`、`DP=1` 但 `VIDEO-OUT=0` 时，借用空闲 VT 调用 `drmModeSetCrtc(crtc_id, 0)` 后切回 `tty1` 触发 DP 重训，不重启 `kmscon`。

排查命令：

```bash
cat /sys/class/typec/port0/{power_role,data_role,port_type,preferred_role}
journalctl -b -u zero3w-typec-dr-swap.service -u a733-kmscon-hotplug.service
```
