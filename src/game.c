#include <gb/gb.h>
#include <gb/cgb.h>
#include <stdint.h>
#include <string.h>
#include "assets.h"
#include "stage.h"
#include "song.h"

#define SCREEN_W 20
#define SCREEN_H 18
#define APPROACH 52
#define COUNT_IN 90
#define PERFECT_WINDOW 4
#define GOOD_WINDOW 6
#define STREAK_LENGTH 8
#define FLASH_FRAMES 10
#define NOTE_SPRITES 12
#define TOTAL_SPRITES 21
#define PAUSE_X 4
#define PAUSE_Y 5
#define PAUSE_WIDTH 12
#define PAUSE_HEIGHT 9

enum { AUDIO_PLAY, AUDIO_PREVIEW, AUDIO_TITLE };
enum { SHOW_SONGS, SHOW_TITLE, SHOW_RESULTS, RESUME_PLAY };

static const palette_color_t sprite_colors[] = {
    0, RGB8(64, 43, 125), RGB8(165, 128, 255), RGB8(236, 220, 255),
    0, RGB8(113, 25, 82), RGB8(255, 54, 142), RGB8(255, 218, 233),
    0, RGB8(126, 48, 29), RGB8(255, 126, 40), RGB8(255, 232, 169)
};
static const palette_color_t stage_flash[] = {
    RGB8(195, 159, 255), RGB8(255, 133, 212), RGB8(255, 186, 110)
};
static const uint8_t note_buttons[] = {J_UP, J_DOWN, J_LEFT, J_RIGHT, J_B, J_A};
static const uint8_t receptors[] = {39, 80, 121};
static const uint8_t flash_palettes[] = {5, 4, 6};
static uint8_t map[SCREEN_W * SCREEN_H];
static uint8_t attrs[SCREEN_W * SCREEN_H];
static volatile uint16_t audio_left;
static volatile uint8_t menu_loop;
static uint8_t audio_bank;
static const uint8_t *audio_ptr;
static uint8_t flash[3], meter, progress, feedback_age;
static uint8_t selected_song;
static const Track *track;
static uint16_t song_frames[MAX_SONG_NOTES];
static uint8_t song_buttons[MAX_SONG_NOTES];
static uint16_t session_best[SONG_COUNT];
static uint16_t next_note, score, combo, best, perfect, good, misses;
static uint16_t shown_score, shown_combo;
static const char *feedback, *shown_feedback;

static void audio_seek(uint8_t bank, uint16_t blocks) {
    audio_left = blocks;
    audio_bank = bank;
    audio_ptr = (const uint8_t *)0x4000;
    SWITCH_ROM_MBC5(audio_bank);
}

static void audio_block(void) {
    if (!audio_left) {
        if (menu_loop) {
            audio_seek(menu_loop == AUDIO_PREVIEW ? track->menu_bank : track->audio_bank,
                       menu_loop == AUDIO_PREVIEW ? track->menu_blocks : track->audio_blocks);
        } else {
            NR30_REG = 0;
            TAC_REG = TACF_STOP;
            return;
        }
    }
    NR30_REG = 0;
    /* Keep the copy short and the playback code in fixed bank 0. */
    #define COPY_SAMPLE(n) (*(volatile uint8_t *)(0xff30u + (n)) = audio_ptr[n])
    COPY_SAMPLE(0); COPY_SAMPLE(1); COPY_SAMPLE(2); COPY_SAMPLE(3);
    COPY_SAMPLE(4); COPY_SAMPLE(5); COPY_SAMPLE(6); COPY_SAMPLE(7);
    COPY_SAMPLE(8); COPY_SAMPLE(9); COPY_SAMPLE(10); COPY_SAMPLE(11);
    COPY_SAMPLE(12); COPY_SAMPLE(13); COPY_SAMPLE(14); COPY_SAMPLE(15);
    #undef COPY_SAMPLE
    NR30_REG = 0x80;
    NR34_REG = 0x87;

    audio_ptr += 16;
    if (audio_ptr == (const uint8_t *)0x8000 && audio_left > 1) {
        ++audio_bank;
        SWITCH_ROM_MBC5(audio_bank);
        audio_ptr = (const uint8_t *)0x4000;
    }
    --audio_left;
}

