"""Run selected ARM64 commands in a project-local chroot, without system binfmt registration."""
import os
import sys
from pathlib import Path
import subprocess

BASE = Path(__file__).resolve().parent
EMU = Path(os.environ.get('QEMU_AARCH64', '/usr/bin/qemu-aarch64-static'))


def guest(root, args, admin=False):
    assert root.is_mount() and root == BASE/'work/dst'
    assert not admin or args == ['/usr/sbin/ldconfig','-X']
    fd = os.open(EMU,os.O_RDONLY)

    isolate = """
import os,sys
os.chroot(sys.argv[1])
os.chdir('/')
os.setgroups([])
if sys.argv[2] == 'user':
    os.setgid(1000)
    os.setuid(1000)
os.execve(int(sys.argv[3]), ['qemu-aarch64-static',*sys.argv[4:]],dict(os.environ))
"""
    try:
        proc = subprocess.run([sys.executable,'-I','-B','-c',isolate,str(root),'admin' if admin else 'user',str(fd),*args],
                              pass_fds=(fd,), env={'PATH':'/usr/bin:/usr/sbin','LC_ALL':'C',
                              'HOME':'/home/radxa','LIBGL_ALWAYS_SOFTWARE':'1','QT_QUICK_BACKEND':'software'},
                              capture_output=True, timeout=90, text=True)
    finally:
        os.close(fd)
    if proc.returncode:
        raise ValueError((args,proc.returncode,proc.stdout[:250],proc.stderr[:600]))
    return proc.stdout
