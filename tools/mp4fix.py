# Rewrites a fragmented MP4 from MediaRecorder to exact constant frame rate, in place:
# every sample gets duration timescale/fps, tfdt/mdhd/mvhd/tkhd follow, mfra (stale index) dropped.
import struct, sys
path, expect, fps = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
data = bytearray(open(path, 'rb').read())
def walk(off, end, depth, out):
    while off + 8 <= end:
        size, typ = struct.unpack('>I4s', data[off:off+8]); hdr = 8
        if size == 1: size = struct.unpack('>Q', data[off+8:off+16])[0]; hdr = 16
        elif size == 0: size = end - off
        t = typ.decode('latin1'); out.append((depth, t, off, size))
        if t in ('moov', 'trak', 'mdia', 'minf', 'stbl', 'mvex', 'moof', 'traf'): walk(off + hdr, off + size, depth + 1, out)
        off += size
bx = []; walk(0, len(data), 0, bx)
mdhd = next(o for d, t, o, s in bx if t == 'mdhd')
ts = struct.unpack('>I', data[mdhd+20:mdhd+24])[0] if data[mdhd+8] == 0 else struct.unpack('>I', data[mdhd+28:mdhd+32])[0]
step = ts // fps
count = 0
for d, t, o, s in bx:
    if t == 'tfdt':
        if data[o+8] == 1: struct.pack_into('>Q', data, o+12, count * step)
        else: struct.pack_into('>I', data, o+12, count * step)
    if t == 'trun':
        flags = struct.unpack('>I', data[o+8:o+12])[0] & 0xffffff
        assert flags & 0x100, 'trun without per-sample durations'
        cnt = struct.unpack('>I', data[o+12:o+16])[0]; p = o + 16
        if flags & 1: p += 4
        if flags & 4: p += 4
        for i in range(cnt):
            struct.pack_into('>I', data, p, step); p += 4
            if flags & 0x200: p += 4
            if flags & 0x400: p += 4
            if flags & 0x800: p += 4
        count += cnt
total_ms = round(count * 1000 / fps)
for d, t, o, s in bx:
    v = data[o+8]
    if t == 'mdhd': struct.pack_into('>I' if v == 0 else '>Q', data, o+24 if v == 0 else o+32, count * step)
    if t == 'mvhd': struct.pack_into('>I' if v == 0 else '>Q', data, o+24 if v == 0 else o+32, total_ms)
    if t == 'tkhd': struct.pack_into('>I' if v == 0 else '>Q', data, o+28 if v == 0 else o+36, total_ms)
mfra = [o for d, t, o, s in bx if t == 'mfra' and d == 0]
if mfra: data = data[:mfra[0]]
open(path, 'wb').write(data)
print('samples %d/%d, %.2fs, %.1f MB' % (count, expect, count / fps, len(data) / 1e6))
