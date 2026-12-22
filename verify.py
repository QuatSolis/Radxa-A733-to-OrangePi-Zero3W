"""Read-only structural and arm64 checks for this exact Zero 3W image. Run via build.sh."""
import gzip
from hashlib import sha256
import os
from pathlib import Path
import struct
import subprocess
import sys
import uuid
from zlib import crc32
from guestcheck import guest, BASE
from kernel_patch import patch, check, STOCK, FIXED

t,r,o,root_uuid,stage,opi,kde = sys.argv[1:]
t,r,o,stage,opi,kde = map(Path,(t,r,o,stage,opi,kde))
assert t == BASE/'work/dst' and t.is_mount()
assert os.statvfs(t).f_flag & os.ST_RDONLY
ver='6.6.98-sun60iw2'
with stage.open('rb') as f, opi.open('rb') as g:
    disk = f.read(32*1024**2)
    stock = bytearray(g.read(len(disk)))
    struct.pack_into('<I',stock,440,0x73309d31)
    struct.pack_into('<I',stock,458,14614528)
    assert disk==stock and disk[510:512]==b'\x55\xaa'
    assert disk[450]==0x83 and not any(disk[462:510])
    start,sectors=struct.unpack_from('<II',disk,454)
    assert start==65536 and (start+sectors)*512==stage.stat().st_size==7*1024**3
    assert sha256(disk[0x2000:0x41000]).hexdigest()=='5ec7f17be1f2f653496529f0b2cd19a18977d4d122d458969a7cd855ab6d35fb'
    assert sha256(disk[0x1004000:0x1004000+1392640]).hexdigest()=='97ec4cefafb38b5f2fe11621790aee01bf98628dc63c4123cfb00d8285579b8f'
    print('PASS MBR, BOOT0 (including DRAM settings), TOC1, U-Boot, monitor and SCP')
    f.seek(start*512+1024)
    sb=f.read(1024)
    g.seek(start*512+1024)
    src=g.read(1024)
    assert sb[56:58]==b'\x53\xef' and uuid.UUID(bytes=sb[104:120])==uuid.UUID(root_uuid)
    assert sb[92:104]==src[92:104], (sb[92:104].hex(),src[92:104].hex())
    assert struct.unpack_from('<I',sb,4)[0]*4096==sectors*512
    print('PASS ext4 UUID, size and original Orange Pi ext4 feature flags')
assert (t/'etc/fstab').read_text().split()[:3]==['UUID='+root_uuid,'/','ext4']
assert len((t/'etc/fstab').read_text().splitlines())==1
env=dict(line.split('=',1) for line in (t/'boot/orangepiEnv.txt').read_text().splitlines() if line)
assert env['rootdev']=='UUID='+root_uuid and env['rootfstype']=='ext4' and env['console']=='both'
assert env['fdtfile']=='allwinner/sun60i-a733-orangepi-zero3w.dtb'
for file in ['boot/boot.scr','boot/uImage','boot/uInitrd','boot/dtb/'+env['fdtfile'],'boot/config-'+ver]:
    data=(t/file).read_bytes()
    if file=='boot/uImage':
        original=(o/file).read_bytes()
        assert check(data)==FIXED and data==patch(original)
        assert check((t/'boot/uImage.pre-dp-pll1').read_bytes())==STOCK
    else:
        assert data==(o/file).read_bytes(),file
    if file.endswith('.dtb'):
        assert data[:4]==b'\xd0\x0d\xfe\xed' and b'sun60iw2' in data
    if file in ('boot/boot.scr','boot/uImage','boot/uInitrd'):
        magic,hcrc,stamp,size,addr,entry,crc=struct.unpack_from('>7I',data)
        assert magic==0x27051956 and size==len(data)-64
        assert crc32(data[:4]+bytes(4)+data[8:64])==hcrc and crc32(data[64:])==crc
        if file.endswith('uInitrd'):
            archive=gzip.decompress(data[64:])
            assert b'588bfb33' not in archive and b'usr/bin/run-init' in archive
    print('PASS',file,sha256(data).hexdigest())
for directory in ['usr/lib/modules/'+ver,'usr/lib/firmware/aic8800d80']:
    files=[p for p in (o/directory).rglob('*') if p.is_file() and not p.is_symlink()]
    assert files
    for p in files:
        assert p.read_bytes()==(t/p.relative_to(o)).read_bytes(),p
    print('PASS',directory,len(files),'files checked')
mod=t/'usr/lib/modules'/ver
assert any('sdio:' in line and 'aic8800' in line for line in (mod/'modules.alias').read_text().splitlines())
assert (t/'etc/modules').read_text().split()==['aic8800_fdrv','aic8800_btlpm','hci_uart']
for name in ('aic8800_fdrv','aic8800_bsp','aic8800_btlpm','hci_uart'):
    assert ('vermagic='+ver+' ').encode() in next(mod.rglob(name+'.ko')).read_bytes()
assert (t/'usr/bin/hciattach_opi').read_bytes()==(o/'usr/bin/hciattach_opi').read_bytes()
assert not list(mod.rglob('pvrsrvkm.ko*'))
assert 'CONFIG_ZRAM=y' in (t/'boot'/('config-'+ver)).read_text()
assert 'ALGO=zstd' in (t/'etc/default/zramswap').read_text()
print('PASS Wi-Fi SDIO aliases, Bluetooth UART, built-in zram, software desktop')
for unit in ('NetworkManager','wpa_supplicant','zero3w-bt','zero3w-ports','zramswap'):
    assert (t/('etc/systemd/system/multi-user.target.wants/'+unit+'.service')).is_symlink()
