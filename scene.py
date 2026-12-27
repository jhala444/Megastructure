"""Relay: 10 shots x 3 s, all geometry and materials made in code. Blender 5.x, Cycles.
blender -b -P scene.py -- --out frames [--start 0 --end 719 | --frames 36,108] [--samples 64] [--res 100]"""
import bpy, math, random, sys, os, argparse
from mathutils import Vector, noise

ap = argparse.ArgumentParser()
ap.add_argument("--out", default="frames")
ap.add_argument("--start", type=int, default=0)
ap.add_argument("--end", type=int, default=719)
ap.add_argument("--frames", default="")
ap.add_argument("--samples", type=int, default=64)
ap.add_argument("--res", type=int, default=100)
A = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])

FPS, SHOT = 24, 72
random.seed(7)
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
SUN = Vector((0.78, 0.40, 0.30)).normalized()


# ---------- node helpers ----------
def N(t, kind, **inputs):
    n = t.nodes.new(kind)
    for k, v in inputs.items():
        s = n.inputs[int(k[1:])] if k[0] == "i" and k[1:].isdigit() else n.inputs[k]
        if isinstance(v, bpy.types.NodeSocket):
            t.links.new(v, s)
        else:
            s.default_value = v
    return n


def M(t, op, a, b=0.0):
    n = t.nodes.new("ShaderNodeMath"); n.operation = op
    for i, v in enumerate((a, b)):
        if isinstance(v, bpy.types.NodeSocket): t.links.new(v, n.inputs[i])
        else: n.inputs[i].default_value = v
    return n.outputs[0]


def V(t, op, a, b=None):
    n = t.nodes.new("ShaderNodeVectorMath"); n.operation = op
    for i, v in enumerate((a, b)):
        if v is None: continue
        if isinstance(v, bpy.types.NodeSocket): t.links.new(v, n.inputs[i])
        else: n.inputs[i].default_value = v
    return n.outputs["Value" if op in ("DOT_PRODUCT", "LENGTH") else "Vector"]


def mix(t, fac, a, b):
    n = t.nodes.new("ShaderNodeMix"); n.data_type = "RGBA"
    for idx, v in ((0, fac), (6, a), (7, b)):
        if isinstance(v, bpy.types.NodeSocket): t.links.new(v, n.inputs[idx])
        else: n.inputs[idx].default_value = v if idx == 0 else (*v, 1)
    return n.outputs[2]


def ramp(t, x, lo, hi):
    n = N(t, "ShaderNodeMapRange", i0=x, i1=lo, i2=hi)
    n.interpolation_type = "SMOOTHSTEP"
    return n.outputs[0]


def fog_color(t, direction):
    """Shared by sky horizon and aerial perspective so far layers melt into the sky."""
    warm = M(t, "POWER", M(t, "MAXIMUM", V(t, "DOT_PRODUCT", direction, SUN), 0.0), 3.0)
    return mix(t, warm, (0.17, 0.23, 0.30), (0.66, 0.50, 0.36))


def fogged(t, shader, density=0.00048):
    geo = t.nodes.new("ShaderNodeNewGeometry")
    cam = t.nodes.new("ShaderNodeCameraData")
    z = t.nodes.new("ShaderNodeSeparateXYZ"); t.links.new(geo.outputs["Position"], z.inputs[0])
    low = M(t, "POWER", 2.718, M(t, "MULTIPLY", M(t, "MAXIMUM", z.outputs[2], 0.0), -1 / 75))
    d = M(t, "MULTIPLY", cam.outputs["View Distance"], M(t, "ADD", M(t, "MULTIPLY", low, 2.6), 0.55))
    fac = M(t, "SUBTRACT", 1.0, M(t, "POWER", 2.718, M(t, "MULTIPLY", d, -density)))
    fac = M(t, "MULTIPLY", fac, t.nodes.new("ShaderNodeLightPath").outputs["Is Camera Ray"])
    view = V(t, "MULTIPLY", geo.outputs["Incoming"], (-1, -1, -1))
    em = N(t, "ShaderNodeEmission", Color=fog_color(t, view))
    return N(t, "ShaderNodeMixShader", i0=fac, i1=shader, i2=em.outputs[0]).outputs[0]


def new_mat(name):
    m = bpy.data.materials.new(name); m.use_nodes = True
    m.node_tree.nodes.clear()
    return m, m.node_tree


def finish(t, shader):
    N(t, "ShaderNodeOutputMaterial", Surface=shader)


