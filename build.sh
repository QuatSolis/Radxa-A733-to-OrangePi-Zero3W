#!/usr/bin/env bash
# Run from Linux (including WSL2). Every writable loop is backed by our new file.
set -euo pipefail
[[ $EUID == 0 ]] || { echo "Use sudo from a Linux host with loop support"; exit 1; }
unset PYTHONOPTIMIZE
export PYTHONNOUSERSITE=1
cd "$(dirname "$0")"
DIR="$PWD"
export TMPDIR="$DIR/work/tmp" LC_ALL=C PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
mkdir -p work/{opi,kde,dst,tmp}
o="$DIR/work/opi"; r="$DIR/work/kde"; t="$DIR/work/dst"
opi=${OPI_IMG:-"$DIR/inputs/Orangepizero3w_1.0.2_ubuntu_jammy_server_linux6.6.98.img"}
kde=${R9_IMG:-"$DIR/inputs/radxa-a733_trixie_kde_r9.output_512.img"}
mkdir -p dist
image="$DIR/dist/orangepi-zero3w_trixie_kde_r9.output_512.img"
stage="$DIR/work/zero3w.img.partial"
offset=33554432
uuid=7681fb76-3f14-4760-b247-046337855fa9
for m in "$o" "$r" "$t"; do ! mountpoint -q "$m" || exit 1; done
[[ -f "$opi" && -f "$kde" && ! -L "$stage" && ! -L "$image" ]]
if [[ "$1" = prepare ]]; then
    printf '%s  %s\n' a569574cd0fdf4745f23f5e6c81cb652ce95f3f6d7bd506912ef5a1c58c90a79 "$opi" 4f00013bf0eb7a09f3cfc24cdd2c4403bca63ef383d72fa13131315622d2aa0d "$kde" | sha256sum -c -
fi
loop=
cleanup() {
    cd "$DIR"
    for m in "$t" "$r" "$o"; do
        if mountpoint -q "$m"; then umount "$m" || return 1; fi
    done
    if [ -n "$loop" ]; then losetup -d "$loop"; fi
}
trap cleanup EXIT
mount -o loop,ro,noload,nodev,nosuid,noexec,offset=33554432 "$opi" "$o"
mount -o loop,ro,noload,nodev,nosuid,noexec,offset=348127232 "$kde" "$r"
make_loop() {
    [[ -f "$stage" && "$(stat -c %s "$stage")" = 7516192768 ]]
    loop=$(losetup --offset "$offset" --show --find "$stage")
    [[ "$loop" = /dev/loop* && "$(blockdev --getsize64 "$loop")" = 7482638336 ]]
}
case "$1" in
  prepare)
    [[ ! -e "$image" && ! -e "$stage" ]]
    python3 - "$opi" "$stage" <<'PY'
import sys, struct
with open(sys.argv[1], 'rb') as src:
    head=bytearray(src.read(32*1024**2))
assert head[510:512]==b'\x55\xaa' and head[0x2004:0x200c]==b'eGON.BT0'
assert head[450]==0x83 and struct.unpack_from('<II',head,454)==(65536,7036928)
assert head[0x1004000:0x100400d]==b'sunxi-package'
size=7*1024**3
struct.pack_into('<I',head,440,0x73309D31)
struct.pack_into('<I',head,458,size//512-65536)
with open(sys.argv[2],'xb') as out:
    out.write(head)
    out.truncate(size)
PY
    make_loop
    mkfs.ext4 -q -F -b 4096 -m 1 -U "$uuid" -L zero3w-kde -E nodiscard,lazy_itable_init=0,lazy_journal_init=0 -O '^64bit,^metadata_csum,^metadata_csum_seed,^orphan_file' "$loop"
    mount -o nodev,nosuid,noexec,noatime "$loop" "$t"
    echo 'Copying Debian 13 and Plasma from R9 (numeric owners, capabilities, ACLs and hard links).'
    tar --acls --xattrs --xattrs-include='*' --numeric-owner -C "$r" --exclude='./boot' --exclude='./etc/ssh/ssh_host_*' \
      --exclude='./etc/ssl/private/ssl-cert-snakeoil.key' --exclude='./etc/ssl/certs/ssl-cert-snakeoil.pem' \
      --exclude='./var/lib/systemd/random-seed' --exclude='./var/lib/NetworkManager/secret_key' \
      --exclude='./etc/NetworkManager/system-connections/*' --exclude='./root/.ssh' \
      --exclude='./root/.bash_history' --exclude='./var/log/journal/*' -cpf - . |
      tar --acls --xattrs --xattrs-include='*' --numeric-owner -C "$t" -xpf -
    echo 'Installing Orange Pi boot files and Linux modules.'
    cp -a "$o/boot" "$t/"
    cp -a "$o/usr/lib/modules/6.6.98-sun60iw2" "$t/usr/lib/modules/"
    cp -a "$o/usr/lib/firmware/aic8800d80" "$t/usr/lib/firmware/"
    cp -a "$o/opt/linux-headers-current-sun60iw2_1.0.0_arm64.deb" "$t/opt/"
    install -m755 "$o/usr/bin/hciattach_opi" "$t/usr/bin/"
    sync -f "$t"
    df -h "$t"
    umount "$t"
    tune2fs -M / "$loop"
    e2fsck -fn "$loop"
    echo 'Prepared baseline.'
    ;;
  configure)
    make_loop
    [[ "$(blkid -s UUID -o value "$loop")" = "$uuid" ]]
    mount -o nodev,nosuid,noexec,noatime "$loop" "$t"
    python3 configure.py "$t" "$r" "$o" "$uuid"
    sync -f "$t"
    umount "$t"
    tune2fs -M / "$loop"
    e2fsck -fn "$loop"
    ;;
  verify|finish)
    if [[ "$1" = verify ]]; then stage="$image"; fi
    make_loop
    e2fsck -fn "$loop"
    if [[ "$1" = finish ]]; then
        python3 tools/clean_journal.py "$loop"
        e2fsck -fn "$loop"
    fi
    mount -o ro,noload,nodev,nosuid,noexec "$loop" "$t"
    python3 verify.py "$t" "$r" "$o" "$uuid" "$stage" "$opi" "$kde"
    umount "$t"
    losetup -d "$loop"; loop=
    if [[ "$1" = finish ]]; then
        [[ ! -e "$image" ]]
        mv -n -- "$stage" "$image"
        (cd dist && sha256sum "$(basename "$image")" > SHA256SUMS && cat SHA256SUMS)
    else
        (cd dist && sha256sum -c SHA256SUMS)
    fi
    ;;
  *) echo 'Use prepare, configure, finish, verify in that order.'; exit 2 ;;
esac
