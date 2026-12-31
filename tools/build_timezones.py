import numpy as np, time, zlib, struct
from timezonefinder import TimezoneFinder
from scipy import ndimage
tf = TimezoneFinder()
R = 20                      # cells per degree (0.05°)
names = ["?"]; idx = {"?": 0}
def zid(n):
    n = n or "?"
    if n not in idx: idx[n] = len(names); names.append(n)
    return idx[n]
t0 = time.time()
H, W = 180 * R, 360 * R
grid = np.zeros((H, W), np.uint16)
step = 10                    # coarse block: 0.5°
for by in range(0, H, step):
    for bx in range(0, W, step):
        pts = [(by, bx), (by, bx + step - 1), (by + step - 1, bx), (by + step - 1, bx + step - 1), (by + step // 2, bx + step // 2), (by, bx + step // 2), (by + step // 2, bx)]
        z = {zid(tf.timezone_at(lat=90 - (y + 0.5) / R, lng=-180 + (x + 0.5) / R)) for y, x in pts}
        if len(z) == 1:
            grid[by:by + step, bx:bx + step] = z.pop()
        else:
            for y in range(by, by + step):
                for x in range(bx, bx + step):
                    grid[y, x] = zid(tf.timezone_at(lat=90 - (y + 0.5) / R, lng=-180 + (x + 0.5) / R))
print("raster", time.time() - t0, len(names))
# offshore (Etc/GMT nautical zones): the nearest coastal zone within 300 km (about 3° of latitude; 60 cells)
ocean = np.array([n.startswith("Etc/") or n == "?" for n in names])[grid]
dist, (iy, ix) = ndimage.distance_transform_edt(ocean, return_indices=True)
near = ocean & (dist <= 60)
grid[near] = grid[iy[near], ix[near]]
print("ocean done", time.time() - t0)
used = sorted(set(np.unique(grid).tolist()))
remap = np.zeros(len(names), np.uint16); out_names = []
for i, u in enumerate(used): remap[u] = i; out_names.append(names[u])
grid = remap[grid]
rows = []
for y in range(H):
    r = grid[y]; ch = np.flatnonzero(np.diff(r)) + 1; starts = np.r_[0, ch]; lens = np.diff(np.r_[starts, W])
    rows.append(np.stack([lens, r[starts]], 1).astype(np.uint16))
body = b"".join(struct.pack("<H", len(r)) + r.tobytes() for r in rows)
head = "\n".join(out_names).encode()
blob = b"LKTZ1" + struct.pack("<IHH", len(head), R, len(out_names)) + head + zlib.compress(body, 9)
open("/tmp/tz.bin", "wb").write(blob)
print("bytes", len(blob), "zones", len(out_names), "runs", sum(len(r) for r in rows))
