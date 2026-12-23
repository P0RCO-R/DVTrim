set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set environment CUDA_VISIBLE_DEVICES ""
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/cm_lut_inverse_fallback/data/highprobe.tif /mnt/data/DV/work/cm_lut_inverse_fallback/out/highprobe_patch.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu
python
import gdb, struct, os
BASE={'v':None,'A':None,'z':None}
def rd(inf,a,n): return inf.read_memory(a,n).tobytes()
class AEntry(gdb.Breakpoint):
    def stop(self):
        inf=gdb.selected_inferior()
        if int(gdb.parse_and_eval('$rsi'))!=0: return False
        rdx=int(gdb.parse_and_eval('$rdx')); qs=struct.unpack('<16Q', rd(inf,rdx,0x80))
        BASE['A']=dict(ain=qs[7],aout=qs[6],width=struct.unpack('<i',rd(inf,rdx+0x40,4))[0])
        print('AENTRY', BASE['A']); return False
class Z(gdb.Breakpoint):
    def stop(self):
        inf=gdb.selected_inferior()
        rsp=int(gdb.parse_and_eval('$rsp'))
        try: ptr=struct.unpack('<Q', rd(inf,rsp+0x58,8))[0]
        except Exception: return False
        a=BASE['A']; rel=ptr-a['ain']-4
        if rel<0 or rel%6: return False
        pix=rel//6
        if pix!=0: return False
        try: z=float(gdb.parse_and_eval('$xmm1')['v4_float'][0])
        except Exception: z=None
        print('ZFOUND x0 zL=',z)
        return True
class MprotOne(gdb.Breakpoint):
    def stop(self):
        try: a=int(gdb.parse_and_eval('$rdi')); l=int(gdb.parse_and_eval('$rsi')); p=int(gdb.parse_and_eval('$rdx'))
        except Exception: return False
        if l==0x20000 and p==5:
            BASE['v']=a
            off=int(os.environ['PATCH_OFF'],16); val=int(os.environ['PATCH_VAL'],16)
            inf=gdb.selected_inferior(); addr=a-0x2000+off
            inf.write_memory(addr, struct.pack('<I', val))
            print('PATCHED', hex(addr), hex(val), hex(struct.unpack('<I', rd(inf,addr,4))[0]))
            AEntry('*'+hex(a)); Z('*'+hex(a+0x11e3))
            self.enabled=False
        return False
MprotOne('mprotect', internal=False)
end
run
quit
