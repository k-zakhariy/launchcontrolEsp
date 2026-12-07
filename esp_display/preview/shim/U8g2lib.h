// Just enough of U8g2's C++ class for main.cpp, drawing into the C library's buffer.
// screenRam stands for the OLED's memory: sendBuffer / updateDisplayArea copy into it.
#pragma once
#include "u8g2.h"
#include <cstring>
#define U8X8_PIN_NONE 255
extern u8g2_t U;
extern uint8_t screenRam[1024];
extern long bytesSent;
struct PreviewDisplay {
  PreviewDisplay(const u8g2_cb_t *, int) {}
  void drawPixel(int x, int y) { u8g2_DrawPixel(&U, x, y); }
  void drawHLine(int x, int y, int w) { u8g2_DrawHLine(&U, x, y, w); }
  void drawVLine(int x, int y, int h) { u8g2_DrawVLine(&U, x, y, h); }
  void drawBox(int x, int y, int w, int h) { u8g2_DrawBox(&U, x, y, w, h); }
  void drawFrame(int x, int y, int w, int h) { u8g2_DrawFrame(&U, x, y, w, h); }
  void drawRBox(int x, int y, int w, int h, int r) { u8g2_DrawRBox(&U, x, y, w, h, r); }
  void drawRFrame(int x, int y, int w, int h, int r) { u8g2_DrawRFrame(&U, x, y, w, h, r); }
  void drawDisc(int x, int y, int r) { u8g2_DrawDisc(&U, x, y, r, U8G2_DRAW_ALL); }
  void drawCircle(int x, int y, int r) { u8g2_DrawCircle(&U, x, y, r, U8G2_DRAW_ALL); }
  void setDrawColor(int c) { u8g2_SetDrawColor(&U, c); }
  void clearBuffer() { u8g2_ClearBuffer(&U); }
  uint8_t *getBufferPtr() { return u8g2_GetBufferPtr(&U); }
  void sendBuffer() { memcpy(screenRam, getBufferPtr(), 1024); bytesSent += 1024; }
  void updateDisplayArea(int tx, int ty, int tw, int th) {
    for (int p = ty; p < ty + th; p++) {
      memcpy(screenRam + p * 128 + tx * 8, getBufferPtr() + p * 128 + tx * 8, tw * 8);
      bytesSent += tw * 8;
    }
  }
};
typedef PreviewDisplay U8G2_SH1106_128X64_NONAME_F_HW_I2C;
typedef PreviewDisplay U8G2_SSD1306_128X64_NONAME_F_HW_I2C;
