"""Paints the Archive's map textures (level 3): amber-monochrome, PSX-style pixel art.

Run from the project root:  python tools/assetgen/archive_textures.py

Each texture is drawn at 128 x 128 pixels (32 pixels per meter: one tile is 4 m, like the other map textures at
TrenchBroom's 0.125 scale) and saved 8x larger with hard pixel edges, so it lines up with the existing 1024 px textures.
Glowing parts get a matching <name>_emission.png (TrenchBroom skips those) and the material turns emission on.
Writes trenchbroom/textures/archive/<name>.png, <name>_emission.png and <name>.tres. Pure Python (no PIL or numpy).
Safe to run again: the same seed paints the same textures.
"""
import os
import random
import struct
import zlib

OUT = os.path.join(os.path.dirname(__file__), "..", "..", "trenchbroom", "textures", "archive")
SIZE = 128
UPSCALE = 8
BLACK = (0, 0, 0)

# The palette: near-black browns up to hot amber
VOID = (9, 7, 5)
SOOT = (18, 14, 10)
DARK = (30, 24, 18)
UMBER = (46, 36, 26)
BROWN = (66, 48, 30)
OCHRE = (98, 68, 34)
BRASS = (140, 98, 44)
AMBER = (214, 146, 56)
GLOW = (255, 186, 92)


class Canvas:
    def __init__(self, fill=VOID):
        self.px = [[fill] * SIZE for _ in range(SIZE)]
        self.glow = [[BLACK] * SIZE for _ in range(SIZE)]
        self.has_glow = False

    def rect(self, x0, y0, x1, y1, color, glow=None):
        for y in range(max(0, y0), min(SIZE, y1)):
            row = self.px[y]
            for x in range(max(0, x0), min(SIZE, x1)):
                row[x] = color
                if glow:
                    self.glow[y][x] = glow
        if glow:
            self.has_glow = True

    def dot(self, x, y, color, glow=None):
        self.rect(x, y, x + 1, y + 1, color, glow)

    def shade(self, x, y, amount):
        r, g, b = self.px[y % SIZE][x % SIZE]
        self.px[y % SIZE][x % SIZE] = (clamp(r + amount), clamp(g + amount * 0.8), clamp(b + amount * 0.6))

    def grain(self, rng, strength, x0=0, y0=0, x1=SIZE, y1=SIZE):
        for y in range(y0, y1):
            for x in range(x0, x1):
                self.shade(x, y, rng.randint(-strength, strength))


def clamp(v):
    return max(0, min(255, int(v)))


def mix(a, b, t):
    return tuple(clamp(a[i] + (b[i] - a[i]) * t) for i in range(3))


def jitter(rng, color, amount):
    d = rng.randint(-amount, amount)
    return (clamp(color[0] + d), clamp(color[1] + d * 0.8), clamp(color[2] + d * 0.6))


def write_png(path, rows):
    raw = bytearray()
    for row in rows:
        line = bytearray([0])
        for px in row:
            line += bytes(px) * UPSCALE
        for _ in range(UPSCALE):
            raw += line
    side = SIZE * UPSCALE

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")
    with open(path, "wb") as handle:
        handle.write(png)


