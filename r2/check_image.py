#!/usr/bin/env python3
"""Verify the official R2 CLI v8 IMG or XZ file without mounting or flashing."""
import argparse
import hashlib
import lzma
from pathlib import Path
import struct

HERE = Path(__file__).resolve().parent
RAW_NAME = 'Zero3W_R9_CLI_LPDDR_Auto_v8.img'
RAW_SIZE = 4 << 30
BOOT0_OFFSET = 16 * 512
BOOT0_LENGTH = 258048
BOOT0_SHA256 = '230cb3879a89e074c644045d8f659929bb6106e8a347078da6b55a3a3cfa8794'
CHUNK = 4 << 20


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def sums(bits):
    rows = (HERE / f'SHA{bits}SUMS').read_text(encoding='ascii').splitlines()
    return {name: digest for digest, name in (r.split('  ', 1) for r in rows)}


def validate_boot0(raw):
    require(len(raw) == BOOT0_LENGTH, 'BOOT0 length')
    require(raw[4:12] == b'eGON.BT0', 'BOOT0 signature')
    size = struct.unpack_from('<I', raw, 16)[0]
    require(size == BOOT0_LENGTH, 'BOOT0 declared size')
    stored = struct.unpack_from('<I', raw, 12)[0]
    total = sum(struct.unpack(f'<{size // 4}I', raw))
    require(((total - stored + 0x5f0a6c39) & 0xffffffff) == stored, 'BOOT0 checksum')
    require(hashlib.sha256(raw).hexdigest() == BOOT0_SHA256, 'BOOT0 SHA-256 mismatch')


def check_stream(stream, name, raw):
    sha256, sha512 = hashlib.sha256(), hashlib.sha512()
    total = 0
    while chunk := stream.read(CHUNK):
        if raw and not total:
            require(chunk[510:512] == b'\x55\xaa', 'MBR signature')
            layout = struct.unpack_from('<II', chunk, 454)
            require(layout == (65536, (RAW_SIZE >> 9) - 65536), 'Partition table')
            validate_boot0(chunk[BOOT0_OFFSET:BOOT0_OFFSET + BOOT0_LENGTH])
        total += len(chunk)
        if raw:
            require(total <= RAW_SIZE, 'Excess data')
        sha256.update(chunk)
        sha512.update(chunk)
    if raw:
        require(total == RAW_SIZE, 'Truncated image')
    for bits, digest in ((256, sha256), (512, sha512)):
        require(digest.hexdigest() == sums(bits)[name], f'SHA-{bits} mismatch on {name}')
    print('OK', name, total, 'bytes', flush=True)


def verify(path):
    require(path.is_file(), 'Use a regular disk image or XZ file')
    name = path.name.removesuffix('.xz')
    require(name == RAW_NAME, 'Keep the original Release file name')
    with path.open('rb') as f:
        if path.suffix == '.xz':
            check_stream(f, path.name, False)
            f.seek(0)
            with lzma.open(f, 'rb') as raw:
                check_stream(raw, name, True)
        else:
            check_stream(f, name, True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('image', type=Path, nargs='+')
    try:
        for p in ap.parse_args().image:
            verify(p)
    except (ValueError, OSError, EOFError, lzma.LZMAError) as exc:
        raise SystemExit(f'Failed: {exc}')
