"""Original index-color stage, title and results artwork for the Chromatic."""
from math import ceil, floor, sqrt

from src.tiles import GLYPHS, tile

WIDTH, HEIGHT = 160, 144
PALETTES = [
    ("131114", "30232b", "855760", "fff1df"),   # warm paper on charcoal
    ("22121f", "532041", "d73383", "ffc2e5"),   # left deck
    ("22150f", "603522", "f46933", "ffdb9d"),   # right deck
    ("181214", "4a242b", "cd5e37", "fff0c9"),   # editorial cream
    ("181115", "411530", "a72963", "ec5395"),   # rose speaker
    ("1b1426", "423151", "a585d8", "eadbff"),   # D-pad and violet ambient
    ("181114", "40201d", "934024", "ec8150"),   # tangerine speaker
    ("131114", "442026", "b33562", "ffa773"),   # copper print
]

DISPLAY_SERIF = {
    "H": ("1100011", "0100010", "0100010", "0100010", "0111110",
          "0100010", "0100010", "0100010", "1100011"),
    "E": ("1111111", "0100001", "0100000", "0100100", "0111100",
          "0100100", "0100000", "0100001", "1111111"),
    "R": ("1111100", "0100010", "0100001", "0100010", "0111100",
          "0101000", "0100100", "0100010", "1100011"),
    "O": ("0011100", "0100010", "1000001", "1000001", "1000001",
          "1000001", "1000001", "0100010", "0011100"),
}