def surface(name, c1, c2, metal, rough, panel=(9.0, 4.5), bump=0.6, windows=None, scale=0.035):
    m, t = new_mat(name)
    pos = t.nodes.new("ShaderNodeNewGeometry").outputs["Position"]
    s = t.nodes.new("ShaderNodeSeparateXYZ"); t.links.new(pos, s.inputs[0])
    u = M(t, "ADD", s.outputs[0], s.outputs[1])
    z = s.outputs[2]
    big = N(t, "ShaderNodeTexNoise", Vector=pos, Scale=scale, Detail=8.0, Roughness=0.65).outputs[0]
    fine = N(t, "ShaderNodeTexNoise", Vector=V(t, "MULTIPLY", pos, (1, 1, 0.12)), Scale=0.6, Detail=6.0).outputs[0]
    col = mix(t, ramp(t, big, 0.35, 0.65), c1, c2)
    col = mix(t, M(t, "MULTIPLY", ramp(t, fine, 0.48, 0.72), 0.55), col, tuple(c * 0.4 for c in c1))
    height = fine
    if panel:
        pu, pz = M(t, "DIVIDE", u, panel[0]), M(t, "DIVIDE", z, panel[1])
        seam = M(t, "MAXIMUM", M(t, "LESS_THAN", M(t, "FRACT", pu), 0.025),
                 M(t, "LESS_THAN", M(t, "FRACT", pz), 0.04))
        cell = t.nodes.new("ShaderNodeCombineXYZ")
        t.links.new(M(t, "FLOOR", pu), cell.inputs[0]); t.links.new(M(t, "FLOOR", pz), cell.inputs[1])
        rnd = N(t, "ShaderNodeTexWhiteNoise", Vector=cell.outputs[0]).outputs["Value"]
        col = mix(t, M(t, "MULTIPLY", rnd, 0.35), col, tuple(c * 1.7 for c in c2))
        col = mix(t, seam, col, (0.006, 0.007, 0.009))
        height = M(t, "SUBTRACT", M(t, "MULTIPLY", fine, 0.25), seam)
    nrm = N(t, "ShaderNodeBump", Strength=bump, Distance=0.6, Height=height).outputs[0]
    rg = M(t, "ADD", rough - 0.12, M(t, "MULTIPLY", big, 0.25))
    p = N(t, "ShaderNodeBsdfPrincipled", **{"Base Color": col, "Metallic": metal, "Roughness": rg, "Normal": nrm})
    if windows:
        cw, ch, share = windows
        wu, wz = M(t, "DIVIDE", u, cw), M(t, "DIVIDE", z, ch)
        cell = t.nodes.new("ShaderNodeCombineXYZ")
        t.links.new(M(t, "FLOOR", wu), cell.inputs[0]); t.links.new(M(t, "FLOOR", wz), cell.inputs[1])
        rnd = N(t, "ShaderNodeTexWhiteNoise", Vector=cell.outputs[0]).outputs["Value"]
        row = N(t, "ShaderNodeTexWhiteNoise", Vector=V(t, "MULTIPLY", cell.outputs[0], (0, 1, 0))).outputs["Value"]
        lit = M(t, "GREATER_THAN", M(t, "ADD", rnd, M(t, "MULTIPLY", row, 0.45)), 1.45 - share * 1.4)
        fu, fz = M(t, "FRACT", wu), M(t, "FRACT", wz)
        mask = M(t, "MULTIPLY", M(t, "MULTIPLY", M(t, "GREATER_THAN", fu, 0.18), M(t, "LESS_THAN", fu, 0.82)),
                 M(t, "MULTIPLY", M(t, "GREATER_THAN", fz, 0.36), M(t, "LESS_THAN", fz, 0.64)))
        em = M(t, "MULTIPLY", M(t, "MULTIPLY", lit, mask), M(t, "ADD", M(t, "MULTIPLY", rnd, 5.0), 0.6))
        t.links.new(em, p.inputs["Emission Strength"])
        t.links.new(mix(t, ramp(t, row, 0.6, 0.9), (1.0, 0.50, 0.18), (0.55, 0.75, 1.0)), p.inputs["Emission Color"])
    finish(t, fogged(t, p.outputs[0]))
    return m


def glow(name, color, strength):
    m, t = new_mat(name)
    e = N(t, "ShaderNodeEmission", Color=(*color, 1), Strength=strength)
    finish(t, fogged(t, e.outputs[0]))
    return m, e


