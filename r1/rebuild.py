"""Rebuild both R1 variants on Linux, using the public rsdk-r9 KDE disk as the base.

Writes only new regular files under work/. No physical device or destination
argument. The root filesystem metadata and CLI password salts are build-specific.
"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess as sp
import tempfile
from contextlib import contextmanager

import boot0
from board import boot_files, cli

if not __debug__:
    raise SystemExit('Do not use Python -O')
BASE = boot0.BASE
OVERLAY = boot0.HERE / 'overlay'
OFFSET = 32 << 20
MENU = 'usr/lib/rsetup/tui/system/system.sh'
Z = 'usr/lib/rsetup/zero3w/'
DTB = 'boot/dtb-6.6.98-sun60iw2/allwinner/sun60i-a733-orangepi-zero3w.dtb'
INITRD = 'boot/uInitrd-6.6.98-sun60iw2'
KDE = 'cf36f0c70589c42063cbe1f274cd556f45c9663f58e090573cb7fa55e22bac20'
CLI = '2d310a3d5dc5dbe477f3e8fe071f4de23b5ac1e43587c0133b77810fba0fa329'
RSYNC = '6c9e5a493bfa1aa4ee508d0fa37cc94f36fd051eebcce80922dc70a74911cd55'
CLI_UUID = '224b28d7-0fd5-47a6-99b2-9d283735ace3'
PREFIX = {'kde':'56efc4b01d7670989f09294b95aa5b39a877bdd5a3e8b0c78df71d7a64592273',
          'cli':'61c598795d2c8d9e890fd804d9c3a76f06afb72022b70a41ad945ff97e99d4d1'}
FILES = {
    'boot/uImage':'dc593eb32c485864c65a66280a967c55218c577759bf54a5a7b01142ef872246',
    'boot/boot.scr':'c4010404a7bd83d9fdeddd9a250d3543ac01b83c8a5570c7ce7b9e6ea7acd103',
    DTB:'db35a86a6659d198ff4c272f2f47b5ea936124a3b703f8db5ab8170eec9f4d26',
    INITRD:'d3519b48696a6d441237d52e0758bddeaa54915b20a80a2624120bdf110b97e2',
    MENU:'819c35a54d2bc4cc90a2b9cd0655952d211235578c59cea3ce210893bd546d93',
    Z+'rsync-arm64.deb':RSYNC,
}


def sha(path):
    assert path.is_file() and not path.is_symlink(), path
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def run(*args):
    sp.run(args, check=True)


def capture(*args):
    return sp.check_output(args, text=True).strip()


def store(root, name, data):
    p = root / name
    assert root.is_mount() and p.resolve() == p and p.is_relative_to(root)
    assert not os.path.lexists(p) or (p.is_file() and p.stat().st_nlink == 1)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    p.chmod(0o644)
    assert p.read_bytes() == data


def install(root, edition, rsync):
    source = OVERLAY / edition
    menu = root / MENU
    assert sha(menu) == '205745642780417a13b5ad4c01e0f30f92b6841c593613d4fc72ae092f491bba'
    before = b'__system_bootloader_menu() {\n    menu_init\n'
    assert menu.read_bytes().count(before) == 1
    store(root, MENU, menu.read_bytes().replace(before, (OVERLAY/'menu.inc').read_bytes()))
    store(root, 'etc/zero3w-release', (source/'zero3w-release').read_bytes())
    store(root, Z+'install.py', (source/'install.py').read_bytes())
    store(root, Z+'rsync-arm64.deb', rsync)
    if edition == 'cli':
        store(root, Z+'boot-manifest.json', (source/'boot-manifest.json').read_bytes())


def verify(root, edition):
    for name, expected in FILES.items():
        assert sha(root/name) == expected, (name, sha(root/name))
    assert (root/'etc/machine-id').read_bytes() == b''
    assert not list((root/'etc/NetworkManager/system-connections').glob('*'))
    assert not list((root/'etc/ssh').glob('ssh_host_*'))
    assert (root/'etc/hostname').read_text().strip() == 'zero3w-'+edition
    assert (root/'etc/systemd/system/multi-user.target.wants/ssh.service').is_symlink() == (edition=='cli')
    assert (root/'usr/bin/plasmashell').is_file() == (edition=='kde')
    assert (root/Z/'install.py').read_bytes() == (OVERLAY/edition/'install.py').read_bytes()
    if edition == 'cli':
        assert (root/Z/'boot-manifest.json').read_bytes() == (OVERLAY/edition/'boot-manifest.json').read_bytes()
    assert (root/'etc/zero3w-release').read_bytes() == (OVERLAY/edition/'zero3w-release').read_bytes()
    print('PASS', edition, 'kernel, DTB, initramfs, menu, installer, account settings and release identity', flush=True)


@contextmanager
def loop(path, offset, length, readonly):
    assert path.resolve() == path and path.is_file()
    assert path.stat().st_size >= offset + length and not capture('losetup','-j',path)
    flags = ['--read-only'] if readonly else []
    dev = capture('losetup','--find','--show',*flags,'--offset',str(offset),'--sizelimit',str(length),path)
    assert re.fullmatch(r'/dev/loop\d+', dev)
    try:
        assert capture('losetup','-n','-O','BACK-FILE',dev) == str(path)
        assert capture('blockdev','--getro',dev) == str(int(readonly))
        assert int(capture('blockdev','--getsize64',dev)) == length
        yield dev
    finally:
        run('losetup','--detach',dev)


@contextmanager
def mount(dev, root, readonly):
    root.mkdir(exist_ok=True)
    assert root.resolve() == root and not root.is_mount() and not any(root.iterdir())
    opts = ('ro,noload' if readonly else 'rw') + ',nodev,nosuid,noexec,noatime'
    run('mount','-i','-t','ext4','-o',opts,dev,root)
    try:
        assert root.is_mount() and root.stat().st_dev == os.stat(dev).st_rdev
        assert bool(os.statvfs(root).f_flag & os.ST_RDONLY) == readonly
        yield root
        if not readonly:
            run('sync','-f',root)
    finally:
        run('umount',root)


def build_kde(stock, work, install_overlay):
    kde = work/'KDE-rebuilt.img'
    boot = boot0.rebuild(stock, work)
    h = hashlib.sha256()
    with stock.open('rb') as src, kde.open('xb') as dst:
        prefix = bytearray(src.read(OFFSET))
        h.update(prefix)
        prefix[boot0.OFFSET:boot0.OFFSET+boot0.LENGTH] = boot
        assert boot0.digest(prefix) == PREFIX['kde']
        dst.write(prefix)
        while b := src.read(8<<20):
            h.update(b)
            dst.write(b)
    assert h.hexdigest() == KDE and kde.stat().st_size == 7<<30
    print('PASS verified public KDE base, R1 boot area', flush=True)
    with loop(kde, OFFSET, (7<<30)-OFFSET, False) as dev:
        with mount(dev, work/'target', False) as t:
            kernel = t/'boot/uImage.pre-dp-pll1'
            assert sha(kernel) == FILES['boot/uImage']
            store(t, 'boot/uImage', kernel.read_bytes())
            store(t, DTB, boot_files.sd_dtb((t/DTB).read_bytes()))
            store(t, INITRD, boot_files.initrd((t/INITRD).read_bytes()))
            env = t/'boot/orangepiEnv.txt'
            assert sha(env) == '3379c20e13ba5ac73ed14cc08a24923448aa64d44e860cf069d03a7d0abb7b8a'
            store(t, 'boot/orangepiEnv.txt', env.read_bytes().replace(b'verbosity=5',b'verbosity=7')
                  .replace(b'console=both',b'console=serial'))
            install_overlay(t, 'kde')
            verify(t, 'kde')
        run('e2fsck','-fn',dev)
    return kde


def build_cli(archive, kde, work, install_overlay):
    assert sha(archive) == CLI and cli.QEMU.is_file()
    rootfs = work/'upstream.img'
    with rootfs.open('xb') as f:
        sp.run(['xz','-dc','--',archive],check=True,stdout=f)
    assert rootfs.stat().st_size == 4246406144
    assert sha(rootfs) == '27b7cd368df0ae5cfb1ea37e86528e9ebc314e5329bc53999e22f814fc0d2cc5'
    out, size = work/'CLI-rebuilt.img', 4<<30
    with kde.open('rb') as src, out.open('xb') as dst:
        prefix = bytearray(src.read(OFFSET))
        struct.pack_into('<I',prefix,440,0x7330c105)
        struct.pack_into('<I',prefix,458,(size-OFFSET)//512)
        cyl, rem = divmod((size//512)-1,255*63)
        head, sector = divmod(rem,63)
        prefix[451:454] = bytes([head,(sector+1)|((cyl>>2)&192),cyl&255])
        assert boot0.digest(prefix) == PREFIX['cli']
        dst.write(prefix)
        dst.truncate(size)
    print('PASS verified CLI input and boot area', flush=True)
    with (loop(rootfs,679936*512,7613793*512,True) as source,
          loop(kde,OFFSET,(7<<30)-OFFSET,True) as board,
          loop(out,OFFSET,size-OFFSET,False) as target):
        run('mkfs.ext4','-q','-F','-b','4096','-m','1','-U',CLI_UUID,'-L','zero3w-cli',
            '-E','nodiscard,lazy_itable_init=0,lazy_journal_init=0',
            '-O','^64bit,^metadata_csum,^metadata_csum_seed,^orphan_file,^uninit_bg',target)
        with (mount(source,work/'radxa',True) as r, mount(board,work/'kde',True) as k,
              mount(target,work/'target',False) as t):
            cli.populate(t,r)
            cli.configure(t,r,k,CLI_UUID,install_overlay)
            verify(t,'cli')
        run('tune2fs','-M','/',target)
        run('e2fsck','-fn',target)
    rootfs.unlink()
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('kde', type=Path, help='uncompressed rsdk-r9 Zero 3W KDE release')
    ap.add_argument('rsync', type=Path, help='Debian arm64 rsync package')
    ap.add_argument('--cli', type=Path, help='also rebuild CLI using the Radxa 512-byte CLI XZ')
    args = ap.parse_args()
    assert os.geteuid()==0 and args.kde.is_file() and not args.kde.is_symlink()
    assert args.kde.stat().st_size==7<<30 and sha(args.rsync)==RSYNC
    if args.cli:
        assert cli.QEMU.is_file() and args.cli.is_file() and not args.cli.is_symlink()
    rsync = args.rsync.read_bytes()
    assert boot0.digest(rsync)==RSYNC
    parent = BASE/'work'
    assert parent.resolve()==parent
    parent.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='r1-build-',dir=parent))
    print('Output', work, flush=True)
    os.umask(0o022)
    os.environ.update(LC_ALL='C',TMPDIR=str(work),PATH='/usr/sbin:/usr/bin:/sbin:/bin')
    os.unshare(os.CLONE_NEWNS|os.CLONE_NEWNET)
    run('mount','--make-rprivate','/')
    def overlay(t, edition):
        install(t, edition, rsync)
    kde = build_kde(args.kde, work, overlay)
    if args.cli:
        build_cli(args.cli,kde,work,overlay)
    print('Completed', work)


if __name__ == '__main__':
    main()
