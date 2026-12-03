#!/usr/bin/env python3
"""Import, chart, build, and preview a sampled music cartridge."""
import argparse
from array import array
import hashlib
from html import escape
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import wave

from src.tiles import header as tile_header
from src.stage import header as stage_header

ROOT = Path(__file__).resolve().parent
TOOLCHAIN = Path.home() / "Library/Application Support/modretro-chromatic/toolchain/.local"
RATE = 8192
FPS = 4194304 / 70224
BLOCK = 32
BANK = 16384
STAGE_BANK = 2
FIRST_AUDIO_BANK = 3
MAX_ROM_BANKS = 256
ROM_NAME = "Suno-Hero.gbc"
LEGACY_ROM_NAME = "Signal-Relay.gbc"
MIN_GAP = 17
MIN_EDITED_GAP = 14
MAX_SECONDS = 30
THREE_LANES = "dpad-b-a"
DIRECTIONS = ("up", "down", "left", "right")


def three_lane_notes(notes):
    """Keep beat times and move a few beats in each phrase to the D-pad."""
    arranged = []
    direction = 0
    for i, note in enumerate(notes):
        entry = {"frame": note["frame"], "lane": note["lane"] + 1}
        if i % 8 in (1, 3, 6):
            entry.update(lane=0, direction=DIRECTIONS[direction % len(DIRECTIONS)])
            direction += 1
        arranged.append(entry)
    return arranged


def run(command, **kwargs):
    try:
        return subprocess.run(command, check=True, **kwargs)
    except FileNotFoundError as exc:
        raise ValueError(f"Executable missing: {command[0]}") from exc