static void audio_stop(void) {
    disable_interrupts();
    TAC_REG = TACF_STOP;
    NR30_REG = 0;
    IF_REG &= (uint8_t)~TIM_IFLAG;
    enable_interrupts();
}

static void audio_start(uint8_t menu) {
    disable_interrupts();
    NR52_REG = 0x80;
    NR50_REG = 0x66;
    NR51_REG = 0x44;
    NR32_REG = 0x20;
    NR33_REG = 0;
    menu_loop = menu;
    audio_seek(menu == AUDIO_PREVIEW ? track->menu_bank : track->audio_bank,
               menu == AUDIO_PREVIEW ? track->menu_blocks : track->audio_blocks);
    /* 32 samples at 8192 Hz. Double-speed TIM: 32768 / 128 = 256 Hz. */
    DIV_REG = 0;
    TIMA_REG = TMA_REG = 128;
    IF_REG &= (uint8_t)~TIM_IFLAG;
    audio_block();
    TAC_REG = TACF_START | TACF_16KHZ;
    enable_interrupts();
}

static void put(uint8_t x, uint8_t y, uint8_t tile, uint8_t pal) {
    uint16_t index = (uint16_t)y * SCREEN_W + x;
    map[index] = tile;
    attrs[index] = pal;
}
static uint8_t glyph(char ch) {
    if (ch >= 'A' && ch <= 'Z') return ch - 'A' + FONT_A;
    if (ch >= '0' && ch <= '9') return ch - '0' + FONT_0;
    if (ch == '/') return FONT_SLASH;
    if (ch == '-') return FONT_DASH;
    if (ch == '(') return FONT_OPEN;
    if (ch == ')') return FONT_CLOSE;
    if (ch == '?') return FONT_QUESTION;
    return 0;
}
static void label(uint8_t x, uint8_t y, const char *text, uint8_t pal) {
    while (*text && x < SCREEN_W) put(x++, y, glyph(*text++), pal);
}
static void centered(uint8_t y, const char *text, uint8_t pal) {
    label((SCREEN_W - strlen(text)) / 2u, y, text, pal);
}
static void number(uint8_t x, uint8_t y, uint16_t value, uint8_t width, uint8_t pal) {
    x += width;
    while (width--) {
        put(--x, y, FONT_0 + value % 10u, pal);
        value /= 10u;
    }
}
static void row(uint8_t y) {
    set_bkg_tiles(0, y, SCREEN_W, 1, map + (uint16_t)y * SCREEN_W);
}
static void stage(uint16_t offset, uint8_t count) {
    DISPLAY_OFF;
    SWITCH_ROM_MBC5(ART_BANK);
    const uint8_t *tileset = (const uint8_t *)0x4000 + offset;
    const uint8_t *layout = tileset + (uint16_t)count * 16u;
    set_bkg_palette(0, 8, stage_palettes);
    for (uint8_t i = 0; i < TOTAL_SPRITES; ++i) move_sprite(i, 0, 0);
    set_bkg_data(STAGE_TILE_START, count, tileset);
    memcpy(map, layout, sizeof(map));
    memcpy(attrs, layout + sizeof(map), sizeof(attrs));
}
static void reveal(void) {
    VBK_REG = VBK_ATTRIBUTES;
    set_bkg_tiles(0, 0, SCREEN_W, SCREEN_H, attrs);
    VBK_REG = VBK_TILES;
    set_bkg_tiles(0, 0, SCREEN_W, SCREEN_H, map);
    DISPLAY_ON;
}

