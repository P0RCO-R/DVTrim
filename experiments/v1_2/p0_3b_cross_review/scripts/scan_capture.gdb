set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set environment CUDA_VISIBLE_DEVICES ""
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/cm_lut_inverse_fallback/data/scanAll.tif /mnt/data/DV/work/cm_lut_inverse_fallback/out/scanAllGdb.tif --source-format "rgb bt2020 pq u16 full 1024x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 1024x64 24fps" --targ 1 --disable-gpu
python
import gdb, struct, json
import numpy as np
ST={'base':None,'A':None,'frac':[], 'z':[]}
def rd(inf,addr,n): return inf.read_memory(addr,n).tobytes()
def xmm4(reg):
    try:
        v=gdb.parse_and_eval('$'+reg); return (float(v['v4_float'][0]), float(v['v4_float'][1]))
    except Exception: return (None,None)
class AEntry(gdb.Breakpoint):
    def stop(self):
        inf=gdb.selected_inferior()
        if int(gdb.parse_and_eval('$rsi'))!=0: return False
        rdx=int(gdb.parse_and_eval('$rdx'))
        qs=struct.unpack('<16Q', rd(inf,rdx,0x80))
        ST['A']=dict(ain=qs[7],width=struct.unpack('<i',rd(inf,rdx+0x40,4))[0])
        print('AENTRY',ST['A']); return False
class Fr(gdb.Breakpoint):
    def stop(self):
        inf=gdb.selected_inferior()
        rsp=int(gdb.parse_and_eval('$rsp'))
        try: ptr=struct.unpack('<Q', rd(inf,rsp+0x58,8))[0]
        except Exception: return False
        a=ST['A']; rel=ptr-a['ain']-4
        if rel<0 or rel%6: return False
        pix=rel//6
        x19=xmm4('xmm19'); x15=xmm4('xmm15')
        ST['frac'].append((pix, x19[0], x19[1], x15[0]))
        return False
class Z(gdb.Breakpoint):
    def stop(self):
        inf=gdb.selected_inferior()
        rsp=int(gdb.parse_and_eval('$rsp'))
        try: ptr=struct.unpack('<Q', rd(inf,rsp+0x58,8))[0]
        except Exception: return False
        a=ST['A']; rel=ptr-a['ain']-4
        if rel<0 or rel%6: return False
        pix=rel//6
        ST['z'].append((pix, xmm4('xmm0')[0], xmm4('xmm1')[0], xmm4('xmm2')[0]))
        return False
class Mprot(gdb.Breakpoint):
    def stop(self):
        try: a=int(gdb.parse_and_eval('$rdi')); l=int(gdb.parse_and_eval('$rsi')); p=int(gdb.parse_and_eval('$rdx'))
        except Exception: return False
        if l==0x20000 and p==5:
            ST['base']=a; print('JITBASE',hex(a))
            AEntry('*'+hex(a)); Fr('*'+hex(a+0xd30)); Z('*'+hex(a+0x11e3))
            self.enabled=False
        return False
Mprot('mprotect', internal=False)
end
run
python
np.save('/mnt/data/DV/work/cm_lut_inverse_fallback/data/scan_frac.npy', np.array(ST['frac'],dtype=np.float64))
np.save('/mnt/data/DV/work/cm_lut_inverse_fallback/data/scan_z.npy', np.array(ST['z'],dtype=np.float64))
print('DONE', len(ST['frac']), len(ST['z']))
end
quit
