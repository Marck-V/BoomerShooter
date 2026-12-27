"""Builds the Archive's props (level 3) in Blender and exports one .glb per prop.

Run headless from the project root:
  "/c/Program Files/Blender Foundation/Blender 5.2/blender.exe" --background --factory-startup --python tools/assetgen/archive_props.py

PS1-style low poly: few polygons with chamfers, tapers and eight-sided cylinders, the detail in pixel-art textures with
nearest filtering. Every prop shares one 1024 px texture atlas (8 x 8 tiles of 128 px, painted here with the Archive's
palette from archive_textures.py) and is exported as a single mesh with a single material, so a prop is one draw call.
The bookshelf bays line whole halls, which is why that matters.

Writes models/archive_props/<prop>.glb (mesh, UVs and collision boxes, no textures) and the shared atlas
models/archive_props/archive_atlas.png + archive_atlas_emission.png, which archive_props_material.tres uses for every
prop (ArchiveProp puts it on). Also art/blender/archive_props/ (gitignored): a .blend and a preview render per prop.
Godot: one scene per prop in scenes/props/archive/, placed in TrenchBroom as archive_* entities.
Collision: objects named *-convcolonly become convex collision shapes when Godot imports the .glb.

Scale: the bookshelf bays match the giant books painted on the stacks (archive/shelf: a shelf every metre, books 0.6 to
0.85 m tall), and so do the ladder bay and the toppled stack. The catalogue, terminal and lamp are human sized.
Conventions in Blender: z up, the prop's front faces -y, its origin on the floor. It is turned round at export so that
in Godot the front faces -z, which is the way FuncGodot points an entity's angle. Bookshelf bays have their back on the
origin, so an entity placed on a wall face puts the bay against it; bays are 2.25 m apart, a multiple of the map grid.
"""
import math
import os
import random
import struct
import sys
import zlib

import bmesh
import bpy
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(ROOT, "models", "archive_props")
ART = os.path.join(ROOT, "art", "blender", "archive_props")
sys.path.insert(0, HERE)
import archive_textures as at

TS = at.SIZE          # 128 px per tile
GRID = 8              # tiles per side of the atlas
PAD = 1.0 / TS        # keep UVs a texel inside their tile, so nearest filtering never reads the neighbour


# --- Painting the atlas tiles ---

def solid(color, grain=6, glow=False):
    def paint(rng):
        c = at.Canvas(color)
        c.grain(rng, grain)
        if glow:
            c.glow = [row[:] for row in c.px]
            c.has_glow = True
        return c
    return paint


def wood_grain(rng):
    c = at.Canvas(at.UMBER)
    for x in range(TS):
        s = rng.randint(-6, 6)
        for y in range(TS):
            c.shade(x, y, s + rng.randint(-2, 2))
    for x in range(0, TS, 32):
        c.rect(x, 0, x + 1, TS, at.DARK)
    return c


def page_block(rng):
    c = at.Canvas((150, 124, 86))
    for y in range(0, TS, 3):
        c.rect(0, y, TS, y + 1, (126, 102, 70))
    return c


def page(gutter_left):
    def paint(rng):
        c = at.Canvas((158, 128, 84))
        c.grain(rng, 4)
        inner, outer = 14, 10
        x0, x1 = (inner, TS - outer) if gutter_left else (outer, TS - inner)
        c.rect(x0, 10, x1 - rng.randint(20, 40), 13, (70, 46, 24))
        c.rect(x0, 17, x1, 18, (120, 92, 58))
        y = 23
        while y < TS - 12:
            if rng.random() < 0.1:
                y += 3
                continue
            x = x0 + (4 if rng.random() < 0.15 else 0)
            end = x1 - (rng.randint(10, 40) if rng.random() < 0.2 else rng.randint(0, 4))
            while x < end:
                n = rng.randint(2, 7)
                c.rect(x, y, min(x + n, end), y + 2, (86, 60, 34))
                x += n + 2
            y += 4
        c.rect(49, TS - 8, 57, TS - 6, (100, 74, 44))
        for i in range(8):
            gx = i if gutter_left else TS - 1 - i
            for yy in range(TS):
                c.shade(gx, yy, -(8 - i) * 4)
        return c
    return paint


