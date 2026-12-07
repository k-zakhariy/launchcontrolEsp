# LaunchControl ESP

**English** | [Українська](README.uk.md)

A small screen for the **Novation Launch Control XL 3** and Ableton Live. Turn a knob and it shows
which parameter you are changing and its value. When nothing moves, it shows the song (scene) that
is playing and the beat.

<p align="center">
  <img src="docs/photo.jpg" alt="The display next to a Launch Control XL 3" width="300">
</p>

![Screens](docs/screens.png)

Made for the Launch Control XL 3, but it works with any MIDI controller: the Live script reads no
MIDI, it watches the parameters in your set. Your MIDI mappings stay as they are.

## What you need

- **A controller:** Novation Launch Control XL 3, or any other, mapped in Live as usual (Cmd+M).
- **A board:** Wemos D1 mini (ESP8266) or any ESP32 board.
- **A screen:** 1.3" OLED, 128×64, I2C (4 pins). A 0.96" SSD1306 works too.
- **4 wires** and a USB cable to the Mac.
- **Ableton Live 12** on macOS (tested with Live 12 Lite).

## 1. Connect the screen

![Wiring](docs/wiring.svg)

| OLED | D1 mini | ESP32 |
| --- | --- | --- |
| VCC | 3V3 | 3V3 |
| GND | G | GND |
| SCL | D1 | GPIO 22 |
| SDA | D2 | GPIO 21 |

Check the labels on your screen: on some modules GND comes first.

## 2. Flash the board

Install [PlatformIO](https://platformio.org), close Live (it keeps the USB port busy), plug in the
board and run:

```sh
cd esp_display
pio run -e d1_mini_lite -t upload     # ESP32: pio run -e esp32dev -t upload
```

The screen says **Waiting for Live**.

- Ukrainian screen texts are on in `platformio.ini` (`-D UI_LANG_UK`). Remove that line for English.
- For a 0.96" SSD1306 screen add `-D OLED_SSD1306` there.

## 3. Install the Live script

1. Copy the folder `live_scripts/LaunchControlESP` to
   `~/Music/Ableton/User Library/Remote Scripts/`.
2. Start Live. In **Settings → Link, Tempo & MIDI**, pick **LaunchControlESP** as a Control
   Surface, with Input and Output set to **None**.

That's it: the screen finds Live by itself within a few seconds.

## Settings (optional)

Copy `config.example.json` to `config.json` in the same folder, edit it and restart Live.

The most useful setting is `display_range`. If a knob is mapped to only part of a parameter
(say 0–50 % of Dry/Wet), tell the script, and the knob's end shows as a full bar:

```json
{
  "display_range": [
    {"where": "Piano", "device": "Reverb", "param": "Dry/Wet", "max": 0.5},
    {"where": "Main", "device": null, "param": "Track Volume", "max": "-6 dB"}
  ]
}
```

`where` is the first part of the screen's top line (`Piano` in `Piano / Reverb`).

## More

[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md) covers:

- how the script decides what you are touching;
- what the home screen shows;
- the serial protocol (to build your own display);
- every setting;
- limitations;
- tools for development.

## License

MIT, see [LICENSE](LICENSE). The screen font is rendered from PT Sans (© 2009 ParaType Ltd., Open
Font License). [U8g2](https://github.com/olikraus/u8g2) (BSD) is downloaded by PlatformIO.

Not affiliated with Novation or Ableton.
