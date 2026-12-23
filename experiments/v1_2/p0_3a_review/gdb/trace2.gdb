set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3a_review/inputs/newcases.tif /mnt/data/DV/work/v1_2/p0_3a_review/out/gdb_trace2.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb, struct, json
gdb.execute('delete breakpoints')
STATE = {}
XMM = ['xmm0','xmm1','xmm2','xmm10','xmm19','xmm21','xmm25','xmm14','xmm12','xmm13']
SLOTS = [-0x38,-0x34,-0x3c,-0x44,-0x48,-0x40,-0x50,-0x54,-0x4c,0xc0,0xb0,0x140,0x130]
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
        self.delete()
        for a in [0x7ffff7787e2e, 0x7ffff7787e3b, 0x7ffff7787e47, 0x7ffff77881e3]:
            Trace(a)
        print('AENTRY inp', hex(STATE['inp']), 'width', STATE['width'])
        return False
class Trace(gdb.Breakpoint):
    def __init__(self, addr):
        super().__init__('*%d' % addr, gdb.BP_HARDWARE_BREAKPOINT, internal=False)
        self.addr = addr
    def stop(self):
        rsp = int(gdb.parse_and_eval('$rsp'))
        inf = gdb.selected_inferior()
        ptr = struct.unpack('<Q', inf.read_memory(rsp+0x58, 8).tobytes())[0]
        rel = ptr - STATE['inp'] - 4
        w = STATE['width']
        if rel < 0 or rel % 6 != 0:
            return False
        pix = rel // 6
        if pix >= w:
            return False
        rec = {'x': pix, 'xmm': {rn: xf(rn) for rn in XMM},
               'gpr': {rn: gp(rn) for rn in ['edi','ebp','ebx','esi','eax','ecx','edx']},
               'slot': {('%+d'%s): struct.unpack('<f', inf.read_memory(rsp+s,4).tobytes())[0] for s in SLOTS}}
        STATE.setdefault('rec', {}).setdefault(hex(self.addr), []).append(rec)
        return False
AEntry()
gdb.execute('continue')
json.dump(STATE, open('/mnt/data/DV/work/v1_2/p0_3a_review/data/trace2.json','w'))
print('TRACE2 DONE counts', {k: len(v) for k,v in STATE.get('rec',{}).items()})
end
