"""Apply the A733 USB + DP PLL1 fix to the one supported vendor uImage."""
import struct
import zlib
import hashlib
from pathlib import Path

STOCK='dc593eb32c485864c65a66280a967c55218c577759bf54a5a7b01142ef872246'
FIXED='acc2248685b362860396c5871246c504c736f4bc357bd886b6e51f8825db4221'
OLD=bytes.fromhex('010840f92170409121280091bf3203d56201805222000079010840f92170409121300091bf3203d58244845222000079')
PATCH=bytes.fromhex('010840f921704091bf3203d562008052220c0079bf3203d5620180522214007921300091bf3203d58244845222000079')
POS=0xe8ce78
def require(good,reason):
    if not good: raise SystemExit('STOP: '+reason)
def check(data):
    require(len(data)==26486856,'kernel length')
    h=struct.unpack_from('>7I',data)
    require(h[0]==0x27051956 and h[3]+64==len(data),'uImage')
    require(zlib.crc32(data[:4]+bytes(4)+data[8:64])==h[1],'header CRC')
    require(zlib.crc32(data[64:])==h[6],'ARM64 data CRC')
    digest=hashlib.sha256(data).hexdigest()
    require(digest in (STOCK,FIXED),'unexpected kernel SHA256')
    return digest

def patch(blob):
    require(check(blob)==STOCK, 'expected unmodified Orange Pi 6.6.98 uImage')
    require(blob[POS:POS+len(OLD)]==OLD, 'unexpected instructions')
    new=bytearray(blob)
    new[POS:POS+len(OLD)]=PATCH
    new[4:8]=bytes(4)
    struct.pack_into('>I',new,24,zlib.crc32(new[64:]))
    struct.pack_into('>I',new,4,zlib.crc32(new[:64]))
    require(check(new)==FIXED,'unexpected result')
    return bytes(new)

if __name__=='__main__':
    import argparse
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('original',type=Path)
    ap.add_argument('output',type=Path)
    args=ap.parse_args()
    data=patch(args.original.read_bytes())
    with args.output.open('xb') as f:
        f.write(data)
    require(args.output.read_bytes()==data, 'readback failed')
    print(FIXED, args.output)