def decode(path, start, seconds):
    if not (math.isfinite(start) and start >= 0 and 2 <= seconds <= MAX_SECONDS):
        raise ValueError("Use a finite start of 0 or later and a duration from 2 to 30 seconds.")
    with tempfile.TemporaryDirectory() as temp:
        converted = Path(temp) / "resampled.wav"
        run(["afconvert", "-f", "WAVE", "-d", f"LEI16@{RATE}", str(path), str(converted)])
        with wave.open(str(converted), "rb") as audio:
            first_sample = round(start * RATE)
            if first_sample >= audio.getnframes():
                raise ValueError("The clip start is past the end of the file.")
            audio.setpos(first_sample)
            raw = audio.readframes(round(seconds * RATE))
            channels = audio.getnchannels()
    samples = array("h", raw)
    if sys.byteorder != "little":
        samples.byteswap()
    if channels > 1:
        samples = array("h", (round(sum(samples[i:i + channels]) / channels)
                              for i in range(0, len(samples), channels)))
    samples = samples[:len(samples) // BLOCK * BLOCK]
    if len(samples) < 2 * RATE:
        raise ValueError("Selected clip has less than two seconds of audio.")
    # Remove DC and deep bass that consume headroom on the handheld speaker.
    baseline = 0.0
    for i, sample in enumerate(samples):
        baseline += .035 * (sample - baseline)
        samples[i] = max(-32768, min(32767, round(sample - baseline)))
    return samples


def pack_pcm(samples):
    peak = sorted(abs(x) for x in samples)[int(len(samples) * .99)]
    if peak < 100:
        raise ValueError("The selected clip is silent or too quiet.")
    gain = 6.7 / peak
    quantized = bytearray(len(samples))
    error = 0
    for i, sample in enumerate(samples):
        # Short fades soften the trimmed edge; error feedback reduces quantization hiss.
        fade = min(1.0, i / (RATE * .025), (len(samples) - 1 - i) / (RATE * .08))
        value = sample * gain * fade + 8 + error * .35
        nibble = max(0, min(15, round(value)))
        quantized[i] = nibble
        error = value - nibble if 0 < nibble < 15 else 0
    return bytes(a << 4 | b for a, b in zip(quantized[::2], quantized[1::2]))


def transients(samples):
    """Log-energy changes in a bass, middle and high band, in 10 ms windows."""
    hop = round(RATE * .01)
    bass = low = 0.0
    previous = (0.0, 0.0, 0.0)
    flux = []
    for i in range(0, len(samples) - hop + 1, hop):
        sums = [0.0, 0.0, 0.0]
        for sample in samples[i:i + hop]:
            bass += .075 * (sample - bass)
            low += .48 * (sample - low)
            sums[0] += bass * bass
            sums[1] += (low - bass) ** 2
            sums[2] += (sample - low) ** 2
        energy = tuple(math.log1p(math.sqrt(total / hop) / 25) for total in sums)
        changes = [max(0, a - b) for a, b in zip(energy, previous)]
        flux.append(changes[0] * 1.12 + changes[1] * .75 + changes[2] * .70)
        previous = energy
    return hop, flux


def make_notes(samples, start, beats):
    hop, flux = transients(samples)
    duration = len(samples) / RATE
    if beats is None:
        # Rank local attacks by their strength above the nearby noise floor.
        ranked = []
        for i in range(2, len(flux) - 2):
            flux_here = flux[i]
            neighborhood = flux[max(0, i - 12):i + 13]
            baseline = sum(neighborhood) / len(neighborhood)
            if flux_here >= max(flux[i - 2:i + 3]) and flux_here > max(.24, baseline * 1.65):
                ranked.append((flux_here - baseline, i))
        ranked.sort(reverse=True)
        candidates = [(i * hop / RATE) for _, i in ranked]
    else:
        raw = json.loads(beats.read_text())
        if not isinstance(raw, list) or any(type(t) not in (int, float) or not math.isfinite(t) for t in raw):
            raise ValueError("Beats must be a JSON array of finite source timestamps in seconds.")
        candidates = [t - start for t in sorted(raw)]

    frames = []
    for seconds in candidates:
        if not .12 <= seconds <= duration - .16:
            continue
        frame = round(seconds * FPS)
        if all(abs(frame - other) >= MIN_GAP for other in frames):
            frames.append(frame)
    if not frames:
        raise ValueError("No usable notes detected. Try a stronger section or pass --beats.")
    notes = []
    lanes = (0, 0, 1, 1, 0, 1, 0, 1, 0, 0, 1, 0, 1, 1, 0, 1)
    for i, frame in enumerate(sorted(frames)):
        notes.append({"frame": frame, "lane": lanes[i % len(lanes)]})
    return three_lane_notes(notes)


def write_sample_preview(path, pcm):
    mix = array("h", ((value - 8) * 4096 for byte in pcm for value in (byte >> 4, byte & 15)))
    if sys.byteorder != "little":
        mix.byteswap()
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, RATE, 0, "NONE", ""))
        out.writeframes(mix.tobytes())


def import_song(args):
    source = args.audio.resolve()
    samples = decode(source, args.start, args.seconds)
    pcm = pack_pcm(samples)
    notes = make_notes(samples, args.start, args.beats)
    song = {
        "title": args.title or source.stem,
        "source": source.name,
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "source_start_seconds": args.start,
        "sample_rate": RATE,
        "sample_count": len(samples),
        "seconds": len(samples) / RATE,
        "fps": FPS,
        "lanes": 3,
        "layout": THREE_LANES,
        "chart_method": "supplied beat times" if args.beats else "local onset detection",
        "notes": notes,
    }
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "chart.json").write_text(json.dumps(song, indent=2) + "\n")
    (args.output / "sampled.pcm").write_bytes(pcm)
    write_sample_preview(args.output / "sampled.wav", pcm)
    print(f"Charted {len(notes)} notes across {song['seconds']:.2f}s in {args.output}.")


