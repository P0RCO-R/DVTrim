set pagination off
set breakpoint pending on
break write if $rdx==241
run -m work/v1_2/p0_2_mapping/xml/neutral.xml work/v1_2/p0_2_mapping/input_small.tif work/v1_2/p0_2_mapping/out/probe/gdbout.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu --disable-validation
python
import gdb
inf=gdb.selected_inferior(); pid=inf.pid
needle=open('/mnt/data/DV/work/cmtest/lutpat.bin','rb').read()
maps=open(f'/proc/{pid}/maps').read().splitlines()
bases=[]
for line in maps:
    parts=line.split()
    if 'r' not in parts[1] or 'w' not in parts[1]: continue
    a,b=[int(x,16) for x in parts[0].split('-')]
    try: data=inf.read_memory(a,b-a).tobytes()
    except: continue
    start=0
    while True:
        i=data.find(needle,start)
        if i<0: break
        bases.append(a+i-1207*4); start=i+1
for k,base in enumerate(bases[:2]):
    addr=base+137325*4
    gdb.execute(f'rwatch *(long long*){addr}')
end
continue
delete 2
delete 3
break *0x7ffff7787000
continue
python
import gdb, struct
inf=gdb.selected_inferior(); pid=inf.pid
maps=open(f'/proc/{pid}/maps').read().splitlines()
def scan(val, label):
    needle=struct.pack('<f',val)
    hits=[]
    for line in maps:
        parts=line.split()
        if 'r' not in parts[1] or 'w' not in parts[1]: continue
        a,b=[int(x,16) for x in parts[0].split('-')]
        try: data=inf.read_memory(a,b-a).tobytes()
        except: continue
        start=0
        while True:
            i=data.find(needle,start)
            if i<0: break
            hits.append(a+i); start=i+1
    print('HITS',label,val,len(hits),[hex(x) for x in hits[:8]])
    return hits
h1=scan(0.300122,'mid')
for h in h1[:4]:
    base=h-0x18
    try:
        vals=struct.unpack('<40f',inf.read_memory(base-32,160).tobytes())
        print('WIN',label if False else 'mid',hex(h),'base',hex(base),[round(x,8) for x in vals])
    except Exception as e:
        print('ERR',e)
h2=scan(0.0150764,'tmin')
for h in h2[:4]:
    try:
        vals=struct.unpack('<40f',inf.read_memory(h-32,160).tobytes())
        print('WIN','tmin',hex(h),[round(x,8) for x in vals])
    except Exception as e:
        print('ERR',e)
end
