"""Builds the assault rifle: the Spike Driver, a bullpup with one smooth shell and a glass cassette of glowing spikes.

Run from the project root (Blender 5.1 or newer):
    blender --background --factory-startup --python tools/assetgen/assault_rifle.py -- [--preview-dir DIR] [--no-preview]

Writes:
    art/blender/assault_rifle.blend          the source file (rebuilt from scratch every run, so hand edits are lost)
    models/assault_rifle/assault_rifle.glb   what Godot uses (scenes/weapons/rifle.tscn)
    DIR/assault_rifle_*.png                  preview renders (default art/blender/previews)

A bullpup instead of a rifle with a stock: the grip sits forward and the magazine behind it, a glass cassette with
glowing spikes stacked inside (the Conductor Rounds look). The body is one long shell from the butt pad to a round,
vented barrel shroud, with a low rail and a ring sight on top, a copper charging knob and a glowing seam on the left
flank (the side that faces the middle of the screen). It shares the lightning gun's look: baked gunmetal, copper
and blue glow. Everything that touches the shell is placed from the shell's own cross-sections (`section()`), so
nothing floats off its curved surface.

Modelled about 0.86 m long with the barrel along +Y, x across (-x is the left flank) and z up; Godot scales it into
the weapon slot. Nodes in the glTF:
    Body     every part, one mesh with several materials
    Muzzle   an empty at the end of the muzzle brake, where the shots and the muzzle flash start
"""
import math
import os
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gun_metal  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BLEND_PATH = os.path.join(ROOT, "art", "blender", "assault_rifle.blend")
GLB_PATH = os.path.join(ROOT, "models", "assault_rifle", "assault_rifle.glb")

ELECTRIC = (0.15, 0.45, 1.0)
METAL = (0.09, 0.1, 0.14)
METAL_LIGHT = (0.22, 0.24, 0.3)
COPPER = (0.85, 0.42, 0.18)

X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))

# The shell's cross-sections, back to front: (y, half width, top, bottom). The loft runs straight between them, so
# section() interpolating them linearly is exactly the shell.
STATIONS = [(-0.34, 0.046, 0.05, -0.085), (-0.25, 0.048, 0.055, -0.07), (-0.05, 0.046, 0.05, -0.055),
            (0.12, 0.04, 0.04, -0.045), (0.2, 0.034, 0.03, -0.035)]
ROUNDNESS = 2.8            # superellipse exponent: 2 is an ellipse, higher is boxier
NOSE_DOME = 0.02           # the front rounds over into the barrel shroud

GRIP_TOP = Vector((0.0, 0.075, -0.04))    # sunk into the shell's underside
GRIP_LENGTH, GRIP_RAKE, GRIP_WIDTH, GRIP_DEPTH = 0.14, 16.0, 0.04, 0.058
MAG_Y, MAG_LENGTH, MAG_RAKE = -0.13, 0.13, 12.0

BARREL_Z = 0.0
SHROUD_START, SHROUD_END = 0.2, 0.44
MUZZLE = Vector((0.0, 0.5, BARREL_Z))


def v(*a):
    return Vector(a)


def lerp(a, b, t):
    return a + (b - a) * t


def section(y):
    """The shell's (half width, top, bottom) at y."""
    if y <= STATIONS[0][0]:
        return STATIONS[0][1:]
    for (y0, *a), (y1, *b) in zip(STATIONS, STATIONS[1:]):
        if y <= y1:
            t = (y - y0) / (y1 - y0)
            return tuple(lerp(p, q, t) for p, q in zip(a, b))
    return STATIONS[-1][1:]


def half_width_at(y, z):
    """How far the shell's flank is from the centre line at height z (0 above or below the shell)."""
    hw, top, bot = section(y)
    zc, h = (top + bot) / 2, (top - bot) / 2
    s = min(1.0, abs(z - zc) / h)
    return hw * (1.0 - s ** ROUNDNESS) ** (1.0 / ROUNDNESS)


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

    def make(self, name, mats, coll):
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


