"""Minimal userspace changes to the Radxa A733 R9 CLI root only."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys

HERE=Path(__file__).resolve().parent
SYSTEM='etc/systemd/system/'
NAME='zero3w-cli'
MENU='usr/lib/rsetup/tui/system/system.sh'
BOARD=[
    'boot', 'usr/lib/modules/6.6.98-sun60iw2', 'usr/lib/firmware/aic8800d80',
    'opt/linux-headers-current-sun60iw2_1.0.0_arm64.deb', 'usr/bin/hciattach_opi',
    'etc/default/zramswap','etc/modules','etc/locale.conf',
    'etc/NetworkManager/conf.d/20-override-wifi-powersave-disable.conf',
    'etc/NetworkManager/conf.d/80-zero3w-dns.conf',
    'etc/apt/preferences.d/zero3w-bsp',SYSTEM+'sshd-keygen.service.d/zero3w.conf',
    *('usr/local/sbin/zero3w-'+s for s in ('bt','ports')),
    *(SYSTEM+'zero3w-'+s+'.service' for s in ('bt','ports')),
]
QEMU=Path(os.environ.get('QEMU_AARCH64', '/usr/bin/qemu-aarch64-static')).resolve()


def guest(root,args,admin=False):
    """Use an inherited emulator fd. No binfmt registration, host devices or network."""
    assert root.is_mount() and admin == (args==['/usr/sbin/ldconfig','-X'])
    fd=os.open(QEMU,os.O_RDONLY)
    inner="""import os,sys
os.chroot(sys.argv[1])
os.chdir('/')
os.setgroups([])
if sys.argv[2]=='user':
    os.setgid(1000)
    os.setuid(1000)
