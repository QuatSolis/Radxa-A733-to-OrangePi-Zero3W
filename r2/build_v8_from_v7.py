#!/usr/bin/env python3
"""Build Zero3W R9 CLI v8 (R2) offline from the verified R1 CLI v7 image.

Modifies only a copy of the clean v7 ext4 partition:
  - Patches boot/uImage with the Orange Pi ComboPHY PLL1 fix (backup preserved)
  - Enables kmsconvt@tty1.service and a733-kmscon-hotplug recovery
  - Installs zero3w-typec-dr-swap, zero3w-kmscon-dp-retrain, zero3w-grow-rootfs
  - Updates /etc/zero3w-release to VERSION=v8

Requires root on Linux with losetup, mount, umount, e2fsck, xz, and openssl.
"""
import argparse
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess as sp
import sys
import zlib

HERE = Path(__file__).resolve().parent
OFFSET = 32 << 20
LENGTH = 4 << 30
CHUNK = 8 << 20

V7_IMG_SHA256 = '1610cdd263ed35f257338bc639dde1238adc7100da2b7608760a0c23cd0a4e5b'
V7_XZ_SHA256 = 'b8098279e1f8c85c62a56a5dfd4779b8819136bad3813c112d6b0095a6385e5c'
assert len(V7_IMG_SHA256) == 64 and len(V7_XZ_SHA256) == 64
CLI_PREFIX_SHA256 = '61c598795d2c8d9e890fd804d9c3a76f06afb72022b70a41ad945ff97e99d4d1'
CLI_UUID = '224b28d7-0fd5-47a6-99b2-9d283735ace3'

KERNEL_STOCK = 'dc593eb32c485864c65a66280a967c55218c577759bf54a5a7b01142ef872246'
KERNEL_FIXED = 'acc2248685b362860396c5871246c504c736f4bc357bd886b6e51f8825db4221'
KERNEL_LEN = 26486856
PLL1_POS = 0xe8ce78
PLL1_OLD = bytes.fromhex(
    '010840f92170409121280091bf3203d56201805222000079'
    '010840f92170409121300091bf3203d58244845222000079'
)
PLL1_NEW = bytes.fromhex(
    '010840f921704091bf3203d562008052220c0079bf3203d5'
    '620180522214007921300091bf3203d58244845222000079'
)

EXPECTED_BOARD_FILES = {
    'boot/boot.scr': 'c4010404a7bd83d9fdeddd9a250d3543ac01b83c8a5570c7ce7b9e6ea7acd103',
    'boot/dtb/allwinner/sun60i-a733-orangepi-zero3w.dtb': 'db35a86a6659d198ff4c272f2f47b5ea936124a3b703f8db5ab8170eec9f4d26',
    'boot/uInitrd-6.6.98-sun60iw2': 'd3519b48696a6d441237d52e0758bddeaa54915b20a80a2624120bdf110b97e2',
    'usr/lib/rsetup/zero3w/rsync-arm64.deb': '6c9e5a493bfa1aa4ee508d0fa37cc94f36fd051eebcce80922dc70a74911cd55',
}

PRIVACY_GLOBS = (
    'etc/ssh/ssh_host_*',
    'etc/NetworkManager/system-connections/*',
    'etc/ssl/private/*.key',
    'home/*/.ssh/*',
    'root/.ssh/*',
    'home/*/.*history*',
    'root/.*history*',
    'var/lib/systemd/random-seed',
    'var/log/journal/*',
    'var/lib/iwd/*.psk',
    'home/*/.config/gh/hosts.yml',
    'root/.config/gh/hosts.yml',
)


def require(cond, msg):
    if not cond:
        raise SystemExit(f'STOP: {msg}')


def run(*args):
    sp.run(args, check=True)


def capture(*args):
    return sp.check_output(args, text=True).strip()


def digest_file(path, algo='sha256'):
    h = hashlib.new(algo)
    with path.open('rb') as f:
        while data := f.read(CHUNK):
            h.update(data)
    return h.hexdigest()


def digest_bytes(data, algo='sha256'):
    return hashlib.new(algo, data).hexdigest()