for unit in ('ssh','rsetup','smbd','nmbd'):
    assert not (t/('etc/systemd/system/multi-user.target.wants/'+unit+'.service')).is_symlink()
for unit in ('ssh.service','ssh.socket','smbd.service','nmbd.service',
             'sddm.service','NetworkManager.service','zero3w-bt.service','zero3w-ports.service','zramswap.service'):
    status=subprocess.run(['systemctl','--root='+str(t),'is-enabled',unit],text=True,capture_output=True)
    expected='disabled' if unit.startswith(('ssh.','smbd.','nmbd.')) else 'enabled'
    assert status.stdout.strip()==expected, (unit,status.stdout,status.stderr)
    print('PASS',unit,expected)
assert not list((t/'etc/ssh').glob('ssh_host_*'))
assert 'sddm.service' in os.readlink(t/'etc/systemd/system/display-manager.service')
assert os.readlink(t/'usr/lib/systemd/system/default.target')=='graphical.target'
assert 'startplasma-x11' in (t/'usr/share/xsessions/plasmax11.desktop').read_text()
assert 'LIBGL_ALWAYS_SOFTWARE=1' in (t/'etc/environment').read_text()
assert (t/'usr/lib/aarch64-linux-gnu/dri/swrast_dri.so').exists()
for file in ['usr/bin/Xorg','usr/lib/xorg/modules/drivers/modesetting_drv.so','usr/lib/xorg/modules/libglamoregl.so','usr/bin/sddm-greeter-qt6']:
    assert (t/file).read_bytes()==(r/(file+'.bak')).read_bytes()
for file in ['usr/bin/plasmashell','usr/bin/kwin_x11','usr/lib/systemd/systemd','var/lib/dpkg/status']:
    assert (t/file).read_bytes()==(r/file).read_bytes()
for name in ('usr/local/sbin/zero3w-bt','usr/local/sbin/zero3w-ports','usr/local/bin/zero3w-check'):
    subprocess.run(['/bin/sh','-n',str(t/name)],check=True)
assert (t/'home/radxa').stat().st_uid==1000
assert (t/'usr/bin/sudo').stat().st_mode & 0o4000
assert (t/'etc/shadow').stat().st_mode & 0o007 == 0
saved=next(x.split(':')[1] for x in (t/'etc/shadow').read_text().splitlines() if x.startswith('radxa:'))
pw='radxa'
assert subprocess.check_output(['openssl','passwd','-6','-stdin','-salt',saved.split('$')[2]],
                               input=(pw+'\n').encode()).decode().strip()==saved
assert not (t/'etc/machine-id').read_bytes()
assert not (t/'etc/ssl/private/ssl-cert-snakeoil.key').exists()
assert not list((t/'etc/NetworkManager/system-connections').glob('*'))
for row in (t/'etc/shadow').read_text().splitlines():
    user,value=row.split(':')[:2]
    assert user=='radxa' or value.startswith(('!', '*')),user
units=t/'home/radxa/.config/systemd/user'
for unit in ['zero3w-dp-session.service','zero3w-dp-session.path']:
    installed=units/unit
    assert installed.stat().st_uid==1000
    assert (units/'graphical-session.target.wants'/unit).resolve()==installed
    assert installed.read_bytes()==(BASE/'display'/unit).read_bytes()
for rel in ['usr/local/bin/zero3w-dp-greeter','etc/systemd/system/zero3w-dp-greeter.service',
            'etc/udev/rules.d/85-zero3w-dp-greeter.rules',
            'home/radxa/.config/systemd/user/plasma-powerdevil.service.d/88-zero3w-disable-ddc-scan.conf']:
    assert (t/rel).read_bytes()==(BASE/'display'/Path(rel).name).read_bytes()
assert (t/'etc/systemd/system/graphical.target.wants/zero3w-dp-greeter.service').resolve()==t/'etc/systemd/system/zero3w-dp-greeter.service'
subprocess.run(['sh','-n',str(t/'usr/local/bin/zero3w-dp-greeter')],check=True)
print('PASS display patch, user session hook, SDDM, udev and PowerDevil overrides')
print('PASS serial/desktop login configuration, user password, sudo permissions, services and disabled SSH')
actual=guest(t,['/usr/bin/id','radxa'])
assert 'uid=1000(radxa)' in actual and '(sudo)' in actual
print('PASS ARM64 account query',actual.strip())
print('PASS ARM64 packages',guest(t,['/usr/bin/dpkg-query','-W','plasma-desktop','plasma-workspace','sddm','systemd','network-manager']).strip())
for program in ('/usr/lib/systemd/systemd','/usr/bin/sddm','/usr/bin/sddm-greeter-qt6','/usr/lib/xorg/Xorg',
                '/usr/bin/startplasma-x11','/usr/bin/kwin_x11','/usr/bin/plasmashell','/usr/bin/hciattach_opi',
                '/usr/sbin/NetworkManager','/usr/lib/aarch64-linux-gnu/dri/swrast_dri.so'):
    deps=guest(t,['/lib/ld-linux-aarch64.so.1','--list',program])
    assert 'not found' not in deps and '/usr/local/lib/' not in deps and 'libc.so.6' in deps
    print('PASS ARM64 loader',program,len(deps.splitlines()),'entries')
print('PASS offline checks. Test the exact final image on hardware before relying on it.')
