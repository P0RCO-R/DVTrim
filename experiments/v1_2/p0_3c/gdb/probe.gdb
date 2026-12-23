set pagination off
set confirm off
set breakpoint pending on
set args -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml /mnt/data/DV/work/v1_2/p0_3c_tone/data/consta.tif /mnt/data/DV/work/v1_2/p0_3c_tone/out/gdbprobe.tif --source-format "rgb bt2020 pq u16 full 1920x1080 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 1920x1080 24fps" --targ 1 --disable-gpu
starti
watch *(unsigned long long*)0x7ffff7787000
continue
python
import gdb
print('WATCH HIT rip',hex(int(gdb.parse_and_eval('$rip'))))
inf=gdb.selected_inferior()
b=inf.read_memory(0x7ffff7788270,16).tobytes()
print('bytes at 8270:',b.hex())
end
quit
