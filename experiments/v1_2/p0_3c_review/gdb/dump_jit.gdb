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
import gdb, os
inf=gdb.selected_inferior()
base=0x7ffff7787000
data=inf.read_memory(base,0x20000).tobytes()
open(os.environ.get('DUMP_OUT','/tmp/jit.bin'),'wb').write(data)
print('dumped',len(data),'base',hex(base))
gdb.execute('kill')
end
quit
