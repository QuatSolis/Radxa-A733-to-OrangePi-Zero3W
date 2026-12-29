"""Rebuild R1's eGON.BT0 from a known vendor boot block. Only regular files."""
from pathlib import Path
import argparse
import hashlib
import os
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
OFFSET, LENGTH = 16 * 512, 258048
STOCK = '5ec7f17be1f2f653496529f0b2cd19a18977d4d122d458969a7cd855ab6d35fb'
PAYLOAD = '4f39531196e2ecbe5c9edbfdfa337c1c80ce1d321b0658700634665a9974ad68'
R1 = '230cb3879a89e074c644045d8f659929bb6106e8a347078da6b55a3a3cfa8794'
SPANS = ((0x6f8, 0xaf4), (0x2c9c, 0x2ca0), (0x2d94, 0x2d98), (0x2de8, 0x2dec))


def require(ok, why):
    if not ok:
        raise ValueError(why)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checksum(raw):
    require(len(raw) == LENGTH, 'BOOT0 length')
    words = list(struct.unpack(f'<{LENGTH // 4}I', raw))
    words[3] = 0x5f0a6c39
    return sum(words) & 0xffffffff


def validate(raw, expected):
    require(digest(raw) == expected, 'Unexpected BOOT0 SHA-256')
    require(raw[4:12] == b'eGON.BT0', 'eGON marker')
    require(struct.unpack_from('<II', raw, 12) == (checksum(raw), LENGTH), 'BOOT0 checksum')
    require(struct.unpack_from('<I', raw, 28)[0] == 0x47000, 'BOOT0 address')


def assemble(work):
    prefix = os.environ.get('ARM_PREFIX', 'arm-none-eabi-')
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        obj, elf, payload = (Path(tmp) / name for name in ('mr8.o', 'mr8.elf', 'mr8.payload'))
        def run(tool, *args):
            subprocess.run([prefix + tool, *args], cwd=HERE / 'memory', check=True)
        run('as', '-mcpu=cortex-a7', '-mthumb', '--fatal-warnings', '-o', obj, 'mr8_auto.S')
        run('ld', '--build-id=none', '-Ttext=0x47000', '-e', 'pre_gate', '-o', elf, obj)
        run('objcopy', '-O', 'binary', '-j', '.text', elf, payload)
        return payload.read_bytes()


def patch(original, payload):
    validate(original, STOCK)
    require(len(payload) == 0x2dec and digest(payload) == PAYLOAD, 'Unexpected Thumb payload')
    data = bytearray(original)
    last = 0
    for lo, hi in SPANS:
        require(not any(payload[last:lo]), 'Code outside approved ranges')
        data[lo:hi] = payload[lo:hi]
        last = hi
    require(data[0x38:0x6f4] == original[0x38:0x6f4], 'Active profiles changed')
    for start in range(0x374, 0xaf4, 128):
        require(data[start:start+4] == original[start:start+4], 'Profile selector word changed')
    struct.pack_into('<I', data, 12, checksum(data))
    validate(data, R1)
    return bytes(data)


def rebuild(image, work):
    require(image.is_file() and not image.is_symlink(), 'Use a regular, uncompressed stock IMG')
    require(work.resolve() == work, 'Unexpected work path')
    work.mkdir(parents=True, exist_ok=True)
    with image.open('rb') as stream:
        stream.seek(OFFSET)
        raw = stream.read(LENGTH)
    validate(raw, STOCK)
    return patch(raw, assemble(work))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('stock_image', type=Path)
    opts = ap.parse_args()
    work = BASE / 'work/r1-memory'
    raw = rebuild(opts.stock_image, work)
    target = work / 'boot0-r1.bin'
    if os.path.lexists(target):
        require(target.is_file() and not target.is_symlink() and target.read_bytes() == raw,
                'Refusing to replace existing output')
    else:
        with target.open('xb') as stream:
            stream.write(raw)
    print(digest(raw), target)
