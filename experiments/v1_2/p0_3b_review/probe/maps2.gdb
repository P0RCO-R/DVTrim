set pagination off
set confirm off
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3b_input/inputs/newcases.tif /mnt/data/DV/work/v1_2/p0_3b_review/out/probe.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu --disable-validation
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb, os
pid = gdb.selected_inferior().pid
print('PID', pid)
for line in open('/proc/%d/maps'%pid):
    if '7ffff7' in line and ('rwx' in line or 'rw-p' in line or 'r-xp' in line):
        print(line.rstrip())
inf = gdb.selected_inferior()
for a in [0x7ffff7785000, 0x7ffff7787000]:
    try:
        b = inf.read_memory(a, 48).tobytes()
        print(hex(a), b.hex())
    except Exception as e:
        print(hex(a), 'unreadable', e)
end
quit