def read_bundle(bundle):
    song = json.loads((bundle / "chart.json").read_text())
    pcm = (bundle / "sampled.pcm").read_bytes()
    samples = len(pcm) * 2
    if samples != song["sample_count"] or song["sample_rate"] != RATE or \
            samples % BLOCK or not 2 * RATE <= samples <= RATE * MAX_SECONDS:
        raise ValueError("PCM length and sample rate must match the imported chart.")
    total_frames = math.ceil(samples * FPS / RATE)
    authored_lanes = song.get("lanes", 3)
    layout = song.get("layout")
    if layout not in (None, THREE_LANES) or (layout == THREE_LANES and authored_lanes != 3):
        raise ValueError("The D-pad / B / A layout requires three lanes.")
    if authored_lanes not in (2, 3):
        raise ValueError("The chart must define two lanes or use the original three-lane format.")
    previous = -MIN_EDITED_GAP
    for index, note in enumerate(song["notes"]):
        frame, lane = note["frame"], note["lane"]
        if type(frame) is not int or frame < previous + MIN_EDITED_GAP or not 0 <= frame < total_frames:
            raise ValueError(f"Invalid note frame {frame!r}. Leave at least {MIN_EDITED_GAP} frames between notes.")
        if type(lane) is not int or not 0 <= lane < authored_lanes:
            raise ValueError(f"Invalid lane {lane!r} for a {authored_lanes}-lane chart.")
        if layout == THREE_LANES:
            if lane == 0 and note.get("direction") not in DIRECTIONS:
                raise ValueError(f"D-pad note at frame {frame} requires up, down, left or right.")
            if lane != 0 and "direction" in note:
                raise ValueError(f"Only D-pad notes take a direction, at frame {frame}.")
        elif authored_lanes == 3:
            note["lane"] = (index & 1) if lane == 1 else lane >> 1
        previous = frame
    if not song["notes"]:
        raise ValueError("Add at least one note to chart.json.")
    if layout is None:
        song["notes"] = three_lane_notes(song["notes"])
        song["lanes"] = 3
        song["layout"] = THREE_LANES
    return song, pcm, total_frames


def menu_audio(pcm):
    excerpt = pcm[:BANK]
    fade_samples = RATE // 8
    sample_count = len(excerpt) * 2

    def fade(value, index):
        scale = min(1, index / fade_samples, (sample_count - 1 - index) / fade_samples)
        return round(8 + (value - 8) * scale)

    return bytes(fade(byte >> 4, i * 2) << 4 | fade(byte & 15, i * 2 + 1)
                 for i, byte in enumerate(excerpt))


def pack_songs(sources):
    bank = FIRST_AUDIO_BANK
    charts = bytearray()
    segments, entries, catalog = [], [], []
    for source in sources:
        song, pcm, frames = read_bundle(source)
        title = song.get("display_title", song["title"])
        title = re.sub("[^A-Z0-9 /()?-]", " ", title.upper()).strip()[:17] or "CUSTOM TRACK"
        notes = song["notes"]
        chart_offset = len(charts)
        charts.extend(struct.pack(f"<{len(notes)}H", *(note["frame"] for note in notes)))
        charts.extend(DIRECTIONS.index(note["direction"]) if note["lane"] == 0 else note["lane"] + 3
                      for note in notes)
        audio_bank = bank
        segments.append((bank * BANK, pcm))
        bank += math.ceil(len(pcm) / BANK)
        menu_bank = bank
        menu = menu_audio(pcm)
        segments.append((bank * BANK, menu))
        bank += 1
        entries.append(f'    {{"{title}", {chart_offset}u, {len(notes)}u, {frames}u, '
                       f'{len(pcm) * 2 // BLOCK}u, {len(menu) * 2 // BLOCK}u, {audio_bank}u, {menu_bank}u}}')
        catalog.append({"title": song["title"], "display_title": title, "notes": len(notes),
                        "seconds": len(pcm) * 2 / RATE, "audio_bank": audio_bank, "menu_bank": menu_bank})

    if len(charts) > BANK or bank > MAX_ROM_BANKS:
        raise ValueError("The charts or audio exceed the 4 MiB cartridge layout. Use fewer or shorter tracks.")
    rom_banks = max(16, 1 << (bank - 1).bit_length())
    segments.insert(0, (BANK, charts))
    descriptors = ",\n".join(entries)
    title_track = next((index for index, track in enumerate(catalog)
                        if track["title"].casefold() == "turn the suno up"), 0)
    header = f"""#define SONG_COUNT {len(entries)}u
#define TITLE_TRACK {title_track}u
#define MAX_SONG_NOTES {max(track["notes"] for track in catalog)}u
#define CHART_BANK 1u
#define ART_BANK {STAGE_BANK}u
typedef struct {{
    const char *title;
    uint16_t chart_offset, notes, frames, audio_blocks, menu_blocks;
    uint8_t audio_bank, menu_bank;
}} Track;
static const Track tracks[] = {{
{descriptors}
}};
"""
    return rom_banks, header, segments, catalog


