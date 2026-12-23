set pagination off
set breakpoint pending on
set debuginfod enabled off
break write if $rdx==241
run -m work/v1_2/p0_2_mapping/xml/refmd/neutral_v510full.xml work/v1_2/p0_2_mapping/input_small.tif work/v1_2/p0_2_mapping/out/gdb/neutralrefmd.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu --disable-validation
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
import gdb, struct, math
inf=gdb.selected_inferior(); pid=inf.pid
maps=open(f'/proc/{pid}/maps').read().splitlines()
m1=2610/16384; m2=2523/32; c1=3424/4096; c2=2413/4096*32; c3=2392/4096*32
def pq(nits):
    Y=nits/10000.0
    return ((c1+c2*Y**m1)/(1+c3*Y**m1))**m2
tmin=struct.pack('<f',pq(0.005)); tmax=struct.pack('<f',pq(100))
def scan(nd):
    hits=[]
    for line in maps:
        parts=line.split()
        if 'r' not in parts[1] or 'w' not in parts[1]: continue
        a,b=[int(x,16) for x in parts[0].split('-')]
        try: data=inf.read_memory(a,b-a).tobytes()
        except: continue
        start=0
        while True:
            i=data.find(nd,start)
            if i<0: break
            hits.append(a+i); start=i+1
    return hits
hits=scan(tmin+tmax)
found=0
for h in hits:
    base=h-12
    try:
        vals=struct.unpack('<32f',inf.read_memory(base,128).tobytes())
    except Exception as e:
        continue
    print('PARAMS', [float(x) for x in vals])
    found+=1
    if found>=2: break
print('FOUND',found)
end
