"""Join a ChatGPT 'canvas fill' frame to the frame it continues.

The new frame is first remapped to the reference frame's colour palette, so its sky
and materials match. Then it is aligned on the shared edge and cut along the
lowest-difference path (no blending, so pixel art stays crisp).

usage: python tools/stitch.py NEW.png REF.png left|right OUT.png
  left  = NEW sits to the LEFT of REF (REF's left edge was on NEW's canvas)
  right = NEW sits to the RIGHT of REF
"""
import sys
import numpy as np
from PIL import Image

new_p, ref_p, side, out_p = sys.argv[1:5]
R = Image.open(ref_p).convert('RGB')
W, H = R.size
N = Image.open(new_p).convert('RGB').resize((W, H), Image.NEAREST)

# palette: 120 colours from the reference, plus up to 24 colours for things the
# reference does not have (ivy, police-box blue...). Those come only from pixels
# that the reference palette maps badly, so the sky and shared materials still snap
# to the reference.
def remap(img, flat):
    pal = Image.new('P', (1, 1)); pal.putpalette(flat + [0] * (768 - len(flat)))
    return np.asarray(img.quantize(palette=pal, dither=Image.Dither.NONE).convert('RGB')).astype(float)
kp = R.quantize(120, method=Image.Quantize.MEDIANCUT).getpalette()[:360]
src = np.asarray(N).astype(float)
err = np.abs(remap(N, kp) - src).sum(2)
bad = src[err > 60].astype('uint8')
extra = []
if len(bad) > 200:
    strip = Image.fromarray(bad.reshape(1, -1, 3))
    extra = strip.quantize(24, method=Image.Quantize.MEDIANCUT).getpalette()[:72]
n = remap(N, kp + extra)
r = np.asarray(R).astype(float)
if side == 'right':  # mirror so the code below always handles "new on the left"
    n, r = n[:, ::-1], r[:, ::-1]

# 1) align: find where REF's x=0 sits inside NEW, using horizontal gradients
g = lambda a: np.abs(np.diff(a.mean(2), axis=1))
gn, gr = g(n), g(r)
best = None
for off in range(int(W * 0.55), int(W * 0.85), 2):
    w = W - 1 - off
    for dy in range(-12, 13, 2):
        d = np.abs(gn[100 + dy:H - 24 + dy, off:off + w] - gr[100:H - 24, :w]).mean()
        if best is None or d < best[0]:
            best = (d, off, dy)
_, off, dy = best
n = np.roll(n, -dy, axis=0)

# 2) lowest-difference vertical seam through the overlap
ov = W - off
E = np.abs(n[:, off:] - r[:, :ov]).sum(2)
# a dark line (pavement joint, outline) that only one side has would end abruptly at
# the seam, so make crossing such a line very expensive
dark = lambda a: (a.mean(2) < 120).astype(float)
M = np.abs(dark(n[:, off:]) - dark(r[:, :ov]))
# widen it sideways too, or the seam slides along the line and keeps it on one side
# for some rows and drops it for others
M = np.maximum.reduce([np.roll(M, k, axis=1) for k in range(-6, 7)])
E += 3000 * M
E[:, :20] += 1e4; E[:, -20:] += 1e4
C = E.copy(); B = np.zeros(E.shape, int); S = 3
for y in range(1, H):
    # the seam may shift up to 3 px per row, so it can get around a line quickly
    st = np.vstack([np.r_[np.full(k, np.inf), C[y - 1, :ov - k]] if k > 0 else
                    np.r_[C[y - 1, -k:], np.full(-k, np.inf)] for k in range(-S, S + 1)])
    a = st.argmin(0); C[y] += st.min(0); B[y] = np.arange(ov) - (a - S)
x = int(C[-1].argmin()); path = [0] * H
for y in range(H - 1, -1, -1):
    path[y] = x; x = B[y, x]

P = np.zeros((H, off + W, 3)); P[:, off:] = r
for y in range(H):
    P[y, :off + path[y]] = n[y, :off + path[y]]
if side == 'right':
    P = P[:, ::-1]
Image.fromarray(P.astype('uint8')).save(out_p)
print(f'joined: offset {off}px, dy {dy}, seam error {E[np.arange(H), path].mean():.1f}, size {P.shape[1]}x{H}')
