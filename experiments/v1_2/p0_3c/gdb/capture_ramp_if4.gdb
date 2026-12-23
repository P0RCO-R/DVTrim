set pagination off
set confirm off
set breakpoint pending on
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/cmtest/vramp.tif /mnt/data/DV/work/v1_2/p0_3c_tone/out/rampifout.tif --source-format "rgb bt2020 pq u16 full 1920x1080 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 1920x1080 24fps" --targ 1 --disable-gpu --threads 1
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
        inf=gdb.selected_inferior()
        rdx=int(gdb.parse_and_eval('$rdx'))
        import struct
        globals()['IBASE']=struct.unpack('<Q',inf.read_memory(rdx+0x10,8).tobytes())[0]
        print('IBASE=0x%x'%IBASE)
        bp=gdb.Breakpoint('*0x7ffff77891f7')
        bp.ignore_count=15
        globals()['bp']=bp
        return False
Entry()
end
continue
python
import gdb, numpy as np, os, struct
N=int(os.environ.get('P03C_N','200'))
inf=gdb.selected_inferior()
vals=[]; offs=[]
for i in range(N):
    v=gdb.parse_and_eval('$ymm4.v8_float')
    rsp=int(gdb.parse_and_eval('$rsp'))
    rdxs=struct.unpack('<Q',inf.read_memory(rsp+0x4e0,8).tobytes())[0]
    off=(rdxs-IBASE)//4
    vals.append(float(v[0])); offs.append(off)
    if i < N-1:
        bp.ignore_count=15
        gdb.execute('continue')
np.save(os.environ.get('P03C_OUT','/tmp/ramp_if3.npy'), np.array(vals,dtype=np.float32))
np.save(os.environ.get('P03C_OUT','/tmp/ramp_if3.npy').replace('.npy','_off.npy'), np.array(offs,dtype=np.int64))
print('saved',N,'first rows',[o//1920 for o in offs[:20]])
print('first cols',[(o%1920)//128 for o in offs[:20]])
gdb.execute('kill')
end
quit
