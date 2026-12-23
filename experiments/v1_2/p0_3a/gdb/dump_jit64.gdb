set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3a_input/inputs/cases.tif /mnt/data/DV/work/v1_2/p0_3a_input/out/gdb_dump.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb
gdb.execute('delete breakpoints')
class A(gdb.Breakpoint):
    def __init__(self):
        super().__init__('*%d' % 0x7ffff7787000, gdb.BP_HARDWARE_BREAKPOINT, internal=False)
    def stop(self):
        inf=gdb.selected_inferior()
        d=inf.read_memory(0x7ffff7787000, 0x1300).tobytes()
        open('/mnt/data/DV/work/v1_2/p0_3a_input/data/jit64.bin','wb').write(d)
        print('DUMPED', len(d))
        return True
A()
gdb.execute('continue')
end
quit
