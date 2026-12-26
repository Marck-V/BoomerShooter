"""Builds the lightning gun: the Orb Claw, a plasma globe on a compact body with three claws reaching past it.

Run from the project root (Blender 5.1 or newer):
    blender --background --factory-startup --python tools/assetgen/lightning_gun.py -- [--preview-dir DIR] [--no-preview]

Writes:
    art/blender/lightning_gun.blend          the source file (rebuilt from scratch every run, so hand edits are lost)
    models/lightning_gun/lightning_gun.glb   what Godot uses (scenes/weapons/lightning_gun.tscn)
    DIR/lightning_gun_*.png                  preview renders (default art/blender/previews)

Designed for the first-person view, where the gun sits low on the right and you see its top and left side:
it is short (no stock), the body is one smooth teardrop shell (fat and round at the back where the coil feeds it,
drawing out into a slim neck at the claws) instead of boxes, the orb rides high in the middle of the body with its cage open on the left (close enough
that it sits below the claws on screen instead of hiding them), three glass tubes stick out flat from the left
flank over a glowing seam, a charge gauge sits on top at the back, and the claws are big and spread so their
glowing tips frame the crosshair.

Modelled about 0.75 m long with the barrel along +Y; Godot scales it into the weapon slot. Nodes in the glTF:
    Body          every fixed part, one mesh with several materials
    OrbGlass      the glass globe                         OrbCore   its glowing core
    Claw0..Claw2  the claws, each with its origin at its hinge and its local X along the hinge, so rotating one
                  about its own X swings it outwards (positive) or inwards
    Tip0..Tip2    empties on the claws' glowing tips (children of the claws), where their arcs start
    Orb, Muzzle   empties: the globe's centre (for its light and arcs) and the point between the claw tips where the
                  lightning leaves
    Tube0Start..Tube2End
                  empties at the two ends of each glass tube, for the arcs rattling inside them
The arcs are drawn by the game, not modelled; the previews add a few so the renders read.
"""
import math
import os
import random
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gun_metal  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BLEND_PATH = os.path.join(ROOT, "art", "blender", "lightning_gun.blend")
GLB_PATH = os.path.join(ROOT, "models", "lightning_gun", "lightning_gun.glb")

ELECTRIC = (0.15, 0.45, 1.0)
METAL = (0.09, 0.1, 0.14)
METAL_LIGHT = (0.22, 0.24, 0.3)
COPPER = (0.85, 0.42, 0.18)

ORB_CENTRE = Vector((0.0, 0.05, 0.1))
ORB_RADIUS = 0.085
AXIS_Z = -0.02                      # height of the barrel's and claws' axis: the body's centreline, so they line up with it
CLAW_BASE_Y = 0.3
CLAW_LENGTH = 0.36
CLAW_ANGLES = (35.0, 145.0, 270.0)  # round the barrel, seen from behind: upper right, upper left, bottom
MUZZLE = Vector((0.0, CLAW_BASE_Y + CLAW_LENGTH + 0.02, AXIS_Z))

# The body shell: a teardrop lofted along the gun from behind the coil pack to the collar. At each y its cross-section
# is a superellipse (BODY_ROUNDNESS 2 would be an ellipse, bigger is boxier) with the half width and top and bottom
# heights from body_section().
BODY_FRONT = 0.27                   # where the neck meets the collar
BODY_BACK = -0.17                   # last full section before the rounded end that dives into the coil pack
BODY_ROUNDNESS = 2.4


