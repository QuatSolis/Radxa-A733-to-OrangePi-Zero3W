"""Offline XRandR/DRM test. Run in Linux with python3 -B test_session.py."""
import os, subprocess, tempfile
from pathlib import Path
src = Path(__file__).resolve().parents[1] / 'display'
root = src.parent / 'work'
script = (src / 'zero3w-dp-greeter').read_text()
root.mkdir(exist_ok=True)
edid = b'fixture!' * 32
from hashlib import sha256
import re
script = re.sub(r'(?m)^panel=[a-f0-9]{64}$', 'panel='+sha256(edid).hexdigest(), script)
def check(name, state, expected, hdmi=False, other=False, locked=True, rate=True):
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        d = Path(tmp)
        dp = d/'drm/card0-DP-1'
        ext = d/'extcon/extcon4'
        hd = d/'drm/card0-HDMI-A-1'
        for p in (dp,ext,hd): p.mkdir(parents=True)
        (hd/'status').write_text('connected\n' if hdmi else 'disconnected\n')
        (dp/'status').write_text('connected\n')
        (dp/'enabled').write_text('disabled\n' if state == 'off' else 'enabled\n')
        (dp/'edid').write_bytes(bytes(256) if other else edid)
        (dp/'modes').write_text('1920x1080\n1280x720\n')
        (ext/'name').write_text('drm-dp\n')
        (ext/'state').write_text('VIDEO-OUT=%d\n'%locked)
        (d/'mode').write_text(state)
        fake = r'''
sleep() { :; }
id() { case "$1" in -un) echo radxa;; -u) echo 1000;; esac; }
loginctl() { case "$*" in *ActiveSession*) echo 3;; *Class*) echo user;; *User*) echo 1000;; esac; }
timeout() {
    shift
    [ "$1" = xrandr ] || exit 9
    shift
    case "$*" in
        --query)
            echo 'HDMI-1 disconnected'
            echo 'DP-1 connected'
            case "$(cat mode)" in
                1080) echo '   1920x1080   60.00*+'; echo "   1280x720   $hztest  59.94";;
                720) echo '   1280x720   60.00*  50.00';;
                off) echo "   1280x720   $hztest";;
            esac ;;
        '--fb 1280x720 --output DP-1 --off') echo off >> calls; echo off > mode ;;
        '--output DP-1 --mode 1280x720 --rate 60 --primary')
            echo set >> calls
            echo 720 > mode
            echo enabled > drm/card0-DP-1/enabled
            echo VIDEO-OUT=1 > extcon/extcon4/state ;;
        *) exit 10 ;;
    esac
}
'''
        s = fake + script.replace('/sys/class/', './')
        env = dict(PATH='/usr/bin:/bin', DISPLAY=':0', XAUTHORITY='mode',
                   XDG_SESSION_TYPE='x11', hztest='60.00' if rate else '50.00')
        subprocess.run(['/bin/sh','-ec',s,'fixture','--session'],env=env,cwd=d,check=True)
        calls = (d/'calls').read_text().splitlines() if (d/'calls').exists() else []
        assert calls == expected, (name,calls,expected)
        print('PASS', name, calls)
check('already active', '720', [])
check('login with EDID default', '1080', ['set'])
check('newly connected, off', 'off', ['set'])
check('stale XRandR mode, video stopped', '720', ['off','set'], locked=False)
check('HDMI also connected', '1080', [], hdmi=True)
check('unrecognized EDID', '1080', [], other=True)
check('no 60 Hz mode', 'off', [], rate=False)
