# Suno Hero

Suno Hero is an original three-lane rhythm game that turns songs you make in
Suno into playable tracks for the ModRetro Chromatic. Pick a song, tap along
with the beat, and try to beat your score. The demo fits four 30-second song
clips on one 1 MiB Game Boy Color cartridge (MBC5, no save RAM).

[![Animated Suno Hero gameplay replay](docs/media/gameplay-replay.gif)](docs/media/gameplay-replay.mp4)

[Watch with sound (MP4)](docs/media/gameplay-replay.mp4)

[Download the four-song ROM](builds/suno-hero-cartridge/Suno-Hero.gbc) for a Game
Boy Color emulator. To use the launcher, flash a cartridge, or build a custom
mix, clone the repo and run the commands below from its root.

```sh
git clone https://github.com/dprevoznik/suno-hero-cartridge.git
cd suno-hero-cartridge
```

## How to play

1. what’s the reason(ing)?
2. Context Window Shopping
3. Branch Manager
4. Turn the Suno Up

The title screen loops “Turn the Suno Up.” Press **Start** to open the record
crate. Press **Left/Right** to browse one record at a time and hear its preview.
Press **A** or **Start** to play, or **B** to return to the title.

The lanes run **D-pad, B, A** from left to right.
Use the direction shown on the lavender arrow, **B** for the pink center lane,
and **A** for the orange right lane. Perfect hits earn 100 points
within four frames of the beat. Good hits earn 60 within six frames.
Every eight consecutive hits earns 150 extra points.

Press **Start** during play to freeze the music and notes and open the pause
overlay. Use **Up/Down** to highlight **Resume**, **Songs**, or **Title**,
then press **A** or **Start** to confirm.

![Pause menu during Branch Manager](builds/suno-hero-cartridge/verification/pause-songs.png)

A miss resets the combo. The song plays through to the end. Results award stars
for hitting at least 50%, 75%, or 90% of the chart and show the song’s best
score while the game stays open. Press **Start** to replay or **B/Select** to
return to the song picker.

## Play the cartridge in a browser

For the ModRetro handheld launcher, run the following with Node.js 22.16 or
later and the ModRetro Chromatic plugin installed.

```sh
node launch-chromatic.mjs
```

Open the private URL it prints in Codex’s built-in browser. It opens
`builds/suno-hero-cartridge` by default. Pass a different bundle directory to
open another collection or a single-song cartridge.

### Basic emulator preview

Generate the browser export and serve it locally from the game folder on the Mac.

```sh
python3 relay.py preview builds/suno-hero-cartridge
python3 -m http.server 8765 --bind 127.0.0.1 --directory builds/suno-hero-cartridge/preview
```

