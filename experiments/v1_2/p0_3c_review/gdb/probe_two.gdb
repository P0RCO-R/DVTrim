set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3c_tone/data/ca.tif /mnt/data/DV/work/v1_2/p0_3c_review/out/probe.tif --source-format "rgb bt2020 pq u16 full 1920x1080 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 1920x1080 24fps" --targ 1 --disable-gpu --threads 1
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb, struct
gdb.execute('delete breakpoints')
def f32reg(reg,idx=0):
    v=gdb.parse_and_eval('$%s.v8_float'%reg); return float(v[idx])
class B1(gdb.Breakpoint):
    def __init__(self,a,reg,tag): super().__init__('*%d'%a); self.reg=reg; self.tag=tag; self.n=0
    def stop(self):
        self.n+=1
        if self.n<=2:
            print('HIT %s n=%d reg=%s val=%r rdx=0x%x'%(self.tag,self.n,self.reg,f32reg(self.reg),int(gdb.parse_and_eval('$rdx'))))
        return False
class Entry(gdb.Breakpoint):
    def __init__(self): super().__init__('*0x7ffff7788270', gdb.BP_HARDWARE_BREAKPOINT)
    def stop(self):
        self.enabled=False
        print('ENTRY rsi=%d rdx=0x%x'%(int(gdb.parse_and_eval('$rsi')),int(gdb.parse_and_eval('$rdx'))))
        B1(0x7ffff7788a9f,'ymm0','A_Iadj')
        B1(0x7ffff779d7fb,'ymm1','B_Iadj')
        B1(0x7ffff77891f7,'ymm4','A_If')
        B1(0x7ffff779df21,'ymm8','B_If')
        return False
Entry()
end
continue
python
print('done')
gdb.execute('kill')
end
quit
