"""
Graphics helpers: procedural textures (made on first run, no downloads),
a mesh builder that merges thousands of boxes/quads into a few meshes,
and texture loading with mipmaps so roads don't shimmer.
"""
import math
import os
import random

from ursina import Mesh, Texture, Vec3, color as ucolor
from panda3d.core import SamplerState, Texture as PTexture, Filename

TEX_SIZE = 256


# ------------------------------------------------------------------ textures
def _noise_img(size, base, var, seed, grain=1.0):
    from PIL import Image
    rnd = random.Random(seed)
    img = Image.new('RGB', (size, size))
    px = img.load()
    # value noise: coarse blotches + fine grain
    coarse = [[rnd.uniform(-1, 1) for _ in range(9)] for _ in range(9)]

    def blot(x, y):
        fx, fy = x / size * 8, y / size * 8
        ix, iy = int(fx), int(fy)
        tx, ty = fx - ix, fy - iy
        a = coarse[iy % 8][ix % 8] * (1 - tx) + coarse[iy % 8][(ix + 1) % 8] * tx
        b = coarse[(iy + 1) % 8][ix % 8] * (1 - tx) + coarse[(iy + 1) % 8][(ix + 1) % 8] * tx
        return a * (1 - ty) + b * ty
    for y in range(size):
        for x in range(size):
            n = blot(x, y) * 0.5 + rnd.uniform(-1, 1) * grain * 0.5
            px[x, y] = tuple(max(0, min(255, int((b + n * v) * 255))) for b, v in zip(base, var))
    return img


def _asphalt():
    img = _noise_img(TEX_SIZE, (0.30, 0.30, 0.31), (0.05, 0.05, 0.05), 1, grain=1.4)
    from PIL import ImageDraw
    d = ImageDraw.Draw(img)
    rnd = random.Random(4)
    for _ in range(3):        # tar-sealed cracks
        x, y = rnd.randrange(TEX_SIZE), rnd.randrange(TEX_SIZE)
        pts = [(x, y)]
        for _ in range(6):
            x += rnd.randint(-14, 14)
            y += rnd.randint(4, 18)
            pts.append((x, y))
        d.line(pts, fill=(46, 46, 48), width=2)
    return img


def _pavement():
    img = _noise_img(TEX_SIZE, (0.66, 0.65, 0.62), (0.05, 0.05, 0.05), 2)
    from PIL import ImageDraw
    d = ImageDraw.Draw(img)
    rnd = random.Random(5)
    n = 4
    s = TEX_SIZE // n
    for i in range(n):
        for j in range(n):
            k = rnd.uniform(-0.04, 0.04)
            box = (i * s + 2, j * s + 2, i * s + s - 2, j * s + s - 2)
            overlay = tuple(int(255 * (0.64 + k)) for _ in range(3))
            d.rectangle(box, outline=None, fill=None)
            d.rectangle((i * s, j * s, i * s + s, j * s + 1), fill=(120, 118, 112))
            d.rectangle((i * s, j * s, i * s + 1, j * s + s), fill=(120, 118, 112))
    return img


def _grass():
    img = _noise_img(TEX_SIZE, (0.27, 0.52, 0.14), (0.06, 0.10, 0.04), 3, grain=1.6)
    return img


def _concrete():
    return _noise_img(TEX_SIZE, (0.70, 0.69, 0.66), (0.06, 0.06, 0.06), 6)