Open [Suno Hero on localhost](http://127.0.0.1:8765/) in Codex’s built-in browser.
Click the game to enable audio. Press **Enter** to open the record crate,
then **←/→** to browse and **Z** to play. During play, use the **arrow keys**
for D-pad notes, **X** for **B**, and **Z** for **A**. Press **Enter** to pause,
then **↑/↓** to choose a menu item and **Z** or **Enter** to confirm.
The built ROM runs in the Binjgb emulator distributed with GB Studio.
Browser audio buffering can affect perceived timing.

## Flash the cartridge

Clone or download this repository so you have the ROM, its build manifest,
and the install helper. Use a supported writable ModRetro cartridge with at
least 1 MiB of capacity for the demo. Insert it into the Chromatic and connect
the handheld by USB. On macOS, install the ModRetro Chromatic plugin and use
Node.js 22.16 or later and Python 3. If the vendor reports that Developer Mode
is required, activate it in the official ModRetro Updater.
[ModRetro Updater](https://support.modretro.com/en_us/articles/chromatic-firmware-updater-ryhoYnzCx)

```sh
python3 chromatic.py devices
python3 chromatic.py inspect builds/suno-hero-cartridge
python3 chromatic.py install builds/suno-hero-cartridge
```

The helper checks the ROM against its build manifest and asks you to select
the connected handheld. Verify the device and ROM, then type `ERASE` to
start the write. Flashing erases the cartridge’s existing game data, may
erase saves, and makes no backup.

If the write is interrupted, check the original operation with
`python3 chromatic.py status ID` (operation ID) or
`python3 chromatic.py status ID --request` (request ID) before trying again.
After a verified write, boot the cartridge and check the song picker, speaker
playback, timing, and pause controls on the handheld.

## Make a new song with Suno in Codex

1. Open this checkout in Codex and connect the Suno plugin. Start with the
   prompt below. If the skill is absent from the picker, ask Codex to read the
   [bundled SKILL.md](.agents/skills/suno-hero-track/SKILL.md) directly.

   > $suno-hero-track Find my Suno song “My Song,” pick a clear 30-second hook,
   > chart it, and add it to a new local mix with the demo songs. Ask me before
   > spending a download credit.

   For a new song, replace “Find my Suno song” with the title, genre, voice,
   and subject you want Suno to generate. For a local file, give Codex the
   MP3 or WAV path and ask it to import and chart the excerpt.
2. Suno generates two takes per creation. Audition both and pick one. Codex
   uses the Suno MCP tools `audio-create` and `audio-wait` for generation,
   or `library-search` to find an existing track. Creation uses Suno credits.
3. Ask Codex to download the chosen take as MP3 or WAV with `audio-download`.
   Suno may require a download credit. Optionally ask for `audio-analysis`
   to get the beat timings and find a strong section to chart.

## Put a new song on the cartridge

The import command runs on macOS with Python 3 and the built-in `afconvert`
utility. Building the ROM also requires GBDK. The scripts look for GBDK and
GB Studio in the ModRetro plugin's installed toolchain. For a separate GBDK
install, pass `--gbdk /path/to/gbdk` to `build` or `mix`. For a separate
GB Studio toolchain, use `relay.py preview --help` for the export override.

1. Import a 2–30 second excerpt from a downloaded MP3 or WAV. Give each song
   its own new bundle folder. The importer also works with local audio files.

   ```sh
   python3 relay.py import "/path/to/My New Song.mp3" builds/my-new-song \
     --title "My New Song" --start 12 --seconds 30
   ```

   The importer uses macOS `afconvert` and local onset detection. It produces
   `chart.json`, packed `sampled.pcm`, and a listenable `sampled.wav` of the
   quantized sample data. To use Suno timing, pass `--beats /path/to/beats.json`
   with an array of source timestamps in seconds, for example
   `[0.37, 0.86, 1.34]`. For a Suno analysis response, take each
   `beats[].time_s`; the importer subtracts the trim start.
2. Edit the `notes` array in `chart.json` to tune the chart. New bundles
   declare `"lanes": 3` and `"layout": "dpad-b-a"`. Lane `0` takes a
   `"direction"` of `"up"`, `"down"`, `"left"`, or `"right"`. Lanes
   `1` and `2` are **B** and **A**, respectively.
   Frames are measured from the beginning of the clip at about 59.73 fps.
   Keep notes in ascending order and at least 14 frames apart. The importer
   keeps at least 17 frames between automatically charted notes. The builder
   adapts older bundles to the three-lane layout while keeping their beat times.
3. Add the song to a collection. List the existing song bundles and the new
   bundle in the order you want them to appear. Use a new output directory.

   ```sh
   python3 relay.py mix builds/my-song-library \
     builds/three-lane-whats-the-reasoning builds/three-lane-context-window-shopping \
     builds/three-lane-branch-manager \
     builds/three-lane-turn-the-suno-up builds/my-new-song
   node launch-chromatic.mjs builds/my-song-library
   ```

   `python3 relay.py build builds/my-new-song` also exports that song as a
   single-track cartridge. The mix creates one `Suno-Hero.gbc` for the whole
   collection. When you add songs, rebuild the mix and use the new ROM for
   your next cartridge install.

The scrolling engine and audio code live in `src/game.c`, with original
tile artwork in `src/stage.py` and `src/tiles.py`. The standalone GBDK
project streams sampled audio directly from banked cartridge ROM.

For a public build, review the song list and staged files first. The ROM and
`sampled.pcm` files contain playable excerpts. Keep original MP3s, preview
WAVs, private Suno links, and local preview or save files out of the commit.

## Rebuild the four-song cartridge

```sh
python3 relay.py mix builds/reproduction \
  builds/three-lane-whats-the-reasoning builds/three-lane-context-window-shopping \
  builds/three-lane-branch-manager \
  builds/three-lane-turn-the-suno-up
cmp builds/reproduction/Suno-Hero.gbc builds/suno-hero-cartridge/Suno-Hero.gbc
```

The rebuild uses the bundled charts and **8,192 Hz, 4-bit mono PCM** excerpts.
The Game Boy wave channel plays the samples while the game handles scrolling
and input. The [emulator report](builds/suno-hero-cartridge/verification/report.json)
covers the title music, the record crate, all four songs, and the pause overlay.