def torus(bm, centre, axis, major, minor, segments=16, sides=6):
    """A ring round `axis` through `centre`."""
    rot = v(*axis).normalized().to_track_quat("Z", "Y").to_matrix()
    rings = []
    for i in range(segments):
        a = math.tau * i / segments
        ring = []
        for j in range(sides):
            b = math.tau * j / sides
            r = major + math.cos(b) * minor
            ring.append(bm.verts.new(rot @ v(math.cos(a) * r, math.sin(a) * r, math.sin(b) * minor) + v(*centre)))
        rings.append(ring)
    for i in range(segments):
        a, b = rings[i], rings[(i + 1) % segments]
        for j in range(sides):
            bm.faces.new([a[j], b[j], b[(j + 1) % sides], a[(j + 1) % sides]])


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


def sweep(bm, points, half_width, half_height, n=3.0, segs=12):
    """A flattened rod along a path in the YZ plane: half_width across (x), half_height in the path's plane."""
    sections = []
    for i, p in enumerate(points):
        tangent = (points[min(i + 1, len(points) - 1)] - points[max(i - 1, 0)]).normalized()
        sections.append((p, X, tangent.cross(X).normalized(), half_width, half_height, half_height, n))
    loft(bm, sections, segs)


def bezier(p0, p1, p2, steps):
    """Points along a quadratic Bezier, p1 being the corner it rounds."""
    return [p0 * (1 - t) ** 2 + p1 * 2 * t * (1 - t) + p2 * t * t for t in (k / steps for k in range(steps + 1))]