def check_uimage(data):
    require(len(data) == KERNEL_LEN, f'unexpected kernel length {len(data)}')
    hdr = struct.unpack_from('>7I', data)
    require(hdr[0] == 0x27051956 and hdr[3] + 64 == len(data), 'invalid uImage header')
    require(zlib.crc32(data[:4] + bytes(4) + data[8:64]) == hdr[1], 'uImage header CRC mismatch')
    require(zlib.crc32(data[64:]) == hdr[6], 'uImage data CRC mismatch')
    sha = digest_bytes(data)
    require(sha in (KERNEL_STOCK, KERNEL_FIXED), f'unexpected kernel SHA-256: {sha}')
    return sha


def patch_uimage_bytes(data):
    require(check_uimage(data) == KERNEL_STOCK, 'expected stock Orange Pi 6.6.98 uImage')
    require(data[PLL1_POS:PLL1_POS + len(PLL1_OLD)] == PLL1_OLD, 'unexpected instructions at 0xe8ce78')
    out = bytearray(data)
    out[PLL1_POS:PLL1_POS + len(PLL1_OLD)] = PLL1_NEW
    out[4:8] = bytes(4)
    struct.pack_into('>I', out, 24, zlib.crc32(out[64:]))
    struct.pack_into('>I', out, 4, zlib.crc32(out[:64]))
    result = bytes(out)
    require(check_uimage(result) == KERNEL_FIXED, 'patched kernel SHA-256 mismatch')
    return result


def install_file(root, rel, src_path, mode):
    dst = root / rel
    require(dst.parent.resolve().is_relative_to(root.resolve()), f'unsafe destination {rel}')
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.is_symlink():
        dst.unlink()
    data = src_path.read_bytes().replace(b'\r\n', b'\n')
    dst.write_bytes(data)
    os.chmod(dst, mode)
    os.chown(dst, 0, 0)
    require(dst.read_bytes() == data, f'readback mismatch for {rel}')


def set_symlink(root, rel, target):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.is_symlink() or p.exists():
        p.unlink()
    p.symlink_to(target)
    os.lchown(p, 0, 0)


@contextmanager
def loop_part(img_path, readonly):
    flags = ['--read-only'] if readonly else []
    dev = capture(
        'losetup', '--find', '--show', *flags,
        '--offset', str(OFFSET), '--sizelimit', str(LENGTH - OFFSET),
        str(img_path),
    )
    require(bool(re.fullmatch(r'/dev/loop\d+', dev)), f'unexpected loop device {dev}')
    try:
        require(capture('losetup', '-n', '-O', 'BACK-FILE', dev) == str(img_path.resolve()), 'loop backfile mismatch')
        require(capture('blockdev', '--getro', dev) == str(int(readonly)), 'loop ro flag mismatch')
        require(int(capture('blockdev', '--getsize64', dev)) == LENGTH - OFFSET, 'loop size mismatch')
        yield dev
    finally:
        run('losetup', '--detach', dev)


@contextmanager
def mount_ext4(dev, mnt, readonly):
    mnt.mkdir(parents=True, exist_ok=True)
    require(not mnt.is_mount() and not any(mnt.iterdir()), f'mountpoint busy: {mnt}')
    opts = ('ro,noload' if readonly else 'rw') + ',noatime,nosuid,noexec,nodev'
    run('mount', '-i', '-t', 'ext4', '-o', opts, dev, str(mnt))
    try:
        require(mnt.is_mount(), f'failed to mount {mnt}')
        yield mnt
        if not readonly:
            run('sync', '-f', str(mnt))
    finally:
        run('umount', str(mnt))


