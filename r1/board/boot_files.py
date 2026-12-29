"""Zero 3W TF-specific DTB adjustments and read-only early-boot diagnostics."""
from pathlib import Path
import gzip,hashlib,struct,zlib
if not __debug__:raise SystemExit("Run without -O")
base=Path(__file__).resolve().parent
def digest(data):return hashlib.sha256(data).hexdigest()

def sd_dtb(b):
    assert digest(b)=='54ad198e9019a778d4ff936bd18808b68b828ec452491920aaf9c088f4bffca6'
    w=bytearray(b)
    magic,total,i,strings,res,ver,compat,cpu,ss,sz=struct.unpack_from('>10I',b)
    assert magic==0xd00dfeed and total==len(b) and strings>=i+sz
    def u(n):return struct.unpack_from('>I',w,n)[0]
    def put(n,v):struct.pack_into('>I',w,n,v)
    stack=[]; props={}
    while True:
        tag=u(i); i+=4
        if tag==1:
            end=w.index(0,i);stack.append(b[i:end].decode());i=(end+4)&~3
        elif tag==2:stack.pop()
        elif tag==3:
            size=u(i); ptr=strings+u(i+4)
            key=b[ptr:b.index(0,ptr)].decode()
            if '/'.join(stack)=='/soc@3000000/sdmmc@4020000':props[key]=(i-4,size)
            i=(i+8+size+3)&~3
        elif tag==4:pass
        elif tag==9:break
        else:raise ValueError(tag)
    idx,n=props['max-frequency'];assert n==4 and u(idx+12)==150000000
    put(idx+12,25000000)
    assert 'no-1-8-v' not in props
    string=b'no-1-8-v\0'
    pos=b.find(string,strings,strings+ss)
    if pos==-1:
        pos=strings+ss
        w[pos:pos]=string;put(4,len(w));put(32,ss+len(string))
    for key in ('sd-uhs-sdr50','sd-uhs-ddr50','sd-uhs-sdr104','cap-sd-highspeed'):
        idx,n=props[key];assert n==0
        if key=='sd-uhs-sdr50':
            put(idx+8,pos-strings)
        else:
            for j in (0,4,8):put(idx+j,4) # FDT_NOP
    return bytes(w)

def unpack(b):
    i=0
    while i+110<len(b):
        assert b[i:i+6]==b'070701'
        h=[int(b[i+6+8*j:i+14+8*j],16) for j in range(13)]
        name=b[i+110:i+109+h[11]].decode()
        j=(i+110+h[11]+3)&~3; end=(j+h[6]+3)&~3
        yield (name,b[j:j+h[6]],i,j,end,h)
        i=end
        if name=='TRAILER!!!':
            assert not any(b[i:]);return
def checkrd(u):
    magic,hcrc,stamp,size,addr,entry,crc=struct.unpack_from('>7I',u)
    assert magic==0x27051956 and size==len(u)-64 and crc==zlib.crc32(u[64:])
    assert hcrc==zlib.crc32(u[:4]+bytes(4)+u[8:64])
    return gzip.decompress(u[64:])
def initrd(u):
    assert digest(u)=='1bebf5d216502d268a7b12291d3c4b77b2345540c707ed03821302667734df3d'
    b=checkrd(u)
    diag=(base/'report.sh').read_bytes().replace(b'\r\n',b'\n')
    target='scripts/local'
    [(name,script,start,ds,de,h)]=[v for v in unpack(b) if v[0]==target]
    assert h[4]==1 and script and len(script)>100
    # No extra scans or filesystem operations. Probe only mmc partitions that exist.
    script=diag+b'\n'+script
    for old,rep in [(b'\tlocal_device_setup "${ROOT}"',b'\tz3_report pre-root\n\tlocal_device_setup "${ROOT}"'),
                    (b'\t\techo "Gave up waiting for ${name} device.',b'\t\tz3_report timeout\n\t\techo "Gave up waiting for ${name} device.'),
                    (b'\tROOT="${DEV}"',b'\tROOT="${DEV}"\n\techo "[Z3V2] resolved root=$ROOT"')]:
        assert script.count(old)==1,old
        script=script.replace(old,rep)
    raw=bytearray(b[:ds]+script+bytes(-len(script)%4)+b[de:])
    raw[start+54:start+62]=('%08X'%len(script)).encode()
    raw.extend(bytes(-len(raw)%512))
    def listing(x):return [(n,digest(v),tuple(h[:6]+h[7:])) for n,v,_,_,_,h in unpack(x) if n!=target]
    assert listing(raw)==listing(b)
    assert [(n,v) for n,v,*x in unpack(raw) if n==target]==[(target,script)]
    payload=gzip.compress(bytes(raw),compresslevel=6,mtime=0)
    # Python 3.11/3.12 may use the host OS byte when mtime is zero.
    # R1 was generated with the portable gzip OS code.
    payload=payload[:9]+b'\xff'+payload[10:]
    header=bytearray(u[:64]);header[4:8]=bytes(4)
    struct.pack_into('>I',header,12,len(payload))
    struct.pack_into('>I',header,24,zlib.crc32(payload))
    struct.pack_into('>I',header,4,zlib.crc32(header))
    final=bytes(header)+payload
    assert len(final)<0x1000000 and checkrd(final)==raw
    return final
