"""Test the single PHY fix for the known 6.6.98-sun60iw2 image before deployment."""
from pathlib import Path
import struct, sys, hashlib, zlib, json
import argparse
cmd=argparse.ArgumentParser(description=__doc__)
cmd.add_argument("kernel", type=Path)
cmd.add_argument("system_map", type=Path)
args=cmd.parse_args()
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from kernel_patch import PATCH, patch
from unicorn import Uc,UC_ARCH_ARM64,UC_MODE_ARM,UC_HOOK_MEM_WRITE
from unicorn.arm64_const import UC_ARM64_REG_X0,UC_ARM64_REG_X30,UC_ARM64_REG_PC,UC_ARM64_REG_NZCV
from capstone import Cs,CS_ARCH_ARM64,CS_MODE_ARM
sha=lambda b: hashlib.sha256(b).hexdigest()
start=0xe8bdb4
end=0xe8dc6c
offset=0xe8ce38
orig=args.kernel.read_bytes()
old=orig[64+offset:64+offset+48]
replace=PATCH
assert sha(orig)=='dc593eb32c485864c65a66280a967c55218c577759bf54a5a7b01142ef872246'
assert len(replace)==len(old)==48
assert old.hex()=='010840f92170409121280091bf3203d56201805222000079010840f92170409121300091bf3203d58244845222000079'
assert replace.hex()=='010840f921704091bf3203d562008052220c0079bf3203d5620180522214007921300091bf3203d58244845222000079'
def crc_ok(b):
    assert len(b)==26486856
    h=struct.unpack_from('>7I',b)
    assert h[0]==0x27051956 and h[3]+64==len(b)
    assert h[1]==zlib.crc32(b[:4]+bytes(4)+b[8:64])
    assert h[6]==zlib.crc32(b[64:])
crc_ok(orig)
new=bytearray(orig)
new[64+offset:64+offset+48]=replace
struct.pack_into('>I',new,24,zlib.crc32(new[64:]))
new[4:8]=bytes(4)
struct.pack_into('>I',new,4,zlib.crc32(new[:64]))
new=bytes(new)
crc_ok(new)
assert orig[:4]==new[:4] and orig[8:24]==new[8:24] and orig[28:64+offset]==new[28:64+offset] and orig[64+offset+48:]==new[64+offset+48:]
sym={s.split()[2]:int(s.split()[0],16) for s in args.system_map.read_text().splitlines() if len(s.split())==3}
assert sym['combo0_configure_usb_dp.isra.0']-sym['_text']==start
assert sym['combo0_usb_param_config']-sym['_text']==end
cs=Cs(CS_ARCH_ARM64,CS_MODE_ARM)
code=list(cs.disasm(new[64+offset:64+offset+48],offset))
assert len(code)==12 and [ins.mnemonic for ins in code].count('dmb')==3
print('\n'.join(f'{i.address:#010x}  {i.mnemonic} {i.op_str}' for i in code))
obj,top,phy,stop=0x110000,0x120000,0x130000,0x200000
def execute(data,orientation,flag):
    uc=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
    uc.mem_map(0xe80000,0x10000)
    uc.mem_map(obj,0x50000)
    uc.mem_map(stop,0x1000)
    uc.mem_write(start,data[64+start:64+end])
    uc.mem_write(obj+8,struct.pack('<QQ',top,phy))
    uc.mem_write(obj+0x30,struct.pack('<I',orientation))
    uc.mem_write(obj+0x6a,bytes([flag]))
    uc.mem_write(top,bytes([0xa5])*0x1000)
    uc.reg_write(UC_ARM64_REG_X0,obj)
    uc.reg_write(UC_ARM64_REG_X30,stop)
    writes=[]
    def capture(uc,kind,addr,width,value,context):
        writes.append((addr,width,value))
    uc.hook_add(UC_HOOK_MEM_WRITE,capture)
    uc.emu_start(start,stop,count=5000)
    assert uc.reg_read(UC_ARM64_REG_PC)==stop
    regs=[uc.reg_read(UC_ARM64_REG_X0+i) for i in range(29)]+[uc.reg_read(UC_ARM64_REG_NZCV)]
    return writes,regs
runs=[]
for orientation in (0,1,2):
    for flag in (0,1):
        before,r=execute(orig,orientation,flag)
        after,s=execute(new,orientation,flag)
        assert r==s
        item=(phy+2*0xe003,2,3)
        assert after.count(item)==1
        idx=after.index(item)
        assert after[idx+1:idx+3]==[(phy+2*0xe005,2,11),(phy+2*0xe006,2,0x2224)]
        assert after[:idx]+after[idx+1:]==before
        runs.append(dict(orientation=orientation,flag=flag,original_writes=len(before),updated_writes=len(after),index=idx))
info=dict(original_sha256=sha(orig),patched_sha256=sha(new),payload_offset=hex(offset),uimage_offset=hex(64+offset),
          file_size=len(new),changed_bytes_in_payload=sum(a!=b for a,b in zip(old,replace)),old=old.hex(),new=replace.hex(),
          arm64_emulated_register_traces=runs,header_and_data_crc='OK',
          result='Each run adds one ordered halfword write E003=3 before E005; all other writes, exit registers and flags match. This is not electrical testing.')
print(json.dumps(info,indent=2))
assert patch(orig)==new