def prepare_base(src, dst, in_place=False):
    require(src.is_file() and not src.is_symlink(), f'invalid source {src}')
    if in_place:
        require(src == dst and src.suffix != '.xz', '--in-place requires source == output uncompressed IMG')
        partial = src
    else:
        require(not os.path.lexists(dst), f'output already exists: {dst}')
        partial = dst.with_name(dst.name + '.partial')
        require(not os.path.lexists(partial), f'partial output exists: {partial}')
        if src.suffix == '.xz':
            print(f'Verifying v7 XZ SHA-256: {src.name}', flush=True)
            require(digest_file(src) == V7_XZ_SHA256, 'input v7 XZ SHA-256 mismatch')
            print('Decompressing v7 XZ -> partial v8 IMG...', flush=True)
            with partial.open('xb') as out_f:
                sp.run(['xz', '-dc', '--', str(src)], stdout=out_f, check=True)
                out_f.flush()
                os.fsync(out_f.fileno())
        else:
            print(f'Copying v7 IMG -> partial v8 IMG: {src.name}', flush=True)
            shutil.copyfile(src, partial)
    require(partial.stat().st_size == LENGTH, f'unexpected v7 image size: {partial.stat().st_size}')
    actual_sha = digest_file(partial)
    require(actual_sha == V7_IMG_SHA256, f'input v7 IMG SHA-256 mismatch: got {actual_sha}, expected {V7_IMG_SHA256}')
    with partial.open('rb') as f:
        prefix = f.read(OFFSET)
    require(digest_bytes(prefix) == CLI_PREFIX_SHA256, 'unexpected CLI v7 32 MiB boot prefix')
    print('PASS verified clean CLI v7 base image and 32 MiB boot prefix', flush=True)
    return partial


def apply_changes(root):
    # 1. Patch boot/uImage with PLL1 fix, keeping boot/uImage.pre-dp-pll1 intact.
    uimage = root / 'boot/uImage'
    backup = root / 'boot/uImage.pre-dp-pll1'
    require(uimage.is_file() and not uimage.is_symlink(), 'missing boot/uImage')
    require(backup.is_file() and not backup.is_symlink(), 'missing boot/uImage.pre-dp-pll1')
    require(check_uimage(backup.read_bytes()) == KERNEL_STOCK, 'backup is not stock kernel')
    patched = patch_uimage_bytes(uimage.read_bytes())
    tmp_k = root / 'boot/.uImage.dp-pll1.new'
    tmp_k.write_bytes(patched)
    os.chmod(tmp_k, 0o644)
    os.chown(tmp_k, 0, 0)
    os.replace(tmp_k, uimage)
    require(check_uimage(uimage.read_bytes()) == KERNEL_FIXED, 'patched uImage readback failed')
    print('PASS patched boot/uImage with PLL1 fix', flush=True)

    # 2. Unmask kmscon hotplug recovery and fallback drop-in.
    for rel in (
        'etc/systemd/system/a733-kmscon-hotplug.path',
        'etc/systemd/system/a733-kmscon-hotplug.service',
        'etc/udev/rules.d/80-a733-kmscon-hotplug.rules',
        'etc/systemd/system/getty@tty1.service.d/30-a733-console-fallback.conf',
    ):
        p = root / rel
        if p.is_symlink() and os.readlink(p) == '/dev/null':
            p.unlink()
    dropin_dir = root / 'etc/systemd/system/getty@tty1.service.d'
    if dropin_dir.is_dir() and not any(dropin_dir.iterdir()):
        dropin_dir.rmdir()

    # 3. Switch tty1 from getty to kmscon and enable hotplug recovery.
    getty_link = root / 'etc/systemd/system/getty.target.wants/getty@tty1.service'
    if getty_link.is_symlink() or getty_link.exists():
        getty_link.unlink()
    set_symlink(root, 'etc/systemd/system/autovt@tty1.service', '/usr/lib/systemd/system/kmsconvt@.service')
    set_symlink(root, 'etc/systemd/system/getty.target.wants/kmsconvt@tty1.service', '/usr/lib/systemd/system/kmsconvt@.service')
    set_symlink(root, 'etc/systemd/system/multi-user.target.wants/a733-kmscon-hotplug.path', '/usr/lib/systemd/system/a733-kmscon-hotplug.path')
    print('PASS enabled kmsconvt@tty1.service and a733-kmscon-hotplug.path', flush=True)

    # 4. Install R2 scripts, systemd units/drop-in, and udev rule.
    for name in ('zero3w-typec-dr-swap', 'zero3w-kmscon-dp-retrain', 'zero3w-grow-rootfs'):
        install_file(root, f'usr/local/sbin/{name}', HERE / 'scripts' / name, 0o755)
    install_file(root, 'etc/systemd/system/zero3w-typec-dr-swap.service', HERE / 'systemd/zero3w-typec-dr-swap.service', 0o644)
    install_file(root, 'etc/systemd/system/zero3w-grow-rootfs.service', HERE / 'systemd/zero3w-grow-rootfs.service', 0o644)
    install_file(
        root,
        'etc/systemd/system/a733-kmscon-hotplug.service.d/10-zero3w-dp-retrain.conf',
        HERE / 'systemd/10-zero3w-dp-retrain.conf',
        0o644,
    )
    install_file(root, 'etc/udev/rules.d/85-zero3w-typec-dr-swap.rules', HERE / 'udev/85-zero3w-typec-dr-swap.rules', 0o644)

    set_symlink(root, 'etc/systemd/system/multi-user.target.wants/zero3w-typec-dr-swap.service', '../zero3w-typec-dr-swap.service')
    set_symlink(root, 'etc/systemd/system/local-fs.target.wants/zero3w-grow-rootfs.service', '../zero3w-grow-rootfs.service')
    print('PASS installed R2 scripts, units, drop-in, and udev rule', flush=True)

    # 5. Update release marker to VERSION=v8.
    install_file(root, 'etc/zero3w-release', HERE / 'overlay/zero3w-release', 0o644)
    print('PASS updated /etc/zero3w-release to VERSION=v8', flush=True)


