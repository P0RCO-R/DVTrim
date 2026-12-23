set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3a_input/inputs/cases.tif /mnt/data/DV/work/v1_2/p0_3a_input/out/gdb_trace.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb, struct, json
gdb.execute('delete breakpoints')
STATE = {}
XMM = ['xmm0','xmm1','xmm2','xmm10','xmm12','xmm13','xmm14','xmm15','xmm16','xmm18','xmm26','xmm31']
def xf(reg):
    try:
        v = gdb.parse_and_eval('$'+reg)
        return [float(v['v4_float'][k]) for k in range(4)]
    except Exception:
        return None
def gp(reg):
    try:
        return int(gdb.parse_and_eval('$'+reg)) & 0xffffffff
    except Exception:
        return None
class AEntry(gdb.Breakpoint):
    def __init__(self):
        super().__init__('*%d' % 0x7ffff7787000, gdb.BP_HARDWARE_BREAKPOINT, internal=False)
    def stop(self):
        inf = gdb.selected_inferior()
        rdx = int(gdb.parse_and_eval('$rdx'))
        qs = struct.unpack('<16Q', inf.read_memory(rdx, 0x80).tobytes())
        STATE['inp'] = qs[7]; STATE['out'] = qs[6]
        STATE['width'] = struct.unpack('<i', inf.read_memory(rdx+0x40,4).tobytes())[0]
        STATE['first_rsi'] = int(gdb.parse_and_eval('$rsi'))
        self.delete()
        for a in [0x7ffff7787d30, 0x7ffff7787d99, 0x7ffff77881e3]:
            Trace(a)
        print('AENTRY inp', hex(STATE['inp']), 'width', STATE['width'], 'first rsi', STATE['first_rsi'])
        return False
class Trace(gdb.Breakpoint):
    def __init__(self, addr):
        super().__init__('*%d' % addr, gdb.BP_HARDWARE_BREAKPOINT, internal=False)
        self.addr = addr
    def stop(self):
        rsp = int(gdb.parse_and_eval('$rsp'))
        rdi = struct.unpack('<Q', gdb.selected_inferior().read_memory(rsp+0x58, 8).tobytes())[0]
        rel = rdi - STATE['inp'] - 4
        w = STATE['width']
        if rel < 0 or rel % 6 != 0:
            return False
        pix = rel // 6
        row = pix // w; x = pix % w
        if row != 0:
            return False
        rec = {'x': x, 'xmm': {rn: xf(rn) for rn in XMM},
               'gpr': {rn: gp(rn) for rn in ['ebp','ebx','esi','r9d','eax','ecx','edx']}}
        STATE.setdefault('rec', {}).setdefault(hex(self.addr), []).append(rec)
        return False
AEntry()
gdb.execute('continue')
json.dump(STATE, open('/mnt/data/DV/work/v1_2/p0_3a_input/data/trace_corr.json','w'))
print('TRACE DONE counts', {k: len(v) for k,v in STATE.get('rec',{}).items()})
end