SPINES = [(78, 40, 24), (46, 38, 32), (96, 66, 32), (58, 44, 32), (66, 34, 28), (70, 58, 40), (84, 58, 30)]
GLOWING_SPINE = len(SPINES) - 1


def spine(i):
    base = SPINES[i]

    def paint(rng):
        c = at.Canvas(base)
        c.grain(rng, 3)
        for y0 in (10, 112):
            c.rect(0, y0, TS, y0 + 3, at.mix(base, at.BRASS, 0.7))
        lit = i == GLOWING_SPINE
        c.rect(36, 30, 92, 46, at.GLOW if lit else at.mix((150, 112, 62), base, 0.25), at.GLOW if lit else None)
        return c
    return paint


def cover(i):
    return solid(at.mix(SPINES[i], at.BLACK, 0.15), grain=2)


def waveform(rng):
    """CRT screens of waveforms, bar graphs and scatter plots."""
    c = at.Canvas(at.SOOT)
    for ty in range(4):
        for tx in range(4):
            x0, y0 = tx * 32, ty * 32
            c.rect(x0 + 2, y0 + 2, x0 + 30, y0 + 30, at.DARK)
            c.rect(x0 + 5, y0 + 5, x0 + 27, y0 + 25, (36, 20, 6))
            kind = rng.randint(0, 2)
            if kind == 0:
                ph, fr = rng.random() * 6, 0.3 + rng.random() * 0.5
                for x in range(x0 + 6, x0 + 26):
                    c.dot(x, y0 + 15 + int(math.sin((x - x0) * fr + ph) * 6), at.AMBER, at.AMBER)
            elif kind == 1:
                for x in range(x0 + 7, x0 + 26, 3):
                    h = rng.randint(2, 17)
                    c.rect(x, y0 + 24 - h, x + 2, y0 + 24, at.AMBER, at.mix(at.AMBER, at.BLACK, 0.2))
            else:
                for _ in range(30):
                    c.dot(x0 + rng.randint(6, 25), y0 + rng.randint(6, 23), at.GLOW, at.GLOW)
                c.rect(x0 + 15, y0 + 5, x0 + 16, y0 + 25, (90, 50, 14), (90, 50, 14))
                c.rect(x0 + 5, y0 + 14, x0 + 27, y0 + 15, (90, 50, 14), (90, 50, 14))
            c.rect(x0 + 22, y0 + 27, x0 + 25, y0 + 29, at.OCHRE, (180, 100, 30))
    return c


TILE_PAINTERS = [("grain", wood_grain), ("darkwood", solid(at.DARK)), ("brass", solid(at.BRASS)),
                 ("iron", solid((34, 30, 27))), ("paper", solid((150, 112, 62))), ("trim", at.trim),
                 ("pages", page_block), ("globe", solid((255, 176, 88), grain=4, glow=True)), ("waveform", waveform),
                 ("keys", at.terminal), ("page_left", page(False)), ("page_right", page(True))]
TILE_PAINTERS += [("spine%d" % i, spine(i)) for i in range(len(SPINES))]
TILE_PAINTERS += [("cover%d" % i, cover(i)) for i in range(len(SPINES))]
TILE = {name: i for i, (name, _) in enumerate(TILE_PAINTERS)}


def write_atlas(path, layers):
    side = TS * GRID
    raw = bytearray()
    for y in range(side):
        raw.append(0)
        for x in range(side):
            raw += bytes(layers[y][x])

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")
    with open(path, "wb") as handle:
        handle.write(png)