static void title_screen(void) {
    stage(TITLE_STAGE_OFFSET, TITLE_STAGE_TILES);
    for (uint8_t x = 6; x < 14u; ++x) put(x, 12, TILE_EQ_0, 7);
    centered(16, "PRESS START", 3);
    reveal();
}
static uint8_t title_audio_level(void) {
    uint8_t samples[4];
    disable_interrupts();
    if (!audio_left) {
        enable_interrupts();
        return 0;
    }
    /* Read four packed bytes from the next block while its ROM bank is stable. */
    const uint8_t *source = audio_ptr;
    for (uint8_t i = 0; i < 4u; ++i) samples[i] = source[i * 4u];
    enable_interrupts();

    uint8_t amplitude = 0;
    for (uint8_t i = 0; i < 4u; ++i) {
        uint8_t high = samples[i] >> 4u;
        uint8_t low = samples[i] & 15u;
        amplitude += high < 8u ? 8u - high : high - 8u;
        amplitude += low < 8u ? 8u - low : low - 8u;
    }
    uint8_t level = (amplitude + 7u) >> 3u;
    return level > 4u ? 4u : level;
}
static void wait_title(void) {
    static const palette_color_t glow[] = {
        RGB8(255, 155, 102), RGB8(255, 166, 112), RGB8(255, 177, 126),
        RGB8(255, 190, 141), RGB8(255, 205, 160)
    };
    uint8_t levels[4] = {0, 0, 0, 0};
    uint8_t frames = 0;
    uint8_t previous = joypad();
    for (;;) {
        vsync();
        uint8_t held = joypad();
        if (held & ~previous & J_START) return;
        previous = held;
        if (++frames != 6u) continue;
        frames = 0;
        for (uint8_t i = 3; i; --i) levels[i] = levels[i - 1u];
        levels[0] = title_audio_level();
        for (uint8_t i = 0; i < 4u; ++i) {
            set_bkg_tile_xy(9u - i, 12, TILE_EQ_0 + levels[i]);
            set_bkg_tile_xy(10u + i, 12, TILE_EQ_0 + levels[i]);
        }
        set_bkg_palette_entry(7, 3, glow[levels[0]]);
    }
}
static void picker_screen(void) {
    static const palette_color_t record_colors[4][4] = {
        { RGB8(21, 15, 32), RGB8(71, 43, 96), RGB8(167, 118, 244), RGB8(236, 220, 255) },
        { RGB8(17, 23, 33), RGB8(26, 68, 85), RGB8(78, 194, 194), RGB8(214, 255, 240) },
        { RGB8(35, 15, 28), RGB8(103, 37, 65), RGB8(229, 79, 148), RGB8(255, 221, 232) },
        { RGB8(35, 19, 14), RGB8(105, 49, 25), RGB8(246, 134, 66), RGB8(255, 236, 176) }
    };
    stage(PICKER_STAGE_OFFSET, PICKER_STAGE_TILES);
    set_bkg_palette(4, 1, record_colors[selected_song & 3u]);
    label(1, 1, "RECORD CRATE", 7);
    number(14, 1, selected_song + 1u, 2, 7);
    put(16, 1, FONT_SLASH, 7);
    number(17, 1, SONG_COUNT, 2, 7);
#if SONG_COUNT > 1
    put(1, 7, TILE_ARROW_LEFT, 5);
    put(18, 7, TILE_ARROW_RIGHT, 6);
#endif
    number(9, 7, selected_song + 1u, 2, 4);
    centered(14, track->title, 0);
    centered(16, "A PLAY    B TITLE", 3);
    reveal();
}
static void track_screen(void) {
    stage(TRACK_STAGE_OFFSET, TRACK_STAGE_TILES);
    label(1, 0, "SCORE", 0);
    label(14, 0, "COMBO", 3);
    label(7, 0, "STREAK", 7);
    put(10, 14, glyph('B'), 1);
    put(15, 14, glyph('A'), 2);
    for (uint8_t y = 8; y <= 10u; ++y) {
        put(1, y, TILE_EQ_0, 4);
        put(18, y, TILE_EQ_0, 6);
    }
    for (uint8_t x = 7; x < 13; ++x) put(x, 1, TILE_METER_EMPTY, 7);
    for (uint8_t x = 0; x < SCREEN_W; ++x) put(x, 2, TILE_PROGRESS_EMPTY, 0);
    reveal();
}
static void results_screen(void) {
    stage(RESULTS_STAGE_OFFSET, RESULTS_STAGE_TILES);
    centered(1, "SET COMPLETE", 3);
    uint16_t hits = (perfect + good) * 100u;
    const uint8_t thresholds[] = {50, 75, 90};
    for (uint8_t i = 0; i < 3; ++i) {
        put(7u + i * 2u, 3, hits >= track->notes * thresholds[i] ? TILE_STAR_FULL : TILE_STAR_EMPTY, 3);
    }
    label(2, 6, "SCORE", 0);
    number(13, 6, score, 5, 0);
    label(2, 8, "PERFECT", 0);
    number(15, 8, perfect, 3, 0);
    label(2, 9, "GOOD", 0);
    number(15, 9, good, 3, 0);
    label(2, 10, "MISS", 0);
    number(15, 10, misses, 3, 0);
    label(2, 11, "BEST COMBO", 0);
    number(15, 11, best, 3, 0);
    if (score > session_best[selected_song]) {
        session_best[selected_song] = score;
        label(2, 14, "NEW BEST", 7);
    } else {
        label(2, 14, "BEST SCORE", 7);
    }
    number(13, 14, session_best[selected_song], 5, 7);
    centered(16, "START REPLAY", 3);
    centered(17, SONG_COUNT > 1 ? "B / SEL SONGS" : "SEL MENU", 3);
    reveal();
}

