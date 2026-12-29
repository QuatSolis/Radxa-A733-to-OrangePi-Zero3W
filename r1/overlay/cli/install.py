#!/usr/bin/python3
"""Zero 3W. Interactive rsetup only, in a private mount namespace."""
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess as sp
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass

SECTOR = 512
START = 65536
MIB = 1024**2
GIB = 1024**3
# Board layout is fixed. The image builder supplies the matching data.
MANIFEST = Path(__file__).with_name('boot-manifest.json')
PKG = Path(__file__).with_name('rsync-arm64.deb')
DTB = 'allwinner/sun60i-a733-orangepi-zero3w.dtb'
BOOT = ('boot/boot.scr', 'boot/uImage', 'boot/uInitrd', 'boot/dtb/' + DTB)
CONFIG = ('etc/fstab', 'boot/orangepiEnv.txt')
TITLE = 'Orange Pi Zero 3W  |  TF to eMMC'
SYS = Path('/sys/class/block')
ROOT = Path('/')
BLKRRPART = 0x125f
BLKGETSIZE64 = 0x80081272
BLKFLSBUF = 0x1261


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def cmd(*args):
    p = sp.run(args, stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.PIPE, text=True, errors='replace')
    require(not p.returncode, f'{Path(args[0]).name} failed ({p.returncode})\n' +
            (p.stderr or p.stdout).strip()[-480:])
    return p.stdout.strip()


def read(file):
    return file.read_text().strip()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def parse_manifest(raw):
    doc = json.loads(raw)
    require(doc['schema']==1 and doc['board']=='orangepi-zero3w', 'Unsupported boot manifest.')
    def digest(value):
        require(isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}',value), 'Invalid SHA-256.')
        return value
    stages = []
    # No target offset or unbounded write size may be supplied by a manifest.
    for key, lba, end in (('boot0',16,2064),('package',32800,START)):
        d = doc[key]
        n = d['size']
        require(d['lba']==lba and type(n) is int and 512 <= n <= (end-lba)*SECTOR
                and n % SECTOR == 0, 'Wrong A733 boot layout.')
        hashes = [digest(d['sha256'])]
        if key=='boot0':
            hashes.extend(digest(x) for x in d.get('compatible', []))
        require(len(hashes)==len(set(hashes)), 'Duplicate boot entry.')
        stages.append((lba,n,tuple(hashes)))
    files = tuple(digest(doc['files'][name]) for name in (BOOT[0], BOOT[3]))
    return tuple(stages), files, digest(doc['rsync'])


MANIFEST_DATA = MANIFEST.read_bytes()
STAGES, BOOT_FILES, PKGHASH = parse_manifest(MANIFEST_DATA)


def check_manifest(path):
    s = path.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_uid == 0 and s.st_nlink == 1 and not s.st_mode & 0o022
            and path.read_bytes()==MANIFEST_DATA, 'Missing, inconsistent or unsafe boot manifest.')


def filehash(path):
    with path.open('rb') as fp:
        return hashlib.file_digest(fp, 'sha256').hexdigest()


def device(name):
    return Path('/dev') / name


def verified_node(name):
    node = device(name)
    s = node.lstat()
    require(stat.S_ISBLK(s.st_mode) and
            f'{os.major(s.st_rdev)}:{os.minor(s.st_rdev)}' == read(SYS/name/'dev'),
            f'Unexpected device node {node}')
    return s.st_rdev


def block_uuid(path):
    return str(uuid.UUID(cmd('blkid', '-p', '-s', 'UUID', '-o', 'value', path)))


def checked_file(base, name):
    p = (base/name).resolve(strict=True)
    require(p.is_relative_to(base) and p.stat().st_dev == base.stat().st_dev and p.is_file(),
            f'Not a local system file: {name}')
    return p


def configs(base, old, new):
    """Only the source root UUID is changed. Refuse ambiguous or split roots."""
    fstab, env = (checked_file(base, n) for n in CONFIG)
    require(fstab == base/CONFIG[0] and env == base/CONFIG[1] and
            fstab.stat().st_nlink == env.stat().st_nlink == 1, 'Unexpected config links')
    f, e = fstab.read_text(), env.read_text()
    mounts = [s.partition('#')[0].split() for s in f.splitlines() if s.partition('#')[0].strip()]
    require(len(mounts) == 1 and mounts[0][:3] == ['UUID='+old, '/', 'ext4'],
            'Expected one TF root in /etc/fstab. Check custom mounts.')
    require(re.findall(r'^rootdev=(.*)$', e, re.M) == ['UUID='+old] and
            re.findall(r'^fdtfile=(.*)$', e, re.M) == [DTB] and
            re.findall(r'^rootfstype=(.*)$', e, re.M) == ['ext4'],
            'Unexpected orangepiEnv.txt root, filesystem or board.')
    return (re.sub(r'(?m)^([ \t]*)UUID='+re.escape(old)+r'(?=\s+/[ \t])',
                   lambda m: m[1]+'UUID='+new, f, count=1),
            e.replace('rootdev=UUID='+old, 'rootdev=UUID='+new))