HULL = surface("hull", (0.030, 0.037, 0.048), (0.075, 0.085, 0.10), 0.75, 0.42)
TRIM = surface("trim", (0.16, 0.16, 0.16), (0.30, 0.28, 0.25), 0.35, 0.55, panel=(5.0, 3.0))
GLASS = surface("glass", (0.012, 0.018, 0.028), (0.03, 0.045, 0.065), 0.9, 0.18, panel=(2.4, 4.0),
                bump=0.15, windows=(2.4, 4.0, 0.16))
DECKW = surface("habitat", (0.05, 0.055, 0.065), (0.11, 0.11, 0.12), 0.5, 0.45, windows=(3.0, 4.5, 0.32))
ROCK = surface("rock", (0.018, 0.020, 0.022), (0.085, 0.072, 0.058), 0.0, 0.92, panel=None, bump=1.0, scale=0.012)
FAR = surface("mountain", (0.012, 0.022, 0.040), (0.035, 0.052, 0.078), 0.0, 0.95, panel=None, bump=1.0, scale=0.004)
AMBER, _ = glow("amber", (1.0, 0.45, 0.12), 9.0)
CYAN, _ = glow("thruster", (0.35, 0.65, 1.0), 18.0)
RED, RED_E = glow("beacon", (1.0, 0.04, 0.02), 30.0)


# ---------- geometry ----------
class Mesh:
    def __init__(self): self.v, self.f = [], []

    def hexa(self, p):
        n = len(self.v); self.v += p
        for q in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            self.f.append([n + i for i in q])

    def box(self, x, y, z, sx, sy, sz, rz=0.0):
        c, s = math.cos(rz), math.sin(rz)
        self.hexa([(x + dx * sx / 2 * c - dy * sy / 2 * s, y + dx * sx / 2 * s + dy * sy / 2 * c, z + dz * sz / 2)
                   for dz in (-1, 1) for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1))])

    def beam(self, a, b, r):
        a, b = Vector(a), Vector(b); d = (b - a).normalized()
        s = d.orthogonal().normalized() * r; w = d.cross(s)
        self.hexa([tuple(p + o) for p in (a, b) for o in (-s - w, s - w, s + w, -s + w)])

    def cyl(self, x, y, z0, z1, r0, r1=None, n=20):
        r1 = r0 if r1 is None else r1; k = len(self.v)
        for r, z in ((r0, z0), (r1, z1)):
            self.v += [(x + r * math.cos(6.2832 * i / n), y + r * math.sin(6.2832 * i / n), z) for i in range(n)]
        self.f += [[k + i, k + (i + 1) % n, k + n + (i + 1) % n, k + n + i] for i in range(n)]
        self.f += [[k + i for i in range(n)][::-1], [k + n + i for i in range(n)]]

    def obj(self, name, mat, bevel=0.0, parent=None):
        me = bpy.data.meshes.new(name); me.from_pydata(self.v, [], self.f); me.update()
        me.materials.append(mat)
        o = bpy.data.objects.new(name, me); sc.collection.objects.link(o); o.parent = parent
        if bevel:
            b = o.modifiers.new("bevel", "BEVEL"); b.width = bevel; b.limit_method = "ANGLE"
        return o


hull, trim, glass, hab, amber, red = (Mesh() for _ in range(6))
U = random.uniform


def mast(x, y, z, h):
    hull.cyl(x, y, z, z + h, h * 0.014, h * 0.003, 6)
    for i in range(1, 5):
        zz = z + h * i / 5.5
        hull.beam((x - h * 0.06, y, zz), (x + h * 0.06, y, zz), h * 0.004)
    red.box(x, y, z + h, 1.1, 1.1, 1.1)


