"""Discard old transactions in the clean, private build image only.

Require the exact ext4 geometry, an idle internal journal and a single extent.
Preserve the JBD2 superblock. Never accept a caller-supplied write target.
"""
from pathlib import Path
import os
import re
import struct
import subprocess
import sys
import uuid

stage = Path(__file__).resolve().parents[1] / "work/zero3w.img.partial"
offset = 33554432
block_size = 4096


def require(value, detail):
    if not value:
        raise SystemExit("Refusing journal cleanup: " + detail)


def query(*args):
    return subprocess.check_output(args, text=True, env={**os.environ, "LC_ALL": "C"}).strip()


def main(loop):
    require(re.fullmatch(r"/dev/loop[0-9]+", loop), "loop device required")
    require(stage.is_file() and not stage.is_symlink() and stage.stat().st_nlink == 1, "staging file")
    require(stage.stat().st_size == 7 * 1024**3, "unexpected image size")
    require(query("losetup", "-n", "-O", "BACK-FILE", loop) == str(stage), "backing file")
    require(int(query("losetup", "-n", "-O", "OFFSET", loop)) == offset, "partition offset")
    require(query("lsblk", "-nro", "MOUNTPOINTS", loop) == "", "mounted filesystem")
    info = query("debugfs", "-R", "stat <8>", loop)
    extent = re.search(r"EXTENTS:\s*\(0-16383\):(\d+)-(\d+)\s*$", info)
    require(extent, "unexpected journal extent layout")
    first, last = map(int, extent.groups())
    require(first > 0 and last-first == 16383 and last < 1826816, "journal bounds")
    with open(loop, "r+b", buffering=0) as device:
        device.seek(1024)
        sb = device.read(1024)
        require(sb[56:60] == bytes.fromhex("53ef0100"), "ext4 must be clean")
        require(uuid.UUID(bytes=sb[104:120]) == uuid.UUID("7681fb76-3f14-4760-b247-046337855fa9"), "UUID")
        require(struct.unpack_from("<I", sb, 24)[0] == 2, "block size")
        require(struct.unpack_from("<I", sb, 224)[0] == 8, "journal inode")
        require(not (struct.unpack_from("<I", sb, 96)[0] & 4), "recovery required")
        device.seek(first * block_size)
        header = device.read(block_size)
        require(header[:8] == bytes.fromhex("c03b399800000004"), "JBD2 superblock")
        require(struct.unpack_from(">III", header, 12) == (block_size, 16384, 1), "JBD2 sizes")
        require(struct.unpack_from(">II", header, 28) == (0, 0), "pending transactions or errors")
        blank = bytes(1024 * 1024)
        remaining = (last - first) * block_size
        while remaining:
            block = blank[:remaining]
            require(device.write(block) == len(block), "short write")
            remaining -= len(block)
        os.fsync(device.fileno())
    print("PASS inactive journal records cleared, JBD2 superblock preserved")


if __name__ == "__main__":
    main(sys.argv[1])