def smoothstep(a, b, x):
    t = min(1.0, max(0.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def body_section(y):
    """(half width, top z, bottom z) of the body at `y`: fullest just behind the orb, tapering to the neck, and
    rounding off at the back into the coil pack."""
    t = smoothstep(-0.08, 0.26, y)
    hw = 0.09 + (0.04 - 0.09) * t
    top = 0.068 + (0.018 - 0.068) * t
    bot = -0.1 + (-0.058 - -0.1) * t
    if y < -0.08:
        s = smoothstep(BODY_BACK, -0.08, y)
        hw, top, bot = hw * (0.85 + 0.15 * s), top * (0.8 + 0.2 * s), bot * (0.85 + 0.15 * s)
    return hw, top, bot


def body_half_width_at(y, z):
    """How far the shell reaches sideways at height `z` (0 if `z` is above or below it)."""
    hw, top, bot = body_section(y)
    zc = (top + bot) / 2
    h = (top - zc) if z >= zc else (zc - bot)
    k = abs(z - zc) / h
    return 0.0 if k >= 1 else hw * (1 - k ** BODY_ROUNDNESS) ** (1 / BODY_ROUNDNESS)


def inside_body(x, y, z):
    return BODY_BACK - 0.02 <= y <= BODY_FRONT and abs(x) <= body_half_width_at(y, z)


# The glass tubes on the left flank: three in a row along the gun, each lying flat and sticking straight out
# sideways from a socket on the body's surface. (start, end): start at the body, end at the tube's outer tip.
TUBE_RADIUS = 0.021
TUBE_LENGTH = 0.115
TUBES = []
for _y in (-0.07, 0.0, 0.07):        # centred on the flank
    _x = -body_half_width_at(_y, -0.02) + 0.002
    TUBES.append((Vector((_x, _y, -0.02)), Vector((_x - TUBE_LENGTH, _y, -0.02))))


def v(*a):
    return Vector(a)


# ------------------------------------------------------------------------------------------------------ materials

def _nodes(mat):
    try:
        mat.use_nodes = True
    except AttributeError:
        pass
    return mat.node_tree.nodes


def surface(name, colour, metallic=0.0, roughness=0.5):
    mat = bpy.data.materials.new(name)
    b = _nodes(mat).get("Principled BSDF")
    b.inputs["Base Color"].default_value = (*colour, 1.0)
    b.inputs["Metallic"].default_value = metallic
    b.inputs["Roughness"].default_value = roughness
    return mat


def glow(name, colour, strength):
    mat = surface(name, colour)
    b = mat.node_tree.nodes.get("Principled BSDF")
    b.inputs["Emission Color"].default_value = (*colour, 1.0)
    b.inputs["Emission Strength"].default_value = strength
    return mat


def glass(name, colour, alpha):
    mat = surface(name, colour, 0.0, 0.05)
    b = mat.node_tree.nodes.get("Principled BSDF")
    b.inputs["Alpha"].default_value = alpha
    b.inputs["Emission Color"].default_value = (*colour, 1.0)
    b.inputs["Emission Strength"].default_value = 0.3
    try:
        mat.surface_render_method = "BLENDED"
    except AttributeError:
        mat.blend_method = "BLEND"
    mat.use_backface_culling = False
    return mat


# ---------------------------------------------------------------------------------------------------------- shapes

class Mesh:
    """Geometry for one object, kept per material, joined into one mesh with a slot per material."""

    def __init__(self):
        self.parts = {}

    def bm(self, material):
        if material not in self.parts:
            self.parts[material] = bmesh.new()
        return self.parts[material]

    def make(self, name, mats, coll, location=(0, 0, 0)):
        me = bpy.data.meshes.new(name)
        merged = bmesh.new()
        for index, (key, bm) in enumerate(self.parts.items()):
            tmp = bpy.data.meshes.new("tmp")
            bm.to_mesh(tmp)
            for poly in tmp.polygons:
                poly.material_index = index
            merged.from_mesh(tmp)
            bpy.data.meshes.remove(tmp)
            me.materials.append(mats[key])
            bm.free()
        bmesh.ops.recalc_face_normals(merged, faces=merged.faces)
        merged.to_mesh(me)
        merged.free()
        ob = bpy.data.objects.new(name, me)
        ob.location = location
        coll.objects.link(ob)
        return ob


def box(bm, centre, size, rot=None):
    ret = bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=v(*size), verts=ret["verts"])
    if rot:
        bmesh.ops.rotate(bm, verts=ret["verts"], cent=v(0, 0, 0), matrix=rot)
    bmesh.ops.translate(bm, verts=ret["verts"], vec=v(*centre))


def tube(bm, p0, p1, r0, r1=None, segments=10):
    """A capped cylinder (or cone) from point p0 to p1."""
    r1 = r0 if r1 is None else r1
    p0, p1 = v(*p0), v(*p1)
    axis = p1 - p0
    ret = bmesh.ops.create_cone(bm, cap_ends=True, segments=segments, radius1=r0, radius2=r1, depth=axis.length)
    rot = axis.normalized().to_track_quat("Z", "Y").to_matrix()
    bmesh.ops.rotate(bm, verts=ret["verts"], cent=v(0, 0, 0), matrix=rot)
    bmesh.ops.translate(bm, verts=ret["verts"], vec=(p0 + p1) / 2)


def torus(bm, centre, axis, major, minor, segments=16, sides=6, arc=1.0, start=0.0):
    """A ring (or part of one, `arc` of the way round from `start` radians) round `axis` through `centre`."""
    axis = v(*axis).normalized()
    rot = axis.to_track_quat("Z", "Y").to_matrix()
    closed = arc >= 1.0
    count = segments if closed else segments + 1
    rings = []
    for i in range(count):
        a = start + math.tau * arc * i / segments
        ring = []
        for j in range(sides):
            b = math.tau * j / sides
            r = major + math.cos(b) * minor
            ring.append(bm.verts.new(rot @ v(math.cos(a) * r, math.sin(a) * r, math.sin(b) * minor) + v(*centre)))
        rings.append(ring)
    for i in range(segments):
        a, b = rings[i], rings[(i + 1) % count]
        for j in range(sides):
            bm.faces.new([a[j], b[j], b[(j + 1) % sides], a[(j + 1) % sides]])
    if not closed:
        bm.faces.new(rings[0][::-1])
        bm.faces.new(rings[-1])


def se(c, n):
    """Superellipse coordinate: cos or sin raised so n=2 traces an ellipse and bigger n a rounded box."""
    return math.copysign(abs(c) ** (2.0 / n), c)


def loft(bm, sections, segs=28):
    """A smooth closed shell through superellipse rings, capped at both ends.
    sections: (centre, x_axis, z_axis, half_width, half_height_up, half_height_down, n)."""
    rings = []
    for centre, xa, za, hw, up, down, n in sections:
        ring = []
        for i in range(segs):
            a = math.tau * i / segs
            c, s = math.cos(a), math.sin(a)
            ring.append(bm.verts.new(centre + xa * (hw * se(c, n)) + za * ((up if s >= 0 else down) * se(s, n))))
        rings.append(ring)
    faces = [bm.faces.new([r0[i], r0[(i + 1) % segs], r1[(i + 1) % segs], r1[i]])
             for r0, r1 in zip(rings, rings[1:]) for i in range(segs)]
    faces += [bm.faces.new(rings[0][::-1]), bm.faces.new(rings[-1])]
    for f in faces:
        f.smooth = True


def ball(bm, centre, radius, segs=8):
    ret = bmesh.ops.create_uvsphere(bm, u_segments=segs, v_segments=max(4, segs // 2), radius=radius)
    bmesh.ops.translate(bm, verts=ret["verts"], vec=v(*centre))


def bolt(bm, p0, p1, rng, kinks=6, jitter=0.25, radius=0.004):
    """A jagged arc of lightning from p0 to p1, made of thin tubes (previews only)."""
    p0, p1 = v(*p0), v(*p1)
    span = p1 - p0
    side = span.orthogonal().normalized()
    up = span.cross(side).normalized()
    points = [p0]
    for k in range(1, kinks):
        t = k / kinks
        wiggle = span.length * jitter * math.sin(math.pi * t)
        points.append(p0 + span * t + side * rng.uniform(-1, 1) * wiggle + up * rng.uniform(-1, 1) * wiggle)
    points.append(p1)
    for a, b in zip(points, points[1:]):
        tube(bm, a, b, radius, radius, 5)


# ------------------------------------------------------------------------------------------------------------ gun

def claw_radial(angle_deg):
    a = math.radians(angle_deg)
    return v(math.cos(a), 0.0, math.sin(a))


def claw_profile():
    """Points along a claw in its own space: base at the origin, reaching along +Y, bulging out along +Z."""
    pts = []
    for k in range(7):
        t = k / 6
        out = 0.1 * math.sin(math.pi * t * 0.85) - 0.03 * t
        pts.append(v(0.0, CLAW_LENGTH * t, out))
    return pts


def rib_drop(r, y):
    """How far (radians) below the dome's equator a rib's hoop of radius `r`, at height `y` along the barrel, runs
    before it meets the body shell, plus a little so its ends sink in instead of just touching."""
    for deg in range(0, 80):
        a = math.radians(deg)
        if inside_body(r * math.cos(a), y, ORB_CENTRE.z - r * math.sin(a)):
            return a + math.radians(4)
    return math.radians(40)


def body_stations():
    """(y, half width, top, bottom) rings for the shell, plus a few shrinking ones behind the last so the back domes
    over into the coil pack instead of ending flat."""
    ys = [BODY_BACK, -0.14, -0.1, -0.06, -0.02, 0.02, 0.06, 0.1, 0.14, 0.18, 0.22, 0.25, BODY_FRONT]
    stations = [(y, *body_section(y)) for y in ys]
    y0, hw0, top0, bot0 = stations[0]
    zc = (top0 + bot0) / 2
    for k in range(1, 5):
        a = math.pi / 2 * k / 4.6
        sc = math.cos(a)
        stations.insert(0, (y0 - 0.02 * math.sin(a), hw0 * sc, zc + (top0 - zc) * sc, zc + (bot0 - zc) * sc))
    return stations


def grip_loft(bm, top_centre, length, rake_deg, width, depth):
    """A rounded grip hanging from top_centre, raked back, a little fuller in the middle and narrowing at the butt."""
    rake = Matrix.Rotation(math.radians(-rake_deg), 3, "X")
    down, fwd = rake @ v(0, 0, -1), rake @ v(0, 1, 0)
    sections = []
    for k in range(7):
        t = k / 6
        scale = (1.0 + 0.12 * math.sin(math.pi * t)) * (1.0 if t < 0.85 else 1.0 - (t - 0.85) / 0.15 * 0.35)
        sections.append((top_centre + down * length * t, v(1, 0, 0), fwd, width / 2 * scale, depth / 2 * scale,
                         depth / 2 * scale, 2.6))
    loft(bm, sections, 16)


def build_body(coll):
    m = Mesh()
    metal, light, copper, glowing = m.bm("metal"), m.bm("metal_light"), m.bm("copper"), m.bm("glow")

    # one smooth shell from the coil pack to the collar
    loft(metal, [(v(0, y, (top + bot) / 2), v(1, 0, 0), v(0, 0, 1), hw, (top - bot) / 2, (top - bot) / 2,
                  BODY_ROUNDNESS) for y, hw, top, bot in body_stations()], 32)
    grip_loft(metal, v(0, -0.035, -0.06), 0.15, 18, 0.042, 0.062)
    torus(metal, v(0, 0.025, -0.075), (1, 0, 0), 0.035, 0.0055, 16, 6, 0.5, math.pi)     # trigger guard loop
    tube(light, (0, 0.012, -0.07), (0, 0.006, -0.1), 0.005, 0.004, 8)                     # trigger

    # short coil pack at the back, no stock
    tube(copper, (0, -0.205, AXIS_Z), (0, -0.155, AXIS_Z), 0.056, 0.056, 20)
    for k in range(3):
        torus(copper, v(0, -0.198 + k * 0.017, AXIS_Z), (0, 1, 0), 0.057, 0.0045, 20, 5)  # windings
    tube(copper, (0, -0.222, AXIS_Z), (0, -0.203, AXIS_Z), 0.05, 0.06, 20)                 # the butt is all copper

    # the orb sits high: a ring mount under it and three ribs over its right side, open on the left
    torus(light, ORB_CENTRE - v(0, 0, ORB_RADIUS * 0.55), (0, 0, 1), ORB_RADIUS * 0.85, 0.012, 18, 6)
    for k in range(3):
        y = ORB_CENTRE.y + (k - 1) * 0.055
        r = math.sqrt(max(ORB_RADIUS ** 2 - (y - ORB_CENTRE.y) ** 2, 0.0)) + 0.012
        start = len(copper.verts)
        drop = rib_drop(r, y)       # the rib carries on below the dome's equator until it is sunk into the body
        torus(copper, v(0, y, ORB_CENTRE.z), (0, 1, 0), r, 0.008, round(12 * (math.pi + 2 * drop) / math.pi), 5,
              (math.pi + 2 * drop) / math.tau, -drop)
        copper.verts.ensure_lookup_table()
        rib = copper.verts[start:]
        if sum(vert.co.x for vert in rib) < 0:     # keep the ribs on the right: the left stays open towards you
            for vert in rib:
                vert.co.x = -vert.co.x
            bmesh.ops.reverse_faces(copper, faces=list({f for vert in rib for f in vert.link_faces}))

    # round collar the claws grow from, with a lip at each end, round the barrel axis
    tube(light, (0, CLAW_BASE_Y - 0.045, AXIS_Z), (0, CLAW_BASE_Y + 0.005, AXIS_Z), 0.064, 0.064, 24)
    for y in (CLAW_BASE_Y - 0.045, CLAW_BASE_Y + 0.005):
        torus(light, v(0, y, AXIS_Z), (0, 1, 0), 0.06, 0.008, 24, 6)
    tube(metal, (0, CLAW_BASE_Y, AXIS_Z), (0, CLAW_BASE_Y + 0.05, AXIS_Z), 0.03, 0.022, 16)   # emitter nose

    # left flank, the side that faces the middle of the screen: glass tubes sticking out sideways (the game fills
    # them with rattling arcs) and a glowing seam under them that follows the shell
    for start, end in TUBES:
        out = (end - start).normalized()
        tube(light, start - out * 0.006, start + out * 0.014, TUBE_RADIUS + 0.007, TUBE_RADIUS + 0.005, 12)  # socket
        tube(m.bm("glass"), start + out * 0.01, end, TUBE_RADIUS, TUBE_RADIUS, 12)
        tube(copper, end - out * 0.01, end + out * 0.01, TUBE_RADIUS + 0.004, TUBE_RADIUS + 0.004, 12)  # end cap
        ball(copper, end + out * 0.012, 0.007, 6)                         # terminal nub
    seam = []
    for k in range(11):
        y = -0.15 + 0.3 * k / 10
        hw, top, bot = body_section(y)
        z = bot + (top - bot) * 0.2
        seam.append(v(-body_half_width_at(y, z) - 0.001, y, z))
    for a, b in zip(seam, seam[1:]):
        tube(glowing, a, b, 0.004, 0.004, 6)
        ball(glowing, b, 0.004, 6)

    # charge gauge on top at the back, right under your eye: a low pod set into the curve of the shell
    gz = body_section(-0.125)[1]
    loft(metal, [(v(0, y, gz + 0.002), v(1, 0, 0), v(0, 0, 1), 0.032, 0.008, 0.01, 3.0)
                 for y in (-0.165, -0.16, -0.09, -0.085)], 16)
    for k in range(4):
        box(glowing, (0, -0.15 + k * 0.017, gz + 0.0105), (0.04, 0.01, 0.003))

    return m.make("Body", MATS, coll)


def build_orb(coll):
    g = Mesh()
    ball(g.bm("glass"), (0, 0, 0), ORB_RADIUS, 16)
    glass_ob = g.make("OrbGlass", MATS, coll, ORB_CENTRE)
    c = Mesh()
    ball(c.bm("glow"), (0, 0, 0), 0.024, 8)
    core = c.make("OrbCore", MATS, coll, ORB_CENTRE)
    return glass_ob, core


def build_claws(coll):
    claws = []
    pts = claw_profile()
    for i, angle in enumerate(CLAW_ANGLES):
        m = Mesh()
        for j, (q0, q1) in enumerate(zip(pts, pts[1:])):
            tube(m.bm("copper"), q0, q1, 0.019 - j * 0.0022, 0.017 - j * 0.0022, 8)
        box(m.bm("copper"), (0, 0.04, 0.02), (0.03, 0.05, 0.02))          # knuckle plate
        ball(m.bm("glow"), pts[-1], 0.02, 8)
        radial = claw_radial(angle)
        base = v(0, CLAW_BASE_Y, AXIS_Z) + radial * 0.055
        ob = m.make(f"Claw{i}", MATS, coll, base)
        ob.rotation_euler = (0.0, math.atan2(radial.x, radial.z), 0.0)     # local +Z points out along `radial`
        tip = bpy.data.objects.new(f"Tip{i}", None)                        # where the claw's arcs start
        tip.parent = ob
        tip.location = pts[-1]
        tip.empty_display_size = 0.02
        coll.objects.link(tip)
        claws.append(ob)
    return claws


def build_markers(coll):
    markers = [("Orb", ORB_CENTRE), ("Muzzle", MUZZLE)]
    for i, (start, end) in enumerate(TUBES):
        markers += [(f"Tube{i}Start", start), (f"Tube{i}End", end)]
    for name, at in markers:
        empty = bpy.data.objects.new(name, None)
        empty.location = at
        empty.empty_display_size = 0.03
        coll.objects.link(empty)


def build_preview_arcs(coll, claws, rng):
    m = Mesh()
    for _ in range(6):
        d = v(rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1)).normalized()
        bolt(m.bm("arc"), ORB_CENTRE + d * 0.024, ORB_CENTRE + d * (ORB_RADIUS - 0.006), rng, 4, 0.35, 0.0025)
    bpy.context.view_layer.update()
    for start, end in TUBES:
        bolt(m.bm("arc"), start, end, rng, 7, 0.04, 0.0025)
    tip_local = claw_profile()[-1]
    for claw in claws:
        bolt(m.bm("arc"), claw.matrix_world @ tip_local, MUZZLE, rng, 4, 0.3, 0.003)
    return m.make("PreviewArcs", MATS, coll)


# --------------------------------------------------------------------------------------------------------- preview

def build_preview_scene():
    scene = bpy.context.scene
    coll = bpy.data.collections.new("Preview")
    scene.collection.children.link(coll)
    world = bpy.data.worlds.new("Synthwave")
    _nodes(world)
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.12, 0.0, 0.07, 1.0)
    scene.world = world
    for name, energy, colour, rot in (("PreviewKey", 3.5, (1.0, 0.85, 0.9), (50, 0, -35)),
                                      ("PreviewFill", 1.5, (0.4, 0.8, 1.0), (110, 0, 150))):
        light = bpy.data.lights.new(name, "SUN")
        light.energy = energy
        light.color = colour
        ob = bpy.data.objects.new(name, light)
        ob.rotation_euler = [math.radians(r) for r in rot]
        coll.objects.link(ob)
    orb_light = bpy.data.lights.new("PreviewOrbLight", "POINT")             # what the game's orb light does
    orb_light.energy = 6.0
    orb_light.color = ELECTRIC
    orb_light.shadow_soft_size = 0.02
    ob = bpy.data.objects.new("PreviewOrbLight", orb_light)
    ob.location = ORB_CENTRE
    coll.objects.link(ob)
    cam = bpy.data.objects.new("PreviewCamera", bpy.data.cameras.new("PreviewCamera"))
    coll.objects.link(cam)
    scene.camera = cam
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 32
    scene.view_settings.view_transform = "Standard"
    return cam, ob


def render(cam, path, location, target, lens=50, size=(1000, 800)):
    scene = bpy.context.scene
    scene.render.resolution_x, scene.render.resolution_y = size
    cam.data.sensor_fit = "AUTO"
    cam.location = location
    cam.rotation_euler = (target - location).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = lens
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    print("rendered", path)


def held_view(cam, path, coll, orb_light):
    """Roughly the game's first-person view: a 90 degree vertical field of view like the player camera, the gun low
    on the right. The real position is tuned in Godot."""
    scene = bpy.context.scene
    scene.render.resolution_x, scene.render.resolution_y = 1244, 700
    rig = bpy.data.objects.new("HeldRig", None)
    coll.objects.link(rig)
    moved = [o for o in coll.objects if o is not rig and o.parent is None] + [orb_light]
    for o in moved:
        o.parent = rig
    rig.location = (0.27, 0.4, -0.3)
    rig.rotation_euler = (math.radians(7), math.radians(-8), math.radians(2))
    cam.location = (0, 0, 0)
    cam.rotation_euler = (math.radians(90), 0, 0)
    cam.data.sensor_fit = "VERTICAL"
    cam.data.angle_y = math.radians(90)
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    print("rendered", path)
    bpy.context.view_layer.update()
    for o in moved:
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
    bpy.data.objects.remove(rig)
    bpy.context.view_layer.update()


def previews(out_dir, coll):
    os.makedirs(out_dir, exist_ok=True)
    cam, orb_light = build_preview_scene()
    render(cam, os.path.join(out_dir, "lightning_gun_side.png"), v(-1.6, 0.2, 0.05), v(0, 0.2, 0.0), 50)
    render(cam, os.path.join(out_dir, "lightning_gun_angle.png"), v(-0.95, 1.2, 0.5), v(0, 0.18, 0.0), 45)
    render(cam, os.path.join(out_dir, "lightning_gun_back.png"), v(-0.55, -0.9, 0.45), v(0, 0.2, 0.0), 40)
    held_view(cam, os.path.join(out_dir, "lightning_gun_held.png"), coll, orb_light)


# ---------------------------------------------------------------------------------------------------------- export

def export_glb(coll, arcs):
    os.makedirs(os.path.dirname(GLB_PATH), exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for o in coll.objects:
        o.select_set(o is not arcs)
    bpy.context.view_layer.objects.active = coll.objects["Body"]
    bpy.ops.export_scene.gltf(filepath=GLB_PATH, export_format="GLB", use_selection=True, export_yup=True,
                              export_animations=False)
    print("exported", GLB_PATH)


# ------------------------------------------------------------------------------------------------------------ main

MATS = {}


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    preview_dir = os.path.join(ROOT, "art", "blender", "previews")
    if "--preview-dir" in argv:
        preview_dir = argv[argv.index("--preview-dir") + 1]

    bpy.ops.wm.read_factory_settings(use_empty=True)
    MATS.update({
        "metal": surface("Metal", METAL, 0.7, 0.4),
        "metal_light": surface("MetalLight", METAL_LIGHT, 0.8, 0.3),
        "copper": surface("Copper", COPPER, 0.9, 0.3),
        "glass": glass("Glass", (0.5, 0.75, 1.0), 0.2),
        "glow": glow("Glow", ELECTRIC, 1.6),
        "arc": glow("Arc", (0.2, 0.5, 1.0), 1.3),
    })
    rng = random.Random(5)
    coll = bpy.data.collections.new("LightningGun")
    bpy.context.scene.collection.children.link(coll)
    build_body(coll)
    build_orb(coll)
    claws = build_claws(coll)
    build_markers(coll)
    # Brushed, worn gunmetal in place of the flat colours: one atlas, one material (see gun_metal.py)
    metal_objects = [coll.objects[n] for n in ("Body", "Claw0", "Claw1", "Claw2")]
    gun_metal.texture_metal(metal_objects, [MATS["metal"], MATS["metal_light"], MATS["copper"]],
                            os.path.join(ROOT, "art", "blender", "textures"), "lightning_gun")
    arcs = build_preview_arcs(coll, claws, rng)

    if "--no-preview" not in argv:
        previews(preview_dir, coll)
    bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH)
    print("saved", BLEND_PATH)
    export_glb(coll, arcs)


main()
