# Remux a single-track fragmented MP4 (MediaRecorder) into a plain fast-start MP4:
# ftyp + moov (full sample tables, no mvex) + one mdat. No re-encode.
# Usage: python remux.py in.mp4 out.mp4
import struct, sys

def boxes(d, a, b):
    while a < b:
        sz, typ = struct.unpack('>I4s', d[a:a+8]); h = 8
        if sz == 1: sz = struct.unpack('>Q', d[a+8:a+16])[0]; h = 16
        if sz == 0: sz = b - a
        yield typ, a, a + h, a + sz
        a += sz

def child(d, s, e, name):
    for t, a, c, z in boxes(d, s, e):
        if t == name: return a, c, z
    return None

def box(typ, payload): return struct.pack('>I4s', 8 + len(payload), typ) + payload
def full(typ, ver, flags, payload): return box(typ, struct.pack('>I', (ver << 24) | flags) + payload)

src, dst = sys.argv[1], sys.argv[2]
d = open(src, 'rb').read()
top = list(boxes(d, 0, len(d)))
moov = next(x for x in top if x[0] == b'moov')
_, ma, mc, mz = moov
trak = child(d, mc, mz, b'trak'); mvex = child(d, mc, mz, b'mvex')
assert sum(1 for t, *_ in boxes(d, mc, mz) if t == b'trak') == 1, 'expects one track'
trex = child(d, mvex[1], mvex[2], b'trex')
_, tid, t_sdi, t_dur, t_size, t_flags = struct.unpack('>IIIIII', d[trex[1]:trex[1]+24])

samples = []  # (offset, size, duration, flags, cto)
for typ, a, c, z in top:
    if typ != b'moof': continue
    traf = child(d, c, z, b'traf')
    tf = child(d, traf[1], traf[2], b'tfhd')
    p = tf[1]; fl = struct.unpack('>I', d[p:p+4])[0] & 0xffffff; p += 8
    base = a  # default-base-is-moof / no base offset -> moof start
    dd, ds, dfl = t_dur, t_size, t_flags
    if fl & 0x1: base = struct.unpack('>Q', d[p:p+8])[0]; p += 8
    if fl & 0x2: p += 4
    if fl & 0x8: dd = struct.unpack('>I', d[p:p+4])[0]; p += 4
    if fl & 0x10: ds = struct.unpack('>I', d[p:p+4])[0]; p += 4
    if fl & 0x20: dfl = struct.unpack('>I', d[p:p+4])[0]; p += 4
    tr = child(d, traf[1], traf[2], b'trun')
    p = tr[1]; vf = struct.unpack('>I', d[p:p+4])[0]; ver, fl = vf >> 24, vf & 0xffffff; p += 4
    n = struct.unpack('>I', d[p:p+4])[0]; p += 4
    off = base
    if fl & 0x1: off = base + struct.unpack('>i', d[p:p+4])[0]; p += 4
    first = None
    if fl & 0x4: first = struct.unpack('>I', d[p:p+4])[0]; p += 4
    for i in range(n):
        du, sz, sf, ct = dd, ds, dfl, 0
        if fl & 0x100: du = struct.unpack('>I', d[p:p+4])[0]; p += 4
        if fl & 0x200: sz = struct.unpack('>I', d[p:p+4])[0]; p += 4
        if fl & 0x400: sf = struct.unpack('>I', d[p:p+4])[0]; p += 4
        if fl & 0x800: ct = struct.unpack('>i' if ver else '>I', d[p:p+4])[0]; p += 4
        if i == 0 and first is not None: sf = first
        samples.append((off, sz, du, sf, ct)); off += sz

# --- sample tables ---
def rle(vals):
    out = []
    for v in vals:
        if out and out[-1][1] == v: out[-1][0] += 1
        else: out.append([1, v])
    return out
stts = rle([s[2] for s in samples])
sync = [i + 1 for i, s in enumerate(samples) if not (s[3] & 0x10000)]
ctts = rle([s[4] for s in samples]) if any(s[4] for s in samples) else None
N = len(samples); media_dur = sum(s[2] for s in samples)

# --- copy/patch header boxes ---
def patch_dur(raw, kind, dur):
    raw = bytearray(raw); ver = raw[8]
    if kind in (b'mvhd', b'mdhd'): pos = 8 + 4 + (16 if ver else 8) + 4
    else: pos = 8 + 4 + (16 if ver else 8) + 8  # tkhd: + track_id + reserved
    if ver: struct.pack_into('>Q', raw, pos, dur)
    else: struct.pack_into('>I', raw, pos, dur)
    return bytes(raw)
def ts_of(raw):
    ver = raw[8]; pos = 8 + 4 + (16 if ver else 8)
    return struct.unpack('>I', raw[pos:pos+4])[0]

