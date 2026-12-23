set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3b_review/inputs/review_cases.tif /mnt/data/DV/work/v1_2/p0_3b_review/out/gdb_capture.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu --disable-validation
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb, struct, json, os
import numpy as np
gdb.execute('delete breakpoints')
D = '/mnt/data/DV/work/v1_2/p0_3b_review/data/cap_a/'
os.makedirs(D, exist_ok=True)
STATE = {}
BASE = 0x7ffff7787000
class BP(gdb.Breakpoint):
    def __init__(self, addr, name):
        super().__init__('*%d' % addr, gdb.BP_HARDWARE_BREAKPOINT, internal=False)
        self.name = name
    def stop(self):
        inf = gdb.selected_inferior()
        rsi = int(gdb.parse_and_eval('$rsi'))
        rdx = int(gdb.parse_and_eval('$rdx'))
        if self.name == 'A' and rsi == 0 and 'A' not in STATE:
            qs = struct.unpack('<16Q', inf.read_memory(rdx, 0x80).tobytes())
            width = struct.unpack('<i', inf.read_memory(rdx+0x40, 4).tobytes())[0]
            pstride = struct.unpack('<i', inf.read_memory(rdx+0x50, 4).tobytes())[0]
            STATE['A'] = dict(aout=qs[6], ain=qs[7], width=width, pstride=pstride,
                              lut0=qs[0], lut1=qs[1], lut2=qs[2], m1=qs[3], m2=qs[4], m3=qs[5])
            for name, ptr, n in [('lut0', qs[0], 960), ('lut1', qs[1], 960), ('lut2', qs[2], 1040)]:
                a = np.frombuffer(inf.read_memory(ptr, n*4).tobytes(), dtype='<f4').copy()
                np.save(D + name + '.npy', a)
            mats = {}
            for i, name in [(3, 'rgb2xyz'), (4, 'xyz2lms'), (5, 'ipt')]:
                vals = struct.unpack('<9f', inf.read_memory(qs[i], 36).tobytes())
                mats[name] = [float(v) for v in vals]
            json.dump(mats, open(D + 'mats.json', 'w'), indent=1)
            # live constant pool + JIT code + mappings
            open(D + 'constpool_live.bin', 'wb').write(inf.read_memory(0x7ffff7785000, 0x200).tobytes())
            open(D + 'jit_code.bin', 'wb').write(inf.read_memory(BASE, 0x4000).tobytes())
            pid = inf.pid
            maps = [l.strip() for l in open('/proc/%d/maps' % pid) if '7ffff77' in l or 'rwx' in l]
            open(D + 'maps.txt', 'w').write('\n'.join(maps))
            print('AENTRY', {k: hex(v) for k, v in STATE['A'].items()})
        if self.name == 'B':
            qs = struct.unpack('<16Q', inf.read_memory(rdx, 0x80).tobytes())
            off1 = struct.unpack('<i', inf.read_memory(rdx+0x58, 4).tobytes())[0]
            off2 = struct.unpack('<i', inf.read_memory(rdx+0x5c, 4).tobytes())[0]
            width = struct.unpack('<i', inf.read_memory(rdx+0x18, 4).tobytes())[0]
            if 'B' not in STATE:
                STATE['B'] = dict(buf=qs[2], off1=off1, off2=off2, width=width,
                                  aout=STATE['A']['aout'])
                ps = STATE['A']['pstride']
                full = []
                for k in range(3):
                    base = STATE['A']['aout'] + k*ps*4
                    full.append(np.frombuffer(inf.read_memory(base, ps*4).tobytes(), dtype='<f4').copy())
                np.save(D + 'a_full_planes.npy', np.stack(full))
        return False
BP(BASE, 'A')
BP(BASE + 0x1270, 'B')
gdb.execute('continue')
print('B buf == A out:', STATE.get('B', {}).get('buf') == STATE.get('A', {}).get('aout'))
json.dump(STATE, open(D + 'capture_state.json', 'w'), indent=1)
end
quit
