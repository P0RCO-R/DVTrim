set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3a_review/inputs/newcases.tif /mnt/data/DV/work/v1_2/p0_3a_review/out/probe.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb
print('WATCH HIT at pc', hex(int(gdb.parse_and_eval('$pc'))))
inf=gdb.selected_inferior()
for l in open('/proc/%d/maps'%inf.pid).read().splitlines():
    if 'rwx' in l: print('RWX', l)
end
