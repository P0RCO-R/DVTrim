set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3a_review/inputs/newcases.tif /mnt/data/DV/work/v1_2/p0_3a_review/out/gdb_patch_lut1.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb, struct
import numpy as np
gdb.execute('delete breakpoints')
STATE={}
class A(gdb.Breakpoint):
    def __init__(self): super().__init__('*%d'%0x7ffff7787000, gdb.BP_HARDWARE_BREAKPOINT, internal=False)
    def stop(self):
        inf=gdb.selected_inferior()
        rdx=int(gdb.parse_and_eval('$rdx'))
        qs=struct.unpack('<16Q',inf.read_memory(rdx,0x80).tobytes())
        STATE['lut1']=qs[1]; STATE['aout']=qs[6]; STATE['width']=struct.unpack('<i',inf.read_memory(rdx+0x40,4).tobytes())[0]
        STATE['pstride']=struct.unpack('<i',inf.read_memory(rdx+0x50,4).tobytes())[0]
        v=np.frombuffer(inf.read_memory(qs[1],944*4).tobytes(),dtype='<f4').copy()
        STATE['lut1_orig0']=float(v[0]); STATE['lut1_orig100']=float(v[100])
        v2=(v+np.float32(0.05)).astype('<f4')
        inf.write_memory(qs[1], v2.tobytes())
        print('PATCHED LUT1 +0.05: orig0',STATE['lut1_orig0'],'->',float(v2[0]))
        self.delete()
        B()
        return False
class B(gdb.Breakpoint):
    def __init__(self): super().__init__('*%d'%0x7ffff7788270, gdb.BP_HARDWARE_BREAKPOINT, internal=False)
    def stop(self):
        inf=gdb.selected_inferior()
        w=STATE['width']; ps=STATE['pstride']
        planes=[]
        for k in range(3):
            base=STATE['aout']+k*ps*4
            planes.append(np.frombuffer(inf.read_memory(base,w*4).tobytes(),dtype='<f4').copy())
        np.save('/mnt/data/DV/work/v1_2/p0_3a_review/data/patch/lut1_shift_row0.npy',np.stack(planes))
        print('B: saved row0')
        return False
A()
gdb.execute('continue')
end
