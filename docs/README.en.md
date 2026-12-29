# Radxa A733 to Orange Pi Zero 3W

**R1 · Debian 13 Trixie for arm64 · KDE and CLI**

[简体中文](../README.md) · [Release R1](https://github.com/QuatSolis/Radxa-A733-to-OrangePi-Zero3W/releases/tag/R1) · [Build and verification](../r1/README.md) · [Previous rsdk-r9 release](https://github.com/QuatSolis/Radxa-A733-to-OrangePi-Zero3W/releases/tag/rsdk-r9)

This community port combines the [Radxa A733 R9](https://github.com/radxa-build/radxa-a733/releases/tag/rsdk-r9) user space with the Orange Pi Zero 3W boot chain, the stock `6.6.98-sun60iw2` kernel, a board-specific device tree and SDIO firmware. Use only on the **Orange Pi Zero 3W (Allwinner A733)** with LPDDR4 or a matching LPDDR4X upgrade. LPDDR5 boards have not been tested. Other boards, including the Orange Pi Zero 3 and Radxa Cubie A7Z, are outside the scope of this port.

## Downloads

| Edition | Use | XZ download | Raw disk |
|---|---|---|---|
| [KDE v7](https://github.com/QuatSolis/Radxa-A733-to-OrangePi-Zero3W/releases/download/R1/Zero3W_R9_KDE_LPDDR_Auto_v7.img.xz) | Plasma on X11, SDDM and software rendering | 1.39 GiB | 7 GiB |
| [CLI v7](https://github.com/QuatSolis/Radxa-A733-to-OrangePi-Zero3W/releases/download/R1/Zero3W_R9_CLI_LPDDR_Auto_v7.img.xz) | Serial console, SSH and headless use | 701 MiB | 4 GiB |

[R1 SHA-256](../r1/SHA256SUMS) and [SHA-512](../r1/SHA512SUMS) cover both the downloads and the decompressed images. R1 is the GitHub release tag. Both system images identify themselves as `VERSION=v7` and retain the upstream `RELEASE=rsdk-r9` identifier.

> [!WARNING]
> **CLI enables SSH, including password login for root.** Start offline using the serial console or a local terminal. Sign in as `radxa` and run `passwd` followed by `sudo passwd root` before connecting the CLI system to a network. On KDE change the `radxa` password after first login.

| Edition | Login | Initial password | Defaults |
|---|---|---|---|
| KDE | `radxa` | `radxa` | sudo, SSH disabled, root password locked |
| CLI | `radxa` | `radxa` | sudo, SSH enabled |
| CLI | `root` | `1234` | SSH password login enabled |

## First boot

1. Download one `.img.xz` asset. GitHub's source archives contain code only. Verify the matching checksum or run `python3 r1/check_image.py Zero3W_R9_KDE_LPDDR_Auto_v7.img.xz` from this repository.
2. Use an image writer with XZ support or decompress the archive first. Verify your destination. Writing a whole disk image erases the selected card. A spare microSD card of 16 GB or more is recommended.
3. Connect a stable power supply. For a full boot trace start serial capture at 115200 8N1 with flow control disabled before applying power. On KDE choose Plasma (X11).
4. Check `cat /etc/zero3w-release`, `findmnt -no SOURCE,UUID /` and `free -h` after login. Kernel reservations reduce the RAM available to applications.

## DRAM identification and test status

Both downloads contain the same BOOT0. The target set is 1, 2, 3, 4 and 8 GB. The vendor paths remain active for ordinary 1, 2, 4 and 8 GB configurations. A matching 1 GB configuration also reports diagnostic MR8 values. For the ambiguous 1866 MHz, dual-channel x16, dual-rank case, eight consistent `0x0C` readings select 3072 MiB. Eight `0x10` readings retain 4096 MiB. BOOT0 checks the values again after training. A mismatch or timeout in this decision path stops boot to avoid reporting the wrong capacity.

All five capacities have simulation coverage. One upgraded 3 GB board booted the P1 prototype from eMMC on a warm restart. Both R1 disk images passed offline checks. Cold boot with the final assets, a matching physical 4 GB comparison and high-address testing on 8 GB are still outstanding. Other 3 GB layouts, mixed densities and LPDDR5 hardware remain unverified. Save the full serial log on any `Z3P1 STOP` or size mismatch. See [the verification guide](../r1/README.md).

## Optional eMMC installation

**Installation repartitions the onboard eMMC and erases its contents.** Back up the destination first. Test the microSD system and memory before migrating. Close applications that write to disk and unmount any eMMC partitions.

1. Boot from microSD. For a read-only preflight run `sudo python3 -I -B /usr/lib/rsetup/zero3w/install.py --check`.
2. Run `sudo rsetup` and choose **System → Bootloader Management → Install current TF system to eMMC**. Check the source, destination and capacity before confirming.
3. Keep the power connected until `Installation verified` appears. Record the new UUID, run `sudo poweroff`, disconnect power, remove the card and boot again. Confirm the new root UUID and an `MMC` device. Keep the microSD card for recovery.

R1 uses the stock kernel in both editions. The earlier PLL1 kernel patch belongs to the previous release. KDE retains the display-specific 720p workaround. Display adapters, accelerated graphics, audio, Bluetooth, NPU and suspend require further testing. See [display notes](DISPLAY.md), [the previous build guide](BUILD.md) and [sources and licensing](../NOTICE.md).
