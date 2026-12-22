# 项目来源与许可

本仓库由社区维护。Radxa、Orange Pi 和相关商标属于各自权利人。这里发布的镜像没有获得厂商官方版本标识。

本项目原创构建、测试和适配脚本以 [GNU GPL version 2 only](LICENSE) 开源。该许可仅适用于本项目有权授权的部分。系统镜像包含第三方软件、启动固件和设备固件，各组件沿用各自许可。请查阅系统中的 `/usr/share/doc/<package>/copyright`、内核源代码及上游分发说明。

| 组件 | 上游与对应资料 |
| --- | --- |
| Debian 13 Trixie、KDE Plasma | [Debian 源码包](https://sources.debian.org/) · [Debian 快照](https://snapshot.debian.org/) · [KDE 源码](https://invent.kde.org/plasma) |
| Radxa A733 R9 桌面用户空间 | [原始发布](https://github.com/radxa-build/radxa-a733/releases/tag/rsdk-r9) · [构建项目](https://github.com/radxa-build/radxa-a733) · [RSDK](https://github.com/radxa/rsdk) |
| Zero 3W 启动链、DTB、Linux 内核、模块及固件 | [香橙派支持页](http://www.orangepi.org/html/hardWare/computerAndMicrocontrollers/service-and-support/Orange-Pi-Zero-3W.html) · [原始 Ubuntu 镜像](https://drive.google.com/file/d/1tJdNc71VrvljfnE56tCYxOsBvB-olo43/view) · [构建脚本](https://github.com/orangepi-xunlong/orangepi-build) · [Linux sun60iw2 分支](https://github.com/orangepi-xunlong/linux-orangepi/tree/orange-pi-6.6-sun60iw2) · [U-Boot](https://github.com/orangepi-xunlong/u-boot-orangepi) |
| DP 与 USB 共用时的 PLL1 修复 | [chufleco 的上游补丁](https://github.com/orangepi-xunlong/linux-orangepi/pull/139) · [随仓库保留的原补丁](patches/0001-combophy-pll1.patch) · [Armbian 对应变更](https://github.com/armbian/build/pull/11211) |

[构建说明](docs/BUILD.md)给出输入镜像的确切版本和 SHA-256。发布固件中保留 `/boot/config-6.6.98-sun60iw2`、原厂内核备份和厂商提供的内核头文件包。仓库提供板级适配的变更和重建步骤，不包含所有上游二进制组件的完整源码或额外授权。
