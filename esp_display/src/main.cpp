// OLED display for the LaunchControlESP Live script: ESP8266 or ESP32 + a 128x64 I2C OLED (SH1106 or SSD1306)
// on the board's default I2C pins (D1 mini: SDA=D2, SCL=D1). Options as build flags in platformio.ini:
//   -D OLED_SSD1306      an SSD1306 display (default: SH1106, the usual 1.3" module)
//   -D UI_LANG_UK        Ukrainian screen texts (default: English)
//
// Reads lines from USB serial (115200, UTF-8, tab-separated):
//   P <context> <name> <value text> [<0..1000>]  -> parameter screen for 4 s (name, value, bar / switch)
//   S play <playing scene> <cursor scene>        -> home: a scene plays (+ where the cursor is, if elsewhere)
//   S cursor <selected scene>                    -> home: nothing plays, the scene under the cursor
//   S off                                        -> Live closed the script: waiting screen
//   T <playing 0/1> <beat 1..n> <beats per bar>  -> transport, for the beat dots
// The script re-sends S and T every 2 s; after LINK_TIMEOUT_MS of silence the waiting screen is back.
// Text is PT Sans (fonts_pt.h, made by tools/oled_font.swift): proportional and with і ї є ґ.
// Only the 8x8 tiles that changed are sent to the OLED (see flush()), so a knob turn costs ~1 ms of I2C.
#include <Arduino.h>
#if defined(ESP8266)
#include <ESP8266WiFi.h>
#elif defined(ESP32)
#include <WiFi.h>
#endif
#include <U8g2lib.h>
#include <Wire.h>
#include <math.h>
#include "fonts_pt.h"

#ifdef OLED_SSD1306
U8G2_SSD1306_128X64_NONAME_F_HW_I2C display(U8G2_R0, U8X8_PIN_NONE);
#else
U8G2_SH1106_128X64_NONAME_F_HW_I2C display(U8G2_R0, U8X8_PIN_NONE);
#endif

// screen texts (the fonts have Latin and Cyrillic, see tools/oled_font.swift)
#ifdef UI_LANG_UK
const char *TXT_WAITING = "Чекаю на Live";
const char *TXT_PLAYING = "ГРАЄ";
const char *TXT_STANDBY = "STANDBY";
#else
const char *TXT_WAITING = "Waiting for Live";
const char *TXT_PLAYING = "PLAYING";
const char *TXT_STANDBY = "STANDBY";
#endif

const unsigned long PARAM_MS = 4000;
const unsigned long LINK_TIMEOUT_MS = 6000;   // no line from Live for this long: it is gone
const unsigned long FULL_EVERY_MS = 10000;    // resend the whole screen now and then (noise on the wires)
const int W = 128;

bool scenePlaying = false;                 // clips of a scene play
String sceneName, cursorName;              // cursorName: only when the cursor is on another scene
bool transport = false;
int beat = 0, beatsPerBar = 4;
unsigned long beatAt = 0;                  // millis() of the last beat, for the pulse
String pContext, pName, pValue;
int pLevel = -1;
unsigned long paramAt = 0;                 // millis() of the last P line
bool paramActive = false;
bool haveScene = false, dirty = true;
unsigned long lastRx = 0;
String line;

// millis() wraps after 49 days: compare elapsed times, never absolute ones
bool within(unsigned long since, unsigned long ms) { return millis() - since < ms; }
bool paramShowing() { return paramActive && within(paramAt, PARAM_MS); }

// ---------------------------------------------------------------- PT Sans text
uint32_t nextCodepoint(const char *&s) {
  uint8_t c = *s++;
  if (c < 0x80) return c;
  int more = (c >= 0xF0) ? 3 : (c >= 0xE0) ? 2 : (c >= 0xC0) ? 1 : 0;
  uint32_t cp = c & (0x3F >> more);
  while (more-- && (*s & 0xC0) == 0x80) cp = (cp << 6) | (*s++ & 0x3F);
  return cp;
}

bool findGlyph(const PtFont &f, uint32_t cp, PtGlyph &g) {
  int lo = 0, hi = f.n - 1;
  while (lo <= hi) {
    int mid = (lo + hi) / 2;
    memcpy_P(&g, &f.g[mid], sizeof(PtGlyph));
    if (g.code == cp) return true;
    if (g.code < cp) lo = mid + 1; else hi = mid - 1;
  }
  return false;
}