class Picture:
    def __init__(self):
        self.pixels = [bytearray(WIDTH) for _ in range(HEIGHT)]
        self.attrs = [0] * 360

    def dot(self, x, y, shade):
        if 0 <= x < WIDTH and 0 <= y < HEIGHT:
            self.pixels[y][x] = shade

    def rect(self, x, y, w, h, shade):
        left, right = max(0, x), min(WIDTH, x + w)
        if left < right:
            for row in self.pixels[max(0, y):min(HEIGHT, y + h)]:
                row[left:right] = bytes([shade]) * (right - left)

    def palette(self, x, y, w, h, bank):
        for ty in range(y // 8, (y + h + 7) // 8):
            for tx in range(x // 8, (x + w + 7) // 8):
                if 0 <= tx < 20 and 0 <= ty < 18:
                    self.attrs[ty * 20 + tx] = bank

    def polygon(self, vertices, shade):
        edges = list(zip(vertices, vertices[1:] + vertices[:1]))
        for y in range(max(0, min(p[1] for p in vertices)), min(HEIGHT, max(p[1] for p in vertices) + 1)):
            intersections = sorted(a + (y - b) * (c - a) / (d - b)
                                   for (a, b), (c, d) in edges if min(b, d) <= y < max(b, d))
            for left, right in zip(intersections[::2], intersections[1::2]):
                self.rect(ceil(left), y, floor(right) - ceil(left) + 1, 1, shade)

    def line(self, x0, y0, x1, y1, shade):
        length = max(abs(x1 - x0), abs(y1 - y0), 1)
        for p in range(length + 1):
            self.dot(round(x0 + (x1 - x0) * p / length),
                     round(y0 + (y1 - y0) * p / length), shade)

    def ellipse(self, cx, cy, rx, ry, shade):
        for y in range(-ry, ry + 1):
            span = round(rx * sqrt(1 - (y / ry) ** 2))
            self.rect(cx - span, cy + y, 2 * span + 1, 1, shade)

    def word(self, x, y, text, sx, sy, shade):
        for ch in text:
            stamp = GLYPHS[ord(ch) - ord("A")]
            for row, digits in enumerate(stamp.split()):
                bits = int(digits, 16)
                for col in range(5):
                    if (bits >> (4 - col)) & 1:
                        self.rect(x + col * sx, y + row * sy, sx, sy, shade)
            x += 6 * sx

    def serif(self, x, y, text, shade):
        for ch in text:
            for row, pattern in enumerate(DISPLAY_SERIF[ch]):
                for col, pixel in enumerate(pattern):
                    if pixel == "1":
                        self.rect(x + col * 3, y + row * 3, 3, 3, shade)
            x += 24


def panel(im, x, y, w, h, color=0):
    im.palette(x, y, w, h, color)
    for row in range(h):
        edge = min(row, h - 1 - row)
        inset = (5, 3, 2, 1, 1)[edge] if edge < 5 else 0
        im.rect(x + inset, y + row, w - 2 * inset, 1, 2 if row < h // 2 else 1)
        if edge:
            margin = (6, 4, 3, 2, 2)[edge - 1] if edge <= 5 else 1
            im.rect(x + margin, y + row, w - 2 * margin, 1, 0)


def lightwash(im, y):
    im.palette(0, max(0, y - 40), 80, 92, 5)
    im.palette(80, max(0, y - 40), 80, 92, 6)
    im.ellipse(27, y, 71, 46, 1)
    im.ellipse(132, y + 1, 67, 40, 1)
    for x, tilt in ((12, 1), (147, -1)):
        for line in range(3):
            im.line(x, y + 21 + line * 5, x + tilt * (28 + line * 9), y - 33, 2)
        for row in range(y - 23, y + 28, 4):
            for col in range(x - 22, x + 22, 4):
                if ((col ^ row) & 12) != 4:
                    im.dot(col, row, 2)


def title():
    im = Picture()
    lightwash(im, 49)
    im.palette(8, 16, 144, 72, 7)
    for cx, cy, rx, ry, shade in ((79, 51, 72, 37, 1), (81, 51, 70, 34, 2),
                                  (79, 51, 67, 32, 3), (79, 51, 65, 30, 2),
                                  (80, 51, 62, 28, 1), (81, 50, 59, 25, 0)):
        im.ellipse(cx, cy, rx, ry, shade)
    im.palette(24, 24, 112, 24, 0)
    im.palette(24, 48, 112, 32, 3)
    im.word(49, 29, "SUNO", 3, 2, 2)
    im.word(46, 27, "SUNO", 3, 2, 3)
    im.serif(36, 49, "HERO", 2)
    im.serif(33, 47, "HERO", 3)
    im.palette(24, 96, 112, 8, 7)
    im.line(25, 101, 45, 101, 1)
    im.line(114, 101, 134, 101, 1)
    im.dot(45, 101, 2)
    im.dot(114, 101, 2)
    panel(im, 24, 120, 112, 22, 3)
    return im


def picker():
    im = Picture()
    lightwash(im, 62)
    panel(im, 0, 0, 160, 23, 7)
    panel(im, -12, 41, 35, 50, 5)
    panel(im, 137, 41, 35, 50, 6)
    for x, color in ((-8, 5), (167, 6)):
        im.palette(x - 23, 40, 46, 48, color)
        for radius, shade in ((23, 2), (21, 0), (18, 1), (16, 0), (12, 1)):
            im.ellipse(x, 64, radius, radius, shade)
    panel(im, 30, 25, 100, 76, 0)
    im.palette(48, 32, 64, 64, 4)
    for radius, shade in ((33, 1), (32, 2), (30, 0), (28, 1), (27, 0),
                          (24, 1), (23, 0), (20, 1), (19, 0), (15, 1),
                          (13, 2), (11, 0)):
        im.ellipse(79, 63, radius, radius, shade)
    im.line(55, 53, 65, 38, 2)
    im.line(52, 55, 60, 43, 1)
    im.ellipse(118, 37, 5, 5, 2)
    im.line(119, 37, 121, 69, 2)
    im.line(121, 69, 109, 80, 3)
    im.rect(107, 78, 5, 3, 2)
    panel(im, 4, 103, 152, 25)
    im.rect(0, 130, 160, 14, 0)
    im.palette(0, 128, 160, 16, 0)
    return im


def track():
    im = Picture()
    lightwash(im, 62)
    im.palette(48, 24, 64, 24, 7)
    for radius, shade in ((28, 1), (24, 2), (21, 1), (18, 0)):
        im.ellipse(80, 39, radius, max(3, radius // 4), shade)
    for x, aim, color in ((9, 67, 4), (150, 93, 6)):
        im.polygon([(x - 4, 31), (x + 4, 31), (aim + 16, 76), (aim - 20, 76)], 1)
        im.line(x, 33, aim, 72, 2)
        im.rect(x - 5, 27, 11, 5, 2)
        im.rect(x - 3, 31, 7, 2, 3)
        left = 0 if x < 80 else 136
        im.palette(left, 56, 24, 48, color)
        panel(im, left, 57, 24, 43, color)
        im.rect(left + 4, 65, 16, 23, 0)
        im.rect(left + 4, 90, 16, 2, 2)
        for dx in (5, 9, 14, 18):
            im.dot(left + dx, 95, 3)
    for x, y in ((6, 110), (15, 104), (146, 105), (154, 112)):
        im.ellipse(x, y, 3, 3, 2)
        im.ellipse(x, y + 7, 6, 5, 1)
    for y in range(44, 118):
        half = 12 + round((y - 44) * 54 / 73)
        left, right = 80 - half, 80 + half
        inner = half // 3
        im.palette(left, y, half - inner, 1, 5)
        im.palette(80 - inner, y, inner * 2, 1, 1)
        im.palette(80 + inner, y, half - inner + 1, 1, 2)
        im.rect(left, y, 2 * half + 1, 1, 0)
        im.rect(left + 2, y, 2 * half - 3, 1, 1 if y in (83, 94) else 0)
        if y in (51, 60, 70, 83, 94, 108):
            im.rect(left + 2, y, 2 * half - 3, 1, 1)
        for edge in (left, right):
            im.dot(edge, y, 3)
        im.dot(left + 1, y, 2)
        im.dot(right - 1, y, 2)
        for divider in (80 - inner, 80 + inner):
            im.dot(divider, y, 2 if y >= 97 else 1)
    for cx in (39, 80, 121):
        im.ellipse(cx, 110, 12, 6, 1)
        im.ellipse(cx, 109, 11, 5, 3)
        im.ellipse(cx, 109, 9, 4, 2)
        im.ellipse(cx, 109, 7, 3, 0)
        im.rect(cx - 3, 106, 6, 1, 3)
    panel(im, 0, 0, 56, 23)
    panel(im, 104, 0, 56, 23, 3)
    panel(im, 56, 0, 48, 23, 7)
    im.palette(0, 120, 160, 24, 0)
    im.rect(0, 120, 160, 24, 0)
    im.rect(0, 124, 160, 1, 2)
    # Center the D-pad cross below its receptor, alongside the B and A labels.
    im.palette(32, 112, 16, 16, 5)
    im.rect(38, 113, 3, 7, 3)
    im.rect(35, 115, 9, 3, 3)
    im.rect(38, 119, 3, 1, 2)
    im.dot(35, 117, 2)
    im.dot(43, 117, 2)
    return im


def results():
    im = Picture()
    lightwash(im, 65)
    panel(im, 8, 8, 144, 34, 3)
    panel(im, 8, 48, 144, 57)
    panel(im, 8, 108, 144, 14, 7)
    panel(im, 8, 128, 144, 15, 3)
    return im


def c_array(name, values, ctype="uint8_t"):
    lines = [", ".join(f"0x{x:02x}" for x in values[i:i + 16]) for i in range(0, len(values), 16)]
    return f"static const {ctype} {name}[] = {{\n    " + ",\n    ".join(lines) + "\n};"


def header(base):
    lines = [f"#define STAGE_TILE_START {base}u"]
    colors = []
    for palette in PALETTES:
        for rgb in palette:
            red, green, blue = bytes.fromhex(rgb)
            colors.append(f"RGB8({red}, {green}, {blue})")
    lines.append("static const palette_color_t stage_palettes[] = {\n    " +
                 ",\n    ".join(", ".join(colors[i:i + 4]) for i in range(0, len(colors), 4)) + "\n};")
    lines.append(c_array("note_depth", [44 + round(65 * (frame / 52) ** 1.65) for frame in range(53)]))
    packed = bytearray()
    for name, picture in (("title", title()), ("picker", picker()),
                          ("track", track()), ("results", results())):
        tiles, variants, numbers, attributes = [], {}, [], []
        for y in range(0, HEIGHT, 8):
            for x in range(0, WIDTH, 8):
                pixels = tuple(bytes(picture.pixels[y + i][x:x + 8]) for i in range(8))
                if pixels not in variants:
                    index = base + len(tiles)
                    tiles.append(pixels)
                    mirrored = tuple(row[::-1] for row in pixels)
                    for flip, pattern in ((0, pixels), (0x20, mirrored),
                                          (0x40, pixels[::-1]), (0x60, mirrored[::-1])):
                        variants.setdefault(pattern, (index, flip))
                index, flip = variants[pixels]
                attributes.append(picture.attrs[len(numbers)] | flip)
                numbers.append(index)
        if base + len(tiles) > 256:
            raise ValueError(f"{name} uses {base + len(tiles)} tiles; maximum is 256.")
        lines.extend([f"#define {name.upper()}_STAGE_TILES {len(tiles)}u",
                      f"#define {name.upper()}_STAGE_OFFSET {len(packed)}u"])
        packed.extend(n for pixels in tiles for n in tile(pixels))
        packed.extend(numbers)
        packed.extend(attributes)
    return "\n".join(lines) + "\n", packed
