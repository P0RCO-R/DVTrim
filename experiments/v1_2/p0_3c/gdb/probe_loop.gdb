set pagination off
set confirm off
set breakpoint pending on
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/cmtest/vramp.tif /mnt/data/DV/work/v1_2/p0_3c_tone/out/probeloop.tif --source-format "rgb bt2020 pq u16 full 1920x1080 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 1920x1080 24fps" --targ 1 --disable-gpu
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb, struct
gdb.execute('delete breakpoints')
class Entry(gdb.Breakpoint):
    def __init__(self): super().__init__('*0x7ffff7788270', gdb.BP_HARDWARE_BREAKPOINT)
    def stop(self):
        self.enabled=False
        print('ENTRY rsi=%d'%int(gdb.parse_and_eval('$rsi')))
        gdb.Breakpoint('*0x7ffff7788a65')
        return False
Entry()
end
continue
python
import gdb, struct
inf=gdb.selected_inferior()
def reg(n): return int(gdb.parse_and_eval('$'+n))
rsp=reg('rsp'); rdx=reg('rdx'); rax=reg('rax')
print('AT 8a65: rax=%d rcx=%d r8=0x%x r9=0x%x rdx=0x%x rsi=0x%x'%(rax,reg('rcx'),reg('r8'),reg('r9'),rdx,reg('rsi')))
print('  [rsp+0x78]=%d [rsp+0xeb0]=%d'%(struct.unpack('<q',inf.read_memory(rsp+0x78,8).tobytes())[0], struct.unpack('<q',inf.read_memory(rsp+0xeb0,8).tobytes())[0]))
print('  I[rax]=%r'%struct.unpack('<f',inf.read_memory(rdx+rax*4,4).tobytes())[0])
print('  r8val=%r'%struct.unpack('<f',inf.read_memory(reg('r8')+rax*4,4).tobytes())[0])
gdb.execute('kill')
end
quit
