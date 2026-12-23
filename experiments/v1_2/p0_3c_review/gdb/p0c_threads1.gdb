set pagination off
set confirm off
set breakpoint pending on
set args -m $P03C_XML $P03C_INPUT $P03C_OUTPUT --source-format "rgb bt2020 pq u16 full 1920x1080 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 1920x1080 24fps" --targ 1 --disable-gpu --threads 1
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb, os, struct
gdb.execute('delete breakpoints')
OUT=os.environ.get('P03C_CAP','/tmp/cap.txt')
f=open(OUT,'w')
def p(*a):
    s=' '.join(str(x) for x in a); print(s); f.write(s+'\n'); f.flush()
CAPS=[0x7ffff7788a9f,0x7ffff7788b3f,0x7ffff7788c3e,0x7ffff7788de8,0x7ffff7788e00,0x7ffff7788f32,0x7ffff7789004,0x7ffff778907b,0x7ffff7789089,0x7ffff77890a3,0x7ffff7789130,0x7ffff77891f7,0x7ffff778927c,0x7ffff7789285,0x7ffff77892dc,0x7ffff77892e4]
class Cap(gdb.Breakpoint):
    def __init__(self,addr):
        super().__init__('*%d'%addr, gdb.BP_BREAKPOINT, internal=False)
        self.addr=addr
    def stop(self):
        self.enabled=False
        inf=gdb.selected_inferior()
        def rd(addr,n=4):
            return inf.read_memory(addr,n).tobytes()
        def f32(addr): return struct.unpack('<f',rd(addr))[0]
        def ymmf(name):
            try:
                v=gdb.parse_and_eval('$%s.v8_float'%name)
                return [float(v[i]) for i in range(8)]
            except Exception as e:
                return 'ERR:%s'%e
        p('=== HIT 0x%x rip=0x%x'%(self.addr,int(gdb.parse_and_eval('$rip'))))
        if self.addr==0x7ffff7788a9f:
            rdx=int(gdb.parse_and_eval('$rdx'))
            p('rdx=0x%x'%rdx)
            for off,nm in [(0x24,'sor'),(0x28,'c1'),(0x2c,'c2'),(0x30,'c3'),(0x34,'slope'),(0x38,'offset'),(0x3c,'power'),(0x40,'chromaWeight'),(0x44,'edgeWeight'),(0x48,'targetMax')]:
                p('  param+0x%02x %s = %r'%(off,nm,f32(rdx+off)))
            p('ymm0 I_adj', ymmf('ymm0'))
            rsp=int(gdb.parse_and_eval('$rsp'))
            p('  [rsp+0xa0] P = %r'%f32(rsp+0xa0))
            p('  [rsp+0x120] T = %r'%f32(rsp+0x120))
            p('  [rsp+0xe0] I_adj_mem = %r'%f32(rsp+0xe0))
        if self.addr==0x7ffff7788b3f:
            for r in ['rsi','rdi','r14','r13']:
                a=int(gdb.parse_and_eval('$'+r))
                p('  %s=0x%x val=%r'%(r,a,f32(a)))
            p('ymm4 t', ymmf('ymm4'))
        if self.addr==0x7ffff7788c3e:
            p('ymm6 fastln', ymmf('ymm6'))
            p('ymm5', ymmf('ymm5'))
            p('ymm4', ymmf('ymm4'))
        if self.addr==0x7ffff7788de8:
            p('ymm4 x_pow', ymmf('ymm4'))
            p('ymm1 c2?', ymmf('ymm1'))
            rsp=int(gdb.parse_and_eval('$rsp'))
            for off,nm in [(0x570,'c2'),(0x670,'c1'),(0x380,'c3'),(0x7a0,'power')]:
                p('  [rsp+0x%x] %s = %r'%(off,nm,f32(rsp+off)))
        if self.addr==0x7ffff7788e00:
            p('ymm1 rational', ymmf('ymm1'))
        if self.addr==0x7ffff7788f32:
            p('ymm4 ln_rat', ymmf('ymm4'))
            p('ymm0', ymmf('ymm0'))
            p('ymm12', ymmf('ymm12'))
        if self.addr==0x7ffff7789004:
            p('ymm8 cbrt', ymmf('ymm8'))
            p('ymm4', ymmf('ymm4'))
        if self.addr==0x7ffff778907b:
            p('ymm1 z', ymmf('ymm1'))
        if self.addr==0x7ffff7789089:
            p('ymm1 y_raw', ymmf('ymm1'))
        if self.addr==0x7ffff77890a3:
            p('ymm4 y_clamped', ymmf('ymm4'))
        if self.addr==0x7ffff7789130:
            p('ymm4 power_ln', ymmf('ymm4'))
            rsp=int(gdb.parse_and_eval('$rsp'))
            p('  [rsp+0x7a0] power = %r'%f32(rsp+0x7a0))
        if self.addr==0x7ffff778927c:
            p('ymm2 P_gain', ymmf('ymm2'))
            p('ymm3 gain*edge', ymmf('ymm3'))
            p('ymm1 If', ymmf('ymm1'))
        if self.addr==0x7ffff7789285:
            p('ymm2 P_gain', ymmf('ymm2'))
            p('ymm0 T_gain', ymmf('ymm0'))
            p('ymm3 gain*edge', ymmf('ymm3'))
        if self.addr==0x7ffff77892dc:
            p('ymm3 final_scale', ymmf('ymm3'))
            p('ymm2 P_gain', ymmf('ymm2'))
            rsp=int(gdb.parse_and_eval('$rsp'))
            p('  [rsp+0xb90] = %r'%f32(rsp+0xb90))
            p('  [rsp+0xbb0] = %r'%f32(rsp+0xbb0))
        if self.addr==0x7ffff77892e4:
            p('ymm4 P_scaled', ymmf('ymm4'))
            p('ymm0 T_scaled', ymmf('ymm0'))
            p('ymm3 final_scale', ymmf('ymm3'))
        if self.addr==0x7ffff77891f7:
            p('ymm1?', ymmf('ymm1'))
            p('ymm4?', ymmf('ymm4'))
            p('ymm0?', ymmf('ymm0'))
        return False
class Entry(gdb.Breakpoint):
    def __init__(self):
        super().__init__('*0x7ffff7788270', gdb.BP_HARDWARE_BREAKPOINT)
    def stop(self):
        self.enabled=False
        p('ENTRY rsi=%d rdx=0x%x'%(int(gdb.parse_and_eval('$rsi')),int(gdb.parse_and_eval('$rdx'))))
        for a in CAPS:
            Cap(a)
        return False
Entry()
end
continue
python
f.close()
end
quit