def paint_atlas():
    side = TS * GRID
    albedo = [[at.VOID] * side for _ in range(side)]
    glow = [[at.BLACK] * side for _ in range(side)]
    for i, (name, painter) in enumerate(TILE_PAINTERS):
        c = painter(random.Random(name))
        ox, oy = (i % GRID) * TS, (i // GRID) * TS
        for y in range(TS):
            albedo[oy + y][ox:ox + TS] = c.px[y]
            glow[oy + y][ox:ox + TS] = c.glow[y]
    os.makedirs(ART, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    paths = os.path.join(OUT, "archive_atlas.png"), os.path.join(OUT, "archive_atlas_emission.png")
    write_atlas(paths[0], albedo)
    write_atlas(paths[1], glow)
    return paths


# --- Modelling helpers: every part is its own object until the prop is joined into one mesh ---

TILE_MATS = {}


def tile_mat(name):
    """A stand-in material per atlas tile: it only tells to_atlas() where each face's UVs go."""
    if name not in TILE_MATS:
        TILE_MATS[name] = bpy.data.materials.new(name)
    return TILE_MATS[name]


def to_atlas(o, fit):
    """Moves the object's UVs into each face's atlas tile. fit: every face shows its whole tile (book spines, pages);
    otherwise a face keeps its scale, shrunk only if it spans more than one tile."""
    me = o.data
    uv = me.uv_layers.active.data
    for poly in me.polygons:
        tile = TILE[me.materials[poly.material_index].name]
        loops = list(poly.loop_indices)
        us = [uv[i].uv.x for i in loops]
        vs = [uv[i].uv.y for i in loops]
        if fit:
            u0, v0 = min(us), min(vs)
            su, sv = max(max(us) - u0, 1e-6), max(max(vs) - v0, 1e-6)
        else:
            u0, v0 = math.floor(min(us)), math.floor(min(vs))
            su, sv = max(1.0, max(us) - u0), max(1.0, max(vs) - v0)
        tx, ty = tile % GRID, tile // GRID
        for i in loops:
            u = (uv[i].uv.x - u0) / su
            v = (uv[i].uv.y - v0) / sv
            uv[i].uv.x = (tx + PAD + u * (1 - 2 * PAD)) / GRID
            uv[i].uv.y = (GRID - 1 - ty + PAD + v * (1 - 2 * PAD)) / GRID   # image rows run top-down, UVs bottom-up


def finish(o, tile, uv=1.5, bevel=0.0, fit=False, extra=None):
    """Apply scale, chamfer edges, cube-project UVs (uv metres per tile), put them in the atlas. extra: a function that
    reassigns face materials (after the first one) before the UVs move."""
    bpy.ops.object.select_all(action="DESELECT")
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel > 0:
        mod = o.modifiers.new("chamfer", "BEVEL")
        mod.width = bevel
        mod.segments = 1
        mod.limit_method = "ANGLE"
        bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.cube_project(cube_size=uv)
    bpy.ops.object.mode_set(mode="OBJECT")
    for poly in o.data.polygons:
        poly.use_smooth = False
    o.data.materials.append(tile_mat(tile))
    if extra:
        extra(o)
    to_atlas(o, fit)
    return o


def box(loc, size, tile, rot=(0, 0, 0), uv=1.5, bevel=0.0, taper=None, fit=False, extra=None):
    bpy.ops.mesh.primitive_cube_add(location=loc, rotation=rot)
    o = bpy.context.object
    o.scale = (size[0] / 2, size[1] / 2, size[2] / 2)
    if taper:
        bm = bmesh.new()
        bm.from_mesh(o.data)
        for v in bm.verts:
            if v.co.z > 0:
                v.co.x *= taper[0]
                v.co.y *= taper[1]
        bm.to_mesh(o.data)
        bm.free()
    return finish(o, tile, uv, bevel, fit, extra)


def cyl(loc, r, depth, tile, rot=(0, 0, 0), sides=8, uv=1.5, r2=None):
    if r2 is None:
        bpy.ops.mesh.primitive_cylinder_add(location=loc, radius=r, depth=depth, rotation=rot, vertices=sides)
    else:
        bpy.ops.mesh.primitive_cone_add(location=loc, radius1=r, radius2=r2, depth=depth, rotation=rot, vertices=sides)
    return finish(bpy.context.object, tile, uv)


def ring(loc, R, r, tile, rot=(0, 0, 0), sides=8):
    bpy.ops.mesh.primitive_torus_add(location=loc, major_radius=R, minor_radius=r, rotation=rot, major_segments=sides,
                                     minor_segments=4)
    return finish(bpy.context.object, tile, 1.0)


def bar(p0, p1, r, tile, sides=6):
    v = Vector(p1) - Vector(p0)
    bpy.ops.mesh.primitive_cylinder_add(location=(Vector(p0) + Vector(p1)) / 2, radius=r, depth=v.length + r, vertices=sides)
    o = bpy.context.object
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(v)
    return finish(o, tile, 1.0)


# --- Books ---

class Books:
    def __init__(self, seed):
        self.rng = random.Random(seed)

    def kind(self):
        return GLOWING_SPINE if self.rng.random() < 0.035 else self.rng.randrange(GLOWING_SPINE)

    def book(self, loc, w, d, h, rot=(0, 0, 0), kind=None):
        """Thickness w (local x), depth d (y), height h (z): spine on -y, covers on the sides, pages elsewhere."""
        k = self.kind() if kind is None else kind

        def faces(o):
            o.data.materials.append(tile_mat("spine%d" % k))
            o.data.materials.append(tile_mat("cover%d" % k))
            for poly in o.data.polygons:
                n = poly.normal
                poly.material_index = 1 if n.y < -0.9 else (2 if abs(n.x) > 0.9 else 0)
        return box(loc, (w, d, h), "pages", rot=rot, fit=True, extra=faces)

    def row(self, x0, x1, z, depth, max_h, w_range, front_y=0.0):
        """Books standing on z from x0 to x1, spines at front_y. Now and then one leans left with its corner on the book
        before it, which leaves a gap behind it."""
        rng = self.rng
        x, prev_h = x0, None
        while x < x1 - w_range[0]:
            w = rng.uniform(*w_range)
            h = rng.uniform(0.72, 0.97) * max_h
            d = depth * rng.uniform(0.85, 1.0)
            if prev_h and rng.random() < 0.07:
                a = rng.uniform(0.28, 0.42)
                h = max(h, prev_h / math.cos(a) + 0.01)
                xb = x + prev_h * math.tan(a)
                if h * math.cos(a) + w * math.sin(a) < max_h + 0.02 and xb + w * math.cos(a) < x1:
                    self.book((xb + w / 2 * math.cos(a) - h / 2 * math.sin(a), front_y + d / 2,
                               z + w / 2 * math.sin(a) + h / 2 * math.cos(a)), w, d, h, rot=(0, -a, 0))
                    x, prev_h = xb + w * math.cos(a) + 0.01, None
                    continue
            if x + w > x1:
                break
            self.book((x + w / 2, front_y + d / 2, z + h / 2), w * 0.97, d, h)
            x, prev_h = x + w, h


def shelf_bay(books, width, height, depth, rows, w_range, cornice=False):
    """A shelving bay full of books, back on y = depth (or on the origin with back_on_origin), open side facing -y."""
    gap = (height - 0.16) / rows
    box((0, depth - 0.02, height / 2), (width, 0.04, height), "darkwood", uv=2.0)
    for sx in (-1, 1):
        box((sx * (width / 2 + 0.04), depth / 2, height / 2), (0.08, depth + 0.02, height + 0.02), "grain", bevel=0.012, uv=2.0)
    for r in range(rows + 1):
        z = 0.12 + r * gap
        box((0, depth / 2, z - 0.03), (width, depth, 0.06), "grain", bevel=0.008, uv=2.0)
        box((0, -0.005, z - 0.03), (width, 0.014, 0.07), "brass", uv=1.0)
        if r < rows:
            books.row(-width / 2 + 0.02, width / 2 - 0.02, z, depth - 0.08, gap - 0.1, w_range)
    box((0, depth / 2, 0.05), (width + 0.16, depth + 0.04, 0.1), "darkwood")
    if cornice:
        box((0, depth / 2, height + 0.08), (width + 0.24, depth + 0.12, 0.14), "grain", bevel=0.03, taper=(0.95, 0.88))


# Stack scale (the giant books painted on the stacks): three rows of about a metre. A bay with its side panels is
# BAY_PITCH wide (72 map units), so rows of bays line up with the map grid and neighbours meet without overlapping.
BAY_PITCH = 2.25
BAY_W, BAY_H, BAY_D, BAY_ROWS, BAY_BOOK_W = BAY_PITCH - 0.16, 3.125, 0.5, 3, (0.08, 0.19)


def collider(center, size, rot=(0, 0, 0)):
    """A box Godot turns into a convex collision shape (the -convcolonly suffix). Not part of the visible mesh."""
    bpy.ops.mesh.primitive_cube_add(location=center, rotation=rot)
    o = bpy.context.object
    o.scale = (size[0] / 2, size[1] / 2, size[2] / 2)
    o.name = "collision%d-convcolonly" % len([x for x in bpy.data.objects if x.name.startswith("collision")])
    return o


def build_bookshelf(seed):
    shelf_bay(Books(seed), BAY_W, BAY_H, BAY_D, BAY_ROWS, BAY_BOOK_W)
    for o in bpy.context.scene.objects:      # back on the origin: the bay sits against the wall it is placed on
        if o.type == "MESH":
            o.location.y -= BAY_D
    collider((0, -0.26, BAY_H / 2), (BAY_PITCH, 0.52, BAY_H))


def build_ladder_bay():
    build_bookshelf("ladder_bay")
    rail_y, rail_z = -BAY_D - 0.18, BAY_H - 0.35
    cyl((0, rail_y, rail_z), 0.03, BAY_W + 0.1, "brass", rot=(0, math.pi / 2, 0))
    for sx in (-BAY_W / 2 + 0.05, BAY_W / 2 - 0.05):
        box((sx, rail_y + 0.1, rail_z), (0.05, 0.22, 0.06), "brass")
    tilt = math.atan2(0.9, rail_z)            # the foot stands 0.9 m out from the rail
    length = rail_z / math.cos(tilt) + 0.1
    cx, foot_y = 0.35, rail_y - 0.9
    for sx in (-0.3, 0.3):
        top = Vector((cx + sx, rail_y - 0.03, rail_z + 0.05))
        foot = Vector((cx + sx, foot_y, 0.08))
        mid = (top + foot) / 2
        box(tuple(mid), (0.08, 0.06, length), "grain", rot=(-tilt, 0, 0), bevel=0.012)
        box((cx + sx, rail_y + 0.02, rail_z + 0.02), (0.06, 0.12, 0.14), "brass", rot=(-tilt, 0, 0))
        cyl((cx + sx, foot_y, 0.08), 0.08, 0.05, "iron", rot=(0, math.pi / 2, 0))
    steps = 11
    for k in range(steps):
        t = (k + 1) / (steps + 1)
        z = 0.08 + t * (rail_z - 0.03)
        y = foot_y + t * (rail_y - foot_y)
        box((cx, y, z), (0.64, 0.09, 0.04), "grain", bevel=0.008)
    collider((cx, (rail_y + foot_y) / 2, (rail_z + 0.08) / 2), (0.72, 0.12, length), rot=(-tilt, 0, 0))


def build_toppled_stack():
    """A bay fallen on its back at a slant, books still in it, more spilled across the floor in front."""
    books = Books("toppled")
    before = set(bpy.context.scene.objects)
    shelf_bay(books, BAY_W, BAY_H, BAY_D, BAY_ROWS, BAY_BOOK_W)
    collider((0, BAY_D / 2, BAY_H / 2), (BAY_PITCH, BAY_D + 0.04, BAY_H))
    unit = [o for o in bpy.context.scene.objects if o not in before]
    group = bpy.data.objects.new("unit", None)
    bpy.context.scene.collection.objects.link(group)
    group.location = (0.1, 1.0, 0.55)
    group.rotation_euler = (-math.pi / 2 + 0.2, 0.08, 0.12)
    for o in unit:
        o.parent = group
    bpy.context.view_layer.update()
    for o in unit:                            # bake the fall into the meshes
        world = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = world
    bpy.data.objects.remove(group)
    rng = books.rng
    placed = []

    def free_spot(r, xr=(-1.0, 1.0), yr=(-2.0, -0.3), tries=80):
        for _ in range(tries):
            x, y = rng.uniform(*xr), rng.uniform(*yr)
            if all(math.hypot(x - px, y - py) > r + pr + 0.02 for px, py, pr in placed):
                placed.append((x, y, r))
                return x, y
        return None

    for _ in range(2):                        # neat stacks
        d, h = rng.uniform(0.36, 0.44), rng.uniform(0.6, 0.75)
        spot = free_spot(math.hypot(d, h) / 2 + 0.03)
        if spot:
            z, turn = 0.0, rng.uniform(0, math.pi)
            for _ in range(rng.randint(3, 4)):
                w = rng.uniform(0.09, 0.15)
                books.book((spot[0], spot[1], z + w / 2), w, d * rng.uniform(0.92, 1.0), h * rng.uniform(0.92, 1.0),
                           rot=(0, math.pi / 2, turn + rng.uniform(-0.15, 0.15)))
                z += w
    spot = free_spot(0.55)                    # one lying open, face down
    if spot:
        kind, turn, a, half = books.kind(), rng.uniform(0, math.pi), 0.35, 0.33
        for side in (-1, 1):
            off = side * half * math.cos(a) / 2
            books.book((spot[0] + off * math.cos(turn), spot[1] + off * math.sin(turn), half / 2 * math.sin(a) + 0.03),
                       0.05, 0.42, half, rot=(0, math.pi / 2 + side * a, turn), kind=kind)
    for _ in range(9):                        # single books lying flat
        w, d, h = rng.uniform(0.08, 0.16), rng.uniform(0.34, 0.44), rng.uniform(0.55, 0.8)
        spot = free_spot(math.hypot(d, h) / 2)
        if spot:
            books.book((spot[0], spot[1], w / 2), w, d, h, rot=(0, math.pi / 2, rng.uniform(0, math.pi)))


def build_catalogue():
    """A card catalogue: a carcass with an exact grid of drawers, each with a label and a pull; one is pulled out."""
    rng = random.Random("catalogue")
    CW, CH, CD = 1.3, 1.36, 0.62
    COLS, ROWS = 6, 8
    fy = -CD / 2
    box((0, 0, 0.16 + CH / 2), (CW, CD, CH), "darkwood", uv=1.5)
    box((0, 0, 0.08), (CW + 0.1, CD + 0.08, 0.16), "darkwood", bevel=0.03, taper=(0.95, 0.92))
    box((0, 0, 0.16 + CH + 0.05), (CW + 0.15, CD + 0.1, 0.1), "grain", bevel=0.03, taper=(1.04, 1.06))
    box((0, 0, 0.16 + CH + 0.13), (CW + 0.08, CD + 0.04, 0.06), "darkwood", bevel=0.015)
    for sx in (-1, 1):
        box((sx * (CW / 2 - 0.03), fy - 0.012, 0.16 + CH / 2), (0.06, 0.03, CH), "grain", bevel=0.01)
    iw, ih = CW - 0.1, CH - 0.06
    cw, ch = iw / COLS, ih / ROWS
    pulled = (4, 2)
    for r in range(ROWS):
        for c in range(COLS):
            x = -iw / 2 + cw * (c + 0.5)
            z = 0.19 + ch * (r + 0.5)
            out = 0.42 if (c, r) == pulled else 0.0
            if out:
                box((x, fy + 0.04, z), (cw - 0.012, 0.08, ch - 0.012), "iron")
                box((x, fy + 0.2 - out, z - 0.005), (cw - 0.03, 0.4, ch - 0.03), "grain")
                box((x, fy + 0.2 - out, z + 0.004), (cw - 0.05, 0.38, ch - 0.035), "iron")
                for k in range(8):
                    box((x, fy + 0.05 - out + k * 0.042, z + 0.005), (cw - 0.06, 0.004, ch - 0.05), "paper", fit=True)
            box((x, fy - 0.012 - out, z), (cw - 0.014, 0.024, ch - 0.014), "grain", bevel=0.004, uv=0.6)
            lit = rng.random() < 0.1
            box((x, fy - 0.026 - out, z + ch * 0.16), (cw * 0.44, 0.004, ch * 0.24),
                "spine%d" % GLOWING_SPINE if lit else "paper", fit=True)
            box((x, fy - 0.03 - out, z - ch * 0.2), (cw * 0.2, 0.012, ch * 0.1), "brass")
    collider((0, 0, (0.16 + CH + 0.16) / 2), (CW + 0.15, CD + 0.1, 0.16 + CH + 0.16))


def build_terminal():
    """A CRT on a stand: tapered tube, bevelled bezel with waveform screens, a keyboard on a sloped shelf, a cable."""
    box((0, 0.05, 1.32), (0.66, 0.56, 0.58), "iron", rot=(-math.pi / 2, 0, 0), bevel=0.03, taper=(0.62, 0.62))
    box((0, -0.27, 1.32), (0.72, 0.1, 0.62), "darkwood", bevel=0.04)
    box((0, -0.32, 1.33), (0.54, 0.02, 0.44), "waveform", fit=True)
    for sx in (-0.2, 0.0, 0.2):
        box((sx + 0.06, 0.37, 1.25), (0.1, 0.02, 0.02), "brass")
    box((0, 0, 1.0), (0.8, 0.6, 0.06), "iron", bevel=0.02)
    box((0, -0.42, 0.93), (0.74, 0.28, 0.05), "darkwood", rot=(0.22, 0, 0), bevel=0.015)
    box((0, -0.43, 0.96), (0.66, 0.2, 0.012), "keys", rot=(0.22, 0, 0), fit=True)
    for sx in (-0.33, 0.33):
        for sy in (-0.24, 0.24):
            box((sx, sy, 0.48), (0.05, 0.05, 0.96), "iron", rot=(0, 0.06 * (1 if sx > 0 else -1), 0))
    box((0, 0, 0.25), (0.7, 0.5, 0.03), "iron")
    cyl((0.2, 0.4, 0.5), 0.02, 1.0, "darkwood", rot=(0.3, 0, 0), sides=6)
    collider((0, -0.06, 0.82), (0.82, 0.98, 1.64))


LAMP_CHAIN = 6.0     # metres of chain above the cap: it rises into the dark over the hall


def build_lamp():
    """A cage lamp hanging on a chain. Origin at the globe's centre, so the entity marks where the light is."""
    z_cap = 0.5
    links = int(LAMP_CHAIN / 0.075)
    for k in range(links):
        ring((0, 0, z_cap + 0.08 + k * 0.075), 0.04, 0.011, "iron", rot=(math.pi / 2, 0, (k % 2) * math.pi / 2), sides=6)
    cyl((0, 0, z_cap), 0.3, 0.14, "iron", r2=0.1)
    cyl((0, 0, z_cap - 0.08), 0.31, 0.03, "brass")
    bpy.ops.mesh.primitive_ico_sphere_add(location=(0, 0, 0), radius=0.24, subdivisions=2)
    finish(bpy.context.object, "globe", uv=0.5)
    r_mid, r_end, z_top, z_mt, z_mb, z_bot = 0.32, 0.2, z_cap - 0.09, 0.22, -0.22, -0.41
    for a in range(8):
        ang = a * math.pi / 4 + math.pi / 8
        c, s = math.cos(ang), math.sin(ang)
        pts = [(c * r_end, s * r_end, z_top), (c * r_mid, s * r_mid, z_mt), (c * r_mid, s * r_mid, z_mb),
               (c * r_end, s * r_end, z_bot)]
        for i in range(3):
            bar(pts[i], pts[i + 1], 0.013, "brass")
    for z, r in ((z_mt, r_mid), (0.0, r_mid), (z_mb, r_mid), (z_top, r_end), (z_bot, r_end)):
        ring((0, 0, z), r / math.cos(math.pi / 8), 0.017, "brass")
    cyl((0, 0, -0.44), 0.24, 0.07, "iron", r2=0.12, rot=(math.pi, 0, 0))
    cyl((0, 0, -0.5), 0.05, 0.06, "brass", sides=6)


PROPS = [("archive_bookshelf_a", lambda: build_bookshelf("bay_a")),
         ("archive_bookshelf_b", lambda: build_bookshelf("bay_b")),
         ("archive_bookshelf_c", lambda: build_bookshelf("bay_c")),
         ("archive_ladder_bay", build_ladder_bay),
         ("archive_toppled_stack", build_toppled_stack),
         ("archive_catalogue", build_catalogue),
         ("archive_terminal", build_terminal),
         ("archive_lamp", build_lamp)]


# --- Joining, the material, export and a preview ---

def atlas_material(albedo_path, glow_path):
    m = bpy.data.materials.new("ArchiveProps")
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    for path, socket in ((albedo_path, "Base Color"), (glow_path, "Emission Color")):
        img = nt.nodes.new("ShaderNodeTexImage")
        img.image = bpy.data.images.load(path)
        img.interpolation = "Closest"
        nt.links.new(img.outputs["Color"], p.inputs[socket])
    p.inputs["Emission Strength"].default_value = 4.0
    p.inputs["Roughness"].default_value = 0.85
    p.inputs["Metallic"].default_value = 0.0
    return m


def join_prop(name, material):
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    for o in meshes:                         # turned round: the front faces -y in Blender, -z in Godot
        o.matrix_world = Matrix.Rotation(math.pi, 4, "Z") @ o.matrix_world
    meshes = [o for o in meshes if not o.name.endswith("-convcolonly")]
    for o in meshes:                         # bake every part's placement, so the joined prop's origin is the world's
        o.data.transform(o.matrix_world)
        o.matrix_world.identity()
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.join()
    o = bpy.context.object
    o.name = o.data.name = name
    o.data.materials.clear()
    o.data.materials.append(material)
    for poly in o.data.polygons:
        poly.material_index = 0
    return o


def preview(name, obj):
    scene = bpy.context.scene
    lo = Vector(obj.bound_box[0])
    hi = Vector(obj.bound_box[6])
    hi.z = min(hi.z, lo.z + 3.5)             # the lamp's chain runs far above: frame the lamp itself
    centre, size = (lo + hi) / 2, (hi - lo).length
    bpy.ops.object.light_add(type="AREA", location=centre + Vector((2, 4, 4)) * size * 0.4)
    light = bpy.context.object
    light.data.energy = 300 * size * size
    light.data.size = size
    light.rotation_euler = (centre - light.location).to_track_quat("-Z", "Y").to_euler()
    bpy.ops.object.camera_add(location=centre + Vector((-0.55, 1.0, 0.5)).normalized() * size * 1.5)
    cam = bpy.context.object
    cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    world = bpy.data.worlds.new("w")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.03, 0.022, 0.014, 1)
    scene.world = world
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x, scene.render.resolution_y = 640, 560
    scene.render.filepath = os.path.join(ART, name + ".png")
    bpy.ops.render.render(write_still=True)


def main():
    albedo, glow = paint_atlas()
    os.makedirs(OUT, exist_ok=True)
    only = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    for name, build in PROPS:
        if only and name not in only:
            continue
        bpy.ops.wm.read_factory_settings(use_empty=True)
        TILE_MATS.clear()
        build()
        obj = join_prop(name, atlas_material(albedo, glow))
        for o in bpy.context.scene.objects:
            if o.name.endswith("-convcolonly"):
                o.data.transform(o.matrix_world)
                o.matrix_world.identity()
        bpy.ops.object.select_all(action="SELECT")
        bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, name + ".glb"), export_format="GLB", use_selection=True,
                                  export_apply=True, export_yup=True, export_image_format="NONE")
        for o in bpy.context.scene.objects:
            if o.name.endswith("-convcolonly"):
                o.hide_render = True
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(ART, name + ".blend"))
        preview(name, obj)
        print("built", name, len(obj.data.polygons), "faces")


main()
