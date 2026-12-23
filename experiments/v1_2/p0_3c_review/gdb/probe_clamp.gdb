set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/field_6.xml $P03CR_INPUT $P03CR_OUTPUT --source-format "rgb bt2020 pq u16 full 1920x1080 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 1920x1080 24fps" --targ 1 --disable-gpu --threads 1
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb, struct, json, os
gdb.execute('delete breakpoints')
RES={}
def ymm(reg):
    v=gdb.parse_and_eval('$%s.v8_float'%reg); return [float(v[i]) for i in range(8)]
class Cap(gdb.Breakpoint):
    def __init__(self,a,reg,tag): super().__init__('*%d'%a); self.reg=reg; self.tag=tag
    def stop(self):
        self.enabled=False
        RES[self.tag]={'reg':self.reg,'v':ymm(self.reg)}
        json.dump(RES,open(os.environ.get('P03CR_CAP','/tmp/clamp.json'),'w'))
        return False
class Entry(gdb.Breakpoint):
    def __init__(self): super().__init__('*0x7ffff7788270', gdb.BP_HARDWARE_BREAKPOINT)
    def stop(self):
        self.enabled=False
        # A chain: after vbroadcastss -> ymm3 is the upper clamp; ymm10 is the lower clamp
        Cap(0x7ffff7788aad,'ymm3','A_upper')
        Cap(0x7ffff7788ab1,'ymm10','A_lower')
        Cap(0x7ffff7788a9f,'ymm0','A_I_adj')
        # B (odd) chain
        Cap(0x7ffff778a9a6,'ymm21','B_upper')
        Cap(0x7ffff778a9b0,'ymm0','B_lower')
        return False
Entry()
end
continue
python
import gdb
try: gdb.execute('kill')
except Exception: pass
end
quit
