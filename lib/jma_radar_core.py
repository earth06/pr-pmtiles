import numpy as np
from numba import jit

def decode_int32(buf,begin,swap=False):
    if swap:
        val_int32=np.frombuffer(buf[begin+3].tobytes()+buf[begin+2].tobytes()+buf[begin+1].tobytes()+buf[begin].tobytes(),dtype=">u4")       
    else:
        val_int32=np.frombuffer(buf[begin].tobytes()+buf[begin+1].tobytes()+buf[begin+2].tobytes()+buf[begin+3].tobytes(),dtype=">u4")  
    return val_int32[0]

def decode_int16(buf,begin,swap=False):
    if swap:
        val_int16=np.frombuffer(buf[begin+1].tobytes()+buf[begin].tobytes(),dtype=">u2")
    else:
        val_int16=np.frombuffer(buf[begin].tobytes()+buf[begin+1].tobytes(),dtype=">u2")
    return val_int16[0]

@jit
def unpack_runlength(data, nx, ny, length, aa, VMAX, RR):
    """Decode GRIB2 template 5.200. Level zero denotes a missing observation."""
    result = np.empty(nx * ny, dtype=np.float32)
    pos = 0
    filled = 0
    while pos < length:
        level = int(data[pos])
        if level > VMAX or level > len(RR):
            raise ValueError("Invalid GRIB2 precipitation level")
        pos += 1
        count = 1
        place = 1
        while pos < length and data[pos] > VMAX:
            count += (int(data[pos]) - VMAX - 1) * place
            place *= aa
            pos += 1
        if filled + count > result.size:
            raise ValueError("GRIB2 run exceeds grid size")
        result[filled:filled + count] = -999.9 if level == 0 else RR[level - 1]
        filled += count
    if filled != result.size:
        raise ValueError("Incomplete GRIB2 grid")
    return result
