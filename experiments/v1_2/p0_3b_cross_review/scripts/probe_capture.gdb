set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set environment CUDA_VISIBLE_DEVICES ""
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/cm_lut_inverse_fallback/data/fallback_probe.tif /mnt/data/DV/work/cm_lut_inverse_fallback/out/probe_capture_out.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu
python
import gdb, struct, json
import numpy as np

ST = {'base': None, 'A': None, 'B': None, 'trace_7d30': [], 'trace_7d58': [], 'trace_81e3': []}

def rd(inf, addr, n):
    return inf.read_memory(addr, n).tobytes()

def xmm4(reg):
    try:
        v = gdb.parse_and_eval('$'+reg)
        return [float(v['v4_float'][k]) for k in range(4)]
    except Exception:
        return None

def gpr(reg, mask=0xffffffff):
    try: return int(gdb.parse_and_eval('$'+reg)) & mask
    except Exception: return None

class AEntry(gdb.Breakpoint):
    def stop(self):
        inf = gdb.selected_inferior()
        if int(gdb.parse_and_eval('$rsi')) != 0: return False
        rdx = int(gdb.parse_and_eval('$rdx'))
        qs = struct.unpack('<16Q', rd(inf, rdx, 0x80))
        ST['A'] = dict(aout=qs[6], ain=qs[7], lut0=qs[0], lut1=qs[1], lut2=qs[2],
                       width=struct.unpack('<i', rd(inf, rdx+0x40, 4))[0])
        # dump LUT1/LUT2 (1024/1025 floats) and LUT0
        np.save('/mnt/data/DV/work/cm_lut_inverse_fallback/data/probe_lut1.npy',
                np.frombuffer(rd(inf, qs[1], 944*4), dtype='<f4').copy())
        np.save('/mnt/data/DV/work/cm_lut_inverse_fallback/data/probe_lut2.npy',
                np.frombuffer(rd(inf, qs[2], 1025*4), dtype='<f4').copy())
        np.save('/mnt/data/DV/work/cm_lut_inverse_fallback/data/probe_lut0.npy',
                np.frombuffer(rd(inf, qs[0], 932*4), dtype='<f4').copy())
        print('AENTRY width', ST['A']['width'], 'lut1', qs[1], 'lut2', qs[2])
        return False

class BEntry(gdb.Breakpoint):
    def stop(self):
        inf = gdb.selected_inferior()
        if int(gdb.parse_and_eval('$rsi')) != 0: return False
        rdx = int(gdb.parse_and_eval('$rdx'))
        qs = struct.unpack('<16Q', rd(inf, rdx, 0x80))
        ST['B'] = dict(buf=qs[2])
        a = ST['A']
        w = a['width']; out = a['aout']; ps = 4096
        planes = [np.frombuffer(rd(inf, out + k*ps*4, w*4), dtype='<f4').copy() for k in range(3)]
        np.save('/mnt/data/DV/work/cm_lut_inverse_fallback/data/probe_a_row0_planes.npy', np.stack(planes))
        print('B buf==A out', qs[2] == out)
        return True

class Trace(gdb.Breakpoint):
    def __init__(self, addr, key, xmm_names):
        super().__init__('*'+hex(addr), gdb.BP_HARDWARE_BREAKPOINT, internal=False)
        self.addr = addr; self.key = key; self.xmm_names = xmm_names
    def stop(self):
        inf = gdb.selected_inferior()
        rsp = int(gdb.parse_and_eval('$rsp'))
        ptr = struct.unpack('<Q', rd(inf, rsp+0x58, 8))[0]
        a = ST['A']; w = a['width']
        rel = ptr - a['ain'] - 4
        if rel < 0 or rel % 6 != 0: return False
        pix = rel // 6
        row = pix // w; x = pix % w
        if row != 0: return False
        rec = {'x': x, 'xmm': {n: xmm4(n) for n in self.xmm_names},
               'gpr': {n: gpr(n) for n in ['eax','ebx','ecx','edx','esi','edi','ebp','r9d','r10d','r11d','r12d','r13d','r14d','r15d']}}
        ST[self.key].append(rec)
        return False

class Mprotect(gdb.Breakpoint):
    def stop(self):
        try:
            a = int(gdb.parse_and_eval('$rdi')); l = int(gdb.parse_and_eval('$rsi')); prot = int(gdb.parse_and_eval('$rdx'))
        except Exception:
            return False
        if l == 0x20000 and prot == 5:
            ST['base'] = a
            print('JITBASE', hex(a))
            AEntry('*'+hex(a))
            BEntry('*'+hex(a+0x1270))
            Trace(a+0xd30, 'trace_7d30', ['xmm0','xmm1','xmm2','xmm12','xmm13','xmm14','xmm15','xmm16','xmm18','xmm19','xmm21','xmm22','xmm25','xmm26','xmm31'])
            Trace(a+0xd58, 'trace_7d58', ['xmm0','xmm1','xmm2','xmm10','xmm12','xmm13','xmm14','xmm15','xmm16','xmm18','xmm19','xmm21','xmm22','xmm25','xmm26','xmm31'])
            Trace(a+0x11e3, 'trace_81e3', ['xmm0','xmm1','xmm2'])
            self.enabled = False
        return False

Mprotect('mprotect', internal=False)
end
run
python
json.dump(ST, open('/mnt/data/DV/work/cm_lut_inverse_fallback/data/probe_state.json', 'w'), indent=1)
print('DONE trace7d30', len(ST['trace_7d30']), 'trace7d58', len(ST['trace_7d58']), 'trace81e3', len(ST['trace_81e3']), 'A', bool(ST['A']), 'B', bool(ST['B']))
end
quit
