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
CAP = os.environ.get('P03CR_CAP', '/tmp/cap.json')
RES = {'entry': {}, 'points': {}}
def f32(addr):
    return struct.unpack('<f', gdb.selected_inferior().read_memory(addr, 4).tobytes())[0]
def ymm(reg):
    try:
        v = gdb.parse_and_eval('$%s.v8_float' % reg)
        return [float(v[i]) for i in range(8)]
    except Exception as e:
        return 'ERR:%s' % e
def save():
    json.dump(RES, open(CAP, 'w'), indent=1)
def stackvals(rsp, offs):
    return {name: f32(rsp + off) for off, name in offs}
# A chain (even rows) capture points: name -> (addr, reg, extra stack slots)
A_PTS = {
 'I_adj':      (0x7ffff7788a9f, 'ymm0', [(0xa0,'P'),(0x120,'T'),(0xe0,'I_adj_mem')]),
 't':          (0x7ffff7788b3f, 'ymm4', []),
 'fast_ln':    (0x7ffff7788c3e, 'ymm6', [(0x8c0,'sor_slot')]),
 'x':          (0x7ffff7788de8, 'ymm4', [(0x570,'c2'),(0x670,'c1'),(0x380,'c3'),(0x7a0,'power')]),
 'rational':   (0x7ffff7788e00, 'ymm1', []),
 'ln_rat':     (0x7ffff7788f32, 'ymm4', []),
 'cbrt':       (0x7ffff7789004, 'ymm8', []),
 'z':          (0x7ffff778907b, 'ymm1', []),
 'y_raw':      (0x7ffff7789089, 'ymm1', []),
 'y_clamped':  (0x7ffff77890a3, 'ymm4', []),
 'ln_y':       (0x7ffff7789130, 'ymm4', [(0x7a0,'power')]),
 'If':         (0x7ffff77891f7, 'ymm4', []),
 'P_gain':     (0x7ffff778927c, 'ymm2', []),
 'T_gain':     (0x7ffff7789285, 'ymm0', []),
 'scale':      (0x7ffff77892dc, 'ymm3', [(0xb90,'scale32'),(0xbb0,'targetMax')]),
 'P_scaled':   (0x7ffff77892e4, 'ymm4', []),
}
# B chain (odd rows, 0x778a982): name -> (addr, reg, extra stack slots)
# capture at the instruction AFTER the producing op (pre-exec value = result)
B_PTS = {
 'I_adj':      (0x7ffff778a99d, 'ymm1', []),
 'fast_ln':    (0x7ffff778aaa5, 'ymm6', [(0x8c0,'sor_slot')]),
 'x':          (0x7ffff778ab74, 'ymm8', [(0x570,'c2'),(0x670,'c1'),(0x380,'c3'),(0x7a0,'power')]),
 'rational':   (0x7ffff778abf9, 'ymm1', []),
 'ln_rat':     (0x7ffff778ac97, 'ymm6', []),
 'cbrt':       (0x7ffff778ad14, 'ymm10', []),
 'z':          (0x7ffff778ad51, 'ymm1', []),
 'y_raw':      (0x7ffff778ad64, 'ymm1', []),
 'y_clamped':  (0x7ffff778ad6c, 'ymm6', []),
 'ln_y':       (0x7ffff778ae02, 'ymm6', [(0x7a0,'power')]),
 'If':         (0x7ffff778aeb5, 'ymm6', []),
}
class Cap(gdb.Breakpoint):
    def __init__(self, addr, reg, extra, tag):
        super().__init__('*%d' % addr)
        self.addr=addr; self.reg=reg; self.extra=extra; self.tag=tag; self.done=False
    def stop(self):
        if self.done: return False
        self.done=True
        self.enabled=False
        rsp=int(gdb.parse_and_eval('$rsp'))
        d={'reg': self.reg, 'v': ymm(self.reg)}
        if self.extra:
            d['stack']=stackvals(rsp, self.extra)
        if self.tag in ('P_scaled',):
            d['T_scaled']=ymm('ymm0')
        if self.tag == 'I_adj' and self.addr==0x7ffff7788a9f:
            d['T_gain_check']=None
        RES['points'][self.tag]=d
        save()
        return False
class Entry(gdb.Breakpoint):
    def __init__(self): super().__init__('*0x7ffff7788270', gdb.BP_HARDWARE_BREAKPOINT)
    def stop(self):
        self.enabled=False
        inf=gdb.selected_inferior(); rdx=int(gdb.parse_and_eval('$rdx'))
        RES['entry']={'rsi':int(gdb.parse_and_eval('$rsi')),'rdx':rdx,
                      'ibase':struct.unpack('<Q',inf.read_memory(rdx+0x10,8).tobytes())[0]}
        save()
        for name,(a,r,ex) in A_PTS.items(): Cap(a,r,ex,'A_'+name)
        for name,(a,r,ex) in B_PTS.items(): Cap(a,r,ex,'B_'+name)
        return False
Entry()
end
continue
python
import gdb
try:
    gdb.execute('kill')
except Exception:
    pass
end
quit
