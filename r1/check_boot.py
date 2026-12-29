"""按单次启动核对 BOOT0、U-Boot 和 Linux 的容量记录。仅读本地串口文本。"""
import re,sys,argparse
from pathlib import Path
def need(ok,msg):
    if not ok:raise ValueError(msg)
def first(expr,s,error):
    m=re.search(expr,s,re.I|re.M)
    need(m is not None,error)
    return m
def read_mr(s,ranks,expect=None):
    rows=re.findall(r'Z3P1 MR8 CH([01]) CS([01]) val=([0-9a-f]+)/([0-9a-f]+) raw=([0-9a-f]+)/([0-9a-f]+)',s,re.I)
    need(len(rows)==ranks*2,'MR8 记录不全或重复')
    values=[]
    for pos,(chan,cs,v1,v2,r1,r2) in enumerate(rows):
        ch,cs=int(chan),int(cs)
        need((ch,cs)==divmod(pos,ranks),'通道或片选顺序异常')
        a,b,c,d=[int(w,16) for w in (v1,v2,r1,r2)]
        shift=0 if ch else 8
        need(a==b==((c>>shift)&255)==((d>>shift)&255),'MR8 两次读数不一致或与原始值不符')
        need(expect is None or a==expect,'MR8 与所选容量冲突')
        values.append(a)
    return values
def check(s,expected=None):
    s=re.sub(r'\x1b\[[0-9;?]*[A-Za-z]','',s.replace('\r',''))
    need(s.count('HELLO! BOOT0 is starting!')==1,'请按单次启动提供从 HELLO! BOOT0 开始的串口记录')
    s=s[s.index('HELLO! BOOT0 is starting!'):]
    need(not re.search(r'Z3P1 STOP|Z3P1 CH\d CS\d timeout|init dram fail|Failed preparing the second boot|Kernel panic|Bad page state',s,re.I),'出现训练、MR8 或内核错误，需查看原始日志')
    final=first(r'DRAM SIZE\s*=\s*(\d+)\s*MBytes,\s*para1\s*=\s*([\da-f]+),\s*para2\s*=\s*([\da-f]+),\s*dram_tpr13\s*=\s*([\da-f]+)',s,'缺 BOOT0 最终容量和参数')
    size=int(final[1])
    p1,p2,t=[int(w,16) for w in final.groups()[1:]]
    need(size in (1024,2048,3072,4096,8192),'超出本版目标容量')
    need(expected is None or size==expected*1024,'与指定容量不符')
    actual=re.findall(r'Actual DRAM SIZE\s*=\s*(\d+)\s*M',s,re.I)
    need(not actual or actual==[str(size)],'BOOT0 计算值与最终输出冲突')
    need((p2>>16)&32767==size,'para2 写回的容量与最终值不符')
    simple=first(r'DRAM simple test OK\.',s,'未找到内存简单测试通过记录')
    ub=first(r'\bDRAM:\s+(\d+(?:\.\d+)?)\s*(GiB|MiB)\b',s,'缺 U-Boot DRAM 行')
    linux=first(r'\bMemory:\s*\d+K/(\d+)K available',s,'缺 Linux 启动时的 Memory 行')
    need(final.start()<simple.start()<ub.start()<linux.start(),'各阶段顺序异常')
    need(float(ub[1])*(1024 if ub[2].lower()=='gib' else 1)==size and int(linux[1])==size*1024,'三个阶段的容量有差异，请核对保留内存与内核参数')
    note='原厂容量路径，日志本身不能证明使用了 v7'
    target=(p1==0x310a and (p2&65535)==0x1001 and (t&~65536)==0x6067
            and re.search(r'DRAM Type\s*=\s*8\b',s) and re.search(r'DRAM CLK\s*=\s*1866\b',s))
    if target or 'Z3P1 PRE' in s or size==3072 and 'select dram para7' in s:
        need(bool(target) and size in (3072,4096),'不属于已验证的双 Rank 候选')
        mr,flag=(12,0x16067) if size==3072 else (16,0x6067)
        need(t==flag,'3/4 模式与容量不符')
        pre=first('Z3P1 PRE p1=310a p2=1001 t13=6067',s,'缺候选判断')
        pick=first(f'Z3P1 SELECT mr8={mr:x} t13={flag:x}',s,'缺 MR8 选择记录')
        post=first(f'Z3P1 POST size={size}',s,'缺训练后复核')
        done=first(f'Z3P1 PASS mr8={mr:x} size={size}MiB',s,'未确认训练后复核通过')
        need(pre.end()<pick.start()<final.start()<simple.start()<post.start()<done.start()<ub.start(),'MR8 检查顺序异常')
        read_mr(s[pre.end():pick.start()],2,mr)
        read_mr(s[post.end():done.start()],2,mr)
        note=f'训练前后 16 次 MR8 一致，均为 0x{mr:02X}'
    elif 'Z3P1 MR8 size=' in s:
        head=first('Z3P1 MR8 size=1024MiB ranks=([12])',s,'未知的 MR8 诊断头')
        r=int(head[1])
        need(size==1024 and (p2&65535)==(1 if r==1 else 0x1001) and simple.end()<head.start()<ub.start(),'1 GiB 诊断与参数不一致')
        values=read_mr(s[head.end():ub.start()],r)
        note='1 GiB 训练后诊断，MR8 为 '+', '.join(f'0x{x:02X}' for x in values)
    return f'三个阶段容量一致，{size} MiB。{note}。'
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('log',type=Path)
    ap.add_argument('--gb',type=int,choices=(1,2,3,4,8))
    opts=ap.parse_args()
    b=opts.log.read_bytes()
    log=b.decode('utf-16' if b[:2] in (b'\xff\xfe',b'\xfe\xff') else 'utf-8-sig',errors='replace')
    try:print(check(log,opts.gb))
    except ValueError as err:
        print('未确认通过。'+str(err)+'。')
        sys.exit(1)