def slab(cx, cy, z0, w, d, h, lean, detail=True):
    """Tapered slab with a raked crown. lean = +1 / -1: which side of the crown is higher."""
    def half(z): return w / 2 * (1 - 0.30 * (z - z0) / h)
    hl, hr = (h, h * 0.86) if lean < 0 else (h * 0.86, h)
    a, b = half(z0), half(z0 + h * 0.93)
    glass.hexa([(cx - a, cy - d / 2, z0), (cx + a, cy - d / 2, z0), (cx + a, cy + d / 2, z0), (cx - a, cy + d / 2, z0),
                (cx - b, cy - d / 2, z0 + hl), (cx + b, cy - d / 2, z0 + hr), (cx + b, cy + d / 2, z0 + hr), (cx - b, cy + d / 2, z0 + hl)])
    low = min(hl, hr)
    for side in (-1, 1):  # corner spines and side cores
        hull.beam((cx + side * a, cy - d / 2, z0), (cx + side * b, cy - d / 2, z0 + (hl if side < 0 else hr) + 6), 1.8)
        hull.beam((cx + side * a * 0.96, cy, z0), (cx + side * b * 0.96, cy, z0 + low * 0.9), d * 0.16)
    z = z0 + 8
    while z < z0 + low - 4:
        hw = half(z)
        hull.box(cx, cy, z, hw * 2 + 1.6, d + 1.6, 1.1 if detail else 2.5)
        if detail:
            if random.random() < 0.3:
                trim.box(cx + U(-hw * 0.5, hw * 0.5), cy - d / 2 - 0.8, z + 1.4, U(5, hw), 1.6, 1.6)
            if random.random() < 0.12:
                amber.box(cx + U(-hw * 0.6, hw * 0.6), cy - d / 2 - 1.0, z - 0.8, U(3, 12), 0.3, 0.35)
            for side in (-1, 1):
                if random.random() < 0.65:
                    m = random.choice((hull, hull, trim, hab))
                    sx, sz = U(2, 9), U(3, 13)
                    m.box(cx + side * (hw + sx * 0.4), cy + U(-d * 0.35, d * 0.35), z + sz / 2, sx, U(4, d * 0.5), sz)
                    for k in range(3):
                        hull.box(cx + side * (hw + sx * 0.9), cy + U(-d * 0.4, d * 0.4), z + U(0, sz), 1.2, 1.6, U(0.6, 2.5))
        z += 8.0 if detail else 22.0
    for i in range(-3, 4):  # front fins
        if abs(i) == 3 or i == 0 or random.random() < 0.4:
            top = z0 + low * U(0.55, 0.98)
            hull.beam((cx + i * a / 3.4, cy - d / 2 - 1.0, z0), (cx + i * b / 3.4, cy - d / 2 - 1.0, top), 0.7 if detail else 1.4)
    if detail:  # mullions, vents and small service boxes catch the raking light
        for i in range(-5, 6):
            hull.beam((cx + i * a / 5.6, cy - d / 2 - 0.35, z0), (cx + i * b / 5.6, cy - d / 2 - 0.35, z0 + low - 3), 0.28)
        for _ in range(420):
            z = U(z0 + 6, z0 + low - 8); x = cx + U(-0.9, 0.9) * half(z)
            random.choice((hull, hull, hull, trim)).box(x, cy - d / 2 - 0.6, z, U(0.6, 3.5), U(0.5, 1.6), U(0.4, 2.2))
    for i in range(3):
        mast(cx + U(-b * 0.8, b * 0.8), cy + U(-d * 0.3, d * 0.3), z0 + low - 2, U(22, 60) * (h / 380))


def rubble(mesh, cx, cy, z, rx, ry, n, smin, smax):
    for _ in range(n):
        sx, sy, sz = U(smin, smax), U(smin, smax), U(smin, smax) * 0.6
        mesh.box(cx + U(-rx, rx), cy + U(-ry, ry), z + sz / 2, sx, sy, sz)


# main relay: two unequal slabs with sky bridges
slab(-36, 6, 92, 46, 34, 330, -1)
slab(32, -2, 92, 58, 42, 440, 1)
for z in (168, 262, 338):
    hab.box(-4, 2, z, 30, 14, 9); trim.box(-4, 2, z - 5.6, 34, 17, 1.6); trim.box(-4, 2, z + 5.4, 34, 17, 1.0)
    amber.box(-4, -7.2, z - 4.4, 24, 0.3, 0.4)
    for i in range(10):  # lit cabin windows
        amber.box(-15 + i * 2.5, -5.2, z + 1.2, 1.7, 0.3, 1.5)
# podium, service blocks, legs
for z, sx, sy, sz, m in ((48, 190, 110, 12, hull), (62, 160, 92, 16, hab), (74, 176, 100, 6, trim), (86, 134, 76, 18, hull)):
    m.box(0, 0, z, sx, sy, sz)
    for _ in range(70):
        side = random.choice((-1, 1))
        random.choice((hull, hull, trim)).box(U(-sx / 2, sx / 2), side * sy / 2, z + U(-sz / 2, sz / 2), U(2, 14), U(2, 7), U(1.5, 9))
