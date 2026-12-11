// The character's status on the 8x13 LED matrix.
// The host supervisor calls pumpkin_led(state, arg, seq) through the router about once a second.
// If seq stops advancing for STALE_MS, the sketch shows HOST_STALE ("H?") on its own,
// so a frozen host, a dead supervisor or a dead router is visible.
//
// Each state plays its frames (per-frame durations from glyphs.h). States with a message play
// MSG_CYCLES loops, then scroll the text once (ArduinoGraphics 5x7 font) and repeat. ERROR scrolls
// "E<arg> <ERROR_MSG[arg]>". SPEAKING with arg 1..N_MOUTHS shows that mouth shape (host lip sync).
// A message with MSG_CYCLES 0 scrolls once, when the state starts. What a character's glyphs.h defines adds:
//   HAS_ARG_MSG  states whose text is ARG_MSG[state][arg % 1000] (a carol's title, a greeting)
//   HAS_PANELS   NEXT (arg = minutes to the next carol, with the hour's bar) and DAYS (arg = icon * 100 + days):
//                an icon and a number drawn from arg, not frames
//   BEAT_STATE   the host sends each beat as arg / 1000 = 1 or 2, alternating: the frames restart at group A or
//                B (BEAT_B_FIRST) on the beat, so the lights follow the music's clock
// Everything is driven from millis() with a short tick, so Bridge calls are never held up.

#include <Arduino_RouterBridge.h>
#include <ArduinoGraphics.h>
#include <Arduino_LED_Matrix.h>
#include "glyphs.h"

const unsigned long STALE_MS = 3000;
const unsigned long TICK_MS = 10;

Arduino_LED_Matrix matrix;

int req_state = ST_BOOT;
int req_arg = 0;
int last_seq = -1;
bool have_update = false;
unsigned long last_advance_ms = 0;

int shown = -1;
int shown_arg = -1;
int frame_i = 0;
int cycles_left = 0;
bool scrolling = false;
int scroll_pos = 0;
int text_cols = 0;
char text[64];
unsigned long due = 0;
uint8_t frame[104];
bool once = false;  // the message scrolls once, at the start
int panel_arg = -1;
int beat_phase = 0;

// Runs in loop context (provide_safe), so no locking is needed.
int pumpkin_led(int state, int arg, int seq) {
    if (state < 0 || state >= N_STATES || state == ST_HOST_STALE) {
        return -1;
    }
    req_state = state;
    req_arg = arg;
    if (seq != last_seq) {
        last_seq = seq;
        last_advance_ms = millis();
        have_update = true;
    }
    return seq;
}

void start_state(int st, int arg, unsigned long now) {
    shown = st;
    shown_arg = arg;
    frame_i = 0;
    cycles_left = MSG_CYCLES[st];
    scrolling = false;
    due = now;
    text[0] = '\0';
    panel_arg = -1;
    beat_phase = 0;
    if (st == ST_ERROR) {
        int code = (arg >= 0 && arg < N_ERRORS) ? arg : 0;
        snprintf(text, sizeof(text), "E%d %s", code, ERROR_MSG[code]);
#ifdef HAS_ARG_MSG
    } else if (ARG_MSG_N[st] > 0) {
        int i = arg % 1000;
        snprintf(text, sizeof(text), "%s", ARG_MSG[st][(i >= 0 && i < ARG_MSG_N[st]) ? i : 0]);
#endif
    } else if (STATE_MSG[st] != nullptr) {
        snprintf(text, sizeof(text), "%s", STATE_MSG[st]);
    }
    text_cols = strlen(text) * Font_5x7.width;
    once = text[0] != '\0' && MSG_CYCLES[st] == 0;
    if (once) {
        scrolling = true;
        scroll_pos = 0;
    }
}

// A new arg restarts these states: another error, title or greeting (the beat, arg / 1000, does not).
bool arg_restarts(int st) {
#ifdef HAS_ARG_MSG
    if (ARG_MSG_N[st] > 0) {
        return true;
    }
#endif
    return st == ST_ERROR;
}