def ball(bm, centre, radius, segs=8):
    ret = bmesh.ops.create_uvsphere(bm, u_segments=segs, v_segments=max(4, segs // 2), radius=radius)
    bmesh.ops.translate(bm, verts=ret["verts"], vec=v(*centre))


# ------------------------------------------------------------------------------------------------------------ parts

def shell_stations():
    """STATIONS plus shrinking rings past the front one, so the nose rounds over into the shroud."""
    y0, hw0, t0, b0 = STATIONS[-1]
    zc = (t0 + b0) / 2
    out = list(STATIONS)
    for k in range(1, 5):
        a = math.pi / 2 * k / 4.6
        c = math.cos(a)
        out.append((y0 + NOSE_DOME * math.sin(a), hw0 * c, zc + (t0 - zc) * c, zc + (b0 - zc) * c))
    return out


def grip_axes():
    rake = Matrix.Rotation(math.radians(-GRIP_RAKE), 3, "X")
    return rake @ v(0, 0, -1), rake @ Y


def build_shell(m):
    metal, light = m.bm("metal"), m.bm("metal_light")
    loft(metal, [(v(0, y, (t + b) / 2), X, Z, hw, (t - b) / 2, (t - b) / 2, ROUNDNESS)
                 for y, hw, t, b in shell_stations()], 32)
    # rubber butt pad: a slightly fuller ring over the shell's back end
    y0, hw0, t0, b0 = STATIONS[0]
    zc, h = (t0 + b0) / 2, (t0 - b0) / 2
    loft(light, [(v(0, y, zc), X, Z, hw0 + d, h * k, h * k, ROUNDNESS)
                 for y, d, k in ((y0 + 0.002, 0.001, 1.01), (y0 - 0.016, -0.001, 0.97))], 32)


def build_grip_and_trigger(m):
    """A raked grip hanging from the shell, and a trigger guard that runs from the grip's front forward under the
    trigger and up into the shell, sunk into both at its ends."""
    metal, light = m.bm("metal"), m.bm("metal_light")
    down, fwd = grip_axes()
    sections = []
    for k in range(7):
        t = k / 6
        scale = (1.0 + 0.12 * math.sin(math.pi * t)) * (1.0 if t < 0.85 else 1.0 - (t - 0.85) / 0.15 * 0.35)
        sections.append((GRIP_TOP + down * GRIP_LENGTH * t, X, fwd, GRIP_WIDTH / 2 * scale,
                         GRIP_DEPTH / 2 * scale, GRIP_DEPTH / 2 * scale, 2.6))
    loft(metal, sections, 16)

    # the guard starts inside the grip's front face, 6 cm below its top
    grip_front = GRIP_TOP + down * 0.06 + fwd * (GRIP_DEPTH / 2 - 0.008)
    front_y = 0.162
    bottom_z = grip_front.z - 0.004
    top = v(0, front_y, section(front_y)[2] + 0.007)        # 7 mm up inside the shell's underside
    path = [grip_front, v(0, 0.13, bottom_z)]
    path += bezier(v(0, 0.13, bottom_z), v(0, front_y, bottom_z), v(0, front_y, bottom_z + 0.032), 6)[1:]
    path += [top]
    sweep(metal, path, 0.0078, 0.005, 3.0, 12)

    # a curved trigger blade hanging from the shell inside the guard
    blade_y = 0.123
    root_z = section(blade_y)[2] + 0.004
    blade = bezier(v(0, blade_y, root_z), v(0, blade_y + 0.002, root_z - 0.03), v(0, blade_y - 0.01, root_z - 0.037), 5)
    sweep(light, blade, 0.0052, 0.0036, 2.6, 10)
    ball(light, blade[-1], 0.0046, 10)          # a rounded tip (a flat end cap is too small to get its own texels)


def build_magazine(m):
    """Behind the grip: a dark mag well sunk into the shell, then a glass cassette with spikes stacked inside, held
    by a dark spine down its back and caps at both ends."""
    metal, light, glowing, glass_bm = m.bm("metal"), m.bm("metal_light"), m.bm("glow"), m.bm("glass")
    rake = Matrix.Rotation(math.radians(-MAG_RAKE), 3, "X")
    down, fwd = rake @ v(0, 0, -1), rake @ Y
    bottom = section(MAG_Y)[2]
    well_top = v(0, MAG_Y, bottom + 0.012)                    # 12 mm inside the shell
    top = v(0, MAG_Y, bottom - 0.01)                          # where the glass starts
    loft(metal, [(well_top + down * d, X, fwd, 0.028, 0.043, 0.043, 4.0) for d in (0.0, 0.024)], 20)
    loft(glass_bm, [(top + down * MAG_LENGTH * t, X, fwd, 0.022, 0.036, 0.036, 4.0) for t in (0.0, 1.0)], 20)
    end = top + down * MAG_LENGTH
    loft(light, [(end + down * d, X, fwd, 0.026, 0.04, 0.04, 4.0) for d in (-0.008, 0.008)], 20)  # base cap
    loft(metal, [(top + down * MAG_LENGTH * t - fwd * 0.037, X, fwd, 0.012, 0.004, 0.004, 3.0)       # spine
                 for t in (-0.05, 1.0)], 12)
    for k in range(5):
        c = top + down * (0.016 + 0.022 * k)
        tube(glowing, c - fwd * 0.028, c + fwd * 0.03, 0.004, 0.0005, 6)          # a spike, point forward


def build_barrel(m):
    """A round shroud out of the shell's nose with a copper band, two rows of glowing vents and a slotted brake."""
    metal, light, copper, glowing = m.bm("metal"), m.bm("metal_light"), m.bm("copper"), m.bm("glow")
    tube(metal, (0, SHROUD_START - 0.03, BARREL_Z), (0, SHROUD_END, BARREL_Z), 0.026, 0.024, 20)
    torus(copper, v(0, SHROUD_START + 0.012, BARREL_Z), Y, 0.0285, 0.0068, 28, 10)   # covers the seam to the nose
    for k in range(5):
        y = SHROUD_START + 0.045 + k * 0.04
        r = 0.026 + (0.024 - 0.026) * (y - SHROUD_START + 0.03) / (SHROUD_END - SHROUD_START + 0.03)
        for side in (-1, 1):
            ball(glowing, (side * (r - 0.003), y, BARREL_Z + 0.006), 0.0065, 8)
    tube(light, (0, SHROUD_END - 0.005, BARREL_Z), (0, MUZZLE.y - 0.03, BARREL_Z), 0.018, 0.018, 12)
    loft(light, [(v(0, y, BARREL_Z), X, Z, 0.031, 0.014, 0.014, 4.0) for y in (MUZZLE.y - 0.045, MUZZLE.y)], 20)
    for k in range(2):
        box(glowing, (0, MUZZLE.y - 0.034 + k * 0.02, BARREL_Z), (0.064, 0.006, 0.012))


def build_top(m):
    """A low rail lying along the shell's back and a ring sight on a post over the grip."""
    light, glowing = m.bm("metal_light"), m.bm("glow")
    ys = [-0.2, -0.15, -0.1, -0.05, 0.0, 0.05, 0.075]
    loft(light, [(v(0, y, section(y)[1] + 0.002), X, Z, 0.013, 0.005, 0.005, 4.0) for y in ys], 16)
    post_y = 0.03
    base = section(post_y)[1]
    box(light, (0, post_y, base + 0.012), (0.01, 0.012, 0.024))
    torus(light, v(0, post_y, base + 0.035), Y, 0.022, 0.004, 20, 6)
    ball(glowing, (0, post_y, base + 0.035), 0.003, 6)


def build_left_flank(m):
    """The side facing the middle of the screen: a copper charging knob and a glowing seam that follows the shell."""
    copper, glowing = m.bm("copper"), m.bm("glow")
    knob_y, knob_z = -0.02, 0.02
    x0 = -half_width_at(knob_y, knob_z)
    tube(copper, (x0 + 0.006, knob_y, knob_z), (x0 - 0.02, knob_y, knob_z), 0.008, 0.009, 10)
    ball(copper, (x0 - 0.02, knob_y, knob_z), 0.009, 8)
    seam_z = -0.018
    for y0, y1 in ((-0.31, -0.18), (-0.08, 0.15)):
        pts = []
        for k in range(7):
            y = lerp(y0, y1, k / 6)
            pts.append(v(-half_width_at(y, seam_z) + 0.0015, y, seam_z))
        for a, b in zip(pts, pts[1:]):
            tube(glowing, a, b, 0.0035, 0.0035, 6)
            ball(glowing, b, 0.0035, 6)
        ball(glowing, pts[0], 0.0035, 6)


def build_rifle(coll):
    m = Mesh()
    build_shell(m)
    build_grip_and_trigger(m)
    build_magazine(m)
    build_barrel(m)
    build_top(m)
    build_left_flank(m)
    body = m.make("Body", MATS, coll)
    muzzle = bpy.data.objects.new("Muzzle", None)
    muzzle.location = MUZZLE
    muzzle.empty_display_size = 0.03
    coll.objects.link(muzzle)
    return body


# --------------------------------------------------------------------------------------------------------- previews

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
    cam = bpy.data.objects.new("PreviewCamera", bpy.data.cameras.new("PreviewCamera"))
    coll.objects.link(cam)
    scene.camera = cam
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 32
    scene.view_settings.view_transform = "Standard"
    return cam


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


def previews(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    cam = build_preview_scene()
    render(cam, os.path.join(out_dir, "assault_rifle_side.png"), v(-1.7, 0.06, 0.0), v(0, 0.06, -0.02), 50)
    render(cam, os.path.join(out_dir, "assault_rifle_angle.png"), v(-0.85, 1.05, 0.45), v(0, 0.08, -0.02), 45)
    render(cam, os.path.join(out_dir, "assault_rifle_back.png"), v(-0.55, -0.95, 0.5), v(0, 0.04, -0.02), 40)
    render(cam, os.path.join(out_dir, "assault_rifle_trigger.png"), v(-0.42, 0.2, -0.12), v(0, 0.08, -0.07), 50)


# ---------------------------------------------------------------------------------------------------------- export

def export_glb(coll):
    os.makedirs(os.path.dirname(GLB_PATH), exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for o in coll.objects:
        o.select_set(True)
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
    })
    coll = bpy.data.collections.new("AssaultRifle")
    bpy.context.scene.collection.children.link(coll)
    body = build_rifle(coll)
    # Brushed, worn gunmetal in place of the flat colours: one atlas, one material (see gun_metal.py). Each part is
    # baked on its own, so the trigger, grip, magazine and copper ring don't get wear and grime where they meet the shell.
    gun_metal.texture_metal([body], [MATS["metal"], MATS["metal_light"], MATS["copper"]],
                            os.path.join(ROOT, "art", "blender", "textures"), "assault_rifle",
                            island_margin=0.024, separate_parts=True)

    if "--no-preview" not in argv:
        previews(preview_dir)
    bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH)
    print("saved", BLEND_PATH)
    export_glb(coll)


main()