rubble(hab, 0, 0, 92, 80, 36, 40, 6, 20)
for x in range(-90, 91, 30):
    for y in (-52, 52):
        hull.beam((x, y, 45), (x + U(-6, 6), y * 1.25, 6), 3.0)
        trim.beam((x, y, 45), (x + 30, y * 1.2, 14), 1.0)
for _ in range(14):
    mast(U(-85, 85), U(-45, 45), 95, U(14, 38))
# pipes down the right flank
for i in range(6):
    hull.beam((66 + i * 3, -30 + i * 7, 45), (60 + i * 2, -18 + i * 5, U(150, 260)), 1.1)
# landing deck
DX, DY, DZ = -142, -34, 112
trim.cyl(DX, DY, DZ - 2, DZ, 40, n=8); hull.cyl(DX, DY, DZ - 9, DZ - 2, 30, 38, 8)
hull.beam((DX + 20, DY, DZ - 6), (-55, -8, DZ - 6), 4.0)
hull.beam((DX, DY, DZ - 9), (-62, -10, 58), 3.0)
hull.cyl(DX, DY, 20, DZ - 9, 7, 5, 8)
for i in range(32):
    a = i / 32 * 6.2832
    x, y = DX + 39 * math.cos(a), DY + 39 * math.sin(a)
    hull.box(x, y, DZ + 1.2, 0.5, 0.5, 2.4); amber.box(x, y, DZ + 0.2, 0.9, 0.9, 0.3)
hab.box(DX + 22, DY + 12, DZ + 4, 14, 10, 8); rubble(trim, DX - 8, DY + 14, DZ, 18, 12, 14, 1.5, 5)
mast(DX - 30, DY + 16, DZ, 26)
# distant relays
for (x, y, h, w) in ((-540, 620, 300, 70), (470, 1000, 380, 90), (-190, 1350, 270, 80)):
    slab(x, y, 40, w, w * 0.6, h, random.choice((-1, 1)), detail=False)
    slab(x + w * 0.75, y + 30, 40, w * 0.6, w * 0.5, h * 0.6, 1, detail=False)
    hull.box(x + 20, y, 30, w * 2.4, w * 1.4, 40); rubble(hab, x + 20, y, 45, w, w * 0.6, 14, 10, 28)

hull.obj("hull", HULL, 0.22); trim.obj("trim", TRIM, 0.18); glass.obj("glass", GLASS, 0.5)
hab.obj("habitat", DECKW, 0.22); amber.obj("amber", AMBER); red.obj("red", RED)


def terrain(name, x0, x1, y0, y1, nx, ny, fn, mat):
    v = [(x, y, fn(x, y)) for j in range(ny + 1) for i in range(nx + 1)
         for x, y in ((x0 + (x1 - x0) * i / nx, y0 + (y1 - y0) * j / ny),)]
    f = [(j * (nx + 1) + i, j * (nx + 1) + i + 1, (j + 1) * (nx + 1) + i + 1, (j + 1) * (nx + 1) + i)
         for j in range(ny) for i in range(nx)]
    m = Mesh(); m.v, m.f = v, f
    return m.obj(name, mat)


def fbm(x, y, s, oct=7):
    return noise.fractal((x * s, y * s, 0.37), 0.9, 2.1, oct, noise_basis="PERLIN_ORIGINAL")


def ground(x, y):
    mesa = 42 * max(0.0, 1 - (max(0.0, math.hypot(x, y * 1.3) - 110) / 90) ** 2)
    return -8 + mesa + fbm(x, y, 0.008) * 16 * (1.0 if math.hypot(x, y) > 110 else 0.15)


def ridge(x, y):
    env = max(0.0, 1 - ((y - 2500) / 650) ** 2)
    peak = 360 + 420 * math.exp(-((x + 750) / 650) ** 2) + 160 * fbm(x, 0, 0.0016, 4)
    return -20 + env * max(0.0, peak + 170 * fbm(x, y, 0.0035) - 90 * abs(fbm(x, y, 0.009)))


terrain("ground", -1500, 1500, -1400, 1500, 300, 290, ground, ROCK)
terrain("range", -3600, 3600, 1850, 3150, 420, 90, ridge, FAR)

# scattered crags for foreground depth
ico = bpy.data.meshes.new("rock")
import bmesh
bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=5, radius=1.0)
for vert in bm.verts:
    vert.co *= 1 + 0.45 * noise.fractal(vert.co * 1.7, 0.8, 2.0, 5)
