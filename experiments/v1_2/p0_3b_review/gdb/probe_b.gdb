set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3b_review/inputs/review_cases.tif /mnt/data/DV/work/v1_2/p0_3b_review/out/gdb_probe_b.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu --disable-validation
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb, struct, json
gdb.execute('delete breakpoints')
STATE = {'rec': []}
BASE = 0x7ffff7787000
def lanes(reg):
    v = gdb.parse_and_eval('$'+reg)
    return [float(v['v8_float'][k]) for k in range(8)]
class Probe(gdb.Breakpoint):
    def __init__(self, addr):
        super().__init__('*%d' % addr, gdb.BP_BREAKPOINT, internal=False)
    def stop(self):
        if len(STATE["rec"]) >= 32:
            return False
        rec = {'t': lanes('ymm4'), 't2': lanes('ymm8'), 'poly_even': lanes('ymm12'),
               'poly_odd': lanes('ymm10'), 'E_ln2_plus_even': lanes('ymm6')}
        STATE['rec'].append(rec)
        return False
class Entry(gdb.Breakpoint):
    def __init__(self):
        super().__init__('*%d' % BASE, gdb.BP_HARDWARE_BREAKPOINT, internal=False)
    def stop(self):
        self.delete()
        Probe(BASE + 0x1c33)
        print('ENTRY: B fast_ln probe set at', hex(BASE + 0x1c33))
        return False
Entry()
gdb.execute('continue')
json.dump(STATE, open('/mnt/data/DV/work/v1_2/p0_3b_review/data/probe_b.json','w'))
print('B probe hits', len(STATE['rec']))
end
quit
