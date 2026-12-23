set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m $P03CR_XML $P03CR_INPUT $P03CR_OUTPUT --source-format "rgb bt2020 pq u16 full 1920x1080 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 1920x1080 24fps" --targ 1 --disable-gpu --threads 1
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb, struct, json, os
gdb.execute('delete breakpoints')
OUT = os.environ.get('P03CR_CAP', '/tmp/ifcap.json')
RES = {'A': [], 'B': [], 'ibase': None, 'stride': 240}
def f32(addr):
    return struct.unpack('<f', gdb.selected_inferior().read_memory(addr, 4).tobytes())[0]
class IfCap(gdb.Breakpoint):
    def __init__(self, addr, reg, slot, tag):
        super().__init__('*%d' % addr); self.reg=reg; self.slot=slot; self.tag=tag
        self.n=0; self.ignore_count=239
    def stop(self):
        inf=gdb.selected_inferior()
        v=float(gdb.parse_and_eval('$%s.v8_float' % self.reg)[0])
        rsp=int(gdb.parse_and_eval('$rsp'))
        ptr=struct.unpack('<Q',inf.read_memory(rsp+self.slot,8).tobytes())[0]
        off=(ptr-self.ibase)//4
        RES[self.tag].append([int(off//1920), float(v)])
        self.n+=1
        self.ignore_count=239
        return False
class Entry(gdb.Breakpoint):
    def __init__(self): super().__init__('*0x7ffff7788270', gdb.BP_HARDWARE_BREAKPOINT)
    def stop(self):
        self.enabled=False
        inf=gdb.selected_inferior(); rdx=int(gdb.parse_and_eval('$rdx'))
        ib=struct.unpack('<Q',inf.read_memory(rdx+0x10,8).tobytes())[0]
        RES['ibase']=ib
        a=IfCap(0x7ffff77891f7,'ymm4',0x4e0,'A'); a.ibase=ib
        b=IfCap(0x7ffff778aeb5,'ymm6',0x160,'B'); b.ibase=ib
        return False
Entry()
end
continue
python
import json, os
json.dump(RES, open(os.environ.get('P03CR_CAP','/tmp/ifcap.json'),'w'))
print('SAVED A=%d B=%d'%(len(RES['A']),len(RES['B'])))
end
quit
