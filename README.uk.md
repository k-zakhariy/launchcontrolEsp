# LaunchControl ESP

[English](README.md) | **Українська**

Маленький екран для **Novation Launch Control XL 3** та Ableton Live. Крутите кноб, і на екрані
видно, який параметр ви змінюєте і його значення. Коли нічого не рухається, екран показує пісню
(сцену), що грає, і долі такту.

<p align="center">
  <img src="docs/photo.jpg" alt="Екран поруч із Launch Control XL 3" width="300">
</p>

![Екрани](docs/screens.png)

Зроблено для Launch Control XL 3, але підходить будь-який MIDI-контролер. Скрипт для Live не читає
MIDI, а стежить за параметрами у вашому сеті, тож ваш MIDI-мапінг лишається як є.

## Що потрібно

- **Контролер:** Novation Launch Control XL 3 або будь-який інший, змапований у Live як завжди
  (Cmd+M).
- **Плата:** Wemos D1 mini (ESP8266) або будь-яка плата на ESP32.
- **Екран:** OLED 1,3", 128×64, I2C (4 піни). Підійде й 0,96" SSD1306.
- **4 дроти** і USB-кабель до Mac.
- **Ableton Live 12** на macOS (перевірено з Live 12 Lite).

## 1. Підключіть екран

![Схема](docs/wiring.svg)

| OLED | D1 mini | ESP32 |
| --- | --- | --- |
| VCC | 3V3 | 3V3 |
| GND | G | GND |
| SCL | D1 | GPIO 22 |
| SDA | D2 | GPIO 21 |

Звірте підписи на своєму екрані: на деяких модулях першим іде GND.

## 2. Прошийте плату

Встановіть [PlatformIO](https://platformio.org). Закрийте Live, бо він займає USB-порт.
Підключіть плату й запустіть:

```sh
cd esp_display
pio run -e d1_mini_lite -t upload     # ESP32: pio run -e esp32dev -t upload
```

На екрані з'явиться **«Чекаю на Live»**.

- Українські написи вмикає рядок `-D UI_LANG_UK` у `platformio.ini`. Приберіть його, і написи
  будуть англійською.
- Для екрана 0,96" SSD1306 додайте туди ж `-D OLED_SSD1306`.

## 3. Встановіть скрипт для Live

1. Скопіюйте папку `live_scripts/LaunchControlESP` у
   `~/Music/Ableton/User Library/Remote Scripts/`.
2. Запустіть Live. У **Settings → Link, Tempo & MIDI** виберіть **LaunchControlESP** як Control
   Surface, Input і Output залиште **None**.

Готово: за кілька секунд екран сам знайде Live.

## Налаштування (необов'язково)

Скопіюйте `config.example.json` у `config.json` у тій самій папці, відредагуйте й перезапустіть Live.

Найкорисніше налаштування — `display_range`. Буває, що кноб змаповано лише на частину параметра,
скажімо на 0–50 % Dry/Wet. Вкажіть це скрипту, і кінець ходу кноба покаже повну смужку:

```json
{
  "display_range": [
    {"where": "Piano", "device": "Reverb", "param": "Dry/Wet", "max": 0.5},
    {"where": "Main", "device": null, "param": "Track Volume", "max": "-6 dB"}
  ]
}
```

`where` — це перша частина верхнього рядка на екрані (`Piano` у `Piano / Reverb`).

## Більше

У [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md) (англійською) описано:

- як скрипт вирішує, що ви крутите;
- що показує головний екран;
- протокол обміну, якщо хочете зробити власний екран;
- усі налаштування;
- обмеження;
- інструменти для розробки.

## Ліцензія

MIT, див. [LICENSE](LICENSE). Шрифт екрана зроблено з PT Sans (© 2009 ParaType Ltd., Open Font
License). Бібліотеку [U8g2](https://github.com/olikraus/u8g2) (BSD) завантажує PlatformIO.

Проєкт не пов'язаний з Novation чи Ableton.