#ifdef HAS_PANELS
// An icon at the left and n (0..99) in 3x5 digits at the right, as characters/christmas/glyphs.py number_panel.
void draw_panel(int st, int arg) {
    int icon = ICON_BELL, n = arg;
    if (st == ST_DAYS) {
        icon = arg / 100;
        n = arg % 100;
        if (icon < 0 || icon > 2) {
            icon = 1;
        }
    }
    n = n < 0 ? 0 : (n > 99 ? 99 : n);
    memset(frame, 0, sizeof(frame));
    for (int y = 0; y < 6; y++) {
        for (int x = 0; x < 5; x++) {
            frame[y * 13 + x] = ICONS[icon][y * 5 + x];
        }
    }
    int digits[2] = {n / 10, n % 10}, xs[2] = {6, 10};
    int first = n >= 10 ? 0 : 1;
    for (int k = first; k < 2; k++) {
        int x0 = (first == 1) ? 8 : xs[k];
        for (int y = 0; y < 5; y++) {
            for (int x = 0; x < 3; x++) {
                if (DIGITS[digits[k]][y * 3 + x]) {
                    frame[(y + 1) * 13 + x0 + x] = 7;
                }
            }
        }
    }
    if (st == ST_NEXT) {  // the share of the hour gone, on the bottom row
        int lit = ((60 - (n > 60 ? 60 : n)) * 13 + 30) / 60;
        for (int x = 0; x < lit; x++) {
            frame[7 * 13 + x] = 1;
        }
    }
    matrix.draw(frame);
}
#endif

// Text column tc of the message, starting off the right edge at pos 0.
void draw_text(int pos) {
    memset(frame, 0, sizeof(frame));
    for (int x = 0; x < 13; x++) {
        int tc = x + pos - 13;
        if (tc < 0 || tc >= text_cols) {
            continue;
        }
        int ch = (unsigned char)text[tc / Font_5x7.width];
        const uint8_t *glyph = (ch < 128) ? Font_5x7.data[ch] : nullptr;
        if (glyph == nullptr) {
            glyph = Font_5x7.data['?'];
        }
        int col = tc % Font_5x7.width;
        for (int y = 0; y < Font_5x7.height && y < 7; y++) {
            if ((glyph[y] >> (7 - col)) & 1) {
                frame[(y + 1) * 13 + x] = 7;
            }
        }
    }
}

void setup() {
    matrix.begin();
    matrix.setGrayscaleBits(3);
    Bridge.begin();
    Bridge.provide_safe("pumpkin_led", pumpkin_led);
}

void loop() {
    unsigned long now = millis();
    int want;
    if (!have_update) {
        want = now < STALE_MS ? ST_BOOT : ST_HOST_STALE;
    } else if (now - last_advance_ms > STALE_MS) {
        want = ST_HOST_STALE;
    } else {
        want = req_state;
    }
    if (want != shown || (arg_restarts(want) && req_arg % 1000 != shown_arg % 1000)) {
        start_state(want, req_arg, now);
    }

#ifdef ST_SPEAKING
    if (shown == ST_SPEAKING && req_arg >= 1 && req_arg <= N_MOUTHS) {
        if (req_arg != shown_arg) {
            shown_arg = req_arg;
            matrix.draw(MOUTH_FRAMES[req_arg - 1]);
        }
        due = now;  // resume the talking loop at once when the host stops sending levels
        delay(TICK_MS);
        return;
    }
#endif
#ifdef HAS_PANELS
    if (shown == ST_NEXT || shown == ST_DAYS) {
        if (req_arg != panel_arg) {
            panel_arg = req_arg;
            draw_panel(shown, req_arg);
        }
        delay(TICK_MS);
        return;
    }
#endif
#ifdef BEAT_STATE
    if (shown == BEAT_STATE && !scrolling && req_arg / 1000 != beat_phase) {
        beat_phase = req_arg / 1000;
        frame_i = beat_phase == 2 ? BEAT_B_FIRST : 0;
        due = now;
    }
#endif
    if ((long)(now - due) >= 0) {
#ifdef ST_SPEAKING
        if (shown == ST_SPEAKING) {
            shown_arg = req_arg;
        }
#endif
        if (scrolling) {
            draw_text(scroll_pos++);
            due = now + SCROLL_MS;
            if (scroll_pos > text_cols + 13) {
                scrolling = false;
                frame_i = 0;
                cycles_left = MSG_CYCLES[shown];
                if (once) {
                    text[0] = '\0';
                }
            }
        } else {
            int k = ANIM_FIRST[shown] + frame_i;
            memcpy(frame, FRAMES[k], sizeof(frame));
            due = now + FRAME_MS[k];
            if (++frame_i >= ANIM_COUNT[shown]) {
                frame_i = 0;
                if (text[0] != '\0' && --cycles_left <= 0) {
                    scrolling = true;
                    scroll_pos = 0;
                }
            }
        }
        matrix.draw(frame);
    }
    delay(TICK_MS);
}
