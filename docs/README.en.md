# Radxa A733 to Orange Pi Zero 3W

> [!IMPORTANT]
> This microSD image targets the **LPDDR4 version of the Orange Pi Zero 3W (Allwinner A733)**. Compatibility with LPDDR4X and other memory variants has not been verified. Check your board's memory type before flashing.

[中文说明](../README.md) · [Firmware ZIP](https://github.com/QuatSolis/Radxa-A733-to-OrangePi-Zero3W/releases/download/rsdk-r9/orangepi-zero3w_trixie_kde_r9.output_512.img.zip) · [Release and checksums](https://github.com/QuatSolis/Radxa-A733-to-OrangePi-Zero3W/releases/tag/rsdk-r9)

This community port combines the Debian 13 Trixie arm64 userspace and KDE Plasma 6.3.6 desktop from [Radxa A733 R9](https://github.com/radxa-build/radxa-a733/releases/tag/rsdk-r9) with the Orange Pi Zero 3W boot chain, device tree, 6.6.98-sun60iw2 kernel, modules and SDIO firmware.

The image does not support the Cubie A7Z, the Orange Pi Zero 3, or installation on UFS or eMMC.

## Quick start

1. Download the `.img.zip` firmware under Release Assets. Verify the ZIP with the matching entry in `SHA256SUMS`. Use a ZIP64-capable extractor to obtain one 7 GiB raw IMG.
2. Flash the raw IMG to a spare microSD card, preferably 16 GB or larger. Writing the image erases the target card. Verify the write and insert the card with the board powered off.
3. Connect the monitor and keyboard. For USB-C to HDMI, seat both connectors fully and use the board's separate power port. The serial console uses 115200 8N1.
4. Sign in locally as **`radxa`** with the initial password **`radxa`**. Run `passwd` before connecting to a network. SSH and Samba are disabled by default. Use `sudo systemctl start ssh` when needed.

The desktop uses X11 and software rendering. The development image was tested on two Zero 3W boards. It booted from TF and supported SDIO Wi-Fi, a USB storage device at 5000M, and 720p60 over a USB-C HDMI dock. The display workaround targets a single matching EDID. Other monitors keep their regular display settings. Mini HDMI, high resolutions, hardware acceleration, audio and onboard storage need further testing. The release image is a clean rebuild validated offline.

See the [build guide](BUILD.md), [display notes](DISPLAY.md) and [upstream notices](../NOTICE.md).