def _facade(kind):
    """One tile = one window bay, 4 m wide x 3.2 m tall. Wall is near-white so the
    per-building vertex colour tints it."""
    from PIL import Image, ImageDraw
    W, H = 128, 102
    if kind == 'office':
        img = Image.new('RGB', (W, H), (205, 210, 215))
        d = ImageDraw.Draw(img)
        for y in range(6, H - 10):
            t = y / H
            c = (int(70 + 60 * t), int(95 + 60 * t), int(125 + 50 * t))
            d.line((4, y, W - 4, y), fill=c)
        d.line((W // 2, 6, W // 2, H - 10), fill=(190, 195, 200), width=3)
        d.rectangle((0, H - 10, W, H), fill=(215, 218, 222))
        d.polygon([(10, 8), (40, 8), (16, 60), (6, 60)], fill=(150, 175, 200))  # reflection
        return img
    img = Image.new('RGB', (W, H), (235, 232, 225))
    d = ImageDraw.Draw(img)
    rnd = random.Random(8)
    for _ in range(400):    # plaster texture
        x, y = rnd.randrange(W), rnd.randrange(H)
        g = rnd.randint(215, 245)
        d.point((x, y), fill=(g, g - 3, g - 8))
    wx0, wx1, wy0, wy1 = 30, 98, 22, 82
    d.rectangle((wx0 - 4, wy0 - 4, wx1 + 4, wy1 + 4), fill=(250, 250, 248))       # frame
    for y in range(wy0, wy1):
        t = (y - wy0) / (wy1 - wy0)
        d.line((wx0, y, wx1, y), fill=(int(55 + 50 * t), int(70 + 50 * t), int(90 + 45 * t)))
    d.line((64, wy0, 64, wy1), fill=(245, 245, 242), width=3)                      # mullion
    d.polygon([(wx0 + 6, wy0 + 4), (wx0 + 22, wy0 + 4), (wx0 + 10, wy1 - 20), (wx0 + 4, wy1 - 20)], fill=(140, 160, 180))
    d.rectangle((wx0 - 6, wy1 + 4, wx1 + 6, wy1 + 9), fill=(200, 198, 190))      # sill
    return img


TEXTURES = {
    'asphalt': _asphalt, 'pavement': _pavement, 'grass': _grass, 'concrete': _concrete,
    'facade_res': lambda: _facade('res'), 'facade_office': lambda: _facade('office'),
}


def ensure_textures(folder):
    os.makedirs(folder, exist_ok=True)
    for name, fn in TEXTURES.items():
        p = os.path.join(folder, name + '.png')
        if not os.path.exists(p):
            fn().save(p)
    return folder


def load_texture(path):
    """Load a png with mipmaps + anisotropic filtering, repeating."""
    from ursina import application
    pt = application.base.loader.loadTexture(Filename.fromOsSpecific(path))
    pt.setMinfilter(SamplerState.FT_linear_mipmap_linear)
    pt.setMagfilter(SamplerState.FT_linear)
    pt.setAnisotropicDegree(8)
    pt.setWrapU(SamplerState.WM_repeat)
    pt.setWrapV(SamplerState.WM_repeat)
    return Texture(pt)


# ------------------------------------------------------------- mesh builder
def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _norm(v):
    L = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2) or 1.0
    return (v[0] / L, v[1] / L, v[2] / L)


class MeshBuilder:
    def __init__(self):
        self.v, self.t, self.n, self.uv, self.c = [], [], [], [], []

    def quad(self, pts, col=(1, 1, 1, 1), uvs=None, outward=None):
        """pts: 4 corners in order around the quad. `outward` picks the visible side."""
        p0, p1, p2, p3 = pts
        # Ursina (left-handed): front face normal = -(e1 x e2)
        n = _cross(_sub(p1, p0), _sub(p2, p0))
        n = (-n[0], -n[1], -n[2])
        if outward is not None and n[0] * outward[0] + n[1] * outward[1] + n[2] * outward[2] < 0:
            pts = [p0, p3, p2, p1]
            if uvs:
                uvs = [uvs[0], uvs[3], uvs[2], uvs[1]]
            n = (-n[0], -n[1], -n[2])
        n = _norm(n)
        i = len(self.v)
        self.v += [Vec3(*p) for p in pts]
        self.n += [Vec3(*n)] * 4
        self.uv += uvs if uvs else [(0, 0), (1, 0), (1, 1), (0, 1)]
        c = tuple(col) if len(col) == 4 else (*col, 1)
        self.c += [ucolor.rgba(*c)] * 4
        self.t += [(i, i + 1, i + 2), (i, i + 2, i + 3)]

    def ground_quad(self, x0, z0, x1, z1, y=0.0, col=(1, 1, 1, 1), tile=4.0, rot=False):
        """Horizontal quad facing up with world-space UVs (tile = metres per texture repeat)."""
        pts = [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)]
        uvs = [(p[0] / tile, p[2] / tile) for p in pts]
        if rot:
            uvs = [(p[2] / tile, p[0] / tile) for p in pts]
        self.quad(pts, col, uvs, outward=(0, 1, 0))

    def box(self, x0, y0, z0, x1, y1, z1, col=(1, 1, 1, 1), tile=None, facade=None,
            top=True, bottom=False, top_builder=None):
        """Axis-aligned box. facade=(w, h) maps side UVs as repeating window bays."""
        faces = [
            ([(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)], (0, 0, -1), x1 - x0),
            ([(x1, y0, z1), (x0, y0, z1), (x0, y1, z1), (x1, y1, z1)], (0, 0, 1), x1 - x0),
            ([(x0, y0, z1), (x0, y0, z0), (x0, y1, z0), (x0, y1, z1)], (-1, 0, 0), z1 - z0),
            ([(x1, y0, z0), (x1, y0, z1), (x1, y1, z1), (x1, y1, z0)], (1, 0, 0), z1 - z0),
        ]
        h = y1 - y0
        for pts, out, w in faces:
            if facade:
                fw, fh = facade
                bays = max(1, round(w / fw))
                floors = max(1, round(h / fh))
                uvs = [(0, 0), (bays, 0), (bays, floors), (0, floors)]
            elif tile:
                uvs = [(0, 0), (w / tile, 0), (w / tile, h / tile), (0, h / tile)]
            else:
                uvs = None
            self.quad(pts, col, uvs, outward=out)
        tb = top_builder or self
        if top:
            tb.ground_quad(x0, z0, x1, z1, y1, col if top_builder is None else (1, 1, 1, 1), tile or 4.0)
        if bottom:
            self.quad([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)], col, outward=(0, -1, 0))

    def oriented_box(self, cx, cy, cz, sx, sy, sz, heading, col, pitch=0.0):
        """Box rotated by heading (deg, clockwise from +z) - used for markings on slopes."""
        hr = math.radians(heading)
        f = (math.sin(hr), 0, math.cos(hr))
        r = (math.cos(hr), 0, -math.sin(hr))
        pr = math.radians(pitch)
        f = (f[0] * math.cos(pr), math.sin(pr), f[2] * math.cos(pr))
        up = _norm(_cross(r, f))
        up = (-up[0], -up[1], -up[2]) if up[1] < 0 else up

        def P(a, b, c):
            return (cx + r[0] * a + up[0] * b + f[0] * c, cy + r[1] * a + up[1] * b + f[1] * c,
                    cz + r[2] * a + up[2] * b + f[2] * c)
        hx, hy, hz = sx / 2, sy / 2, sz / 2
        self.quad([P(-hx, hy, -hz), P(hx, hy, -hz), P(hx, hy, hz), P(-hx, hy, hz)], col, outward=up)

    def empty(self):
        return not self.v

    def mesh(self):
        return Mesh(vertices=self.v, triangles=self.t, normals=self.n, uvs=self.uv, colors=self.c)