static void judgment(const char *message) {
    feedback = message;
    feedback_age = 24;
}
static uint8_t lane_for(uint8_t button) {
    return button < 4 ? 0 : button - 3u;
}
static void judge(uint8_t pressed, int16_t frame) {
    if (frame < 0 || next_note == track->notes) return;
    int16_t delta = frame - (int16_t)song_frames[next_note];
    if (delta > GOOD_WINDOW) {
        ++next_note;
        ++misses;
        combo = 0;
        judgment("MISS");
        if (next_note == track->notes) return;
        delta = frame - (int16_t)song_frames[next_note];
    }
    uint8_t button = song_buttons[next_note];
    if (delta < -GOOD_WINDOW || !(pressed & note_buttons[button])) return;
    ++next_note;
    ++combo;
    if (combo > best) best = combo;
    flash[lane_for(button)] = FLASH_FRAMES;
    if (delta >= -PERFECT_WINDOW && delta <= PERFECT_WINDOW) {
        ++perfect;
        score += 100;
        judgment("PERFECT");
    } else {
        ++good;
        score += 60;
        judgment("GOOD");
    }
    if (combo % STREAK_LENGTH == 0) {
        score += 150;
        judgment("STREAK BONUS");
    }
}

static void sprite_at(uint8_t sprite, uint8_t tile, uint8_t props, uint8_t x, uint8_t y) {
    set_sprite_tile(sprite, tile);
    set_sprite_prop(sprite, props);
    move_sprite(sprite, x + 8u, y + 16u);
}
static void draw_notes(int16_t frame) {
    uint8_t sprite = 0;
    for (uint16_t i = next_note; i < track->notes && sprite < NOTE_SPRITES - 1u; ++i) {
        int16_t remaining = (int16_t)song_frames[i] - frame;
        if (remaining > APPROACH) break;
        uint8_t y = remaining < 0 ? (uint8_t)(109 - remaining) : note_depth[APPROACH - remaining];
        uint8_t button = song_buttons[i];
        uint8_t lane = lane_for(button);
        uint8_t spread = 8u + (y - 44u) * 33u / 65u;
        uint8_t center = lane == 1 ? 80u : lane == 2 ? 80u + spread : 80u - spread;
        if (lane == 0) {
            sprite_at(sprite++, TILE_ARROW_UP + button, 0, center - 4u, y - 4u);
        } else if (y >= 83) {
            sprite_at(sprite++, TILE_NOTE_NEAR, lane, center - 8u, y - 4u);
            sprite_at(sprite++, TILE_NOTE_NEAR, lane | S_FLIPX, center, y - 4u);
        } else {
            sprite_at(sprite++, y >= 61 ? TILE_NOTE_MID : TILE_NOTE_FAR, lane, center - 4u, y - 4u);
        }
    }
    while (sprite < NOTE_SPRITES) move_sprite(sprite++, 0, 0);
}
static void draw_hits(void) {
    uint8_t sprite = NOTE_SPRITES;
    for (uint8_t lane = 0; lane < 3; ++lane) {
        uint8_t age = flash[lane];
        if (age) {
            uint8_t palette = flash_palettes[lane];
            if (age == FLASH_FRAMES) set_bkg_palette_entry(palette, 3, stage_flash[lane]);
            if (age == 1) set_bkg_palette_entry(palette, 3, stage_palettes[palette * 4u + 3u]);
            uint8_t center = receptors[lane];
            uint8_t drift = FLASH_FRAMES - age;
            sprite_at(sprite, TILE_SPARK, lane, center - 4u, 103u - drift * 2u);
            if (age >= 3) {
                sprite_at(sprite + 1u, TILE_NOTE_FAR, lane, center - 9u - drift, 106u - drift);
                sprite_at(sprite + 2u, TILE_NOTE_FAR, lane, center + 1u + drift, 106u - drift);
            } else {
                move_sprite(sprite + 1u, 0, 0);
                move_sprite(sprite + 2u, 0, 0);
            }
            --flash[lane];
        } else {
            for (uint8_t i = 0; i < 3; ++i) move_sprite(sprite + i, 0, 0);
        }
        sprite += 3;
    }
}
static void draw_lights(int16_t frame) {
    static const uint8_t columns[] = {1, 18};
    static const uint8_t idle[] = {1, 2, 3, 2, 1, 0, 1, 2};
    if (frame & 3) return;
    int16_t next = next_note < track->notes ? (int16_t)song_frames[next_note] - frame : APPROACH;
    uint8_t beat = next >= -GOOD_WINDOW && next < 8;
    uint8_t phase = (uint16_t)(frame + COUNT_IN) >> 2;
    for (uint8_t side = 0; side < 2u; ++side) {
        uint8_t level = idle[(phase + side * 3u) & 7u] + beat * 2u;
        if (flash[side ? 2u : 0u] || flash[1]) level += 3u;
        for (uint8_t band = 0; band < 3u; ++band) {
            uint8_t fill = level > 4u ? 4u : level;
            uint8_t y = 10u - band;
            uint16_t index = (uint16_t)y * SCREEN_W + columns[side];
            uint8_t tile = TILE_EQ_0 + fill;
            if (map[index] != tile) {
                map[index] = tile;
                set_bkg_tile_xy(columns[side], y, tile);
            }
            level -= fill;
        }
    }
}
static void draw_hud(int16_t frame) {
    if (score != shown_score || combo != shown_combo) {
        number(1, 1, score, 5, 0);
        number(15, 1, combo, 3, 3);
        uint8_t streak = combo ? ((combo - 1u) % STREAK_LENGTH) + 1u : 0;
        if (streak != meter) {
            uint8_t bars = (streak * 6u + STREAK_LENGTH - 1u) / STREAK_LENGTH;
            for (uint8_t i = 0; i < 6; ++i)
                put(7u + i, 1, i < bars ? TILE_METER_FULL : TILE_METER_EMPTY, 7);
            meter = streak;
        }
        row(1);
        shown_score = score;
        shown_combo = combo;
    }
    if (frame >= 0) {
        uint8_t fill = (uint16_t)frame * SCREEN_W / track->frames;
        if (fill != progress && fill <= SCREEN_W) {
            for (uint8_t x = progress; x < fill; ++x) put(x, 2, TILE_PROGRESS_FULL, 0);
            row(2);
            progress = fill;
        }
    }
    const char *message = NULL;
    if (frame < 0) {
        message = "READY";
    } else if (feedback_age) {
        message = feedback;
        --feedback_age;
    } else if (frame < 20) {
        message = "GO";
    }
    if (message != shown_feedback) {
        for (uint8_t x = 0; x < SCREEN_W; ++x) put(x, 16, 0, 0);
        if (message) centered(16, message, 0);
        row(16);
        shown_feedback = message;
    }
}

