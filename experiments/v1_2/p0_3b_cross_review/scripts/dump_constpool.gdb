set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set environment CUDA_VISIBLE_DEVICES ""
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/cm_lut_inverse_fallback/data/fallback_probe.tif /mnt/data/DV/work/cm_lut_inverse_fallback/out/dumpc_out.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu
python
import gdb, struct, json
ST={}
def rd(inf,a,n): return inf.read_memory(a,n).tobytes()
class Mprot(gdb.Breakpoint):
    def stop(self):
        try: a=int(gdb.parse_and_eval('$rdi')); l=int(gdb.parse_and_eval('$rsi')); p=int(gdb.parse_and_eval('$rdx'))
        except Exception: return False
        if l==0x20000 and p==5:
            print('JITBASE',hex(a)); inf=gdb.selected_inferior()
            for off in range(-0x2000, -0x2000+0x90, 4):
                try:
                    v=struct.unpack('<f', rd(inf,a+off,4))[0]; u=struct.unpack('<I', rd(inf,a+off,4))[0]
                    if abs(v-1e-4)<1e-9 or abs(v-0.9999)<1e-9: print('CAND off',hex(off),v,hex(u))
                except Exception: pass
            # dump 0x60 and 0x5c
            for off in [0x505c-0x5000, 0x5060-0x5000]:
                v=struct.unpack('<f', rd(inf,a-0x2000+off,4))[0]; print('CHECK',hex(off),v)
            self.enabled=False
        return False
Mprot('mprotect', internal=False)
end
run
quit
