set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set environment CUDA_VISIBLE_DEVICES ""
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/cm_lut_inverse_fallback/data/fallback_probe.tif /mnt/data/DV/work/cm_lut_inverse_fallback/out/equality_tst.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu
python
import gdb, struct
ST={'base':None,'A':None,'n':0,'kread':None}
def rd(inf,addr,n): return inf.read_memory(addr,n).tobytes()
class AEntry(gdb.Breakpoint):
    def stop(self):
        inf=gdb.selected_inferior()
        if int(gdb.parse_and_eval('$rsi'))!=0: return False
        rdx=int(gdb.parse_and_eval('$rdx')); qs=struct.unpack('<16Q', rd(inf,rdx,0x80))
        ST['A']=dict(ain=qs[7],width=struct.unpack('<i',rd(inf,rdx+0x40,4))[0]); print('AENTRY',ST['A']); return False
class KRead(gdb.Breakpoint):
    def stop(self):
        try: kv=gdb.parse_and_eval('$k1')
        except Exception as e: kv=str(e)
        try: kv2=gdb.parse_and_eval('$k2')
        except Exception as e: kv2=str(e)
        print('KREAD k1',kv,'k2',kv2)
        ST['kread']=(str(kv),str(kv2)); self.enabled=False
        return False
class Mprot(gdb.Breakpoint):
    def stop(self):
        try: a=int(gdb.parse_and_eval('$rdi')); l=int(gdb.parse_and_eval('$rsi')); p=int(gdb.parse_and_eval('$rdx'))
        except Exception: return False
        if l==0x20000 and p==5:
            ST['base']=a; print('JITBASE',hex(a)); AEntry('*'+hex(a)); KRead('*'+hex(a+0xd5e)); self.enabled=False
        return False
Mprot('mprotect', internal=False)
end
run
quit
