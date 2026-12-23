set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3c_review/inputs/parity.tif /mnt/data/DV/work/v1_2/p0_3c_review/out/parity.tif --source-format "rgb bt2020 pq u16 full 1920x1080 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 1920x1080 24fps" --targ 1 --disable-gpu --threads 1
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb, struct
gdb.execute('delete breakpoints')
class OddCap(gdb.Breakpoint):
    def __init__(self): super().__init__('*0x7ffff778aeb5'); self.n=0; self.seen={}; self.IBASE=None
    def stop(self):
        inf=gdb.selected_inferior()
        v=float(gdb.parse_and_eval('$ymm6.v8_float')[0])
        rsp=int(gdb.parse_and_eval('$rsp'))
        ptr=struct.unpack('<Q',inf.read_memory(rsp+0x160,8).tobytes())[0]
        off=(ptr-self.IBASE)//4
        key=(off//1920, round(v,9))
        self.seen[key]=self.seen.get(key,0)+1
        self.n+=1
        if self.n>=1200:
            print('ODD n=%d pairs=%s'%(self.n, sorted(self.seen.items())[:12]))
            return True
        return False
class Entry(gdb.Breakpoint):
    def __init__(self): super().__init__('*0x7ffff7788270', gdb.BP_HARDWARE_BREAKPOINT)
    def stop(self):
        self.enabled=False
        inf=gdb.selected_inferior(); rdx=int(gdb.parse_and_eval('$rdx'))
        b=struct.unpack('<Q',inf.read_memory(rdx+0x10,8).tobytes())[0]
        print('IBASE=0x%x'%b)
        c=OddCap(); c.IBASE=b
        return False
Entry()
end
continue
python
gdb.execute('kill')
end
quit
