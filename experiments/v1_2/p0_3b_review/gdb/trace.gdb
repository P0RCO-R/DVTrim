set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3b_review/inputs/review_cases.tif /mnt/data/DV/work/v1_2/p0_3b_review/out/gdb_trace.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu --disable-validation
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb, struct, json
gdb.execute('delete breakpoints')
STATE = {}
BASE = 0x7ffff7787000
def lanes(reg):
    v = gdb.parse_and_eval('$'+reg)
    return [float(v['v4_float'][k]) for k in range(4)]
def gpr(reg):
    return int(gdb.parse_and_eval('$'+reg)) & 0xffffffffffffffff
def kmask(reg):
    try:
        return int(gdb.parse_and_eval('$'+reg)) & 0xff
    except Exception:
        return None
OFFS = [0x736,0x76a,0x7da,0x7ed,0x7f9,0x968,0x9ad,0x9ff,0xaa2,0xab2,0xac8,0xd54,0xdbf,0xe22,0x11e3]
class Entry(gdb.Breakpoint):
    def __init__(self):
        super().__init__('*%d' % BASE, gdb.BP_HARDWARE_BREAKPOINT, internal=False)
    def stop(self):
        inf = gdb.selected_inferior()
        rdx = gpr('rdx')
        qs = struct.unpack('<16Q', inf.read_memory(rdx, 0x80).tobytes())
        STATE['inp'] = qs[7]; STATE['out'] = qs[6]
        STATE['width'] = struct.unpack('<i', inf.read_memory(rdx+0x40,4).tobytes())[0]
        self.delete()
        for off in OFFS:
            Trace(BASE+off, off)
        print('ENTRY inp', hex(STATE['inp']), 'width', STATE['width'])
        return False
class Trace(gdb.Breakpoint):
    def __init__(self, addr, off):
        super().__init__('*%d' % addr, gdb.BP_BREAKPOINT, internal=False)
        self.off = off
    def stop(self):
        rsp = gpr('rsp')
        inf = gdb.selected_inferior()
        ptr = struct.unpack('<Q', inf.read_memory(rsp+0x58, 8).tobytes())[0]
        rel = ptr - STATE['inp'] - 4
        if rel < 0 or rel % 6 != 0:
            return False
        pix = rel // 6
        if pix >= STATE['width']:
            return False
        key = hex(self.off)
        lst = STATE.setdefault('rec', {}).setdefault(key, [])
        if len(lst) >= STATE['width']:
            return False
        rec = {'pix': pix}
        if self.off == 0x736:
            rec['x_M'] = lanes('xmm17')[0]
        elif self.off == 0x76a:
            rec['t_M'] = lanes('xmm0')[0]; rec['t2_M'] = lanes('xmm16')[0]
        elif self.off == 0x7da:
            rec['E_M'] = lanes('xmm10')[0]; rec['even_M'] = lanes('xmm0')[0]; rec['odd_M'] = lanes('xmm0')[1]
        elif self.off == 0x7ed:
            rec['ln_M'] = lanes('xmm0')[0]
        elif self.off == 0x7f9:
            rec['u_M'] = lanes('xmm0')[0]
        elif self.off == 0x968:
            rec['x_LS'] = lanes('xmm0')[:2]
        elif self.off == 0x9ad:
            rec['t_S'] = lanes('xmm11')[0]; rec['t2_S'] = lanes('xmm22')[0]
        elif self.off == 0x9ff:
            rec['t_L'] = lanes('xmm26')[0]; rec['t2_L'] = lanes('xmm27')[0]; rec['P_L'] = lanes('xmm31')[0]
        elif self.off == 0xaa2:
            rec['evenprod_LS'] = lanes('xmm11')[:2]; rec['E_LS'] = lanes('xmm0')[:2]
        elif self.off == 0xab2:
            rec['ln_LS'] = lanes('xmm0')[:2]; rec['evenE_LS'] = lanes('xmm11')[:2]
        elif self.off == 0xac8:
            rec['u_LS'] = lanes('xmm0')[:2]
        elif self.off == 0xd54:
            rec['fb_S_edi'] = gpr('edi') & 0xff; rec['k1'] = kmask('k1')
        elif self.off == 0xdbf:
            rec['fb_L_ecx'] = gpr('ecx') & 0xff; rec['k2'] = kmask('k2')
        elif self.off == 0xe22:
            rec['fb_M_k3'] = kmask('k3'); rec['zM_pre'] = lanes('xmm2')[0]; rec['z0M'] = lanes('xmm17')[0]
        elif self.off == 0x11e3:
            rec['z_xmm0_S'] = lanes('xmm0')[0]; rec['z_xmm1_L'] = lanes('xmm1')[0]; rec['z_xmm2_M'] = lanes('xmm2')[0]
        lst.append(rec)
        return False
Entry()
gdb.execute('continue')
json.dump(STATE, open('/mnt/data/DV/work/v1_2/p0_3b_review/data/trace.json','w'))
print('DONE counts', {k: len(v) for k,v in STATE.get('rec',{}).items()})
end
quit