def build_cartridge(output, sources, gbdk):
    rom_banks, header, segments, catalog = pack_songs(sources)
    compiler = gbdk.expanduser().resolve() / "bin/lcc"
    with tempfile.TemporaryDirectory(dir=output) as temp:
        work = Path(temp)
        art = tile_header()
        (work / "assets.h").write_text(art)
        stage_start = int(re.search(r"^#define TILE_COUNT (\d+)", art, re.MULTILINE)[1])
        art_header, stage_bytes = stage_header(stage_start)
        if len(stage_bytes) > BANK:
            raise ValueError("The stage artwork exceeds its ROM bank.")
        segments.append((STAGE_BANK * BANK, stage_bytes))
        (work / "stage.h").write_text(art_header)
        (work / "song.h").write_text(header)
        run([str(compiler), "-Wm-yC", "-Wm-ynSUNOHERO", f"-Wl-yo{rom_banks}",
             "-Wl-yt0x19", "-Wl-ya0", "-Wl-m", "-Wl-j", "-I" + str(work),
             "-o", ROM_NAME, str(ROOT / "src/game.c")], cwd=work)
        rom = bytearray((work / ROM_NAME).read_bytes())
        if len(rom) != BANK * rom_banks or rom[0x143] != 0xC0 or rom[0x147] != 0x19:
            raise ValueError("GBDK did not produce the expected CGB-only MBC5 cartridge.")
        if any(value not in (0, 255) for value in rom[BANK:]):
            raise ValueError("Linked code overlaps the reserved chart or audio banks.")
        for offset, data in segments:
            rom[offset:offset + len(data)] = data
        checksum = (sum(rom[:0x14E]) + sum(rom[0x150:])) & 0xFFFF
        rom[0x14E:0x150] = checksum.to_bytes(2, "big")
        (work / ROM_NAME).write_bytes(rom)
        (work / ROM_NAME).replace(output / ROM_NAME)
        for extension in (".map", ".noi"):
            path = work / Path(ROM_NAME).with_suffix(extension)
            if path.exists():
                path.replace(output / path.name)
    build_info = {"file": ROM_NAME, "bytes": len(rom), "sha256": hashlib.sha256(rom).hexdigest(),
                  "mapper": "MBC5", "song_picker": "record-crate",
                  "notes": sum(track["notes"] for track in catalog),
                  "seconds": sum(track["seconds"] for track in catalog), "tracks": catalog}
    (output / "rom.json").write_text(json.dumps(build_info, indent=2) + "\n")
    return build_info


def build(args):
    bundle = args.bundle.resolve()
    info = build_cartridge(bundle, [bundle], args.gbdk)
    print(f"Built {bundle / ROM_NAME}\nSHA-256 {info['sha256']}")


