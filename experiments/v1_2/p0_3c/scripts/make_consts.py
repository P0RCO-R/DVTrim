import sys
sys.path.insert(0,'scripts')
from make_const import write_tiff16
import numpy as np
codes=[2700,30360,32580,35040,39780,41100,48120,6000,30000,50000]
letters='abcdefghijklmnopqrstuvwxyz'
for i,c in enumerate(codes):
    name='c'+letters[i]
    a=np.full((1080,1920,3),c,dtype='<u2')
    write_tiff16('data/%s.tif'%name,a)
    print(name,c)
