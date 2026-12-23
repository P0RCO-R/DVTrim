set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3c_review/inputs/parity.tif /mnt/data/DV/work/v1_2/p0_3c_review/out/parity.tif --source-format "rgb bt2020 pq u16 full 1920x1080 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 1920x1080 24fps" --targ 1 --disable-gpu --threads 1
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb
gdb.execute('delete breakpoints')
ADDRS=[0x7ffff7788a8c,0x7ffff778a982,0x7ffff778c515,0x7ffff778e09b,0x7ffff778fc92,0x7ffff7792d90,0x7ffff7798143,0x7ffff779b102,0x7ffff779d7ee,0x7ffff779f29c]
class Cap(gdb.Breakpoint):
    def __init__(self,a): super().__init__('*%d'%a); self.a=a; self.n=0; self.first=None
    def stop(self):
        self.n+=1
        if self.first is None:
            self.first=(int(gdb.parse_and_eval('$rip')),)
        return False
class Entry(gdb.Breakpoint):
    def __init__(self): super().__init__('*0x7ffff7788270', gdb.BP_HARDWARE_BREAKPOINT)
    def stop(self):
        self.enabled=False
        for a in ADDRS: Cap(a)
        return False
Entry()
end
continue
python
for b in gdb.breakpoints():
    if isinstance(b,Cap): print('SQRT 0x%x hits=%d'%(b.a,b.n))
gdb.execute('kill')
end
quit
