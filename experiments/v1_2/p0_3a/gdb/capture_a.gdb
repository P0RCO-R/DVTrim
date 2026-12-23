set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3a_input/inputs/cases.tif /mnt/data/DV/work/v1_2/p0_3a_input/out/gdb_out.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb, struct, json
import numpy as np
gdb.execute('delete breakpoints')
STATE = {}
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
                              qs=[hex(q) for q in qs[:8]],
                              lut0=qs[0], lut1=qs[1], lut2=qs[2],
                              m1=qs[3], m2=qs[4], m3=qs[5])
            print('A rsi0', STATE['A'])
        if self.name == 'B' and rsi == 0 and 'B' not in STATE:
            qs = struct.unpack('<16Q', inf.read_memory(rdx, 0x80).tobytes())
            off1 = struct.unpack('<i', inf.read_memory(rdx+0x58, 4).tobytes())[0]
            off2 = struct.unpack('<i', inf.read_memory(rdx+0x5c, 4).tobytes())[0]
            width = struct.unpack('<i', inf.read_memory(rdx+0x18, 4).tobytes())[0]
            STATE['B'] = dict(buf=qs[2], off1=off1, off2=off2, width=width,
                              qs=[hex(q) for q in qs[:3]])
            print('B rsi0', STATE['B'])
            a = STATE['A']
            out = a['aout']; ps = a['pstride']; w = a['width']
            planes = []
            for k in range(3):
                base = out + k*ps*4
                planes.append(np.frombuffer(inf.read_memory(base, w*4).tobytes(), dtype='<f4').copy())
            np.save('/mnt/data/DV/work/v1_2/p0_3a_input/data/a_row0_planes.npy', np.stack(planes))
            # full buffer dump (3 planes of pstride floats)
            full = []
            for k in range(3):
                base = out + k*ps*4
                full.append(np.frombuffer(inf.read_memory(base, ps*4).tobytes(), dtype='<f4').copy())
            np.save('/mnt/data/DV/work/v1_2/p0_3a_input/data/a_full_planes.npy', np.stack(full))
            # B's view of row0 using its own offsets
            bplanes = []
            for k, off in enumerate([0, off1, off2]):
                base = qs[2] + off*4
                bplanes.append(np.frombuffer(inf.read_memory(base, w*4).tobytes(), dtype='<f4').copy())
            np.save('/mnt/data/DV/work/v1_2/p0_3a_input/data/b_row0_planes.npy', np.stack(bplanes))
            print('A row0 planes saved; A out==B buf?', a['aout'] == qs[2])
            print('A pstride', ps, 'B off1', off1, 'B off2', off2)
            print('B planes==A planes?', np.array_equal(np.stack(planes), np.stack(bplanes)))
        return False
a = BP(0x7ffff7787000, 'A')
b = BP(0x7ffff7788270, 'B')
gdb.execute('continue')
json.dump(STATE, open('/mnt/data/DV/work/v1_2/p0_3a_input/data/a_params.json','w'), indent=1)
end