os.execve(int(sys.argv[3]),['qemu-aarch64-static',*sys.argv[4:]],dict(os.environ))
"""
    try:
        p=sp.run([sys.executable,'-I','-B','-c',inner,root,'admin' if admin else 'user',str(fd),*args],
                 env={'PATH':'/usr/bin:/usr/sbin','LC_ALL':'C','HOME':'/home/radxa'},
                 pass_fds=(fd,),capture_output=True,text=True,timeout=60)
    finally:
        os.close(fd)
    if p.returncode:
        raise RuntimeError((args,p.returncode,p.stdout[:300],p.stderr[:480]))
    return p.stdout.strip()


def configure(t,r,k,uid,install_overlay):
    assert __debug__ and t==t.resolve() and t.is_mount() and t.name=='target'
    assert t.is_relative_to(HERE.parents[1]/'work') and not os.statvfs(t).f_flag & os.ST_RDONLY
    assert all(p.is_mount() and os.statvfs(p).f_flag & os.ST_RDONLY for p in (r,k))
    assert (t/'etc/hostname').read_text().strip()=='radxa-a733'
    assert not (t/'boot').exists() and not (t/'usr/bin/plasmashell').exists()
    assert hashlib.sha256((t/MENU).read_bytes()).hexdigest()=='205745642780417a13b5ad4c01e0f30f92b6841c593613d4fc72ae092f491bba'

    def path(item):
        p=t/item
        assert p.parent.resolve().is_relative_to(t),p
        return p

    def save(item,content,mode=0o644):
        p=path(item)
        assert not p.is_symlink() and (not p.exists() or p.stat().st_nlink==1),p
        p.parent.mkdir(exist_ok=True,parents=True)
        p.write_text(content.rstrip('\n')+'\n' if content else '')
        p.chmod(mode)

    def link(item,goal):
        p=path(item)
        p.parent.mkdir(parents=True,exist_ok=True)
        if p.is_symlink():
            p.unlink()
        p.symlink_to(goal)

    def park(item):
        p=path(item)
        if p.is_symlink() or p.exists():
            backup=path('opt/zero3w/r9-original/'+item)
            backup.parent.mkdir(parents=True,exist_ok=True)
            assert not os.path.lexists(backup)
            p.rename(backup)

    for item in BOARD:
        p=path(item)
        assert (k/item).exists() and not p.is_symlink()
        p.parent.mkdir(parents=True,exist_ok=True)
        if p.exists():
            assert p.is_file()
        sp.run(['cp','-a','--',k/item,p],check=True)

    old='7681fb76-3f14-4760-b247-046337855fa9'
    env=(k/'boot/orangepiEnv.txt').read_text()
    assert env.count(old)==1 and 'console=serial' in env
    save('boot/orangepiEnv.txt',env.replace(old,uid))
    save('etc/fstab',f'UUID={uid} / ext4 defaults,noatime,errors=remount-ro,x-systemd.growfs 0 1')
    save('etc/hostname',NAME)
    save('etc/hosts',(r/'etc/hosts').read_text().replace('radxa-a733',NAME))
    save('etc/machine-id','',0o444)


    for item in ['etc/kernel/cmdline','etc/ld.so.conf.d/00_xserver-xorg-img-bxm.conf',
                 'etc/X11/xorg.conf.d/20-modesetting.conf','etc/environment',
                 'etc/apt/sources.list.d/70-radxa.list','etc/apt/sources.list.d/80-radxa-a733.list',
                 'etc/apt/sources.list.d/local-apt-repository.sources','etc/apt/preferences.d/local-apt-repository']:
        park(item)
    for d in ['postinst.d','postrm.d']:
        for f in ['yz-update-overlays','yz-uncompress-kernel','zz-u-boot-menu']:
            park(f'etc/kernel/{d}/{f}')
    for item in sorted((t/'usr/local/lib').iterdir()):
        if item.name.startswith('lib') or item.name in ['dri','pkgconfig']:
            park(str(item.relative_to(t)))
    save('etc/environment','')
    for name in ('60-kwin-gles.conf','99-vulkan_for_qt.conf'):
        if (t/'usr/lib/environment.d'/name).is_file():
            link('etc/environment.d/'+name,'/dev/null')

    # rsetup's interactive menu is independent of the board-specific provisioning unit.
    masked={'rsetup.service','radxa-otgutils.target','hdmi-toggle-once.service',
            'a733-kmscon-hotplug.path','a733-kmscon-hotplug.service'}
    for unit in sorted(masked|{'ssh.socket','smbd.service','nmbd.service',
                               'NetworkManager-wait-online.service','local-apt-repository.path'}):
        for p in (t/SYSTEM).glob('*.wants/'+unit):
            assert p.is_symlink()
            p.unlink()
        if unit in masked:
            link(SYSTEM+unit,'/dev/null')
    for n in ['60-hdmi-hotplug.rules','80-a733-kmscon-hotplug.rules']:
        link('etc/udev/rules.d/'+n,'/dev/null')
    for alias in ['nmb','smb']:
        p=path(SYSTEM+alias+'.service')
        if p.is_symlink():
            p.unlink()
    for lvl in '2345':
        for name in ['smbd','nmbd']:
            p=path('etc/rc'+lvl+'.d/S01'+name)
            if p.is_symlink(): p.rename(p.with_name('K01'+name))
    link(SYSTEM+'default.target','/usr/lib/systemd/system/multi-user.target')
    link(SYSTEM+'multi-user.target.wants/ssh.service','/usr/lib/systemd/system/ssh.service')
    link(SYSTEM+'sshd.service','/usr/lib/systemd/system/ssh.service')
    link(SYSTEM+'ssh.service.wants/sshd-keygen.service','/usr/lib/systemd/system/sshd-keygen.service')
    save('etc/ssh/sshd_config.d/10-zero3w-login.conf',
         'PasswordAuthentication yes\nPermitRootLogin yes\nPermitEmptyPasswords no')
    link(SYSTEM+'getty.target.wants/serial-getty@ttyS0.service','/usr/lib/systemd/system/serial-getty@.service')
    link(SYSTEM+'getty.target.wants/getty@tty1.service','/usr/lib/systemd/system/getty@.service')
    # Use the stock getty without Radxa's display-manager dependency.
    link(SYSTEM+'getty@tty1.service.d/30-a733-console-fallback.conf','/dev/null')
    for name in ['zero3w-ports.service','zero3w-bt.service']:
        link(SYSTEM+'multi-user.target.wants/'+name,'../'+name)

    # R1 factory defaults. Change both passwords before going online. Host keys are generated on the board.
    def initial(value):
        result=sp.check_output(['openssl','passwd','-6','-stdin'],input=value+b'\n').decode().strip()
        assert result.startswith('$6$')
        return result
    hp=initial(b'radxa')
    groups={'adm','dialout','sudo','audio','video','plugdev','render','gpio','i2c','spidev','pwm','netdev','users','bluetooth'}
    for name,line in [('passwd','radxa:x:1000:1000:Zero 3W:/home/radxa:/bin/bash'),
                      ('shadow','radxa:'+hp+':20000:0:99999:7:::'),
                      ('group','radxa:x:1000:'),('gshadow','radxa:!::')]:
        p=path('etc/'+name)
        items=p.read_text().splitlines()
        assert not p.is_symlink() and not any(l.startswith('radxa:') for l in items)
        if name in ('passwd','group'):
            assert not any(l.split(':')[2]=='1000' for l in items)
        if name=='shadow':
            index,=[j for j,row in enumerate(items) if row.startswith('root:')]
            cols=items[index].split(':')
            assert cols[1]=='*'
            cols[1:3]=[initial(b'1234'),'20000']
            items[index]=':'.join(cols)
        if name in ('group','gshadow'):
            for i,entry in enumerate(items):
                cols=entry.split(':')
                if cols[0] in groups:
                    cols[-1]=','.join(filter(None,(cols[-1],'radxa')))
                    items[i]=':'.join(cols)
        p.write_text('\n'.join(items+[line])+'\n')
    home=path('home/radxa')
    shutil.copytree(t/'etc/skel',home,symlinks=True)
    home.chmod(0o750)
    for file in [home,*home.rglob('*')]:
        os.chown(file,1000,1000,follow_symlinks=False)
    for entry in ('subuid','subgid'):
        assert not path('etc/'+entry).read_text().strip()
        save('etc/'+entry,'radxa:100000:65536')

    install_overlay(t, 'cli')
    save('usr/local/bin/zero3w-check',"""#!/bin/sh
