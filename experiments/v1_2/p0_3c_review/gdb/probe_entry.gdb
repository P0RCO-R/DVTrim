set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3c_tone/data/ca.tif /mnt/data/DV/work/v1_2/p0_3c_review/out/probe.tif --source-format "rgb bt2020 pq u16 full 1920x1080 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 1920x1080 24fps" --targ 1 --disable-gpu --threads 1
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb
gdb.execute('delete breakpoints')
class Entry(gdb.Breakpoint):
    def __init__(self): super().__init__('*0x7ffff7788270', gdb.BP_HARDWARE_BREAKPOINT)
    def stop(self):
        self.enabled=False
        return True
Entry()
end
continue
python
import gdb
inf=gdb.selected_inferior(); pid=inf.pid
print('PID',pid,'ENTRY rip=0x%x'%int(gdb.parse_and_eval('$rip')))
print('rsi=%d rdx=0x%x'%(int(gdb.parse_and_eval('$rsi')),int(gdb.parse_and_eval('$rdx'))))
for line in open('/proc/%d/maps'%pid).read().splitlines():
    if '00:00 0' in line and ('rwxp' in line or 'r-xp' in line or 'rw-p' in line):
        print('ANON',line)
print('bytes@8270:', inf.read_memory(0x7ffff7788270,16).tobytes().hex())
base=0x7ffff7787000
data=inf.read_memory(base,0x40000).tobytes()
sig=bytes.fromhex('c4c17c100c81')
i=0; hits=[]
while True:
    i=data.find(sig,i)
    if i<0: break
    hits.append(base+i); i+=1
print('sig hits:', [hex(x) for x in hits])
gdb.execute('kill')
end
quit
