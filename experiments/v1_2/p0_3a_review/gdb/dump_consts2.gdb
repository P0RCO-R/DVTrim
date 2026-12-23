set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3a_review/inputs/newcases.tif /mnt/data/DV/work/v1_2/p0_3a_review/out/gdb_consts2.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb, struct
gdb.execute('delete breakpoints')
class A(gdb.Breakpoint):
    def __init__(self): super().__init__('*%d'%0x7ffff7787000, gdb.BP_HARDWARE_BREAKPOINT, internal=False)
    def stop(self):
        self.delete(); T(); return False
class T(gdb.Breakpoint):
    def __init__(self): super().__init__('*%d'%0x7ffff7787d30, gdb.BP_HARDWARE_BREAKPOINT, internal=False)
    def stop(self):
        inf=gdb.selected_inferior()
        buf=inf.read_memory(0x7ffff7785000,0x200).tobytes()
        open('/mnt/data/DV/work/v1_2/p0_3a_review/data/consts_live.bin','wb').write(buf)
        vals=struct.unpack('<128f',buf)
        for i in range(0,128,4):
            print('0x%04x:'%(0x5000+i*4), ['%.9g'%v for v in vals[i:i+4]], [hex(struct.unpack('<I',struct.pack('<f',v))[0]) for v in vals[i:i+4]])
        gdb.execute('kill')
        return True
A()
gdb.execute('continue')
end
quit