static uint8_t wait_menu(uint8_t accepted) {
    uint8_t previous = joypad();
    for (;;) {
        vsync();
        uint8_t held = joypad();
        uint8_t pressed = held & ~previous;
        previous = held;
        if (pressed & accepted) return pressed & accepted;
    }
}
static uint8_t choose_record(void) {
    static const uint8_t spin_x[] = {75, 92, 98, 92, 75, 58, 52, 58};
    static const uint8_t spin_y[] = {36, 43, 59, 75, 82, 75, 59, 43};
    uint8_t previous = joypad();
    uint8_t phase = 0;
    track = &tracks[selected_song];
    picker_screen();
    audio_start(AUDIO_PREVIEW);
    for (;;) {
        vsync();
        uint8_t spin = phase++ >> 3;
        sprite_at(0, TILE_LED, (selected_song & 1u) ? 1u : 2u,
                  spin_x[spin & 7u], spin_y[spin & 7u]);
        uint8_t held = joypad();
        uint8_t pressed = held & ~previous;
        previous = held;
        if (pressed & (J_A | J_START)) return 1;
        if (pressed & (J_B | J_SELECT)) return 0;
#if SONG_COUNT > 1
        if (!(pressed & (J_LEFT | J_RIGHT))) continue;
        if (pressed & J_RIGHT) selected_song = selected_song + 1u == SONG_COUNT ? 0 : selected_song + 1u;
        else selected_song = selected_song ? selected_song - 1u : SONG_COUNT - 1u;
        audio_stop();
        track = &tracks[selected_song];
        picker_screen();
        phase = 0;
        audio_start(AUDIO_PREVIEW);
#endif
    }
}
static void load_chart(void) {
    /* The timer is stopped until the countdown ends. */
    SWITCH_ROM_MBC5(CHART_BANK);
    const uint8_t *chart = (const uint8_t *)0x4000 + track->chart_offset;
    uint16_t frame_bytes = track->notes * sizeof(song_frames[0]);
    memcpy(song_frames, chart, frame_bytes);
    memcpy(song_buttons, chart + frame_bytes, track->notes);
}

