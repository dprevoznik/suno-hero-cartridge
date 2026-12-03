"""Original 8px tile art, encoded as Game Boy 2bpp."""
GLYPHS = """
0e 11 11 1f 11 11 11
1e 11 11 1e 11 11 1e
0f 10 10 10 10 10 0f
1e 11 11 11 11 11 1e
1f 10 10 1e 10 10 1f
1f 10 10 1e 10 10 10
0f 10 10 17 11 11 0f
11 11 11 1f 11 11 11
0e 04 04 04 04 04 0e
07 02 02 02 12 12 0c
11 12 14 18 14 12 11
10 10 10 10 10 10 1f
11 1b 15 15 11 11 11
11 19 15 13 11 11 11
0e 11 11 11 11 11 0e
1e 11 11 1e 10 10 10
0e 11 11 11 15 12 0d
1e 11 11 1e 14 12 11
0f 10 10 0e 01 01 1e
1f 04 04 04 04 04 04
11 11 11 11 11 11 0e
11 11 11 11 11 0a 04
11 11 11 15 15 1b 11
11 11 0a 04 0a 11 11
11 11 0a 04 04 04 04
1f 01 02 04 08 10 1f
0e 11 13 15 19 11 0e
04 0c 04 04 04 04 0e
0e 11 01 02 04 08 1f
1e 01 01 0e 01 01 1e
02 06 0a 12 1f 02 02
1f 10 10 1e 01 01 1e
0e 10 10 1e 11 11 0e
1f 01 02 04 08 08 08
0e 11 11 0e 11 11 0e
0e 11 11 0f 01 01 0e
01 01 02 04 08 10 10
00 00 00 1f 00 00 00
02 04 08 08 08 04 02
08 04 02 02 02 04 08
0e 11 01 02 04 00 04
""".strip().splitlines()


def tile(rows):
    return [sum((int(p) >> plane & 1) << (7 - x) for x, p in enumerate(row))
            for row in rows for plane in (0, 1)]


def header():
    tiles = [tile(["00000000"] * 8)]
    for glyph in GLYPHS:
        rows = [f"{int(bits, 16):05b}".replace("1", "3") for bits in glyph.split()]
        tiles.append(tile(["00000000"] + ["0" + row + "00" for row in rows]))
    up = ["00033000", "00333300", "03333330", "00033000",
          "00033000", "00033000", "00022000", "00000000"]
    right = list(zip(*reversed(up)))
    left = list(reversed(list(zip(*up))))
    specials = {
        "TILE_STAR_FULL": ["00030000", "00030000", "03333330", "00333300",
                           "00333000", "03303300", "03000300", "00000000"],
        "TILE_STAR_EMPTY": ["00020000", "00020000", "02222220", "00200200",
                            "00202000", "02202200", "02000200", "00000000"],
        "TILE_METER_EMPTY": ["00000000"] * 3 + ["01111110"] * 3 + ["00000000"] * 2,
        "TILE_METER_FULL": ["00000000"] * 3 + ["02222220", "03333330", "02222220"] + ["00000000"] * 2,
        "TILE_PROGRESS_EMPTY": ["00000000"] * 5 + ["11111111", "00000000", "00000000"],
        "TILE_PROGRESS_FULL": ["00000000"] * 4 + ["22222222", "33333333", "22222222", "00000000"],
        "TILE_NOTE_FAR": ["00000000", "00000000", "00033000", "00233200",
                          "00222200", "00011000", "00000000", "00000000"],
        "TILE_NOTE_MID": ["00000000", "00133100", "01233210", "12333321",
                          "12222221", "01122110", "00011000", "00000000"],
        "TILE_NOTE_NEAR": ["00000011", "00011333", "01333333", "12332222",
                           "12222222", "11122222", "01111111", "00000111"],
        "TILE_SPARK": ["00033000", "00033000", "00333200", "33333322",
                       "33333322", "00233200", "00022000", "00022000"],
        "TILE_ARROW_UP": up,
        "TILE_ARROW_DOWN": [row[::-1] for row in reversed(up)],
        "TILE_ARROW_LEFT": left,
        "TILE_ARROW_RIGHT": right,
        "TILE_LED": ["00000000", "00000000", "00000000", "00023000",
                     "00032000", "00000000", "00000000", "00000000"],
        "TILE_PANEL_CORNER": ["00122222", "01221111", "12210000", "22100000",
                              "21000000", "21000000", "21000000", "21000000"],
        "TILE_PANEL_EDGE": ["22222222", "11111111"] + ["00000000"] * 6,
        "TILE_PANEL_SIDE": ["21000000"] * 8,
    }
    for level in range(5):
        specials[f"TILE_EQ_{level}"] = [
            row for segment in range(4)
            for row in ("00000000", ("03300330" if segment == 4 - level else "02200220")
                         if segment >= 4 - level else "01100110")
        ]
    defs = ["#define FONT_A 1", "#define FONT_0 27", "#define FONT_SLASH 37",
            "#define FONT_DASH 38", "#define FONT_OPEN 39", "#define FONT_CLOSE 40",
            "#define FONT_QUESTION 41"]
    for name, rows in specials.items():
        defs.append(f"#define {name} {len(tiles)}")
        tiles.append(tile(rows))
    defs.append(f"#define TILE_COUNT {len(tiles)}")
    data = "\n".join("    " + ", ".join(f"0x{byte:02x}" for byte in entry) + "," for entry in tiles)
    return "\n".join(defs) + f"\nstatic const uint8_t tiles[] = {{\n{data}\n}};\n"