cat /etc/zero3w-release
uname -a
findmnt -no SOURCE,UUID,FSTYPE /
lsblk -o NAME,SIZE,TYPE,MOUNTPOINTS
free -h
swapon --show
systemctl is-active NetworkManager zero3w-ports zero3w-bt
systemctl --failed --no-pager
nmcli device status
lsusb -t
""",0o755)
    guest(t,['/usr/sbin/ldconfig','-X'],admin=True)
    print('PASS Orange Pi board files, serial console, local login, Wi-Fi, BT, zram, R1 CLI menu, arm64 ldconfig',flush=True)


def populate(dest,src):
    # Avoid writing pre-generated identifiers or host private keys, even transiently.
    excludes=['boot','etc/ssh/ssh_host_*','etc/ssl/private/ssl-cert-snakeoil.key',
              'etc/ssl/certs/ssl-cert-snakeoil.pem','var/lib/systemd/random-seed',
              'var/lib/NetworkManager/secret_key','etc/NetworkManager/system-connections/*',
              'root/.ssh','root/.bash_history','var/log/journal/*','etc/machine-id','var/lib/dbus/machine-id']
    args=['tar','--acls','--xattrs','--xattrs-include=*','--numeric-owner']
    with sp.Popen([*args,'-C',src,*['--exclude=./'+x for x in excludes],'-cpf','-','.'],stdout=sp.PIPE) as arc:
        try:
            sp.run([*args,'-C',dest,'-xpf','-'],stdin=arc.stdout,check=True)
        finally:
            arc.stdout.close()
        assert arc.wait()==0
    assert (dest/'var/lib/dpkg/status').read_bytes()==(src/'var/lib/dpkg/status').read_bytes()
    print('PASS Radxa R9 CLI root transfer and original dpkg database',flush=True)