def load_stages(node):
    data = []
    with node.open('rb', buffering=0) as f:
        for lba, size, expected in STAGES:
            b = os.pread(f.fileno(), size, lba*SECTOR)
            require(len(b) == size and sha(b) in expected, f'Wrong boot image at LBA {lba}.')
            data.append(b)
    return data


def unused(target):
    """Reject mounts, swap and holders."""
    disks = [target] + [p.name for p in (SYS/target).glob(target+'p*') if (p/'partition').exists()]
    ids = {verified_node(n) for n in disks}
    for n in disks:
        require(not list((SYS/n/'holders').iterdir()), f'/dev/{n} is in use.')
    for line in Path('/proc/self/mountinfo').read_text().splitlines():
        num = os.makedev(*map(int, line.split()[2].split(':')))
        require(num not in ids, 'eMMC is mounted. Unmount every eMMC volume and retry.')
    for line in Path('/proc/swaps').read_text().splitlines()[1:]:
        entry = Path(line.split()[0])
        if entry.exists():
            st = entry.stat()
            require(st.st_rdev not in ids and st.st_dev not in ids, 'eMMC is in use as swap.')
    # O_EXCL also catches kernel claims / mounts in other namespaces.
    with contextlib.closing(os.fdopen(os.open(device(target), os.O_RDONLY | os.O_EXCL), 'rb')):
        pass


@dataclass(frozen=True)
class Plan:
    source: str
    target: str
    root_uuid: str
    sectors: int
    cid: str
    tcid: str
    source_id: int
    target_id: int
    boot_hashes: tuple
    target_layout: str
    stage_hashes: tuple


