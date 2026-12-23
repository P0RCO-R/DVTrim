set pagination off
set confirm off
set breakpoint pending on
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/cmtest/vramp.tif /mnt/data/DV/work/v1_2/p0_3c_tone/out/rampifout.tif --source-format "rgb bt2020 pq u16 full 1920x1080 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 1920x1080 24fps" --targ 1 --disable-gpu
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
        bp=gdb.Breakpoint('*0x7ffff77891f7')
        bp.ignore_count=239
        globals()['bp']=bp
        return False
Entry()
end
continue
python
import gdb, numpy as np, os
N=int(os.environ.get('P03C_N','1080'))
vals=[]
for i in range(N):
    v=gdb.parse_and_eval('$ymm4.v8_float')
    vals.append(float(v[0]))
    if i < N-1:
        bp.ignore_count=239
        gdb.execute('continue')
np.save(os.environ.get('P03C_OUT','/tmp/ramp_if.npy'), np.array(vals,dtype=np.float32))
print('saved',N,'values; first',vals[:5],'last',vals[-1])
gdb.execute('kill')
end
quit
