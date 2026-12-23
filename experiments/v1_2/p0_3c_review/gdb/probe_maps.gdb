set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3c_tone/data/ca.tif /mnt/data/DV/work/v1_2/p0_3c_review/out/probe.tif --source-format "rgb bt2020 pq u16 full 1920x1080 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 1920x1080 24fps" --targ 1 --disable-gpu --threads 1
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb, re
inf=gdb.selected_inferior()
pid=inf.pid
print('PID',pid)
maps=open('/proc/%d/maps'%pid).read()
for line in maps.splitlines():
    if 'rwxp' in line or 'r-xp' in line:
        a=int(line.split('-')[0],16); b=int(line.split('-')[1].split()[0],16)
        if a>0x700000000000:
            print('MAP',line[:80], 'size=0x%x'%(b-a))
print('bytes@7000:', inf.read_memory(0x7ffff7787000,16).tobytes().hex())
print('bytes@8270:', inf.read_memory(0x7ffff7788270,16).tobytes().hex())
# search the 4MB around 0x7ffff7787000 for a distinctive tone-chain byte signature:
# 0x8a65: c4 c1 7c 10 0c 81  (vmovups ymm1,[r9+rax*4])
sig=bytes.fromhex('c4c17c100c81')
base=0x7ffff7787000
data=inf.read_memory(base,0x30000).tobytes()
i=0; hits=[]
while True:
    i=data.find(sig,i)
    if i<0: break
    hits.append(base+i); i+=1
print('sig hits:', [hex(x) for x in hits])
gdb.execute('kill')
end
quit
