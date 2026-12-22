"""Configure only the new, mounted Orange Pi TF root. Both parent images stay read-only."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

dest, r9, opi = map(Path, sys.argv[1:4])
uuid = sys.argv[4]
base = Path(__file__).resolve().parent
assert dest == base / 'work/dst' and dest.is_mount() and r9.is_mount() and opi.is_mount()
assert (dest/'boot/boot.scr').read_bytes() == (opi/'boot/boot.scr').read_bytes()
assert (dest/'usr/bin/plasmashell').is_file()
assert (dest/'etc/hostname').read_text().strip() in ('radxa-a733','zero3w-kde')
os.chdir(dest)


def path(s):
    p = dest / s
    assert p.parent.resolve().is_relative_to(dest) and not p.is_symlink(), p
    return p


def save(s, content, mode=0o644):
    p = path(s)
    p.parent.mkdir(exist_ok=True, parents=True)
    p.write_text(content.rstrip('\n') + '\n')
    p.chmod(mode)


def link(s, target):
    p = dest / s
    assert p.parent.resolve().is_relative_to(dest)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.is_symlink():
        p.unlink()
    p.symlink_to(target)


def park(s):
    # Keep the displaced graphics stack and board settings inside the image.
    p = dest / s
    b = dest / 'opt/zero3w/r9-original' / s
    assert p.parent.resolve().is_relative_to(dest) and b.parent.resolve().is_relative_to(dest)
    if (p.is_symlink() or p.exists()) and not (b.exists() or b.is_symlink()):
        b.parent.mkdir(parents=True, exist_ok=True)
        p.rename(b)


# Use the vendor's TF boot script, DTB and initramfs. Keep the UART active.
env = (opi/'boot/orangepiEnv.txt').read_text()
assert env.count('588bfb33-781b-4f5b-ac81-10dc269cda3b') == 1
save('boot/orangepiEnv.txt', env.replace('588bfb33-781b-4f5b-ac81-10dc269cda3b',uuid)
     .replace('verbosity=1','verbosity=5') + 'console=both\n')
save('etc/fstab', f'UUID={uuid} / ext4 defaults,noatime,errors=remount-ro,x-systemd.growfs 0 1')
save('etc/hostname','zero3w-kde')
save('etc/hosts',(r9/'etc/hosts').read_text().replace('radxa-a733','zero3w-kde'))
save('etc/locale.conf','LANG=C.UTF-8')
# A zero-length machine-id is assigned on boot, without first-boot preset resets.
path('etc/machine-id').write_bytes(b'')
path('etc/machine-id').chmod(0o444)
for name in ['rsetup.service','radxa-otgutils.target','ssh.service','ssh.socket',
             'smbd.service','nmbd.service','hdmi-toggle-once.service',
             'a733-kmscon-hotplug.path','NetworkManager-wait-online.service']:
    for unit in Path('etc/systemd/system').glob('*.wants/'+name):
        if unit.is_symlink():
            unit.unlink()
    if name in ('rsetup.service','radxa-otgutils.target','hdmi-toggle-once.service','a733-kmscon-hotplug.path'):
        link('etc/systemd/system/'+name, '/dev/null')
link('etc/udev/rules.d/60-hdmi-hotplug.rules','/dev/null')
for alias,real in [('sshd','ssh'),('smb','smbd'),('nmb','nmbd')]:
    p=Path('etc/systemd/system/'+alias+'.service')
    if p.is_symlink() and os.readlink(p).endswith('/'+real+'.service'):
        p.unlink()
for level in '2345':
    for service in ('ssh','smbd','nmbd'):
        p=Path('etc/rc'+level+'.d/S01'+service)
        if p.is_symlink():
            p.rename(p.with_name('K01'+service))
link('etc/systemd/system/getty.target.wants/serial-getty@ttyS0.service',
     '/usr/lib/systemd/system/serial-getty@.service')
# If SSH is enabled manually later, the image must generate fresh keys.
save('etc/systemd/system/sshd-keygen.service.d/zero3w.conf', '''[Unit]
ConditionFirstBoot=
ConditionPathExists=!/etc/ssh/ssh_host_ed25519_key''')
for pkg in ('70-radxa.list','80-radxa-a733.list','local-apt-repository.sources'):
    park('etc/apt/sources.list.d/'+pkg)
for folder in ('postinst.d','postrm.d'):
    for hook in ('yz-update-overlays','yz-uncompress-kernel','zz-u-boot-menu'):
        park('etc/kernel/'+folder+'/'+hook)
save('etc/apt/preferences.d/zero3w-bsp', '''Package: linux-image-radxa-* linux-headers-radxa-* linux-image-*-aw2511 linux-headers-*-aw2511 u-boot-radxa-* xserver-xorg-img-bxm img-bxm-dkms radxa-overlays-dkms
Pin: version *
Pin-Priority: -1''')

# Public local credentials follow Radxa's A733 R9 quick start. SSH stays disabled.
password = 'radxa'
hashpw = subprocess.check_output(['openssl','passwd','-6','-stdin'], input=(password+'\n').encode()).decode().strip()
assert hashpw.startswith('$6$')
groups = {'adm','dialout','sudo','audio','video','plugdev','render','gpio','i2c','spidev','pwm','netdev','users','bluetooth'}
for file, entry in [('passwd','radxa:x:1000:1000:Zero 3W:/home/radxa:/bin/bash'),
                    ('shadow','radxa:'+hashpw+':20000:0:99999:7:::'),
                    ('group','radxa:x:1000:'),('gshadow','radxa:!::')]:
    lines = (r9/'etc'/file).read_text().splitlines()
    assert not any(line.startswith('radxa:') for line in lines)
    if file in ('group','passwd'):
        assert all(line.split(':')[2]!='1000' for line in lines)
    if file in ('group','gshadow'):
        for i,line in enumerate(lines):
            fields = line.split(':')
            if fields[0] in groups:
                fields[-1] = ','.join(filter(None, [fields[-1],'radxa']))
                lines[i] = ':'.join(fields)
    path('etc/'+file).write_text('\n'.join(lines+[entry])+'\n')
home = path('home/radxa')
if not home.exists():
    shutil.copytree('etc/skel',home,symlinks=True)
    home.chmod(0o750)
save('home/radxa/.config/baloofilerc','[Basic Settings]\nIndexing-Enabled=false')
for item in [home,*home.rglob('*')]:
    os.chown(item,1000,1000,follow_symlinks=False)
for entry in ['subuid','subgid']:
    if (r9/'etc'/entry).exists() and not (r9/'etc'/entry).read_text().strip():
        save('etc/'+entry,'radxa:100000:65536')

# Board-specific initialization as in the orangepizero3w vendor case.
save('etc/modules','aic8800_fdrv\naic8800_btlpm\nhci_uart')
save('etc/NetworkManager/conf.d/20-override-wifi-powersave-disable.conf',
     (opi/'etc/NetworkManager/conf.d/20-override-wifi-powersave-disable.conf').read_text())
save('etc/NetworkManager/conf.d/80-zero3w-dns.conf','[main]\ndns=default\nrc-manager=file')
save('etc/default/zramswap','ALGO=zstd\nPERCENT=100\nPRIORITY=100')
save('usr/local/sbin/zero3w-ports', '''#!/bin/sh
g=/sys/class/gpio/gpio101
role=/sys/devices/platform/soc@3000000/10.usbc0/otg_role
if [ ! -d "$g" ] && [ -w /sys/class/gpio/export ]; then
    echo 101 > /sys/class/gpio/export || true
fi
if [ -w "$g/direction" ]; then
    echo out > "$g/direction" && echo 1 > "$g/value"
fi
if [ -w "$role" ]; then echo usb_host > "$role"; fi
''',0o755)
save('usr/local/sbin/zero3w-bt', '''#!/bin/sh
set -eu
for n in $(seq 1 25); do
    if [ -w /proc/bluetooth/sleep/btwrite ] && [ -c /dev/ttyS1 ]; then
        echo 1 > /proc/bluetooth/sleep/btwrite
        exec /usr/bin/hciattach_opi -n -s 1500000 /dev/ttyS1 aic
    fi
    sleep 1
done
echo "Zero 3W Bluetooth UART or wake interface unavailable" >&2
exit 1
''',0o755)
for name, unit in [('zero3w-ports','''[Unit]
Description=Orange Pi Zero 3W port initialization
After=systemd-modules-load.service systemd-udev-trigger.service
Before=zero3w-bt.service

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/zero3w-ports
RemainAfterExit=yes'''),('zero3w-bt','''[Unit]
Description=Orange Pi Zero 3W AIC Bluetooth UART
After=systemd-modules-load.service zero3w-ports.service
StartLimitIntervalSec=180
StartLimitBurst=3

[Service]
Type=simple
ExecStart=/usr/local/sbin/zero3w-bt
Restart=on-failure
RestartSec=10s''')]:
    save('etc/systemd/system/'+name+'.service',unit+'\n\n[Install]\nWantedBy=multi-user.target')
    link('etc/systemd/system/multi-user.target.wants/'+name+'.service','../'+name+'.service')

# Use Debian Xorg and software rendering for first boot, without requiring pvrsrvkm.
for name in ('usr/bin/Xorg','usr/lib/xorg/modules/drivers/modesetting_drv.so',
             'usr/lib/xorg/modules/libglamoregl.so','usr/bin/sddm-greeter-qt6'):
    park(name)
    shutil.copy2(r9/(name+'.bak'),path(name))
    os.chown(name,0,0)
for item in list(Path('usr/local/lib').iterdir()):
    if item.name.startswith('lib') or item.name in ('dri','pkgconfig'):
        park(str(item))
for name in ('etc/ld.so.conf.d/00_xserver-xorg-img-bxm.conf','etc/X11/xorg.conf.d/20-modesetting.conf',
             'etc/environment','etc/xdg/autostart/radxa-map-tp.desktop','etc/xdg/autostart/radxa-tp-mon.desktop'):
    park(name)
for entry in ('60-kwin-gles.conf','99-vulkan_for_qt.conf'):
    link('etc/environment.d/'+entry,'/dev/null')
save('etc/X11/xorg.conf.d/20-modesetting.conf','''Section "Device"
    Identifier "Zero3W"
    Driver "modesetting"
    Option "kmsdev" "/dev/dri/card0"
    Option "AccelMethod" "none"
EndSection''')
save('etc/sddm.conf.d/90-zero3w.conf','''[General]
DisplayServer=x11
[X11]
DisplayCommand=/usr/share/sddm/scripts/Xsetup
[Theme]
Current=breeze''')
render = ['QT_QUICK_BACKEND=software','LIBGL_ALWAYS_SOFTWARE=1','QSG_RHI_BACKEND=opengl','LP_NUM_THREADS=2']
save('etc/environment','\n'.join(render))
save('etc/systemd/system/sddm.service.d/90-zero3w.conf','[Service]\n' + '\n'.join('Environment='+x for x in render))
save('usr/local/bin/zero3w-check','''#!/bin/sh
uname -a
printf 'Device tree: '; tr -d '\\000' < /proc/device-tree/model; echo
findmnt -no SOURCE,FSTYPE /
lsblk -o NAME,SIZE,TYPE,TRAN,MOUNTPOINTS
free -h
swapon --show
systemctl is-active sddm NetworkManager zero3w-ports zero3w-bt
systemctl --failed --no-pager
nmcli device status
lsusb -t
for i in /sys/class/drm/card*-*/status; do
    if [ -f "$i" ]; then echo "$i: $(cat "$i")"; fi
done
if [ -n "$DISPLAY" ]; then glxinfo -B; fi
''',0o755)
# Ship the verified PLL correction. Retain the exact vendor kernel for recovery.
from kernel_patch import patch
stock = (opi/'boot/uImage').read_bytes()
patched = patch(stock)
path('boot/uImage.pre-dp-pll1').write_bytes(stock)
path('boot/uImage').write_bytes(patched)
for name in ('uImage', 'uImage.pre-dp-pll1'):
    path('boot/'+name).chmod(0o644)

display = base/'display'
for file,folder in [('zero3w-dp-greeter','usr/local/bin'),
                    ('zero3w-dp-greeter.service','etc/systemd/system'),
                    ('85-zero3w-dp-greeter.rules','etc/udev/rules.d')]:
    save(folder+'/'+file, (display/file).read_text(), 0o755 if folder.endswith('bin') else 0o644)
link('etc/systemd/system/graphical.target.wants/zero3w-dp-greeter.service','../zero3w-dp-greeter.service')
units='home/radxa/.config/systemd/user/'
for file in ('zero3w-dp-session.path','zero3w-dp-session.service'):
    save(units+file,(display/file).read_text())
    link(units+'graphical-session.target.wants/'+file,'../'+file)
override='88-zero3w-disable-ddc-scan.conf'
save(units+'plasma-powerdevil.service.d/'+override,(display/override).read_text())
for entry in (home/'.config/systemd').rglob('*'):
    os.chown(entry,1000,1000,follow_symlinks=False)
os.chown(home/'.config/systemd',1000,1000)
save('etc/zero3w-release','BOARD=orangepi-zero3w\nBASE=radxa-a733\nRELEASE=rsdk-r9\nEDITION=trixie-kde\nTARGET=tf-512')
print('TF boot, account, networking, serial access, zram and software X11 configured.')
from guestcheck import guest
guest(dest, ['/usr/sbin/ldconfig','-X'], admin=True)
print('Regenerated arm64 library cache with the target ldconfig.')
