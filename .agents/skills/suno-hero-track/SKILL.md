---
name: suno-hero-track
description: Generate or find a Suno song through Codex and turn it into a playable track for the Suno Hero Game Boy Color cartridge. Also use for importing a local MP3 or WAV into Suno Hero, tuning its chart, or rebuilding its song library.
---

# Make a Suno Hero track

Work from the Suno Hero checkout containing `relay.py` and `src/game.c`.
Read the README for build dependencies, the current lineup, and the flash
workflow. Preserve the existing lineup and order unless the user requests a
change. The order of arguments to `relay.py mix` is the song picker order.

## Get the source audio and beats

1. For a new Suno song, use the connected Suno plugin and its song-making
   skill. Put the requested title, genre, voice, and lyrical premise into the
   creation request. A clear pulse, short intro, and distinct hook help the
   clip survive the cartridge’s mono conversion. With `audio-create`, put
   style in the description when Suno writes lyrics, or use lyrics and style
   for exact words. Use the default model unless the user requests one.
2. Pass both clip IDs to `audio-wait` together and offer both takes. Use the
   user’s chosen take, or select the clearest hook if they delegated the
   choice. For an existing song, use the supplied Suno song ID or
   `library-search` and verify the matching title. For a supplied local audio
   file, go straight to import.
3. Call `audio-download` for the chosen take. Reuse applicable credit
   approval, and obtain approval before confirming a newly quoted charge.
   Save the MP3 or WAV locally. Leave Suno visibility unchanged unless the
   user asks to publish it.
4. Use `audio-analysis` on the same take for the beat map and sections. Pick
   a strong, readable 2–30 second excerpt, usually a hook. Write a JSON array of
   `beats[].time_s` values from the full recording, in seconds. The importer
   subtracts the trim offset. Use local onset detection by omitting
   `--beats` if the timing map is unavailable or unreliable.

## Chart, build, and verify

```sh
python3 relay.py import "/path/to/song.mp3" builds/three-lane-new-song \
  --title "New Song" --start 12 --seconds 30 --beats "/path/to/beats.json"
```

Use a fresh bundle directory. Audition `sampled.wav` for clarity and check
the chart against the excerpt. Keep notes in ascending order at least 14
frames apart. The auto-chart spaces them at least 17 frames apart. Use
`layout: dpad-b-a` with three lanes. Lane 0 needs a direction
(`up`, `down`, `left`, or `right`), lane 1 is B, and lane 2 is A.
Thin out busy passages or simplify direction changes if the hook feels cramped
on the handheld controls.

Build with `python3 relay.py build <song-bundle>` for a one-song test, or
`python3 relay.py mix <new-library> <bundle-1> <bundle-2> ...` for a
multi-song cartridge. Test the exact final ROM in the Chromatic launcher or a
local emulator. Check that the picker shows the expected lineup, the selected
song and its audio match, directional/B/A hits score, and pause, resume, and
return to the picker work. Report the ROM path, size and SHA-256 from
`rom.json`, and state which checks ran.

For a requested GitHub upload, confirm the intended repo and lineup and review
the staged files. A public ROM and its `sampled.pcm` files contain the converted
excerpts. Keep source audio, sample preview WAVs, private Suno URLs, and
download links out of the commit. For a requested physical write, follow the
Chromatic deployment skill and check the exact ROM and selected device.
