set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set environment CUDA_VISIBLE_DEVICES ""
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/cm_lut_inverse_fallback/data/fallback_probe.tif /mnt/data/DV/work/cm_lut_inverse_fallback/out/probe_ln_out.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu
python
import gdb, struct, json
ST={'base':None,'A':None,'rec':{}}
def rd(inf,addr,n): return inf.read_memory(addr,n).tobytes()
def xmm4(reg):
    try:
        v=gdb.parse_and_eval('$'+reg); return [float(v['v4_float'][k]) for k in range(4)]
    except Exception: return None
class AEntry(gdb.Breakpoint):
    def stop(self):
        inf=gdb.selected_inferior()
        if int(gdb.parse_and_eval('$rsi'))!=0: return False
        rdx=int(gdb.parse_and_eval('$rdx'))
        qs=struct.unpack('<16Q', rd(inf,rdx,0x80))
        ST['A']=dict(ain=qs[7],width=struct.unpack('<i',rd(inf,rdx+0x40,4))[0])
        print('AENTRY',ST['A'])
        return False
class Tr(gdb.Breakpoint):
    def __init__(self,addr,key,names):
        super().__init__('*'+hex(addr), gdb.BP_HARDWARE_BREAKPOINT, internal=False)
        self.key=key; self.names=names
    def stop(self):
        inf=gdb.selected_inferior()
        rsp=int(gdb.parse_and_eval('$rsp'))
        try: ptr=struct.unpack('<Q', rd(inf,rsp+0x58,8))[0]
        except Exception: return False
        a=ST['A']; rel=ptr-a['ain']-4
        if rel<0 or rel%6: return False
        pix=rel//6; w=a['width']; row=pix//w; x=pix%w
        if row!=0: return False
        ST['rec'].setdefault(self.key,[]).append({'x':x,'xmm':{n:xmm4(n) for n in self.names}})
        return False
class Mprot(gdb.Breakpoint):
    def stop(self):
        try: a=int(gdb.parse_and_eval('$rdi')); l=int(gdb.parse_and_eval('$rsi')); p=int(gdb.parse_and_eval('$rdx'))
        except Exception: return False
        if l==0x20000 and p==5:
            ST['base']=a; print('JITBASE',hex(a))
            AEntry('*'+hex(a))
            Tr(a+0x764,'t2', ['xmm0','xmm15','xmm16','xmm5','xmm31'])
            Tr(a+0xff9,'ln', ['xmm0','xmm10','xmm31'])
            Tr(a+0xac8,'u',  ['xmm0','xmm1','xmm2','xmm19'])
            Tr(a+0xad9,'frac', ['xmm0','xmm1','xmm2','xmm19'])
            self.enabled=False
        return False
Mprot('mprotect', internal=False)
end
run
python
json.dump(ST, open('/mnt/data/DV/work/cm_lut_inverse_fallback/data/probe_ln_state.json','w'), indent=1)
print('DONE', {k:len(v) for k,v in ST.get('rec',{}).items()})
end
quit