bm.to_mesh(ico); bm.free(); ico.materials.append(ROCK)
for i in range(260):
    x, y = U(-750, 750), U(-1000, 500)
    if math.hypot(x, y) < 175 or math.hypot(x - DX, y - DY) < 60: continue
    o = bpy.data.objects.new("crag", ico); sc.collection.objects.link(o)
    s = U(4, 20)
    o.location = (x, y, ground(x, y)); o.scale = (s * U(0.8, 1.6), s, s * U(0.4, 1.1)); o.rotation_euler = (U(-.3, .3), U(-.3, .3), U(0, 6.28))
# ---------- ships (original twin-nacelle skiff) ----------
def empty(name):
    e = bpy.data.objects.new(name, None); sc.collection.objects.link(e); return e


def skiff(name):
    root = empty(name)
    h, t_, g, a = Mesh(), Mesh(), Mesh(), Mesh()
    def wedge(x0, x1, w0, w1, t0, t1, zc=0.0, yc=0.0, m=h):
        m.hexa([(x0, yc - w0, zc - t0), (x1, yc - w1, zc - t1), (x1, yc + w1, zc - t1), (x0, yc + w0, zc - t0),
                (x0, yc - w0, zc + t0), (x1, yc - w1, zc + t1), (x1, yc + w1, zc + t1), (x0, yc + w0, zc + t0)])
    wedge(-9, 6, 3.2, 2.6, 1.5, 1.6); wedge(6, 17, 2.6, 0.4, 1.6, 0.3)
    wedge(2, 8, 1.3, 0.8, 0.7, 0.4, 1.9, m=t_)
    for s in (-1, 1):
        wedge(-13, 3, 1.5, 1.2, 1.2, 1.0, -0.6, s * 7.2)
        wedge(-7, 1, 5.0, 2.0, 0.25, 0.2, -0.4, s * 3.5, t_)
        h.beam((-10, s * 7.2, 0), (-14, s * 9.0, 4.2), 0.3)
        g.box(-13.15, s * 7.2, -0.6, 0.3, 2.0, 1.6); a.box(2.8, s * 8.5, -0.6, 0.8, 0.25, 0.25)
    for _ in range(40):
        t_.box(U(-8, 5), U(-2.4, 2.4), 1.6, U(0.4, 2), U(0.3, 1), U(0.15, 0.5))
    for i, (m, mt, bv) in enumerate(((h, HULL, 0.12), (t_, TRIM, 0.08), (g, CYAN, 0), (a, AMBER, 0))):
        m.obj(f"{name}{i}", mt, bv, root)
    return root


ship = skiff("ship")
parked = skiff("parked"); parked.location = (DX - 10, DY - 12, DZ + 2.6); parked.rotation_euler = (0, 0, 0.5); parked.scale = (0.7, 0.7, 0.7)
traffic = [skiff(f"far{i}") for i in range(3)]
dish = empty("dish"); dm, ds = Mesh(), Mesh()
dm.cyl(0, 0, 0, 3, 1.0, n=10)
ds.beam((-9, 0, 5), (9, 0, 5), 0.6)
for i in range(-4, 5):
    ds.box(i * 2.1, 0, 5, 1.7, 0.4, 5.5 - abs(i) * 0.7)
dm.obj("dishbase", HULL, 0, dish); ds.obj("dishpanel", TRIM, 0, dish)
dish.location = (DX + 22, DY + 12, DZ + 8)


# ---------- mist: soft drifting cards ----------
def mist(name, loc, w, h, strength, flat=False, seed=0.0):
    m, t = new_mat(name)
    tc = t.nodes.new("ShaderNodeTexCoord")
    mp = N(t, "ShaderNodeMapping", Vector=tc.outputs["Object"], Scale=(w / 260, h / (260 if flat else 70), 1.0))
    mp.inputs["Location"].default_value = (seed, seed * 1.7, 0)
    nz = N(t, "ShaderNodeTexNoise", Vector=mp.outputs[0], Scale=1.0, Detail=9.0, Roughness=0.62).outputs[0]
    edge = M(t, "SUBTRACT", 1.0, ramp(t, V(t, "LENGTH", tc.outputs["Object"]), 0.35, 0.98))
    alpha = M(t, "MULTIPLY", M(t, "MULTIPLY", ramp(t, nz, 0.40, 0.72), edge), strength)
    geo = t.nodes.new("ShaderNodeNewGeometry")
    col = fog_color(t, V(t, "MULTIPLY", geo.outputs["Incoming"], (-1, -1, -1)))
    col = mix(t, ramp(t, nz, 0.5, 0.8), col, (0.55, 0.55, 0.56))
    em = N(t, "ShaderNodeEmission", Color=col).outputs[0]
    tr = t.nodes.new("ShaderNodeBsdfTransparent").outputs[0]
    finish(t, N(t, "ShaderNodeMixShader", i0=alpha, i1=tr, i2=em).outputs[0])
    q = Mesh(); q.v = [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)]; q.f = [(0, 1, 2, 3)]
    o = q.obj(name, m); o.location = loc; o.scale = (w, h, 1)
    if not flat: o.rotation_euler.x = math.pi / 2
    o.visible_shadow = False; o.visible_diffuse = False; o.visible_glossy = False
    return mp


