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


def wall_with_door(y0, y1, door_x0, door_x1, door_h, height, tex):
    """A wall across the hall (along x) with a doorway in it."""
    box(HALL_X[0] - 1, door_x0, y0, y1, 0, height, tex, "wall")
    box(door_x1, HALL_X[1] + 1, y0, y1, 0, height, tex, "wall")
    box(door_x0, door_x1, y0, y1, door_h, height, tex, "lintel")


def point(classname, x, y, z, **props):
    b.entity(classname, m(x), m(y), m(z), **props)


# Floor under everything
box(-21, 21, -1, 71, -1, 0, FLOOR, "floor")

# --- Start room: low and close, terminals on both walls, a lamp overhead; the lightning gun waits here ---
box(-6, -5, 0, 10, 0, 5, WALL, "start room west")
box(5, 6, 0, 10, 0, 5, WALL, "start room east")
box(-6, 6, -1, 0, 0, 5, WALL, "start room south")
box(-6, 6, -1, 10, 5, 6, WALL, "start room ceiling")
box(-5, -4.8, 2, 8, 1, 3, TERMINAL, "terminals west")
box(4.8, 5, 2, 8, 1, 3, TERMINAL, "terminals east")
box(-1, 1, 4, 6, 4.8, 5, LAMP, "start room lamp")
point("info_player_start", 0, 2, 0, angle="90")
point("weapon_unlock", 0, 7, 0.5, unlocks="lightning")

# --- The hall of stacks: shelf walls rising into the dark, no ceiling ---
wall_with_door(10, 11, -2, 2, 4, HALL_H, SHELF)
wall_with_door(60, 61, -2, 2, 4, HALL_H, SHELF)
box(HALL_X[0] - 1, HALL_X[0], HALL_Y[0], HALL_Y[1], 0, HALL_H, SHELF, "hall west")
box(HALL_X[1], HALL_X[1] + 1, HALL_Y[0], HALL_Y[1], 0, HALL_H, SHELF, "hall east")

for x0, x1 in STACKS_X:
    for y0, y1 in STACKS_Y:
        box6(x0, x1, y0, y1, 0, STACK_H, SHELF, TRIM, SIDE, SIDE, "stack")

# Ways up: a ramp along the west outer aisle onto a ledge that meets the first stack's top; bridges between stack tops
b.ramp(m(-20), m(-16), m(15), m(35), 0, m(STACK_H), "+y", TRIM, "ramp up")
box(-20, -16, 35, 56, STACK_H - 0.5, STACK_H, TRIM, "west ledge")
box(-13, -7, 24, 26, STACK_H - 0.5, STACK_H, TRIM, "bridge A-B")
box(-4, 4, 45, 47, STACK_H - 0.5, STACK_H, TRIM, "bridge B-C")
box(7, 13, 28, 30, STACK_H - 0.5, STACK_H, TRIM, "bridge C-D")
box(-7, -4, 33, 37, STACK_H - 0.5, STACK_H, TRIM, "bridge over the cross aisle")
for x, y in [(0, 30), (10, 41), (-10, 50), (18, 20)]:
    point("grapple_point", x, y, 14)

# Consoles in the cross aisle, lamps hanging in the dark over the aisles
box(-1.2, 1.2, 34.5, 35.5, 0, 1.2, TERMINAL, "console")
box(8.8, 11.2, 34.5, 35.5, 0, 1.2, TERMINAL, "console")
for x in (-10, 0, 10):
    for y in (20, 35, 50):
        box(x - 0.6, x + 0.6, y - 0.6, y + 0.6, 13.3, 13.6, LAMP, "hanging lamp")

for x, y in [(-10, 30), (10, 45)]:
    point("pickup", x, y, 0.5, type="Ammo", weapon_id="lightning")

# --- Stub corridor north: where the level goes on ---
box(-3, -2, 61, 70, 0, 5, WALL, "corridor west")
box(2, 3, 61, 70, 0, 5, WALL, "corridor east")
box(-3, 3, 70, 71, 0, 5, WALL, "corridor end")
box(-3, 3, 61, 70, 5, 6, WALL, "corridor ceiling")
box(-1, 1, 64, 66, 4.8, 5, LAMP, "corridor lamp")

if os.path.exists(MAP) and "--force" not in sys.argv:
    sys.exit("level_03.map already exists; pass --force to overwrite it (hand edits in it would be lost)")
b.write(MAP)
print("wrote", MAP)