def write_material(name, canvas, emission_energy):
    lines = ['[gd_resource type="StandardMaterial3D" format=3]', "",
             '[ext_resource type="Texture2D" path="res://trenchbroom/textures/archive/%s.png" id="1_albedo"]' % name]
    if canvas.has_glow:
        lines.append('[ext_resource type="Texture2D" path="res://trenchbroom/textures/archive/%s_emission.png" id="2_glow"]' % name)
    lines += ["", "[resource]", 'albedo_texture = ExtResource("1_albedo")', "metallic_specular = 0.0", "roughness = 0.9",
              "texture_filter = 2"]
    if canvas.has_glow:
        lines += ["emission_enabled = true", "emission = Color(1, 1, 1, 1)", "emission_operator = 1", "emission_energy_multiplier = %.1f" % emission_energy,
                  'emission_texture = ExtResource("2_glow")']
    with open(os.path.join(OUT, name + ".tres"), "w", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")


def save(name, canvas, emission_energy=3.0):
    write_png(os.path.join(OUT, name + ".png"), canvas.px)
    glow_path = os.path.join(OUT, name + "_emission.png")
    if canvas.has_glow:
        write_png(glow_path, canvas.glow)
    elif os.path.exists(glow_path):
        os.remove(glow_path)
    write_material(name, canvas, emission_energy)
    print("wrote", name, "(glows)" if canvas.has_glow else "")


# --- The textures ---

def floor(rng):
    """Worn stone flags, 1 m square, with dark grout and the odd crack."""
    c = Canvas(SOOT)
    for ty in range(4):
        for tx in range(4):
            x0, y0 = tx * 32, ty * 32
            c.rect(x0 + 1, y0 + 1, x0 + 32, y0 + 32, jitter(rng, UMBER, 5))
            c.rect(x0 + 1, y0 + 1, x0 + 32, y0 + 2, mix(UMBER, BROWN, 0.5))     # lit top edge
            c.rect(x0 + 1, y0 + 1, x0 + 2, y0 + 32, mix(UMBER, BROWN, 0.35))
            c.grain(rng, 4, x0 + 2, y0 + 2, x0 + 32, y0 + 32)
            if rng.random() < 0.3:
                x, y = x0 + rng.randint(6, 26), y0 + rng.randint(6, 26)
                for _ in range(rng.randint(5, 12)):
                    c.dot(x, y, SOOT)
                    x += rng.choice((-1, 0, 1))
                    y += 1
    return c


def wall(rng):
    """Dark riveted panels, 1 m wide, with a brass band at waist height."""
    c = Canvas(DARK)
    for px in range(4):
        x0 = px * 32
        c.rect(x0, 0, x0 + 1, SIZE, SOOT)
        c.rect(x0 + 1, 0, x0 + 2, SIZE, mix(DARK, UMBER, 0.6))
        for y in (4, 60, 68, 124):
            c.dot(x0 + 4, y, OCHRE)
            c.dot(x0 + 28, y, OCHRE)
    c.grain(rng, 3)
    c.rect(0, 62, SIZE, 66, BRASS)
    c.rect(0, 62, SIZE, 63, mix(BRASS, AMBER, 0.5))
    c.rect(0, 65, SIZE, 66, OCHRE)
    return c


SPINE_COLORS = [(70, 48, 26), (52, 40, 30), (90, 62, 30), (40, 34, 30), (110, 74, 32), (60, 44, 34), (34, 26, 20)]


def shelf(rng):
    """The face of a stack: a shelf board every meter, crammed with data spines, a few with glowing labels."""
    c = Canvas(VOID)
    for row in range(4):
        base = row * 32 + 28                    # top of this row's board
        x = 0
        while x < SIZE:
            w = rng.choice((3, 3, 4, 4, 5, 6, 7))
            if rng.random() < 0.07:            # a gap where a block is missing
                x += w
                continue
            h = rng.randint(18, 26)
            color = jitter(rng, rng.choice(SPINE_COLORS), 6)
            c.rect(x, base - h, x + w - 1, base, color)
            c.rect(x, base - h, x + 1, base, mix(color, (255, 220, 170), 0.12))   # lit edge
            label_y = base - h + h // 3
            if rng.random() < 0.08:
                c.rect(x + 1, label_y, x + w - 2, label_y + 2, GLOW, GLOW)
            else:
                c.rect(x + 1, label_y, x + w - 2, label_y + 2, mix(color, AMBER, 0.3))
            x += w
        c.rect(0, base, SIZE, base + 4, BROWN)
        c.rect(0, base, SIZE, base + 1, OCHRE)
        c.rect(0, base + 3, SIZE, base + 4, SOOT)
    for x in (0, 64):                          # uprights
        c.rect(x, 0, x + 2, SIZE, UMBER)
        c.rect(x + 2, 0, x + 3, SIZE, SOOT)
    return c


def shelf_side(rng):
    """The end panel of a stack: dark grained boards in a frame, with a brass index plate every meter."""
    c = Canvas(UMBER)
    for x in range(SIZE):
        streak = rng.randint(-6, 6)
        for y in range(SIZE):
            c.shade(x, y, streak + rng.randint(-2, 2))
    for x in range(0, SIZE, 16):
        c.rect(x, 0, x + 1, SIZE, DARK)
    c.rect(0, 0, SIZE, 3, SOOT)
    c.rect(0, SIZE - 3, SIZE, SIZE, SOOT)
    for row in range(4):
        y = row * 32 + 12
        for x0 in (24, 88):
            c.rect(x0, y, x0 + 16, y + 7, BRASS)
            c.rect(x0, y, x0 + 16, y + 1, AMBER)
            for i in range(3):
                c.rect(x0 + 3 + i * 4, y + 3, x0 + 5 + i * 4, y + 5, VOID)
    return c


def trim(rng):
    """Brass edging for ledges, rails and bridges: ribbed strips with notches."""
    c = Canvas(OCHRE)
    for band in range(8):
        y0 = band * 16
        c.rect(0, y0, SIZE, y0 + 2, AMBER)
        c.rect(0, y0 + 2, SIZE, y0 + 13, BRASS)
        c.rect(0, y0 + 13, SIZE, y0 + 16, BROWN)
        for x in range(4, SIZE, 16):
            c.rect(x, y0 + 6, x + 2, y0 + 9, BROWN)
    c.grain(rng, 5)
    return c


def terminal(rng):
    """A wall of CRT terminals, one per meter, scrolling amber text."""
    c = Canvas(SOOT)
    for ty in range(4):
        for tx in range(4):
            x0, y0 = tx * 32, ty * 32
            c.rect(x0 + 2, y0 + 2, x0 + 30, y0 + 30, DARK)                  # bezel
            c.rect(x0 + 2, y0 + 2, x0 + 30, y0 + 3, UMBER)
            c.rect(x0 + 5, y0 + 5, x0 + 27, y0 + 24, (36, 20, 6))            # the screen
            for line_y in range(y0 + 7, y0 + 23, 2):
                x = x0 + 7
                end = x0 + rng.randint(12, 25)
                while x < end:
                    if rng.random() < 0.8:
                        bright = AMBER if rng.random() < 0.85 else GLOW
                        c.dot(x, line_y, bright, mix(bright, BLACK, 0.15))
                    x += 1
            c.rect(x0 + 21, y0 + 26, x0 + 24, y0 + 28, OCHRE, (180, 100, 30))  # power light
            c.rect(x0 + 6, y0 + 26, x0 + 14, y0 + 28, VOID)                      # vent
    return c


def lamp(rng):
    """A caged lamp panel: glowing amber glass behind a dark grille."""
    c = Canvas(GLOW, )
    c.rect(0, 0, SIZE, SIZE, GLOW, GLOW)
    for y in range(SIZE):
        for x in range(SIZE):
            k = rng.randint(-10, 4)
            g = (clamp(GLOW[0] + k), clamp(GLOW[1] + k), clamp(GLOW[2] + k))
            c.px[y][x] = g
            c.glow[y][x] = g
    for i in range(0, SIZE, 16):
        c.rect(i, 0, i + 3, SIZE, SOOT, BLACK)
        c.rect(0, i, SIZE, i + 3, SOOT, BLACK)
    return c


def main():
    os.makedirs(OUT, exist_ok=True)
    for name, painter, energy in [("floor", floor, 0), ("wall", wall, 0), ("shelf", shelf, 4.0),
                                  ("shelf_side", shelf_side, 0), ("trim", trim, 0), ("terminal", terminal, 3.0),
                                  ("lamp", lamp, 2.5)]:
        save(name, painter(random.Random(name)), energy)


if __name__ == "__main__":
    main()