def audit_readonly(img_path, root):
    with img_path.open('rb') as f:
        prefix = f.read(OFFSET)
    require(digest_bytes(prefix) == CLI_PREFIX_SHA256, 'boot prefix modified!')
    require(digest_file(root / 'boot/uImage') == KERNEL_FIXED, 'uImage hash mismatch')
    require(digest_file(root / 'boot/uImage.pre-dp-pll1') == KERNEL_STOCK, 'uImage backup hash mismatch')
    for rel, expected in EXPECTED_BOARD_FILES.items():
        require(digest_file(root / rel) == expected, f'unexpected change in {rel}')
    require((root / 'boot/uInitrd').is_symlink() and os.readlink(root / 'boot/uInitrd') == 'uInitrd-6.6.98-sun60iw2', 'bad uInitrd symlink')

    # Verify fstab & orangepiEnv.txt
    fstab = (root / 'etc/fstab').read_text()
    require(f'UUID={CLI_UUID}' in fstab and ' / ext4 ' in fstab, 'unexpected fstab')
    env = (root / 'boot/orangepiEnv.txt').read_text()
    require(f'rootdev=UUID={CLI_UUID}' in env and 'console=serial' in env, 'unexpected orangepiEnv.txt')
    require((root / 'etc/hostname').read_text().strip() == 'zero3w-cli', 'unexpected hostname')
    rel_map = dict(line.split('=', 1) for line in (root / 'etc/zero3w-release').read_text().splitlines() if '=' in line)
    require(rel_map.get('VERSION') == 'v8' and rel_map.get('EDITION') == 'trixie-cli', f'bad release marker: {rel_map}')

    # Privacy checks
    require((root / 'etc/machine-id').read_bytes() == b'', 'machine-id is not empty')
    for pattern in PRIVACY_GLOBS:
        matches = list(root.glob(pattern))
        require(not matches, f'privacy artifact present ({pattern}): {matches}')

    # Shadow password checks (only radxa='radxa' and root='1234' unlocked)
    creds = {row.split(':')[0]: row.split(':')[1] for row in (root / 'etc/shadow').read_text().splitlines() if ':' in row}
    unlocked = sorted(u for u, v in creds.items() if not v.startswith(('!', '*')))
    require(unlocked == ['radxa', 'root'], f'unexpected unlocked users: {unlocked}')
    for user, pw in (('radxa', b'radxa'), ('root', b'1234')):
        h = creds[user]
        require(h.startswith('$6$') and len(h.split('$')) == 4, f'unexpected hash format for {user}')
        salt = h.split('$')[2]
        got = sp.check_output(['openssl', 'passwd', '-6', '-stdin', '-salt', salt], input=pw + b'\n').decode().strip()
        require(got == h, f'initial password check failed for {user}')

    # Verify R2 scripts syntax, mode, and ownership
    for name in ('zero3w-typec-dr-swap', 'zero3w-kmscon-dp-retrain', 'zero3w-grow-rootfs'):
        p = root / 'usr/local/sbin' / name
        st = p.lstat()
        require(st.st_uid == 0 and st.st_gid == 0 and (st.st_mode & 0o777) == 0o755, f'bad mode/owner on {name}')
        compile(p.read_bytes(), str(p), 'exec')

    # Verify enabled/disabled/masked systemd and udev state
    for link_rel, expected_target in (
        ('etc/systemd/system/autovt@tty1.service', '/usr/lib/systemd/system/kmsconvt@.service'),
        ('etc/systemd/system/getty.target.wants/kmsconvt@tty1.service', '/usr/lib/systemd/system/kmsconvt@.service'),
        ('etc/systemd/system/multi-user.target.wants/a733-kmscon-hotplug.path', '/usr/lib/systemd/system/a733-kmscon-hotplug.path'),
        ('etc/systemd/system/multi-user.target.wants/zero3w-typec-dr-swap.service', '../zero3w-typec-dr-swap.service'),
        ('etc/systemd/system/local-fs.target.wants/zero3w-grow-rootfs.service', '../zero3w-grow-rootfs.service'),
    ):
        lp = root / link_rel
        require(lp.is_symlink() and os.readlink(lp) == expected_target, f'bad symlink {link_rel}')
    require(not os.path.lexists(root / 'etc/systemd/system/getty.target.wants/getty@tty1.service'), 'getty@tty1 still enabled')
    for masked_rel in (
        'etc/systemd/system/hdmi-toggle-once.service',
        'etc/udev/rules.d/60-hdmi-hotplug.rules',
        'etc/systemd/system/rsetup.service',
        'etc/systemd/system/radxa-otgutils.target',
    ):
        mp = root / masked_rel
        require(mp.is_symlink() and os.readlink(mp) == '/dev/null', f'{masked_rel} is no longer masked')
    for unmasked_rel in (
        'etc/systemd/system/a733-kmscon-hotplug.path',
        'etc/systemd/system/a733-kmscon-hotplug.service',
        'etc/udev/rules.d/80-a733-kmscon-hotplug.rules',
        'etc/systemd/system/getty@tty1.service.d/30-a733-console-fallback.conf',
    ):
        require(not os.path.lexists(root / unmasked_rel), f'{unmasked_rel} still exists')
    print('PASS full integrity, privacy, credential, script, and systemd audit', flush=True)