drift = [mist("sea_low", (0, 100, 9), 1500, 1500, 0.85, True, 3.0),
         mist("sea_high", (-100, 0, 24), 1100, 1100, 0.55, True, 11.0),
         mist("bank_mid", (-280, 260, 60), 520, 120, 0.8, False, 5.0),
         mist("bank_far", (250, 700, 90), 900, 190, 0.85, False, 8.0),
         mist("bank_back", (-200, 1650, 150), 2200, 300, 0.9, False, 2.0)]


# ---------- sky ----------
world = bpy.data.worlds.new("sky"); sc.world = world; world.use_nodes = True
t = world.node_tree; t.nodes.clear()
d = V(t, "NORMALIZE", t.nodes.new("ShaderNodeTexCoord").outputs["Generated"])
sep = t.nodes.new("ShaderNodeSeparateXYZ"); t.links.new(d, sep.inputs[0])
el = sep.outputs[2]
sky = mix(t, ramp(t, el, 0.02, 0.55), (0.25, 0.33, 0.43), (0.022, 0.050, 0.105))
sun_amt = M(t, "MAXIMUM", V(t, "DOT_PRODUCT", d, SUN), 0.0)
cloud_maps = []
for scale, lo, hi, col_a, col_b, z_lo, z_hi in (
        (2.3, 0.50, 0.66, (0.34, 0.36, 0.39), (1.05, 0.72, 0.45), 0.05, 0.42),
        (5.5, 0.54, 0.74, (0.10, 0.14, 0.21), (0.55, 0.43, 0.36), 0.16, 0.75)):
    mp = N(t, "ShaderNodeMapping", Vector=d, Scale=(1.0, 1.0, 3.6)); cloud_maps.append(mp)
    nz = N(t, "ShaderNodeTexNoise", Vector=mp.outputs[0], Scale=scale, Detail=12.0, Roughness=0.64, Distortion=0.25).outputs[0]
    band = M(t, "MULTIPLY", ramp(t, el, z_lo - 0.05, z_lo + 0.05), M(t, "SUBTRACT", 1.0, ramp(t, el, z_hi - 0.15, z_hi)))
    lit = M(t, "MULTIPLY", ramp(t, nz, lo, hi + 0.08), M(t, "ADD", M(t, "POWER", sun_amt, 2.0), 0.45))
    sky = mix(t, M(t, "MULTIPLY", ramp(t, nz, lo, hi), band), sky, mix(t, lit, col_a, col_b))
sky = mix(t, M(t, "SUBTRACT", 1.0, ramp(t, el, 0.0, 0.14)), sky, fog_color(t, d))
sky = mix(t, M(t, "POWER", sun_amt, 26.0), sky, (1.15, 0.76, 0.48))
bg = N(t, "ShaderNodeBackground", Color=sky, Strength=1.0)
N(t, "ShaderNodeOutputWorld", Surface=bg.outputs[0])


def sun_lamp(name, towards, color, power, angle):
    l = bpy.data.lights.new(name, "SUN"); l.color = color; l.energy = power; l.angle = angle
    o = bpy.data.objects.new(name, l); sc.collection.objects.link(o)
    o.rotation_euler = (-Vector(towards)).to_track_quat("-Z", "Y").to_euler()


sun_lamp("key", SUN, (1.0, 0.66, 0.40), 5.0, 0.03)
sun_lamp("fill", (-0.6, -0.55, 0.45), (0.45, 0.62, 1.0), 0.55, 0.3)

