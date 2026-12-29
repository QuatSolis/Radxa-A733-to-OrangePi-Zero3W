# 旧版 rsdk-r9 · 重建 Zero 3W（LPDDR4 版）的 R9 KDE TF 镜像

> [!NOTE]
> 本文和仓库根目录的 `build.sh` 对应此前的 `rsdk-r9` KDE 版本。要构建 R1 的 KDE / CLI v7 镜像、MR8 判断和 eMMC 安装菜单，请阅读 [R1 构建说明](../r1/README.md)。

本构建面向搭载 LPDDR4 内存的 Orange Pi Zero 3W。镜像保留香橙派原厂 BOOT0 的内存初始化逻辑，LPDDR4X 等其他内存版本的兼容性尚未验证。

## 1. 准备原始镜像

仅使用下表的两个输入。下载压缩包后先解压，放在仓库根目录下的 `inputs/`。校验值对应**解压后的 IMG**。

| 来源 | 文件名 | SHA-256 |
| --- | --- | --- |
| [Radxa A733 R9 · Standard](https://github.com/radxa-build/radxa-a733/releases/download/rsdk-r9/radxa-a733_trixie_kde_r9.output_512.img.xz) | `radxa-a733_trixie_kde_r9.output_512.img` | `4f00013bf0eb7a09f3cfc24cdd2c4403bca63ef383d72fa13131315622d2aa0d` |
| [Orange Pi Zero 3W 1.0.2 · Jammy Server](https://drive.google.com/file/d/1tJdNc71VrvljfnE56tCYxOsBvB-olo43/view) · [官方镜像目录](https://drive.google.com/drive/folders/1sIFvfLJKRBOK06qqZ2_P0nx33mui3frB?usp=sharing) | `Orangepizero3w_1.0.2_ubuntu_jammy_server_linux6.6.98.img` | `a569574cd0fdf4745f23f5e6c81cb652ce95f3f6d7bd506912ef5a1c58c90a79` |

上游 4096 扇区的 UFS 镜像与本构建使用的分区偏移不同。发布版仅选用 512 扇区的标准镜像。

## 2. 构建环境

已使用 x86-64 Linux / WSL2 Ubuntu 24.04、Python 3 和静态 QEMU 用户态模拟器。需要可用的 loop 设备及挂载权限。建议预留至少 35 GiB 空间，使用干净的工作目录。

```sh
sudo apt-get update
sudo apt-get install bash python3 openssl coreutils tar util-linux e2fsprogs systemd qemu-user-static
test -x /usr/bin/qemu-aarch64-static
```

如 QEMU 位于其他目录，在每次 sudo 命令中使用 `sudo env QEMU_AARCH64=/absolute/path/to/qemu-aarch64-static bash build.sh configure` 这样的形式。也可通过 `OPI_IMG` 和 `R9_IMG` 传入两份源镜像的绝对路径。

## 3. 构建与验证

在仓库根目录执行。下列命令会以 root 权限挂载镜像，在自己的工作目录中创建文件。请核对输入来源，避免在其他人可写的目录运行。构建过程不需要插入 TF 卡。

```sh
sudo bash build.sh prepare
sudo bash build.sh configure
sudo bash build.sh finish
sudo bash build.sh verify
python3 -B tests/test_session.py
sudo python3 -B tools/package.py dist/orangepi-zero3w_trixie_kde_r9.output_512.img
```

| 阶段 | 工作内容 |
| --- | --- |
| `prepare` | 校验输入 SHA-256，以只读方式挂载原盘，保留 Orange Pi 盘头的 BOOT0、TOC1 与启动组件。调整 MBR 磁盘标识和分区长度，在 LBA 65536 建立新的 ext4 根分区。 |
| `configure` | 写入启动配置、显示修复、串口登录、网络、zram 和 X11 软件渲染设置。QEMU 运行目标系统的 ldconfig。 |
| `finish` | 对卸载后的工作镜像先检查 ext4，确认日志没有待恢复事务后清除旧日志内容，再复查 ext4。随后以只读方式检查引导、DTB、内核模块、账号、服务和 ARM64 动态依赖。成功后将镜像移入 `dist/`。 |
| `verify` | 对已完成的本地 IMG 复核并比较校验值。此阶段需要保留两份上游输入。 |
| `package.py` | 生成 ZIP64 / Deflate 单文件压缩包，流式解压核对 IMG 内容，同时生成 ZIP 和 IMG 两组 SHA-256、SHA-512。 |

输出目录为 `dist/`。新构建会改变 ext4 元数据、文件时间和密码盐值，整盘哈希随之变化。请使用对应那一版的校验文件。已有同名输出时，换一个干净的构建目录，避免覆盖旧版本。

构建时固定了 ext4 的布局和工具环境。清理程序只处理本工程的暂存镜像，并核对 loop 后端、分区偏移、文件系统状态、UUID 和 64 MiB 单区段日志布局。若工具链生成的布局不符合这些条件，构建会停止，请核对构建环境。不要将清理程序用于已经写入的 TF 卡。

## 4. 复核内核补丁

原内核与 System.map 在 Orange Pi 原盘首分区的 `/boot/` 中。以下示例假设已将这两个文件复制到 `inputs/`。基础检查只使用 Python 标准库。

```sh
python3 -B tests/test_kernel.py inputs/uImage
python3 -B kernel_patch.py inputs/uImage work/uImage.patched
```

可选仿真需要 Python 的 `capstone` 和 `unicorn`。脚本比较修复前后的硬件寄存器写入顺序、函数返回寄存器及标志位，覆盖三种方向和两种标志组合。参考输出见 [pll1-verification.json](../tests/pll1-verification.json)。

```sh
python3 -B tests/verify_pll.py inputs/uImage inputs/System.map-6.6.98-sun60iw2
```

仿真只能确认指定函数的指令行为。电气信号、显示效果和外设兼容性仍需在具体硬件上验证。
