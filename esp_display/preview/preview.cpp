// Runs main.cpp on the Mac / Linux: renders sample screens to PBM and checks that the partial OLED
// updates (flush) leave the display showing exactly the frame buffer. See build.sh.
#define OLED_PREVIEW
#include <cstdio>
#include "u8g2.h"
u8g2_t U;
unsigned long fakeMillis = 100000;
uint8_t screenRam[1024];
long bytesSent = 0;
#include "../src/main.cpp"

static uint8_t noop(u8x8_t *, uint8_t, uint8_t, void *) { return 1; }
int fails = 0, shots = 0;

void L(const char *s) { handleLine(String(s)); lastRx = fakeMillis; }

// redraw, report the bytes sent and whether the OLED matches the buffer; save what the OLED shows
void step(const char *what, bool save = false) {
  long before = bytesSent;
  redraw();
  bool same = !memcmp(screenRam, u8g2_GetBufferPtr(&U), 1024);
  if (!same) fails++;
  printf("%-28s %5ld bytes  %s\n", what, bytesSent - before, same ? "ok" : "MISMATCH");
  if (!save) return;
  char fn[32];
  snprintf(fn, sizeof fn, "s%02d.pbm", shots++);
  FILE *f = fopen(fn, "w");
  fprintf(f, "P1\n128 64\n");
  for (int y = 0; y < 64; y++) {
    for (int x = 0; x < 128; x++) fprintf(f, "%d ", (screenRam[(y / 8) * 128 + x] >> (y % 8)) & 1);
    fprintf(f, "\n");
  }
  fclose(f);
}

int main() {
  u8g2_Setup_sh1106_128x64_noname_f(&U, &u8g2_cb_r0, noop, noop);
  u8g2_InitDisplay(&U);
  fullAt = fakeMillis;

  step("waiting for Live", true);
  L("S\tplay\t▶ Велика вірність\t"); L("T\t1\t2\t4"); step("home: playing", true);
  for (int i = 0; i < 3; i++) { fakeMillis += 50; step("  equalizer frame"); }
  L("S\tplay\t▶ Велика вірність\t~ Перехід Ре мажор"); L("T\t1\t3\t4"); step("home: playing + cursor", true);
  L("S\tcursor\t~ Перехід Ре мажор\t"); L("T\t0\t0\t4"); step("home: standby", true);
  L("S\tplay\tТи достойний слави і хвали навіки\t"); L("T\t1\t1\t6"); step("home: long name, 6/8", true);
  L("P\tPiano / Reverb\tDry/Wet\t50 %\t1000"); step("param: level", true);
  for (int v = 49; v >= 46; v--) {
    char b[80];
    snprintf(b, sizeof b, "P\tPiano / Reverb\tDry/Wet\t%d %%\t%d", v, v * 20);
    L(b); fakeMillis += 15; step("  knob step");
  }
  L("P\tEP On\tKEYS\tON"); step("param: switch on", true);
  L("P\tPad On\tKEYS\tOFF"); step("param: switch off", true);
  L("P\tPiano Presets\tChain Selector\tGrand"); step("param: list value", true);
  L("P\tDRONE\tTrack Volume\t-23.5 dB\t420"); step("param: volume", true);
  fakeMillis += PARAM_MS + 100; step("back home after 4 s");
  L("S\toff"); step("S off: waiting");

  printf("%s\n", fails ? "PARTIAL UPDATE MISMATCH" : "partial updates ok");
  return fails ? 1 : 0;
}