bool glyphOrFallback(const PtFont &f, uint32_t cp, PtGlyph &g) {
  if (findGlyph(f, cp, g)) return true;
  if (cp == 0x25B6 || cp == 0x25A0) return false;      // ▶ ■ in scene names: skip
  return findGlyph(f, '?', g);
}

int textWidth(const PtFont &f, const char *s) {
  int w = 0;
  PtGlyph g;
  while (*s) if (glyphOrFallback(f, nextCodepoint(s), g)) w += g.adv;
  return w;
}
int textWidth(const PtFont &f, const String &s) { return textWidth(f, s.c_str()); }

// y = baseline; drawn in the current draw color
void drawText(const PtFont &f, int x, int y, const char *s) {
  PtGlyph g;
  while (*s) {
    if (!glyphOrFallback(f, nextCodepoint(s), g)) continue;
    uint32_t bit = g.off;
    for (int r = 0; r < g.h; r++)
      for (int c = 0; c < g.w; c++, bit++)
        if (pgm_read_byte(f.bits + (bit >> 3)) & (0x80 >> (bit & 7))) display.drawPixel(x + g.x + c, y - g.y + r);
    x += g.adv;
  }
}

// remove the last whole UTF-8 character (its continuation bytes and the lead byte)
void dropLastChar(String &t) {
  int i = t.length() - 1;
  while (i > 0 && (((uint8_t)t[i]) & 0xC0) == 0x80) i--;
  t.remove(i);
}

// the first font in which the text fits maxW; in the last one cut it with "…"
void drawFit(const String &text, int x, int y, int maxW, const PtFont *const fonts[], int n, bool center = false) {
  for (int i = 0; i < n; i++) {
    const PtFont &f = *fonts[i];
    if (textWidth(f, text) <= maxW || i == n - 1) {
      String t = text;
      if (textWidth(f, t) > maxW) {
        while (t.length() > 1 && textWidth(f, t + "…") > maxW) dropLastChar(t);
        t += "…";
      }
      int dx = center ? (maxW - textWidth(f, t)) / 2 : 0;
      drawText(f, x + (dx > 0 ? dx : 0), y, t.c_str());
      return;
    }
  }
}

// split into two lines at the last space where the first line still fits
bool wrap2(const String &s, String &a, String &b, const PtFont &f, int maxW) {
  a = s; b = "";
  if (textWidth(f, s) <= maxW) return true;
  int best = -1;
  for (unsigned i = 1; i < s.length(); i++)
    if (s[i] == ' ' && textWidth(f, s.substring(0, i)) <= maxW) best = i;
  if (best < 0) return false;
  a = s.substring(0, best); b = s.substring(best + 1);
  return textWidth(f, b) <= maxW;
}

// skip "▶ ", "~ ", "■ " and other symbols in front of a scene name
String cleanName(const String &s) {
  unsigned i = 0;
  while (i < s.length()) {
    uint8_t c = s[i];
    bool ascii_alnum = (c < 0x80) && isalnum(c);
    bool cyr_lead = (c >= 0xD0 && c <= 0xD3);
    if (ascii_alnum || cyr_lead) break;
    i++;
  }
  return s.substring(i);
}

// ---------------------------------------------------------------- icons
// four corner brackets around a w x h box; inset moves them in (the "focus" frame)
void drawFocus(int x, int y, int w, int h, int inset) {
  const int L = 3;
  int x0 = x + inset, y0 = y + inset, x1 = x + w - 1 - inset, y1 = y + h - 1 - inset;
  display.drawHLine(x0, y0, L); display.drawVLine(x0, y0, L);
  display.drawHLine(x1 - L + 1, y0, L); display.drawVLine(x1, y0, L);
  display.drawHLine(x0, y1, L); display.drawVLine(x0, y1 - L + 1, L);
  display.drawHLine(x1 - L + 1, y1, L); display.drawVLine(x1, y1 - L + 1, L);
}

// equalizer bars that move while the music plays; jump up on every beat
void drawEqualizer(int x, int bottom) {
  float t = millis() / 1000.0f;
  float pulse = 1.0f - (millis() - beatAt) / 250.0f;
  if (pulse < 0) pulse = 0;
  static const float speed[] = {7.1f, 9.3f, 5.7f, 8.2f};
  static const float phase[] = {0.0f, 1.7f, 3.1f, 4.4f};
  for (int i = 0; i < 4; i++) {
    float v = 0.5f + 0.5f * sinf(t * speed[i] + phase[i]);
    v = v * 0.7f + pulse * 0.3f;
    int h = 2 + (int)(v * 8);
    display.drawBox(x + i * 3, bottom - h + 1, 2, h);
  }
}

