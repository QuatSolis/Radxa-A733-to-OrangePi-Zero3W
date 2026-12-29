# R1 构建与验证

[中文使用说明](../README.md) · [English quick start](../docs/README.en.md) · [R1 下载页](https://github.com/QuatSolis/Radxa-A733-to-OrangePi-Zero3W/releases/tag/R1) · [来源和许可](../NOTICE.md)

这里提供 R1 的 BOOT0 汇编、板级适配、两版 eMMC 安装源码和复核工具。只想烧卡时，下载 Release 里的一个 `.img.xz` 即可。**CLI 开启 SSH，允许使用公开初始密码登录 root。先离线更改 `radxa` 和 `root` 两个密码。**

## 校验发布镜像

在仓库根目录运行。文件名需与 Release 一致，可传一个或多个 IMG 或 XZ。命令只读普通文件，自动核对 [SHA-256](SHA256SUMS)、[SHA-512](SHA512SUMS)、解压后长度、MBR、BOOT0 摘要和 eGON 校验和。只依赖 Python 3.9 或更新版本的标准库。无需 root、挂载或连接开发板。

```sh
python3 r1/check_image.py Zero3W_R9_KDE_LPDDR_Auto_v7.img.xz
python3 r1/check_image.py Zero3W_R9_CLI_LPDDR_Auto_v7.img.xz
```

## 内存判断和核对命令

[汇编入口](memory/mr8_auto.S) 和 [MR8 读取函数](memory/read8.inc) 保留原厂选表和训练。选中目标 LPDDR4/4X 参数表时，程序让旧的容量缓存重新走扫描路径，避免更换板子或颗粒后沿用上一次的容量。重新训练可能延长启动时间。

- 处理的歧义组合为 1866 MHz、双通道、每通道 x16、双 Rank，训练前 `para1=0x310A`、`para2=0x1001`、`tpr13=0x6067`。每轮读取 CH0、CH1 的 CS0、CS1 各两遍。
- 八次均为 `0x0C` 时设置 `tpr13=0x16067`，期望 3072 MiB。八次均为 `0x10` 时保留 `0x6067`，期望 4096 MiB。训练通过后再读八次复核。该候选出现不一致、超时或未知编码会停止启动并打印诊断。
- 符合条件的 1 GB 板在训练后额外打印 MR8，这部分诊断不改容量。常规 2 GB、其他 4 GB 以及 8 GB 板仍依赖原厂训练。LPDDR5 沿用原厂路径，尚未验证实板。
- 单 Rank 3 GB、混合密度及其他组织未覆盖。识别通过也不能替代冷启动、全容量读写或高地址测试。

从 `HELLO! BOOT0` 开始保存单次完整的 115200 8N1 串口记录，至少保留至 Linux 的 `Memory:` 行。把 `--gb` 后的值换成标称容量，可选 `1`、`2`、`3`、`4`、`8`。公开日志前请删除个人信息和设备标识。

```sh
python3 r1/check_boot.py r1/tests/P1-3GB.txt --gb 3
python3 r1/check_boot.py boot.log --gb 4
```

[3 GB 实板节选](tests/P1-3GB.txt) 来自较早的 P1 原型，一块扩容板从 eMMC 热重启后，BOOT0、U-Boot、Linux 依次报告 3072 MiB、3 GiB 和 3145728 KiB。P1 与 v7 的完整 BOOT0 摘要不同，3 GB 判断路径一致。[模拟记录](tests/training.json) 单独列出 8 种容量与 Rank 组合、163 组候选条件、44 组串口场景和 1801 个整数 ADC 采样点。**本次发布的两份整盘镜像仍待实板冷启动及 eMMC 迁移验证。**

## 从公开输入重建

以下步骤在仓库根目录执行。建议使用独立的 Ubuntu 24.04 x86-64 或 WSL2 环境、Python 3.12 和 GNU Arm binutils 2.42。重建整盘时需要可用的 loop 设备、挂载权限以及约 30 GiB 可用空间。先审阅源码和输入。请在受信任的独立目录运行，不要在其他用户可修改的目录以 root 构建。

| 输入 | 校验对象及 SHA-256 |
|---|---|
| [本项目旧版 rsdk-r9 KDE ZIP](https://github.com/QuatSolis/Radxa-A733-to-OrangePi-Zero3W/releases/download/rsdk-r9/orangepi-zero3w_trixie_kde_r9.output_512.img.zip) | 解压后的 7 GiB IMG · `cf36f0c70589c42063cbe1f274cd556f45c9663f58e090573cb7fa55e22bac20` |
| [Debian arm64 rsync](https://deb.debian.org/debian/pool/main/r/rsync/rsync_3.5.0+ds1-0+deb13u2_arm64.deb) | DEB · `6c9e5a493bfa1aa4ee508d0fa37cc94f36fd051eebcce80922dc70a74911cd55` |
| [Radxa R9 CLI 512 字节扇区版](https://github.com/radxa-build/radxa-a733/releases/download/rsdk-r9/radxa-a733_trixie_cli_r9.output_512.img.xz) | 保持 XZ 压缩，仅构建 CLI 需要 · `2d310a3d5dc5dbe477f3e8fe071f4de23b5ac1e43587c0133b77810fba0fa329` |

旧版 KDE 的上游来源、构建方法和补丁见[历史构建说明](../docs/BUILD.md)。如 Debian 镜像站轮换包版本，可从 [Debian 快照](https://snapshot.debian.org/package/rsync/) 查找相同版本，并核对上表摘要。把三个文件放在 `inputs/` 中。文件名和命令示例如下。

```sh
sudo apt-get install python3 python3-venv binutils-arm-none-eabi qemu-user-static \
  util-linux e2fsprogs tar xz-utils openssl coreutils
KDE=inputs/orangepi-zero3w_trixie_kde_r9.output_512.img
RSYNC=inputs/rsync_3.5.0+ds1-0+deb13u2_arm64.deb
CLI=inputs/radxa-a733_trixie_cli_r9.output_512.img.xz
sha256sum "$KDE" "$RSYNC" "$CLI"
```

### 只重建 BOOT0 和运行测试

不需要 root。`boot0.py` 从旧版整盘文件 LBA 16 读取 258048 字节，限定原始 BOOT0、汇编载荷及输出摘要。厂商原始二进制由前述输入提供。脚本只在 `work/r1-memory/` 中输出普通文件，不操作物理盘。

```sh
python3 r1/boot0.py "$KDE"
python3 -m venv work/r1-venv
work/r1-venv/bin/python -m pip install unicorn==2.1.4
work/r1-venv/bin/python r1/test_mr8.py -v
```

两份 R1 镜像中 BOOT0 的 SHA-256 均为 `230cb3879a89e074c644045d8f659929bb6106e8a347078da6b55a3a3cfa8794`。[指令测试](test_mr8.py) 使用模拟 MR8 控制器和串口，覆盖全部 256 种一致读数、候选内读数冲突及超时、训练后标志检查、常规路径与 1 GB 诊断。测试不涉及真实电气训练。

### 重建系统

```sh
# 只构建 KDE
sudo python3 -E -s -B r1/rebuild.py "$KDE" "$RSYNC"

# 同时构建 KDE 和 CLI，任选本条或上一条
sudo python3 -E -s -B r1/rebuild.py "$KDE" "$RSYNC" --cli "$CLI"
```

[构建脚本](rebuild.py) 在独立的挂载与网络命名空间中运行，仅为工作目录里的新文件创建可写 loop。`ARM_PREFIX` 可指定交叉工具的绝对路径前缀，`QEMU_AARCH64` 可指定静态模拟器。默认分别为 `arm-none-eabi-` 和 `/usr/bin/qemu-aarch64-static`。CLI 构建使用 QEMU 运行目标系统内的 `ldconfig`。每次运行使用新的 `work/r1-build-*/`，只在脚本正常结束并打印 `Completed` 后使用其中的 `KDE-rebuilt.img` 和可选的 `CLI-rebuilt.img`。

- KDE 从旧版公开镜像直接重建，恢复香橙派原厂内核，保留桌面，应用 [TF 及 initramfs 调整](board/boot_files.py)。TF 控制器最高 25 MHz、禁用 1.8 V 协商，启动控制台走串口。原厂内核 SHA-256 为 `dc593eb32c485864c65a66280a967c55218c577759bf54a5a7b01142ef872246`。
- CLI 使用 [独立的用户空间配置](board/cli.py) 和 Radxa CLI 根文件系统，从重建的 KDE 镜像提取相同的板级组件。两版分别保留 [KDE 安装器](overlay/kde/install.py) 和 [CLI 安装器](overlay/cli/install.py) 及其 [引导清单](overlay/cli/boot-manifest.json)。共享的 [菜单增量](overlay/menu.inc) 由构建脚本合并进上游 rsetup。
- 正式附件以项目各自的历史版本为基础生成。公开重建脚本省略中间测试版，验证同一 BOOT0、启动区、内核、DTB、initramfs、版本标识、安装菜单与脚本。ext4 元数据、创建时间和 CLI 密码盐等可不同。`SHA256SUMS` 和 `SHA512SUMS` 只适用于本次原始发布附件及其解压后的 IMG。