def detect():
    require(os.geteuid() == 0, 'Run sudo rsetup.')
    for tool in ('whiptail', 'blkid', 'mount', 'umount', 'mkfs.ext4', 'e2fsck', 'dpkg-deb', 'lsblk'):
        require(shutil.which(tool), f'Missing command: {tool}')
    require(b'arm,sun60iw2p1' in Path('/proc/device-tree/compatible').read_bytes().split(b'\0'),
            'Unsupported board family.')
    root = ROOT.stat().st_dev
    rp = Path(f'/sys/dev/block/{os.major(root)}:{os.minor(root)}').resolve(strict=True)
    src, part = rp.parent.name, rp.name
    require(re.fullmatch(r'mmcblk\d+', src) and part == src+'p1' and
            read(SYS/src/'device/type') == 'SD' and '4020000.sdmmc' in rp.parts and
            int(read(rp/'start')) == START and verified_node(part) == root,
            'Boot from TF first. The root must be the TF ext4 partition.')
    require(cmd('blkid', '-p', '-s', 'TYPE', '-o', 'value', device(part)) == 'ext4',
            'Only the original ext4 TF layout is supported.')
    candidates = [p.name for p in SYS.glob('mmcblk*') if re.fullmatch(r'mmcblk\d+', p.name)
                  and (p/'device/type').is_file() and read(p/'device/type') == 'MMC']
    require(len(candidates) == 1, 'Exactly one onboard eMMC must be detected. Check the board.')
    dst = candidates[0]
    d = SYS/dst
    require(dst != src and '4022000.sdmmc' in d.resolve().parts and read(d/'removable') == '0'
            and read(d/'ro') == '0', 'Expected a separate writable onboard eMMC.')
    for n in (src, dst):
        require(read(SYS/n/'queue/logical_block_size') == '512', '512-byte sectors required.')
    require(verified_node(src) != verified_node(dst), 'Refusing to overwrite source.')
    unused(dst)
    sectors = int(read(d/'size'))
    usage = shutil.disk_usage('/')
    capacity = (sectors-START)*SECTOR
    require(0 < sectors < 2**32 and capacity > usage.used + max(768*MIB, usage.used//10),
            'Insufficient eMMC capacity for used TF space plus filesystem overhead.')
    require(all(not os.path.ismount('/'+n) for n in ('boot','usr','home','var','etc','opt','root')),
            'Split system mounts are unsupported.')
    for f in ('/uboot.env','/boot/uboot.env'):
        require(not os.path.lexists(f), 'Custom U-Boot environment detected.')
    old = block_uuid(device(part))
    configs(ROOT, old, old)
    check_manifest(MANIFEST)
    stages = tuple(map(sha, load_stages(device(src))))
    hashes = tuple(filehash(checked_file(ROOT, n)) for n in BOOT)
    require((hashes[0], hashes[3]) == BOOT_FILES, 'Boot script or DTB differs from the image manifest.')
    layout = cmd('lsblk','-nrbo','NAME,START,SIZE,TYPE',device(dst))
    return Plan(src, dst, old, sectors, read(SYS/src/'device/cid'), read(d/'device/cid'),
                verified_node(src), verified_node(dst), hashes, layout, stages)


@contextlib.contextmanager
def copy_tool():
    require(not PKG.is_symlink() and filehash(PKG) == PKGHASH, 'Offline rsync package integrity error.')
    with tempfile.TemporaryDirectory(prefix='zero3w-rsync-', dir='/var/tmp') as d:
        cmd('dpkg-deb', '-x', PKG, d)
        binary = Path(d)/'usr/bin/rsync'
        require('rsync  version' in cmd(binary, '--version'), 'Cannot run offline rsync.')
        yield binary


def write_at(fd, offset, data):
    require(os.pwrite(fd, data, offset) == len(data), 'Short eMMC write.')


def mbr(sectors, signature):
    require(START+2048 < sectors < 2**32 and len(signature)==4, 'Bad DOS partition geometry.')
    # LBA 65536 = CHS 4/20/17 with 255 heads and 63 sectors per track.
    entry = struct.pack('<B3sB3sII',0,bytes([20,17,4]),0x83,b'\xfe\xff\xff',START,sectors-START)
    return bytes(440) + signature + bytes(2) + entry + bytes(48) + b'\x55\xaa'


def partition(plan, table):
    """Write only the eMMC user device. Never touch boot0/1 hardware partitions."""
    fd = os.open(device(plan.target), os.O_RDWR | os.O_EXCL | os.O_NOFOLLOW)
    try:
        require(os.fstat(fd).st_rdev == plan.target_id and
                struct.unpack('Q', fcntl.ioctl(fd, BLKGETSIZE64, bytes(8)))[0] == plan.sectors*SECTOR,
                'eMMC identity changed.')
        # Clear stale GPT, boot signatures and cache. Preserve 6 MiB secure storage.
        for first, length in ((0,34),(plan.sectors-33,33),(2064,1),(24496,4),
                              (24504,1),(24576,1),(32800,1)):
            write_at(fd, first*SECTOR, bytes(length*SECTOR))
        write_at(fd, 0, table)
        os.fsync(fd)
        fcntl.ioctl(fd, BLKRRPART)
    finally:
        os.close(fd)
    name = plan.target+'p1'
    for _ in range(100):
        if device(name).is_block_device() and (SYS/name/'start').exists():
            if (int(read(SYS/name/'start')) == START and
                    int(read(SYS/name/'size')) == plan.sectors-START):
                break
        time.sleep(.1)
    else:
        raise RuntimeError('Kernel did not accept the new eMMC partition table.')
    require((SYS/name).resolve().parent == (SYS/plan.target).resolve(), 'Wrong partition parent.')
    verified_node(name)
    unused(plan.target)
    return device(name)


@contextlib.contextmanager
def mounted(node, directory, mode):
    if mode == 'bind':
        cmd('mount','--bind',node,directory)
    else:
        cmd('mount','-i','-t','ext4','-o',mode+',nodev,nosuid,noexec,noatime',node,directory)
    try:
        if mode == 'bind':
            cmd('mount','-o','remount,bind,ro',directory)
            require(directory.stat().st_dev == node.stat().st_dev, 'Source bind failed.')
        else:
            require(directory.stat().st_dev == node.stat().st_rdev, 'Wrong mounted eMMC volume.')
        yield
    finally:
        cmd('umount',directory)


def sync_tree(binary, src, dst):
    """Keep xattrs, ACLs and hardlinks."""
    require(src.is_mount() and dst.is_mount() and src.stat().st_dev != dst.stat().st_dev,
            'Refusing to copy without distinct active mounts.')
    args = [binary, '-aHAXxS', '--numeric-ids','--delete-delay',
            '--exclude=/dev/*','--exclude=/sys/*','--exclude=/proc/*','--exclude=/run/*',
            '--exclude=/tmp/*','--exclude=/lost+found/*','--exclude=/var/tmp/zero3w-rsync-*/']
    for i, flags in enumerate((['--info=progress2'], ['--checksum'], ['--checksum'])):
        require(dst.is_mount(), 'Target volume disappeared.')
        print(f'\nCopy pass {i+1}. '+('Please wait for the checksum comparison.' if i else ''), flush=True)
        # Limit progress updates on slow serial consoles.
        with sp.Popen([*args,*flags,str(src)+'/',str(dst)+'/'], stdin=sp.DEVNULL,
                      stdout=sp.PIPE, text=True, errors='replace') as process:
            last = 0
            for line in process.stdout:
                if time.monotonic() - last >= 2 and '%' in line:
                    print('\r'+line.strip()[:68].ljust(68), end='', flush=True)
                    last = time.monotonic()
            status = process.wait()
        require(status in (0,24), f'rsync failed ({status}).')
        if i and not status:
            return
    raise RuntimeError('Files kept changing. Close running applications and retry.')


def verify_files(dst, plan, new, expected):
    require(tuple(filehash(checked_file(dst,n)) for n in BOOT) == plan.boot_hashes,
            'Boot file verification failed.')
    require(configs(dst,new,new) == expected, 'Boot configuration or fstab mismatch.')
    check_manifest(dst/'usr/lib/rsetup/zero3w/boot-manifest.json')
    for name in ('usr/lib/systemd/systemd', 'usr/bin/rsetup', 'usr/lib/rsetup/tui/system/system.sh',
                 'usr/lib/rsetup/zero3w/install.py', 'usr/lib/rsetup/zero3w/rsync-arm64.deb'):
        require(filehash(checked_file(dst,name)) == filehash(checked_file(ROOT,name)),
                'System file mismatch: '+name)


def transfer(plan, part, binary, new):
    args = ['mkfs.ext4','-q','-b','4096','-m','1','-U',new,'-L','zero3w-emmc',
            '-O','^64bit,^metadata_csum,^metadata_csum_seed,^orphan_file',
            '-E','nodiscard,lazy_itable_init=0,lazy_journal_init=0']
    # Never force a mounted volume.
    cmd(*args, '-F', part)
    require(block_uuid(part) == new and new != plan.root_uuid, 'New UUID readback failed.')
    temp = Path(tempfile.mkdtemp(prefix='rsetup-emmc-', dir='/run'))
    src, dst = temp/'from', temp/'to'
    src.mkdir()
    dst.mkdir()
    try:
        with mounted(ROOT, src, 'bind'), mounted(part, dst, 'rw'):
            require(shutil.disk_usage(dst).free > shutil.disk_usage(src).used, 'Not enough free space.')
            print('[3/6] Copying the current TF system twice. Keep power connected.', flush=True)
            sync_tree(binary, src, dst)
            print('\n[4/6] Setting the eMMC root UUID and verifying files.', flush=True)
            expected = configs(src, plan.root_uuid, new)
            require(configs(dst,plan.root_uuid,new) == expected, 'Source config changed during copy.')
            for name, data in zip(CONFIG,expected):
                (dst/name).write_text(data)
            verify_files(dst,plan,new,expected)
            cmd('sync','-f',dst)
        print('[5/6] Checking the unmounted filesystem and reading it back.', flush=True)
        cmd('e2fsck','-f','-n',part)
        with mounted(part, dst, 'ro,noload'):
            verify_files(dst,plan,new,expected)
    finally:
        # Only remove empty directories.
        for p in (src,dst,temp):
            with contextlib.suppress(OSError):
                p.rmdir()


def finish(plan, table, stages):
    unused(plan.target)
    require(verified_node(plan.target) == plan.target_id, 'Target changed before writing boot code.')
    fd = os.open(device(plan.target), os.O_RDWR | os.O_EXCL | os.O_NOFOLLOW)
    try:
        require(os.fstat(fd).st_rdev == plan.target_id and os.pread(fd,512,0) == table,
                'Partition table mismatch.')
        # Commit BOOT0 last.
        require(tuple(map(sha, stages)) == plan.stage_hashes, 'Staged boot data changed.')
        require(len(stages)==len(STAGES), 'Boot stage count changed.')
        for (lba,size,expected), data in reversed(list(zip(STAGES,stages))):
            require(len(data)==size and sha(data) in expected, 'Unknown boot data.')
            write_at(fd, lba*SECTOR, data)
            os.fsync(fd)
            fcntl.ioctl(fd, BLKFLSBUF)
            require(os.pread(fd,size,lba*SECTOR) == data, 'Boot block verification failed.')
        require(os.pread(fd,512,0) == table, 'MBR verification failed.')
    finally:
        os.close(fd)


def install(plan, binary):
    stages = load_stages(device(plan.source))
    new = str(uuid.uuid4())
    table = mbr(plan.sectors, os.urandom(4))
    with device(plan.target).open('rb', buffering=0) as disklock:
        # Hold the disk lock through commit.
        fcntl.flock(disklock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(detect() == plan and tuple(map(sha, stages)) == plan.stage_hashes,
                'Source, target or boot files changed. Check both disks again.')
        print('[1/6] Replacing the partition table on /dev/'+plan.target, flush=True)
        part = partition(plan,table)
        print('[2/6] Creating the eMMC ext4 filesystem.', flush=True)
        transfer(plan,part,binary,new)
        print('[6/6] Writing and verifying the Orange Pi boot package and BOOT0.', flush=True)
        require(block_uuid(part) == new, 'Wrong eMMC UUID before boot commit.')
        finish(plan,table,stages)
    return new


def summary(plan):
    srcsize = int(read(SYS/plan.source/'size'))*SECTOR/GIB
    name = read(SYS/plan.target/'device/name')
    count = len(plan.target_layout.splitlines()) - 1
    boot_id = plan.stage_hashes[0][:12]
    return (f'Source TF   /dev/{plan.source}p1   ({srcsize:.1f} GiB card, BOOT0 {boot_id})\n'
            f'Target eMMC /dev/{plan.target}     ({plan.sectors*SECTOR/GIB:.1f} GiB, {name})\n'
            f'Existing target partitions: {count}. TF used: {shutil.disk_usage("/").used/GIB:.1f} GiB.')


def dialog(kind, text):
    args = ['whiptail','--title',TITLE]
    if kind == 'yesno':
        args.extend(['--defaultno','--yes-button','Continue','--no-button','Cancel'])
    p = sp.run([*args,'--'+kind,text,'16','74'],
               stderr=sp.PIPE if kind=='inputbox' else None, text=True)
    if p.returncode != 0:
        return None
    return p.stderr if kind=='inputbox' else True


def confirm(plan):
    if not dialog('yesno', summary(plan)+'\n\n'
                  'ALL existing eMMC data and partitions will be LOST.\n'
                  'Back up first. Close programs and stop any databases.\n'
                  'Do not unplug power, remove TF or close this terminal.\n'
                  'The TF card remains bootable. Continue to confirmation?'):
        return False
    token = 'ERASE '+plan.target
    return dialog('inputbox', summary(plan)+'\n\n'
                  'Last confirmation. This will overwrite the entire eMMC layout.\n'
                  'To install, type exactly:\n\n    '+token+'\n\n'
                  'Cancel or leave empty to keep the eMMC unchanged.') == token


def main():
    os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',LC_ALL='C',LANG='C')
    for k in ('RSYNC_RSH','RSYNC_PROXY','RSYNC_PROTECT_ARGS','RSYNC_OLD_ARGS','MKE2FS_CONFIG'):
        os.environ.pop(k,None)
    require(sys.argv[1:] in (['--check'],['--menu']), 'Use the rsetup menu.')
    check_only = sys.argv[1:] == ['--check']
    if not check_only:
        require(os.isatty(0) and os.isatty(1) and
                os.readlink('/proc/self/ns/mnt') != os.readlink('/proc/1/ns/mnt'),
                'Use the interactive rsetup menu in a private mount namespace.')
    stage = 'Preflight failed. No eMMC changes.'
    try:
        plan = detect()
        with copy_tool() as binary:
            if check_only:
                print(summary(plan))
                print('PASS: boot blocks, TF root, board, eMMC, space and offline rsync. No eMMC writes.')
                return
            if not confirm(plan):
                return
            stage = 'Install not verified. Keep the TF card inserted. Do not boot from eMMC.'
            print('\n'+TITLE, flush=True)
            new = install(plan,binary)
        dialog('msgbox', 'Installation verified on /dev/'+plan.target+'p1\nUUID='+new+
               '\n\nPower off cleanly. After shutdown, disconnect power,\nremove the TF card, then power on again.\n'
               'Check the root source with: findmnt -no SOURCE /')
    except (Exception,KeyboardInterrupt) as e:
        if check_only:
            raise
        reason = str(e) or 'Interrupted'
        print(stage+'\n'+reason, file=sys.stderr, flush=True)
        dialog('msgbox', stage+'\n\n'+reason[:380])


if __name__ == '__main__':
    main()
