set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3a_review/inputs/fraccases.tif /mnt/data/DV/work/v1_2/p0_3a_review/out/gdb_frac_out.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb, struct, json
import numpy as np
gdb.execute('delete breakpoints')
STATE = {}
D = '/mnt/data/DV/work/v1_2/p0_3a_review/data/frac/'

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
                              lut0=qs[0], lut1=qs[1], lut2=qs[2],
                              m1=qs[3], m2=qs[4], m3=qs[5])
            # dump LUTs with generous slack, matrices, JIT code
            for name, ptr, n in [('lut0', qs[0], 960), ('lut1', qs[1], 960),
                                 ('lut2', qs[2], 1040)]:
                a = np.frombuffer(inf.read_memory(ptr, n*4).tobytes(), dtype='<f4').copy()
                np.save(D + name + '.npy', a)
            mats = {}
            for i, name in [(3, 'rgb2xyz'), (4, 'xyz2lms'), (5, 'ipt')]:
                vals = struct.unpack('<9f', inf.read_memory(qs[i], 36).tobytes())
                mats[name] = [float(v) for v in vals]
            mats['raw_hex'] = {n: [float.hex(v) for v in mats[n]]
                               for n in ('rgb2xyz', 'xyz2lms', 'ipt')}
            json.dump(mats, open(D + 'mats.json', 'w'), indent=1)
            code = inf.read_memory(0x7ffff7787000, 0x4000).tobytes()
            open(D + 'jit64.bin', 'wb').write(code)
            print('AENTRY rsi0', {k: hex(v) for k, v in STATE['A'].items()})
        if self.name == 'B':
            qs = struct.unpack('<16Q', inf.read_memory(rdx, 0x80).tobytes())
            off1 = struct.unpack('<i', inf.read_memory(rdx+0x58, 4).tobytes())[0]
            off2 = struct.unpack('<i', inf.read_memory(rdx+0x5c, 4).tobytes())[0]
            width = struct.unpack('<i', inf.read_memory(rdx+0x18, 4).tobytes())[0]
            if 'B' not in STATE:
                STATE['B'] = dict(buf=qs[2], off1=off1, off2=off2, width=width,
                                  aout=STATE['A']['aout'])
                STATE['B_rows'] = {}
                # full A output buffer dump (3 planes of pstride floats)
                ps = STATE['A']['pstride']
                full = []
                for k in range(3):
                    base = STATE['A']['aout'] + k*ps*4
                    full.append(np.frombuffer(inf.read_memory(base, ps*4).tobytes(),
                                              dtype='<f4').copy())
                np.save(D + 'a_full_planes.npy', np.stack(full))
            # save row rsi from B's buffer using B's own plane offsets
            if rsi not in STATE['B_rows']:
                planes = []
                for k, off in enumerate([0, off1, off2]):
                    base = qs[2] + off*4
                    planes.append(np.frombuffer(inf.read_memory(base, width*4).tobytes(),
                                                dtype='<f4').copy())
                STATE['B_rows'][rsi] = np.stack(planes)
        return False

a = BP(0x7ffff7787000, 'A')
b = BP(0x7ffff7788270, 'B')
gdb.execute('continue')
if 'B_rows' in STATE:
    rows = STATE['B_rows']
    keys = sorted(rows)
    arr = np.stack([rows[k] for k in keys])   # [nrows, 3, width]
    np.save(D + 'a_rows.npy', arr)
    STATE['B_rows_keys'] = keys
    print('B rows captured', len(keys), 'rsi set', keys[:5], '...', keys[-3:])
    print('B buf == A out:', STATE['B']['buf'] == STATE['B']['aout'])
json.dump(STATE, open(D + 'capture_state.json', 'w'), indent=1, default=lambda o: None)
end
