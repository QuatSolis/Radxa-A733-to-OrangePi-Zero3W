# Serial diagnostics for initramfs. All information comes from the running kernel or read-only probes.
z3_report() (
    echo "[Z3V2] $1 begin"
    echo "[Z3V2] kernel command line"
    cat /proc/cmdline
    grep -E '^(MemTotal|MemAvailable):' /proc/meminfo
    echo "[Z3V2] partitions"
    cat /proc/partitions
    for dev in /sys/class/mmc_host/mmc*/mmc*:*/type; do
        [ -f "$dev" ] || continue
        echo "[Z3V2] $dev $(cat "$dev")"
    done
    for node in /dev/mmcblk*p1; do
        [ -b "$node" ] || continue
        echo "[Z3V2] probing $node"
        blkid "$node" || echo "[Z3V2] no filesystem ID from $node"
    done
    dt=/proc/device-tree/soc@3000000/sdmmc@4020000
    if [ -e "$dt/no-1-8-v" ]; then echo "[Z3V2] TF no-1-8-v present"; fi
    if [ "$1" = timeout ]; then
        dmesg | grep -Ei '4020000.sdmmc|mmc[0-9]:|mmcblk|I/O error|EXT4-fs|Memory:' | tail -25
    fi
    echo "[Z3V2] $1 end"
    exit 0
)