def mix(args):
    output = args.output.resolve()
    sources = [source.resolve() for source in args.bundles]
    if len(sources) < 2 or len(set(sources)) != len(sources):
        raise ValueError("Choose at least two different song bundles.")
    if output.exists():
        raise ValueError("Choose a new directory for the song library.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "collection"
        stage.mkdir()
        info = build_cartridge(stage, sources, args.gbdk)
        (stage / "chart.json").write_text(json.dumps({
            "title": "Song Library", "tracks": info["tracks"],
        }, indent=2) + "\n")
        stage.rename(output)
    print(f"Built {output / ROM_NAME} with {len(sources)} songs ({info['bytes'] // 1024} KiB)"
          f"\nSHA-256 {info['sha256']}")


def preview(args):
    bundle = args.bundle.resolve()
    manifest = json.loads((bundle / "rom.json").read_text())
    rom_name = manifest["file"]
    if rom_name not in (ROM_NAME, LEGACY_ROM_NAME):
        raise ValueError("Unknown ROM filename in the bundle manifest.")
    rom = bundle / rom_name
    if not rom.is_file():
        raise ValueError("Build this song bundle before exporting its emulator preview.")
    app_data = args.gb_studio.expanduser().resolve() / "appData"
    template = app_data / "webTemplates/binjgb"
    wasm = app_data / "wasm/binjgb"
    target = bundle / "preview"
    # Prepare the full web bundle before publishing any of its files.
    with tempfile.TemporaryDirectory(dir=bundle) as temp:
        stage = Path(temp) / "preview"
        shutil.copytree(template, stage)
        for filename in ("binjgb.js", "binjgb.wasm"):
            shutil.copyfile(wasm / filename, stage / "js" / filename)
        (stage / "rom").mkdir()
        shutil.copyfile(rom, stage / "rom/game.gb")
        html = (stage / "index.html").read_text()
        game_name = "Suno Hero" if rom_name == ROM_NAME else "Signal Relay"
        html = html.replace("___PROJECT_NAME___", game_name)
        html = html.replace("___AUTHOR___", "Daniel Prevoznik")
        html = html.replace("___COLORS_HEAD___", "").replace("___PROJECT_HEAD___", "")
        html = html.replace("</head>", '<link rel="stylesheet" href="css/relay.css"></head>')
        title = json.loads((bundle / "chart.json").read_text())["title"]
        keys = ""
        if len(manifest.get("tracks", ())) > 1:
            keys = ('<kbd>←</kbd> <kbd>→</kbd> Browse records '
                    if manifest.get("song_picker") == "record-crate" else
                    '<kbd>↑</kbd> <kbd>↓</kbd> Pick song ')
        html = html.replace("<body>", f'<body><header><h1>{escape(title)}</h1><p>{keys}'
                            '<kbd>Enter</kbd> Start/Pause <kbd>Arrows</kbd> D-pad '
                            '<kbd>X</kbd> B <kbd>Z</kbd> A</p></header>')
        (stage / "index.html").write_text(html)
        shutil.copyfile(ROOT / "src/relay.css", stage / "css/relay.css")
        shutil.copyfile(wasm / "README.md", stage / "BINJGB-NOTICE.md")
        (stage / "gbstudio.json").write_text(json.dumps({
            "rom": "rom/game.gb", "colorCorrection": "none", "customControls": {"select": ["p"]},
        }) + "\n")
        shutil.copytree(stage, target, dirs_exist_ok=True)
    print(f"Browser preview: {target}\nServe with: python3 -m http.server 8765 --bind 127.0.0.1 --directory \"{target}\"")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    importer = commands.add_parser("import", help="decode MP3/WAV and generate an editable chart")
    importer.add_argument("audio", type=Path)
    importer.add_argument("output", type=Path, help="new song bundle directory")
    importer.add_argument("--title")
    importer.add_argument("--start", type=float, default=0)
    importer.add_argument("--seconds", type=float, default=30)
    importer.add_argument("--beats", type=Path, help="JSON array of untrimmed source beat times in seconds")
    importer.set_defaults(action=import_song)
    builder = commands.add_parser("build", help="compile and package the bundle as a .gbc")
    builder.add_argument("bundle", type=Path)
    builder.add_argument("--gbdk", type=Path, default=TOOLCHAIN / "gbdk")
    builder.set_defaults(action=build)
    collection = commands.add_parser("mix", help="pack multiple song bundles into one cartridge")
    collection.add_argument("output", type=Path, help="new song-library directory")
    collection.add_argument("bundles", type=Path, nargs="+", help="song bundles in menu order")
    collection.add_argument("--gbdk", type=Path, default=TOOLCHAIN / "gbdk")
    collection.set_defaults(action=mix)
    player = commands.add_parser("preview", help="export a Binjgb player for the exact ROM")
    player.add_argument("bundle", type=Path)
    player.add_argument("--gb-studio", type=Path, default=TOOLCHAIN / "vendor/gb-studio")
    player.set_defaults(action=preview)
    args = parser.parse_args()
    try:
        args.action(args)
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Suno Hero: {error}\n")


if __name__ == "__main__":
    main()