mvhd = child(d, mc, mz, b'mvhd'); mvhd_raw = d[mvhd[0]:mvhd[2]]
mdia = child(d, trak[1], trak[2], b'mdia')
mdhd = child(d, mdia[1], mdia[2], b'mdhd'); mdhd_raw = d[mdhd[0]:mdhd[2]]
movie_ts, media_ts = ts_of(mvhd_raw), ts_of(mdhd_raw)
movie_dur = round(media_dur * movie_ts / media_ts)
stsd = child(d, child(d, child(d, mdia[1], mdia[2], b'minf')[1], child(d, mdia[1], mdia[2], b'minf')[2], b'stbl')[1],
             child(d, child(d, mdia[1], mdia[2], b'minf')[1], child(d, mdia[1], mdia[2], b'minf')[2], b'stbl')[2], b'stsd')
stsd_raw = d[stsd[0]:stsd[2]]

def build(mdat_start):
    # one chunk per original fragment run keeps tables small: group consecutive samples that were contiguous
    chunks, cur = [], None
    pos = mdat_start
    for i, s in enumerate(samples):
        if cur is None or s[0] != prev_end: cur = [pos, 0]; chunks.append(cur)
        cur[1] += 1; prev_end = s[0] + s[1]; pos += s[1]
    big = chunks[-1][0] > 0xffffffff
    stsc = []
    for i, (_, n) in enumerate(chunks):
        if not stsc or stsc[-1][1] != n: stsc.append((i + 1, n))
    tbl = full(b'stts', 0, 0, struct.pack('>I', len(stts)) + b''.join(struct.pack('>II', c, v) for c, v in stts))
    if ctts: tbl += full(b'ctts', 1 if any(v < 0 for _, v in ctts) else 0, 0, struct.pack('>I', len(ctts)) + b''.join(struct.pack('>Ii', c, v) for c, v in ctts))
    tbl += full(b'stss', 0, 0, struct.pack('>I', len(sync)) + b''.join(struct.pack('>I', i) for i in sync))
    tbl += full(b'stsc', 0, 0, struct.pack('>I', len(stsc)) + b''.join(struct.pack('>III', f, n, 1) for f, n in stsc))
    tbl += full(b'stsz', 0, 0, struct.pack('>II', 0, N) + b''.join(struct.pack('>I', s[1]) for s in samples))
    if big: tbl += full(b'co64', 0, 0, struct.pack('>I', len(chunks)) + b''.join(struct.pack('>Q', o) for o, _ in chunks))
    else: tbl += full(b'stco', 0, 0, struct.pack('>I', len(chunks)) + b''.join(struct.pack('>I', o) for o, _ in chunks))
    stbl = box(b'stbl', stsd_raw + tbl)
    minf_src = child(d, mdia[1], mdia[2], b'minf')
    minf_parts = b''.join(d[a:z] for t, a, c, z in boxes(d, minf_src[1], minf_src[2]) if t != b'stbl')
    minf = box(b'minf', minf_parts + stbl)
    mdia_parts = b''
    for t, a, c, z in boxes(d, mdia[1], mdia[2]):
        if t == b'mdhd': mdia_parts += patch_dur(mdhd_raw, b'mdhd', media_dur)
        elif t == b'minf': mdia_parts += minf
        else: mdia_parts += d[a:z]
    trak_parts = b''
    for t, a, c, z in boxes(d, trak[1], trak[2]):
        if t == b'tkhd': trak_parts += patch_dur(d[a:z], b'tkhd', movie_dur)
        elif t == b'mdia': trak_parts += box(b'mdia', mdia_parts)
        elif t == b'edts': continue
        else: trak_parts += d[a:z]
    moov_parts = b''
    for t, a, c, z in boxes(d, mc, mz):
        if t == b'mvhd': moov_parts += patch_dur(mvhd_raw, b'mvhd', movie_dur)
        elif t == b'trak': moov_parts += box(b'trak', trak_parts)
        elif t == b'mvex': continue
        else: moov_parts += d[a:z]
    return box(b'moov', moov_parts)

ftyp = box(b'ftyp', b'isom' + struct.pack('>I', 0x200) + b'isomiso2avc1mp41')
payload_len = sum(s[1] for s in samples)
mdat_hdr = struct.pack('>I4s', 8 + payload_len, b'mdat') if payload_len + 8 <= 0xffffffff else struct.pack('>I4sQ', 1, b'mdat', 16 + payload_len)
moov_b = build(0)
mdat_start = len(ftyp) + len(moov_b) + len(mdat_hdr)
moov_b = build(mdat_start)
assert len(ftyp) + len(moov_b) + len(mdat_hdr) == mdat_start
with open(dst, 'wb') as f:
    f.write(ftyp); f.write(moov_b); f.write(mdat_hdr)
    for s in samples: f.write(d[s[0]:s[0] + s[1]])
print('%s: %d samples, %d sync, ctts=%s, %.2fs, %d -> %d bytes' % (dst.split('/')[-1], N, len(sync), bool(ctts), media_dur / media_ts, len(d), mdat_start + payload_len))