static void pause_panel(void) {
    uint8_t panel_tiles[PAUSE_WIDTH], panel_attrs[PAUSE_WIDTH];
    for (uint8_t y = 0; y < PAUSE_HEIGHT; ++y) {
        uint8_t edge = y == 0 || y == PAUSE_HEIGHT - 1u;
        uint8_t flip = y == PAUSE_HEIGHT - 1u ? 0x40u : 0;
        memset(panel_tiles, edge ? TILE_PANEL_EDGE : 0, sizeof(panel_tiles));
        memset(panel_attrs, 3u | flip, sizeof(panel_attrs));
        panel_tiles[0] = panel_tiles[PAUSE_WIDTH - 1u] = edge ? TILE_PANEL_CORNER : TILE_PANEL_SIDE;
        panel_attrs[PAUSE_WIDTH - 1u] |= 0x20u;
        VBK_REG = VBK_ATTRIBUTES;
        set_bkg_tiles(PAUSE_X, PAUSE_Y + y, PAUSE_WIDTH, 1, panel_attrs);
        VBK_REG = VBK_TILES;
        set_bkg_tiles(PAUSE_X, PAUSE_Y + y, PAUSE_WIDTH, 1, panel_tiles);
    }
}
static void pause_option(uint8_t item, uint8_t selected) {
    static const char *const options[] = {"RESUME", "SONGS", "TITLE"};
    uint8_t tiles[8] = {0};
    uint8_t palettes[8];
    memset(palettes, selected ? 7u : 3u, sizeof(palettes));
    if (selected) tiles[0] = TILE_ARROW_RIGHT;
    const char *text = options[item];
    for (uint8_t i = 2; *text; ++i) tiles[i] = glyph(*text++);
    uint8_t y = PAUSE_Y + 2u + 2u * item;
    VBK_REG = VBK_ATTRIBUTES;
    set_bkg_tiles(PAUSE_X + 2u, y, sizeof(palettes), 1, palettes);
    VBK_REG = VBK_TILES;
    set_bkg_tiles(PAUSE_X + 2u, y, sizeof(tiles), 1, tiles);
}
static uint8_t choose_pause_option(void) {
    static const uint8_t destinations[] = {RESUME_PLAY, SHOW_SONGS, SHOW_TITLE};
    uint8_t previous = joypad();
    uint8_t choice = 0;
    for (uint8_t item = 0; item < sizeof(destinations); ++item)
        pause_option(item, item == choice);
    for (;;) {
        vsync();
        uint8_t held = joypad();
        uint8_t pressed = held & ~previous;
        previous = held;
        if (pressed & (J_A | J_START)) return destinations[choice];
        if (!(pressed & (J_UP | J_DOWN))) continue;

        pause_option(choice, 0);
        if (pressed & J_DOWN) choice = choice + 1u == sizeof(destinations) ? 0 : choice + 1u;
        else choice = choice ? choice - 1u : sizeof(destinations) - 1u;
        pause_option(choice, 1);
    }
}
static uint8_t pause_game(void) {
    disable_interrupts();
    uint8_t was_running = TAC_REG & TACF_START;
    uint8_t timer_phase = TIMA_REG;
    TAC_REG = TACF_STOP;
    NR30_REG = 0;
    IF_REG &= (uint8_t)~TIM_IFLAG;
    enable_interrupts();

    HIDE_SPRITES;
    for (uint8_t p = 1; p < 7u; ++p) {
        if (p == 3u) continue;
        for (uint8_t c = 0; c < 4u; ++c) {
            palette_color_t color = stage_palettes[p * 4u + c];
            set_bkg_palette_entry(p, c, (color >> 1u) & 0x3defu);
        }
    }
    pause_panel();
    uint8_t destination = choose_pause_option();
    if (destination != RESUME_PLAY) return destination;
    DISPLAY_OFF;
    set_bkg_palette(0, 8, stage_palettes);
    for (uint8_t lane = 0; lane < 3u; ++lane) {
        if (flash[lane]) set_bkg_palette_entry(flash_palettes[lane], 3, stage_flash[lane]);
    }
    SHOW_SPRITES;
    reveal();

    if (was_running) {
        /* Wave RAM still contains the current block. Preserve the timer phase
           and the pointer to the following block when restarting playback. */
        disable_interrupts();
        NR30_REG = 0x80;
        NR34_REG = 0x87;
        TIMA_REG = timer_phase;
        TAC_REG = TACF_START | TACF_16KHZ;
        enable_interrupts();
    }
    return RESUME_PLAY;
}

