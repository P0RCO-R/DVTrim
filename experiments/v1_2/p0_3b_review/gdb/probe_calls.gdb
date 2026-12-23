set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3b_review/inputs/review_cases.tif /mnt/data/DV/work/v1_2/p0_3b_review/out/gdb_probe_calls.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu --disable-validation
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb, json
gdb.execute('delete breakpoints')
BASE = 0x7ffff7787000
STATE = {'A': [], 'B': []}
class C(gdb.Breakpoint):
    def __init__(self, addr, name):
        super().__init__('*%d' % addr, gdb.BP_HARDWARE_BREAKPOINT, internal=False)
        self.name = name
    def stop(self):
        STATE[self.name].append(int(gdb.parse_and_eval('$rsi')) & 0xffffffff)
        return False
C(BASE, 'A'); C(BASE + 0x1270, 'B')
gdb.execute('continue')
json.dump(STATE, open('/mnt/data/DV/work/v1_2/p0_3b_review/data/probe_calls.json','w'))
print('A calls', len(STATE['A']), STATE['A'][:8], '...', STATE['A'][-4:])
print('B calls', len(STATE['B']), STATE['B'][:8], '...', STATE['B'][-4:])
end
quit