// switch: a pill with the knob on the right (ON, filled) or on the left (OFF, outline)
void drawSwitch(int x, int y, bool on) {
  const int w = 40, h = 20, r = h / 2;
  if (on) {
    display.drawRBox(x, y, w, h, r);
    display.setDrawColor(0);
    display.drawDisc(x + w - r, y + r, r - 3);
    display.setDrawColor(1);
  } else {
    display.drawRFrame(x, y, w, h, r);
    display.drawCircle(x + r, y + r, r - 3);
  }
}

// ---------------------------------------------------------------- screens
const PtFont *const BIG[] = {&PTB22, &PTB16, &PT13};
const PtFont *const MID[] = {&PTB16, &PT13};
const PtFont *const SMALL[] = {&PT13};

void drawWaiting() {
  drawFit(TXT_WAITING, 0, 28, W, MID, 2);
  drawText(PT13, 0, 50, "LaunchControl ESP");
}

void drawHome() {
  // header: what is going on
  if (scenePlaying) {
    display.drawRBox(0, 0, W, 15, 3);
    display.setDrawColor(0);
    drawEqualizer(4, 11);
    int n = transport && beatsPerBar > 0 ? (beatsPerBar > 8 ? 8 : beatsPerBar) : 0, step = 7;
    int dotsX = W - 4 - n * step + 2;                 // beat dots, right-aligned
    drawFit(TXT_PLAYING, 22, 13, dotsX - 24, MID, 2); // smaller if the dots leave no room
    if (n) {
      int x = dotsX;
      for (int i = 1; i <= n; i++, x += step) {
        if (i == beat) display.drawBox(x, 5, 5, 5);
        else display.drawFrame(x + 1, 6, 3, 3);
      }
    }
    display.setDrawColor(1);
  } else {
    if ((millis() / 600) % 2 == 0) display.drawDisc(3, 6, 3);   // a dot that blinks: alive, waiting
    drawText(PT13, 11, 11, TXT_STANDBY);
  }

  // the scene: two lines of bold, or smaller if it doesn't fit
  String name = cleanName(sceneName), a, b;
  if (!name.length()) name = sceneName;             // a name made of symbols only
  bool small = !wrap2(name, a, b, PTB16, W);
  if (small) wrap2(name, a, b, PT13, W);
  bool cursorLine = scenePlaying && cursorName.length();
  if (b.length()) {
    drawFit(a, 0, 32, W, small ? SMALL : MID, small ? 1 : 2);
    drawFit(b, 0, 48, W, small ? SMALL : MID, small ? 1 : 2);
  } else {
    drawFit(a, 0, cursorLine ? 36 : 40, W, small ? SMALL : MID, small ? 1 : 2);
  }

  // where the cursor is, when it is not on the playing scene
  if (cursorLine) {
    drawFocus(0, 53, 11, 11, 0);
    display.drawBox(4, 57, 3, 3);
    drawFit(cleanName(cursorName), 15, 63, W - 15, SMALL, 1);
  }
}

void drawParam() {
  drawFit(pContext, 0, 14, W, MID, 2);                // "Piano / Reverb": bold if it fits
  drawFit(pName, 0, 30, W, SMALL, 1);
  String v = pValue;
  v.toUpperCase();
  bool toggle = pLevel < 0 && (v == "ON" || v == "OFF");
  if (toggle) {
    bool on = v == "ON";
    drawSwitch(0, 38, on);
    drawText(PTB22, 50, 57, on ? "ON" : "OFF");
  } else if (pLevel >= 0) {
    drawFit(pValue, 0, 47, W, MID, 2);
    display.drawRFrame(0, 51, W, 12, 3);
    int w = (long)(W - 4) * pLevel / 1000;
    if (w >= 5) display.drawRBox(2, 53, w, 8, 2);
    else if (w > 0) display.drawBox(2, 53, w, 8);
  } else {
    drawFit(pValue, 0, 56, W, BIG, 3);                // a list value (e.g. Arp style), no bar
  }
}

bool homeShown() { return !paramShowing() && haveScene; }

