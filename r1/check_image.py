"""Verify an official R1 IMG or XZ file without mounting it or writing to a card."""
from pathlib import Path
import argparse
import hashlib
import lzma
import struct

from boot0 import HERE, LENGTH, OFFSET, R1, require, validate

SIZES = {f'Zero3W_R9_{name}_LPDDR_Auto_v7.img': size << 30
         for name, size in [('KDE', 7), ('CLI', 4)]}
CHUNK = 4 << 20


def sums(n):
    rows = (HERE / f'SHA{n}SUMS').read_text(encoding='ascii').splitlines()
    return {name: digest for digest, name in (r.split('  ', 1) for r in rows)}


def check_stream(f, name, raw):
    sha256, sha512 = hashlib.sha256(), hashlib.sha512()
    total = 0
    while chunk := f.read(CHUNK):
        if raw and not total:
            require(chunk[510:512] == b'\x55\xaa', 'MBR')
            layout = struct.unpack_from('<II', chunk, 454)
            require(layout == (65536, (SIZES[name] >> 9) - 65536), 'Partition table')
            validate(chunk[OFFSET:OFFSET+LENGTH], R1)
        total += len(chunk)
        if raw:
            require(total <= SIZES[name], 'Excess data')
        sha256.update(chunk)
        sha512.update(chunk)
    if raw:
        require(total == SIZES[name], 'Truncated image')
    for bits, digest in ((256, sha256), (512, sha512)):
        require(digest.hexdigest() == sums(bits)[name], f'SHA-{bits} mismatch on {name}')
    print('OK', name, total, 'bytes', flush=True)


def verify(p):
    require(p.is_file(), 'Use a regular disk image or XZ file')
    name = p.name.removesuffix('.xz')
    require(name in SIZES, 'Keep the original Release file name')
    with p.open('rb') as f:
        if p.suffix == '.xz':
            check_stream(f, p.name, False)
            f.seek(0)
            with lzma.open(f, 'rb') as raw:
                check_stream(raw, name, True)
        else:
            check_stream(f, name, True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('image', type=Path, nargs='+')
    try:
        for path in ap.parse_args().image:
            verify(path)
    except (ValueError, OSError, EOFError, lzma.LZMAError) as exc:
        raise SystemExit(f'Failed: {exc}')
