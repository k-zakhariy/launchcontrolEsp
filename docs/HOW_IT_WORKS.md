# How LaunchControl ESP works

## Which parameter you are touching

The script listens to every device parameter, rack macro, chain volume / on-off and track
volume / on-off in the set. Live reports each change; about every 10 ms the script looks at the
changes since the last look and decides what to show:

- **One change:** that parameter is shown.
- **A rack macro moved:** the controls inside that rack (what the macro drives) are hidden, so the
  macro is shown, not its targets. Two or more macros at once is a clip envelope or a snapshot,
  so nothing is shown.
- **The same parameter in sibling chains** (one knob mapped to Drive on three organ chains) counts
  once. The display shows the instance in the chain the chain selector points at.
- **Several changes inside one top-level chain** (one knob mapped to EQ Low and High): the chain
  selector if it is among them, otherwise the outermost one.
- **Changes spread over chains or tracks** (clips, automation) are ignored.

Switches (Device On, chain / track activators, macros named `… On`) show as an ON / OFF switch,
lists (quantized parameters) as text, everything else as a value with a level bar.

## The home screen

- **PLAYING** with an animated equalizer and the beat dots while clips of a scene play, and the
  name of that scene (the scene with the most playing clips).
- **STANDBY** with a blinking dot when nothing plays, and the scene under the cursor.
- If the cursor stands on another scene than the one playing, it is shown on the bottom line.
- **Waiting for Live** if nothing comes from Live for 6 s (Live closed, cable out).

## Serial protocol

One line per message, UTF-8, fields separated by tabs, 115200 baud:

| Line | Meaning |
| --- | --- |
| `P <context> <name> <value> [<0..1000>]` | A parameter changed. Without a level it is a switch (`ON` / `OFF`) or a list value. |
| `S play <scene> [<cursor scene>]` | Clips of a scene play. The cursor scene only when the cursor is on another scene. |
| `S cursor <scene>` | Nothing plays: the scene under the cursor. |
| `S off` | Live unloaded the script. |
| `T <playing 0/1> <beat> <beats per bar>` | Transport, for the beat dots. |

`S` and `T` are re-sent every 2 s, so a display that restarts catches up and one that hears
nothing for longer knows Live is gone. Any device that reads this from a serial port can be a
display: another board, a bigger screen, a script on a Raspberry Pi.

## Speed

The script polls with `Live.Base.Timer` (~75 times a second in a large set) instead of Live's
100 ms display tick. The firmware sends only the 8x8 tiles of the OLED that changed, so a knob
step costs about 50 bytes of I2C (~1 ms) instead of a full 1 KB frame (~26 ms).

## All settings (`config.json`)

| Key | Default | Meaning |
| --- | --- | --- |
| `serial_port` | `""` | The display's port. Empty: the first USB-serial port found (`serial_globs`). |
| `serial_globs` | CH340, CP210x, then other USB modems | Port patterns to look for, in this order. |
| `baud` | `115200` | Must match the firmware. |
| `focus_device` | `false` | Also select the device in Live's Device View when its parameter changes. |
| `debug` | `false` | Log what is shown or ignored to Live's `Log.txt`. |
| `toggle_macro_suffixes` | `[" On"]` | Macros whose name ends like this are buttons, shown as a switch. |
| `display_range` | `[]` | Bar ranges for knobs mapped with a smaller range, see below. |

**`display_range`:** Live's API can't read the Min / Max of a MIDI mapping. If your knob only
reaches 50 % of Dry/Wet, the bar would stop halfway. Tell the script the range and the knob's
end becomes a full bar:

```json
"display_range": [
  {"where": "Piano", "device": "Reverb", "param": "Dry/Wet", "max": 0.5},
  {"where": "Main", "device": null, "param": "Track Volume", "max": "-6 dB"}
]
```

- `where`: the chain (or the track) as the display shows it, e.g. `Piano` in `Piano / Reverb`.
- `device`: the device name, or `null` for track and chain volumes.
- `min` / `max`: values in the parameter's own units, or `"-6 dB"` for volumes. Leave one out to
  use the parameter's own end.

## Limitations

- macOS only: the script opens `/dev/cu.*` ports.
- The chain selector is assumed to split its range evenly between the chains.
- A clip that moves exactly one macro looks like a knob turn and is shown.

## Development

- `esp_display/preview/build.sh` renders the firmware's screens on the computer
  (`esp_display/preview/screens.png`, no board needed) and checks that the partial OLED updates
  leave the display showing exactly the frame buffer. Run `pio run` once first, to fetch U8g2.
  `./build.sh -DUI_LANG_UK` renders the Ukrainian texts.
- `tools/oled_font.swift` makes the bitmap fonts (`esp_display/src/fonts_pt.h`) from PT Sans,
  which ships with macOS: `swift tools/oled_font.swift > esp_display/src/fonts_pt.h`. Add
  characters to `chars` there.
