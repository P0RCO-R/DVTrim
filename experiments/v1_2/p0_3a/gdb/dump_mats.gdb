set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3a_input/inputs/cases.tif /mnt/data/DV/work/v1_2/p0_3a_input/out/gdb_mats.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb, struct, json
gdb.execute('delete breakpoints')
class A(gdb.Breakpoint):
    def __init__(self):
        super().__init__('*%d' % 0x7ffff7787000, gdb.BP_HARDWARE_BREAKPOINT, internal=False)
    def stop(self):
        inf=gdb.selected_inferior()
        rdx=int(gdb.parse_and_eval('$rdx'))
        qs=struct.unpack('<16Q',inf.read_memory(rdx,0x80).tobytes())
        out={}
        for i,name in [(3,'rgb2xyz'),(4,'xyz2lms'),(5,'ipt')]:
            vals=struct.unpack('<9f',inf.read_memory(qs[i],36).tobytes())
            out[name]=[float(v) for v in vals]
        out['lut0']=qs[0]; out['lut1']=qs[1]; out['lut2']=qs[2]
        json.dump(out, open('/mnt/data/DV/work/v1_2/p0_3a_input/data/mats.json','w'), indent=1)
        print('MATS', out)
        return True
A()
gdb.execute('continue')
end
quit