def main():
    require(os.geteuid() == 0, 'root required')
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('source', type=Path, help='v7 .img or .img.xz')
    ap.add_argument('output', type=Path, help='output v8 .img path')
    ap.add_argument('--in-place', action='store_true', help='modify an already-decompressed scratch v7 IMG in place')
    args = ap.parse_args()

    src = args.source.resolve(strict=True)
    dst = args.output.resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)
    os.umask(0o022)
    os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin', LC_ALL='C')

    partial = prepare_base(src, dst, in_place=args.in_place)
    mnt = dst.parent / '.v8-mount'
    try:
        with loop_part(partial, False) as dev:
            with mount_ext4(dev, mnt, False) as root:
                apply_changes(root)
            print('Running e2fsck -fn...', flush=True)
            res = sp.run(['e2fsck', '-fn', dev], text=True, capture_output=True)
            print(res.stdout.strip(), flush=True)
            if res.stderr.strip():
                print(res.stderr.strip(), flush=True)
            require(res.returncode == 0, f'e2fsck failed with rc={res.returncode}')
        with loop_part(partial, True) as dev:
            with mount_ext4(dev, mnt, True) as root:
                audit_readonly(partial, root)
        if mnt.is_dir():
            mnt.rmdir()
        if not args.in_place:
            os.replace(partial, dst)
    except Exception:
        if mnt.is_dir() and not mnt.is_mount():
            try:
                mnt.rmdir()
            except OSError:
                pass
        raise

    sha256 = digest_file(dst, 'sha256')
    sha512 = digest_file(dst, 'sha512')
    print(f'PASS built {dst} ({dst.stat().st_size} bytes)', flush=True)
    print(f'SHA256 {sha256}', flush=True)
    print(f'SHA512 {sha512}', flush=True)


if __name__ == '__main__':
    main()
