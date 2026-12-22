#!/usr/bin/env python3
"""Pack one TF .img as ZIP64/Deflate, verify its full contents, and write sums."""
import argparse
import hashlib
import os
import struct
import tempfile
import time
import zipfile
import zlib
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BLOCK = 8 * 1024**2
ASSET_LIMIT = 2 * 1024**3
ALGORITHMS = ("sha256", "sha512")


def deflate(block, final):
    # ZIP stores a raw DEFLATE stream. A full flush ends at a byte boundary
    # with an empty dictionary. Only the last chunk may set the final bit.
    compressor = zlib.compressobj(6, zlib.DEFLATED, -15)
    end = zlib.Z_FINISH if final else zlib.Z_FULL_FLUSH
    return compressor.compress(block) + compressor.flush(end)


def headers(name, size, compressed, crc):
    # APPNOTE 4.3.7, 4.3.12 and 4.5.3. One UTF-8 basename with no paths,
    # a fixed DOS date (1980-01-01) and both sizes in the ZIP64 extra field.
    extra = struct.pack("<HHQQ", 1, 16, size, compressed)
    common = struct.pack("<5H3I2H", 45, 0x800, zipfile.ZIP_DEFLATED, 0, 33,
                         crc, 0xFFFFFFFF, 0xFFFFFFFF, len(name), len(extra))
    local = b"PK\x03\x04" + common + name + extra
    attrs = struct.pack("<3H2I", 0, 0, 0, 0o100644 << 16, 0)
    central = b"PK\x01\x02" + struct.pack("<H", 0x032D) + common + attrs + name + extra
    return local, central


def pack(image, archive, jobs):
    name = image.name.encode("utf-8")
    digests = [hashlib.new(a) for a in ALGORITHMS]
    crc = 0
    with image.open("rb") as src, archive.open("xb") as dst:
        before = os.fstat(src.fileno())
        size = remaining = before.st_size
        if size == 0:
            raise ValueError("Empty image")
        placeholder, _ = headers(name, size, 0, 0)
        dst.write(placeholder)
        pending = deque()
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            while remaining:
                block = src.read(min(BLOCK, remaining))
                if not block:
                    raise ValueError("Image truncated during compression")
                remaining -= len(block)
                pending.append(pool.submit(deflate, block, remaining == 0))
                for digest in digests:
                    digest.update(block)
                crc = zlib.crc32(block, crc)
                if len(pending) >= jobs + 1:
                    dst.write(pending.popleft().result())
            for chunk in pending:
                dst.write(chunk.result())
        if src.read(1) or os.fstat(src.fileno()).st_mtime_ns != before.st_mtime_ns:
            raise ValueError("Image changed during compression")

        offset = dst.tell()
        local, central = headers(name, size, offset - len(placeholder), crc)
        if offset + len(central) + 98 >= ASSET_LIMIT:
            raise ValueError("ZIP exceeds the GitHub release asset limit")
        dst.write(central)
        # ZIP64 end record, locator and conventional end record.
        end = dst.tell()
        dst.write(struct.pack("<IQ2H2I4Q", 0x06064B50, 44, 0x032D, 45,
                              0, 0, 1, 1, len(central), offset))
        dst.write(struct.pack("<IIQI", 0x07064B50, 0, end, 1))
        dst.write(struct.pack("<I4H2IH", 0x06054B50, 0, 0, 1, 1, len(central), offset, 0))
        dst.seek(0)
        dst.write(local)
    return [d.hexdigest() for d in digests]


def hashes(stream):
    digests = [hashlib.new(a) for a in ALGORITHMS]
    for block in iter(lambda: stream.read(BLOCK), b""):
        for digest in digests:
            digest.update(block)
    return [d.hexdigest() for d in digests]


def package(image, output, jobs):
    if not image.is_file() or image.suffix != ".img" or any(c in image.name for c in "\\\r\n"):
        raise ValueError("Expected an .img file with a portable basename")
    output.mkdir(parents=True, exist_ok=True)
    target = output / (image.name + ".zip")
    if target.exists() or target.is_symlink():
        raise FileExistsError(target)
    with tempfile.TemporaryDirectory(prefix=".pack-", dir=output) as work:
        archive = Path(work) / target.name
        started = time.monotonic()
        print(f"Packing {image.name} with {jobs} workers", flush=True)
        original = pack(image, archive, jobs)
        print(f"Checking {archive.stat().st_size:,} bytes of ZIP data", flush=True)
        with zipfile.ZipFile(archive) as zf:
            if zf.namelist() != [image.name] or zf.getinfo(image.name).file_size != image.stat().st_size:
                raise ValueError("Unexpected archive contents")
            with zf.open(image.name) as stream:
                if hashes(stream) != original:
                    raise ValueError("Decompressed image mismatch")
        with archive.open("rb") as stream:
            compressed = hashes(stream)
        manifests = []
        for algorithm, source_hash, zip_hash in zip(ALGORITHMS, original, compressed):
            sums = output / (algorithm.upper() + "SUMS")
            first = f"{source_hash}  {image.name}\n"
            content = first + f"{zip_hash}  {target.name}\n"
            if sums.is_symlink() or (sums.exists() and sums.read_text(encoding="utf-8") not in (first, content)):
                raise ValueError(f"Conflicting checksums in {sums}")
            staged = Path(work) / sums.name
            staged.write_bytes(content.encode("utf-8"))
            manifests.append((staged, sums))
            print(content, end="")
        archive.rename(target)
        for staged, sums in manifests:
            staged.replace(sums)
        print(f"Verified {target} in {time.monotonic() - started:.1f} seconds")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output-dir", type=Path, help="defaults to the image directory")
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 1, 8))
    args = parser.parse_args()
    if not 1 <= args.jobs <= 32:
        parser.error("--jobs must be between 1 and 32")
    package(args.image, args.output_dir or args.image.parent, args.jobs)


if __name__ == "__main__":
    main()