static uint8_t play_song(void) {
    uint8_t previous = joypad();
    next_note = score = combo = best = perfect = good = misses = feedback_age = 0;
    flash[0] = flash[1] = flash[2] = meter = progress = 0;
    shown_score = shown_combo = 0xffffu;
    shown_feedback = NULL;
    track_screen();
    int16_t finish = track->frames + GOOD_WINDOW + 1;
    for (int16_t frame = -COUNT_IN; frame < finish; ++frame) {
        vsync();
        if (!frame) audio_start(AUDIO_PLAY);
        uint8_t held = joypad();
        uint8_t pressed = held & ~previous;
        if (pressed & J_START) {
            uint8_t action = pause_game();
            if (action != RESUME_PLAY) return action;
            held = joypad();
        } else {
            judge(pressed, frame);
        }
        previous = held;
        draw_notes(frame);
        draw_hits();
        draw_hud(frame);
        draw_lights(frame);
    }
    audio_stop();
    results_screen();
    return SHOW_RESULTS;
}
void main(void) {
    cpu_fast();
    DISPLAY_OFF;
    set_sprite_palette(0, 3, sprite_colors);
    set_bkg_data(0, TILE_COUNT, tiles);
    set_sprite_data(TILE_NOTE_FAR, 8, tiles + 16u * TILE_NOTE_FAR);
    set_sprite_data(TILE_LED, 1, tiles + 16u * TILE_LED);
    SPRITES_8x8;
    SHOW_BKG;
    SHOW_SPRITES;
    disable_interrupts();
    add_TIM(audio_block);
    add_TIM(nowait_int_handler);
    set_interrupts(VBL_IFLAG | TIM_IFLAG);
    enable_interrupts();
    for (;;) {
        track = &tracks[TITLE_TRACK];
        title_screen();
        SHOW_SPRITES;
        audio_start(AUDIO_TITLE);
        wait_title();
        audio_stop();
        for (;;) {
            SHOW_SPRITES;
            uint8_t playing = choose_record();
            audio_stop();
            if (!playing) break;
            load_chart();
            uint8_t destination;
            do {
                destination = play_song();
            } while (destination == SHOW_RESULTS &&
                     (wait_menu(J_START | J_A | J_SELECT | J_B) & (J_START | J_A)));
            if (destination == SHOW_TITLE) break;
        }
    }
}