# ---------- shots: camera a->b, target a->b, lens a->b ----------
SHOTS = [
    ("wide reveal", (-230, -1020, 75), (-195, -930, 84), (-95, 0, 248), (-90, 0, 250), 36, 38),
    ("tower push-in", (170, -610, 45), (130, -500, 62), (-5, 0, 235), (0, 0, 245), 42, 48),
    ("podium pan", (-90, -370, 92), (20, -370, 92), (-105, 0, 105), (25, 0, 105), 50, 50),
    ("sky bridge", (-62, -215, 232), (-40, -185, 258), (-5, -10, 250), (-5, -10, 268), 68, 76),
    ("crane up", (-330, -440, 55), (-310, -430, 340), (-20, 0, 150), (-10, 0, 350), 42, 42),
    ("skiff flyby", (-330, -470, 138), (-322, -462, 142), (-150, -130, 150), (-125, -130, 154), 70, 70),
    ("deck drift", (-285, -215, 158), (-235, -195, 142), (-132, -26, 118), (-128, -26, 120), 52, 58),
    ("distant relay zoom", (60, -420, 190), (45, -415, 190), (-505, 620, 205), (-505, 620, 240), 68, 105),
    ("spire tilt", (-190, -430, 250), (-180, -415, 290), (0, 0, 330), (20, 0, 455), 62, 62),
    ("pull back", (130, -640, 135), (330, -1330, 235), (-30, 0, 215), (-100, 0, 235), 40, 36),
]
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
cam.data.clip_end = 20000; cam.data.sensor_width = 36


def lerp(a, b, k): return Vector(a).lerp(Vector(b), k)


def pose(f):
    i = min(f // SHOT, len(SHOTS) - 1)
    u = (f - i * SHOT) / (SHOT - 1)
    k = 0.65 * u + 0.35 * u * u * (3 - 2 * u)
    _, ca, cb, ta, tb, la, lb = SHOTS[i]
    cam.location = lerp(ca, cb, k)
    cam.rotation_euler = (lerp(ta, tb, k) - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = la + (lb - la) * k
    s = f / FPS
    if i == 5:  # hero pass
        ship.location = lerp((-290, -262, 139), (-188, -322, 149), u); ship.rotation_euler = (0.22 - 0.3 * u, -0.05, -0.33)
    else:
        ship.location = (-420 + 26 * s, -60 + 3 * s, 205 + 2 * math.sin(s)); ship.rotation_euler = (0, 0, 0.11)
    for n, o in enumerate(traffic):
        o.location = ((-600, 700, -450)[n] + (19, -16, 14)[n] * s, (420, 760, 1100)[n], (175, 265, 330)[n])
        o.rotation_euler = (0, 0, 0 if n != 1 else math.pi)
    if i == 3:  # a skiff crosses behind the bridge gap
        traffic[0].location = (-25 + 80 * u, 95, 262 + 6 * u); traffic[0].rotation_euler = (0, 0, 0)
    sc.view_settings.exposure = (0.15, 0.15, 0.3, 1.1, 0.1, 0.3, 0.2, 0.3, 0.25, 0.15)[i]
    dish.rotation_euler = (0, 0, s * 0.7)
    for n, mp in enumerate(drift):
        seed = (3.0, 11.0, 5.0, 8.0, 2.0)[n]
        mp.inputs["Location"].default_value = (seed + s * 0.018 * (1 + n % 3), seed * 1.7, s * 0.012)
    for n, mp in enumerate(cloud_maps):
        mp.inputs["Location"].default_value = (s * 0.0022 * (n + 1), s * 0.0009, 0)
    RED_E.inputs["Strength"].default_value = 30.0 if (s % 1.6) < 0.25 else 2.0


# ---------- render ----------
sc.render.engine = "CYCLES"
C = sc.cycles
C.device = "CPU"; C.samples = A.samples; C.use_adaptive_sampling = True; C.adaptive_threshold = 0.025
C.use_denoising = True; C.denoiser = "OPENIMAGEDENOISE"
C.max_bounces = 4; C.diffuse_bounces = 2; C.glossy_bounces = 3; C.transparent_max_bounces = 16
C.sample_clamp_indirect = 8.0
sc.render.use_persistent_data = True
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 1920, 1080, A.res
sc.render.image_settings.file_format = "PNG"
sc.view_settings.view_transform = "AgX"
sc.view_settings.look = "AgX - Medium High Contrast"

os.makedirs(A.out, exist_ok=True)
frames = [int(x) for x in A.frames.split(",")] if A.frames else range(A.start, A.end + 1)
for f in frames:
    path = os.path.abspath(os.path.join(A.out, f"f{f:04d}.png"))
    if os.path.exists(path): continue
    pose(f); sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    print("FRAME_DONE", f, flush=True)