// ---------------------------------------------------------------- partial screen updates
// A full frame is 1 KB over I2C (~26 ms at 400 kHz). Here only the runs of 8x8 tiles that differ
// from what the OLED already shows are sent: a knob step ~50 bytes, an equalizer frame ~20.
uint8_t shown[1024];                       // what the OLED shows (U8g2 buffer layout: 8 pages x 128)
unsigned long fullAt = 0;

void flush() {
  uint8_t *buf = display.getBufferPtr();
  if (!within(fullAt, FULL_EVERY_MS)) {
    display.sendBuffer();
    memcpy(shown, buf, sizeof(shown));
    fullAt = millis();
    return;
  }
  for (int page = 0; page < 8; page++) {
    uint8_t *now = buf + page * 128, *was = shown + page * 128;
    int tile = 0;
    while (tile < 16) {
      if (!memcmp(now + tile * 8, was + tile * 8, 8)) { tile++; continue; }
      int end = tile + 1;                  // a run of changed tiles; a one-tile gap is cheaper to send
      while (end < 16 && (memcmp(now + end * 8, was + end * 8, 8) ||
                          (end + 1 < 16 && memcmp(now + (end + 1) * 8, was + (end + 1) * 8, 8)))) end++;
      display.updateDisplayArea(tile, page, end - tile, 1);
      memcpy(was + tile * 8, now + tile * 8, (end - tile) * 8);
      tile = end;
    }
  }
}

void redraw() {
  display.clearBuffer();
  if (paramShowing()) drawParam();
  else if (haveScene) drawHome();
  else drawWaiting();
  flush();
}

// ---------------------------------------------------------------- serial
void handleLine(const String &l) {
  String f[5];
  int n = 0, start = 0;
  for (unsigned i = 0; i <= l.length() && n < 5; i++) {
    if (i == l.length() || l[i] == '\t') { f[n++] = l.substring(start, i); start = i + 1; }
  }
  if (f[0] == "P" && n >= 4) {
    pContext = f[1]; pName = f[2]; pValue = f[3];
    pLevel = n >= 5 && f[4].length() ? f[4].toInt() : -1;
    paramAt = millis();
    paramActive = dirty = true;
  } else if (f[0] == "S" && n >= 2 && f[1] == "off") {
    haveScene = scenePlaying = transport = paramActive = false;
    dirty = true;
  } else if (f[0] == "S" && n >= 3) {
    scenePlaying = f[1] == "play";
    sceneName = f[2];
    cursorName = scenePlaying && n >= 4 ? f[3] : "";
    haveScene = dirty = true;
  } else if (f[0] == "T" && n >= 4) {
    bool was = transport;
    int b = f[2].toInt();
    transport = f[1] == "1";
    beatsPerBar = f[3].toInt();
    if (transport && (b != beat || !was)) beatAt = millis();
    beat = transport ? b : 0;
    dirty = true;
  }
}

#ifndef OLED_PREVIEW
void setup() {
  WiFi.mode(WIFI_OFF);                     // no radio: less current, no interrupts in the I2C timing
#if defined(ESP8266)
  WiFi.forceSleepBegin();
#endif
  Serial.setRxBufferSize(1024);            // lines keep coming while a frame goes out
  Serial.begin(115200);
  Wire.begin();
  display.begin();                         // clears the OLED: `shown` (all zeros) matches it
  fullAt = millis();
  redraw();
}

bool paramShown = false;
unsigned long lastFrame = 0;

void loop() {
  while (Serial.available()) {
    char c = Serial.read();
    lastRx = millis();
    if (c == '\n') { handleLine(line); line = ""; }
    else if (c != '\r' && line.length() < 300) line += c;
  }
  if (haveScene && !within(lastRx, LINK_TIMEOUT_MS)) {   // Live quit or the cable is out
    haveScene = scenePlaying = transport = false;
    dirty = true;
  }
  bool showing = paramShowing();
  if (paramActive && !showing) paramActive = false;
  if (showing != paramShown) { paramShown = showing; dirty = true; }  // back to home after 4 s
  // home is animated: equalizer while playing, a blinking dot on standby
  unsigned long frame = scenePlaying ? 50 : 100;
  if (homeShown() && millis() - lastFrame >= frame) dirty = true;
  if (dirty) { dirty = false; lastFrame = millis(); redraw(); }
}
#endif
