"""Level 3 (the Archive), first section: writes a new trenchbroom/maps/level_03.map.

Owns the whole map while it is a prototype for the Archive's look: a start room with the lightning gun, then one tall
hall of stacks (shelf aisles, a cross aisle, stack tops linked by bridges, a ramp up, grapple points, hanging lamps)
and a stub corridor where the level goes on. Delete this script once the map is edited by hand in TrenchBroom.

Run from the project root:  python tools/levelgen/active/level_03_archive.py [--force]
It refuses to overwrite an existing level_03.map without --force, so hand edits can't be lost by accident.
Positions in meters, x east, y north, z up (map coordinates; Godot x = map y, Godot z = map x).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from mapgen import MapBuilder, m, _faces

MAP = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "trenchbroom", "maps", "level_03.map"))

FLOOR = "archive/floor"
WALL = "archive/wall"
SHELF = "archive/shelf"
SIDE = "archive/shelf_side"
TRIM = "archive/trim"
TERMINAL = "archive/terminal"
LAMP = "archive/lamp"

# 3D bookshelf bays (archive_bookshelf, tools/assetgen/archive_props.py) line the lower 3.125 m of the stacks and walls,
# where the player walks past them, set into a 0.5 m recess so the aisles keep their width. Above them the painted
# archive/shelf texture carries the shelves up into the dark.
BAY = 2.25            # one bay with its side panels: 72 map units
BAY_H = 3.125
BAY_D = 0.5

HALL_X = (-20.0, 20.0)
HALL_Y = (11.0, 60.0)
HALL_H = 20.0
STACK_H = 10.0
STACKS_X = [(-16.0, -13.0), (-7.0, -4.0), (4.0, 7.0), (13.0, 16.0)]
STACKS_Y = [(15.0, 33.0), (37.0, 56.0)]          # the gap between them is the cross aisle

b = MapBuilder()


def box(x0, x1, y0, y1, z0, z1, tex, comment=""):
    b.box(m(x0), m(x1), m(y0), m(y1), m(z0), m(z1), tex, comment)


def box6(x0, x1, y0, y1, z0, z1, sides, top, bottom, ends, comment=""):
    """A box with its own texture on the long (x-facing) sides, the top, the bottom and the y-facing ends."""
    per_face = [sides, ends, bottom, top, ends, sides]   # the order _faces gives: -X, -Y, -Z, +Z, +Y, +X
    lines = ["// brush %d - %s" % (b.brush_count, comment), "{"]
    b.brush_count += 1
    for (points, u, v), tex in zip(_faces(m(x0), m(x1), m(y0), m(y1), m(z0), m(z1)), per_face):
        plane = " ".join("( %d %d %d )" % p for p in points)
        lines.append("%s %s [ %d %d %d 0 ] [ %d %d %d 0 ] 90 0.125 0.125" % ((plane, tex) + u + v))
    lines.append("}")
    b.brushes.append("\n".join(lines))


def point(classname, x, y, z, **props):
    b.entity(classname, m(x), m(y), m(z), **props)


# Floor under everything
box(-21, 21, -1, 71, -1, 0, FLOOR, "floor")

# --- Start room: low and close, all wood, terminals on both walls, a lamp overhead; the lightning gun waits here ---
box(-6, -5, 0, 10, 0, 5, SIDE, "start room west")
box(5, 6, 0, 10, 0, 5, SIDE, "start room east")
box(-6, 6, -1, 0, 0, 5, SIDE, "start room south")
box(-6, 6, -1, 10, 5, 6, SIDE, "start room ceiling")
box(-5, -4.8, 2, 8, 1, 3, TERMINAL, "terminals west")
box(4.8, 5, 2, 8, 1, 3, TERMINAL, "terminals east")
box(-1, 1, 4, 6, 4.8, 5, LAMP, "start room lamp")
point("info_player_start", 0, 2, 0, angle="90")
point("weapon_unlock", 0, 7, 0.5, unlocks="lightning", wave="horde", equip="1")

# --- The hall of stacks: shelf walls rising into the dark, no ceiling ---


TIERS_WALL = 6                         # the 20 m walls: six tiers of bays (18.75 m), plain wood above
TIERS_STACK = 3                        # the 10 m stacks: three tiers (9.375 m), then a cap to stand on
WOOD = SIDE                            # plain wood (archive/shelf_side): behind the bays, doorways, the start room


def wall_part(axis, a0, a1, w0, w1, z0, z1, comment):
    """A box of a wall running along axis ("y": along y, the wall's thickness in x; "x": the other way)."""
    if axis == "y":
        box(w0, w1, a0, a1, z0, z1, WOOD, comment)
    else:
        box(a0, a1, w0, w1, z0, z1, WOOD, comment)


def shelf_wall(axis, face, inward, a0, a1, bands, holes=(), comment="wall"):
    """A 1 m thick hall wall of plain wood, its face at `face` (inward: +1 if the hall is on the + side). bands:
    (z0, z1, [(start, bays)]) where runs of bays are set BAY_D deep into it. holes: (start, end) spans along the wall left
    open in every band (a doorway; the caller builds its frame)."""
    back = face - inward
    full = (min(back, face), max(back, face))
    recess = face - inward * BAY_D
    thin = (min(back, recess), max(back, recess))
    for z0, z1, runs in bands:
        cuts = sorted([(s, s + n * BAY, True) for s, n in runs] + [(h0, h1, False) for h0, h1 in holes])
        a = a0
        for s, e, is_run in cuts + [(a1, a1, False)]:
            if s > a:
                wall_part(axis, a, s, full[0], full[1], z0, z1, comment)
            if is_run:
                wall_part(axis, s, e, thin[0], thin[1], z0, z1, comment + " behind the shelves")
            a = max(a, e)


def bookshelf(x, y, z, facing, n, tiers=1, **props):
    """A wall of bays; (x, y) is the middle of its back. facing: the map angle the books face."""
    point("archive_bookshelf", x, y, z, angle=str(facing), count=str(n), tiers=str(tiers), **props)


TOP_WALL = TIERS_WALL * BAY_H
TOP_STACK = TIERS_STACK * BAY_H

# South and north walls: a wooden doorway in the middle, eight bays a side, six tiers high
for face, inward, facing in ((HALL_Y[0], 1, 90), (HALL_Y[1], -1, 270)):
    runs = [(HALL_X[0], 8), (2, 8)]
    shelf_wall("x", face, inward, HALL_X[0] - 1, HALL_X[1] + 1, [(0, TOP_WALL, runs), (TOP_WALL, HALL_H, [])],
               holes=[(-2, 2)], comment="hall end wall")
    lo, hi = min(face, face - inward), max(face, face - inward)
    box(-2, 2, lo, hi, 4, HALL_H, WOOD, "doorway lintel")
    for x0 in (HALL_X[0], 2):
        bookshelf(x0 + 4 * BAY, face - inward * BAY_D, 0, facing, 8, TIERS_WALL)

# West and east walls: bays every BAY from y 11.5 (21 of them, to 58.75). The west wall has no bottom tier behind the
# ramp (from where it rises past the bays to where it meets the ledge); the east wall's bottom tier has one bay missing,
# fallen into the aisle (the toppled stack).
Y0 = 11.5
shelf_wall("y", HALL_X[0], 1, HALL_Y[0], HALL_Y[1],
           [(0, BAY_H, [(Y0, 5), (Y0 + 11 * BAY, 10)]), (BAY_H, TOP_WALL, [(Y0, 21)]), (TOP_WALL, HALL_H, [])],
           comment="hall west")
bookshelf(HALL_X[0] - BAY_D, Y0 + 2.5 * BAY, 0, 0, 5)
bookshelf(HALL_X[0] - BAY_D, Y0 + 16 * BAY, 0, 0, 10)
bookshelf(HALL_X[0] - BAY_D, Y0 + 10.5 * BAY, BAY_H, 0, 21, TIERS_WALL - 1)
shelf_wall("y", HALL_X[1], -1, HALL_Y[0], HALL_Y[1],
           [(0, BAY_H, [(Y0, 21)]), (BAY_H, TOP_WALL, [(Y0, 21)]), (TOP_WALL, HALL_H, [])], comment="hall east")
bookshelf(HALL_X[1] + BAY_D, Y0 + 7.5 * BAY, 0, 180, 15, ladder="4")
bookshelf(HALL_X[1] + BAY_D, Y0 + 18.5 * BAY, 0, 180, 5)
bookshelf(HALL_X[1] + BAY_D, Y0 + 10.5 * BAY, BAY_H, 180, 21, TIERS_WALL - 1)
point("archive_toppled_stack", 18.4, 44.2, 0, angle="270")

# The stacks: three tiers of bays on each long side around a wooden core, a cap on top to stand on
LADDERS = {(1, 0, "west"): "3", (2, 1, "east"): "6", (0, 0, "east"): "5"}
for i, (x0, x1) in enumerate(STACKS_X):
    for j, (y0, y1) in enumerate(STACKS_Y):
        n = int((y1 - y0) // BAY)
        end = (y1 - y0 - n * BAY) / 2           # left over at each end, filled to the full width
        box6(x0, x1, y0, y1, TOP_STACK, STACK_H, WOOD, TRIM, WOOD, WOOD, "stack cap")
        box6(x0 + BAY_D, x1 - BAY_D, y0 + end, y1 - end, 0, TOP_STACK, WOOD, WOOD, WOOD, WOOD, "stack core")
        if end > 0:
            box6(x0, x1, y0, y0 + end, 0, TOP_STACK, WOOD, WOOD, WOOD, WOOD, "stack end")
            box6(x0, x1, y1 - end, y1, 0, TOP_STACK, WOOD, WOOD, WOOD, WOOD, "stack end")
        mid = (y0 + y1) / 2
        for side, x_back, facing in (("west", x0 + BAY_D, 180), ("east", x1 - BAY_D, 0)):
            extra = {"ladder": LADDERS[(i, j, side)]} if (i, j, side) in LADDERS else {}
            bookshelf(x_back, mid, 0, facing, n, TIERS_STACK, **extra)

# Ways up: a ramp along the west outer aisle onto a ledge that meets the first stack's top; bridges between stack tops
b.ramp(m(-20), m(-16), m(15), m(35), 0, m(STACK_H), "+y", TRIM, "ramp up")
box(-20, -16, 35, 56, STACK_H - 0.5, STACK_H, TRIM, "west ledge")
box(-13, -7, 24, 26, STACK_H - 0.5, STACK_H, TRIM, "bridge A-B")
box(-4, 4, 45, 47, STACK_H - 0.5, STACK_H, TRIM, "bridge B-C")
box(7, 13, 28, 30, STACK_H - 0.5, STACK_H, TRIM, "bridge C-D")
box(-7, -4, 33, 37, STACK_H - 0.5, STACK_H, TRIM, "bridge over the cross aisle")
for x, y in [(0, 30), (10, 41), (-10, 50), (18, 20)]:
    point("grapple_point", x, y, 14)

# Terminals back to back in the cross aisle, card catalogues against the stack ends, cage lamps hanging in the dark over
# the aisles (their light is the level scene's HallLamp OmniLights, at the same spots)
for x in (0, 10):
    point("archive_terminal", x, 34.45, 0, angle="270")
    point("archive_terminal", x, 35.55, 0, angle="90")
point("archive_catalogue", -14.5, 33.42, 0, angle="90")
point("archive_catalogue", 5.5, 36.58, 0, angle="270")
for x in (-10, 0, 10):
    for y in (20, 35, 50):
        point("archive_lamp", x, y, 12.9, prop_scale="2")

for x, y in [(-10, 30), (10, 45)]:
    point("pickup", x, y, 0.5, type="Ammo", weapon_id="lightning")

# --- The hall's fight (wave "stacks"): the level's first. It starts a few metres into the hall. Grunts pour down the
# aisles from the north end, two swordsmen wait behind the nearest stacks to ambush the player in the aisles, and two
# snipers on the north stack tops make the high ground worth taking (the ramp, the bridges and the grapple points get you
# up there). A barrier holds the north doorway until the wave is dead, so the fight can't be skipped. ---
CLIP = "special/clip"


def brush_ent(classname, boxes, **props):
    """A brush entity from boxes in meters: (x0, x1, y0, y1, z0, z1)."""
    b.brush_entity(classname, [tuple(m(v) for v in bx) + (CLIP,) for bx in boxes], **props)


# Taking the lightning gun puts it in the player's hands and a horde of grunts pours out from the bookshelves beyond the
# doorway (wave "horde", started by the weapon_unlock), packed close so the bolts chain from one to the next: the gun
# teaches itself.
brush_ent("wave_trigger", [(-2, 2, 9.5, 10.5, 0, 4)], wave="horde", manual="1", spawn_interval="0.04")
# They gather far down the middle aisle (between the two middle stacks, straight ahead through the doorway) and around
# the terminals and the explosive barrel in the cross aisle, 19 to 31 m from the podium, and appear all at once: the
# player sees the whole crowd coming down the aisle at them as one mass (grunts sprint at 12 m/s, so that is two or
# three seconds), bunched enough for a bolt to fork through the lot (the chain hops up to 8 m).
for y in (26, 28.5, 31, 33.2):
    for x in (-3, -1, 1, 3):
        point("enemy_horde", x, y, 0, wave="horde")
for x, y in [(-3.5, 35.5), (3, 35.5), (1.5, 36.8), (-1.5, 36.8), (-2, 38.5), (0, 38.5), (2, 38.5)]:
    point("enemy_horde", x, y, 0, wave="horde")

# The hall's own fight only arms once the horde is dead
brush_ent("wave_trigger", [(-20, 20, 13, 16, 0, 4)], wave="stacks", spawn_interval="0.35", after_wave="horde")
brush_ent("barrier", [(-2, 2, 59.7, 60, 0, 4)], wave="stacks")
for x, y in [(-10, 55), (0, 57), (10, 55), (18, 52), (-18, 52), (0, 44), (-10, 35), (10, 35)]:
    point("enemy_horde", x, y, 0, wave="stacks")
for x, y in [(10, 21), (-10, 27)]:
    point("enemy_swordsman", x, y, 0, wave="stacks")
for x, y in [(14.5, 50), (5.5, 44)]:
    point("enemy_sniper", x, y, STACK_H, wave="stacks")

# Explosive barrels by the consoles in the cross aisle, where the grunts bunch up; health up on the west ledge (a reward
# for climbing) and in the east outer aisle
for x, y in [(-2.2, 35), (12.2, 35)]:
    point("explosive_barrel", x, y, 0)
point("pickup", -18, 46, STACK_H, type="Health", healing_amount="25")
point("pickup", 18, 24, 0, type="Health", healing_amount="25")

# --- Stub corridor north: where the level goes on ---
box(-3, -2, 61, 70, 0, 5, WALL, "corridor west")
box(2, 3, 61, 70, 0, 5, WALL, "corridor east")
box(-3, 3, 70, 71, 0, 5, WALL, "corridor end")
box(-3, 3, 61, 70, 5, 6, WALL, "corridor ceiling")
box(-1, 1, 64, 66, 4.8, 5, LAMP, "corridor lamp")
brush_ent("checkpoint", [(-2, 2, 62.8, 63.2, 0, 4)])

if os.path.exists(MAP) and "--force" not in sys.argv:
    sys.exit("level_03.map already exists; pass --force to overwrite it (hand edits in it would be lost)")
b.write(MAP)
print("wrote", MAP)
