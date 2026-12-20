# pico-dvi-python

MicroPython v1.29.0 для Raspberry Pi Pico 2 W (RP2350) і Pico W (RP2040) з DVI-виходом на Waveshare **PICO-DVI-LCD**
(PicoDVI): **400×240 → 800×480@60** за замовчуванням, або 320×240 → 640×480@60.
Колір: RGB565 на RP2350, RGB332 на RP2040.

## Структура

| Шлях | Що це |
|---|---|
| `picodvi/` | C-модуль `picodvi` + вендорна копія `libdvi` з [Wren6991/PicoDVI](https://github.com/Wren6991/PicoDVI) (commit `dccd738`, BSD-3) з патчами під MicroPython |
| `boards/PICO2_W_DVI/` | Конфіг Pico 2 W (копія `RPI_PICO2_W` + хук soft-reset, 4 КБ C-heap, без `_thread`) |
| `boards/PICO_W_DVI/` | Те саме для Pico W |
| `device/` | Дашборд: `main.py`, `config.py` + `lib/` (display, screen, tz, net, ha, ha_rest, weather, ota, kira) |
| `case/` | Корпус: FreeCAD-макрос, `.FCStd`, STL для друку, STEP |
| `romfs/` | Згенеровані шрифти `.fnt` і піктограми MDI (ROMFS, `tools/mkassets.py`) |
| `tools/` | `ota.py` (оновлення по Wi-Fi), `mkassets.py` (TTF/MDI → `.fnt`, погодні піктограми → `.pim`), `wxicons.py`, `preview.py` (рендер екрана в PNG на ПК), `hoststub/` |
| `demo/main.py` | Демка: палітра, plasma (viper), м'ячики, зоряне поле |
| `firmware/` | Готові прошивки `micropython-pico2-w-dvi.uf2`, `micropython-pico-w-dvi.uf2` |
| `build.sh` | Збірка прошивки |

## Прошивка

1. Затиснути BOOTSEL, підключити Pico (або `mpremote bootloader`).
2. Скопіювати відповідний `.uf2` з `firmware/` на диск `RP2350` / `RPI-RP2`.
3. Залити демку:

```bash
mpremote cp demo/main.py :main.py + reset
```

## Дашборд

```bash
python3 tools/mkassets.py                 # шрифти/піктограми -> romfs/
mpremote romfs deploy romfs               # у ROMFS (512 КБ, читається без копіювання в RAM)
mpremote mkdir :lib
mpremote cp device/lib/*.py :lib/ + cp device/main.py device/config.py :
cp secrets.py.def secrets.py          # шаблон усіх ключів, заповнити
mpremote cp secrets.py :secrets.py    # secrets.py не в git
python3 tools/preview.py preview.png      # той самий код екрана, відрендерений на ПК
```

### Оновлення по повітрю (OTA)

Після першої заливки через USB код і ROMFS оновлюються по Wi-Fi (`device/lib/ota.py`,
HTTP на порту 8080, кожен запит з токеном). У `secrets.py` (локально й на пристрої):
`OTA_TOKEN = "..."` і `OTA_HOST = "picodvi.lan"` (статична оренда на роутері з `dns=picodvi`, з 2026-12-20).

```bash
./ota.sh info          # файли на пристрої (sha256), вільна RAM/flash
./ota.sh               # (= push) залити змінені файли з device/ і перезапустити
./ota.sh romfs         # залити romfs/ (~5 с), перезапуск; ./ota.sh assets — ще й перегенерувати
./ota.sh all           # ассети + ROMFS + код
./ota.sh put secrets.py /secrets.py
./ota.sh shot shot.png # знімок справжнього екрана (живий кадровий буфер, 800×480)
./ota.sh cat /crash.txt # причина останнього падіння (дашборд після нього перезавантажується сам)
```

`ota.sh` — обгортка над `tools/ota.py` (запускає його з `python3 -I`, бо локальний
`secrets.py` перекриває стандартний модуль `secrets`).
Прошивка MicroPython (`.uf2`) по повітрю не оновлюється — для неї microUSB Pico.

Годинник синхронізується з NTP, час — Europe/Kyiv (EU DST без бази часових поясів).

### Home Assistant (MQTT)

Плитки: батарея (SOC %, поки його немає — напруга), заряд/розряд батареї, споживання будинку;
угорі — наявність мережі. Сутності — у `device/config.py` (профіль ha-solarman для Deye).
Два джерела даних (вибір автоматичний):

1. **REST API (рекомендовано, без змін у HA).** У `secrets.py` додати довгостроковий токен
   (HA → профіль → Безпека → Довгострокові токени доступу):
   ```python
   HA_TOKEN = "eyJ..."
   # HA_URL = "http://192.168.x.x:8123"   # за замовчуванням http://<MQTT_HOST>:8123
   ```
   Пристрій опитує `/api/states/<entity>` кожні 5 с.
2. **MQTT statestream** (якщо `HA_TOKEN` немає). У `configuration.yaml` HA (і повний перезапуск HA):

```yaml
mqtt_statestream:
  base_topic: ha
  include:
    entities:
      - sensor.inverter_battery
      - sensor.inverter_battery_voltage
      - sensor.inverter_battery_power
      - sensor.inverter_battery_state
      - sensor.inverter_load_power
      - binary_sensor.inverter_grid
```

### Погода й анімації

- Погода з `weather.forecast_golovna` (REST): ліворуч від годинника кольорова піктограма
  (`tools/wxicons.py`, 16 станів HA, день/ніч за `sun.sun`) і температура.
- Праворуч — попередження про негоду на 12 год, лише якщо вона очікується (дощ ≥ 2 мм/год, сніг ≥ 0,5 мм/год,
  вітер ≥ 30 км/год, гроза, град). Рахує сам Home Assistant: `sensor.weather_warning` (homeassistant-config,
  `packages/weather_warning.yaml`, з погодинного прогнозу раз на 15 хв); Pico читає лише його, а не весь прогноз
  (~9 КБ, на ньому 2026-12-20 закінчувалась пам'ять). «Зараз» / «о 15:00» — з атрибута `at`.
- Без попередження там по черзі (по 20 с) анімації, що рахуються на C: фрактал Жюліа,
  плазма, лавова лампа, хвилі, «квітка»-калейдоскоп (`picodvi.julia`, `picodvi.effect`).
- Батарея: SOC, а нижче 53 В — ще й напруга.

### Події з містка Кіри

Що показувати, вирішує місток голосової помічниці Кіри (репозиторій `house-voice`, `bridge/screen.py`): розмова
(«Слухаю…», почуте й «Думаю…», відповідь; картка з числом — значок, число з одиницею, підпис), повідомлення бота,
картинка «намалюй», галерея, обкладинка того, що грає. Поки подія є, верхня смуга (погода, годинник, права плитка)
показує її: картинка ліворуч (89 × 104, кути округлені вже в містку), текст праворуч своїми шрифтами; довгий —
сторінками по 3 рядки, кожні 5 с (`1/2` угорі праворуч). Подія скінчилась — смуга знову своя. Термін вирішує місток.
`device/lib/kira.py` щосекунди питає `GET /api/screen/state?have=<seq>` (304 — не змінилось), картинку —
`GET /api/screen/image/<id>`. Читання — сирим сокетом, картинка прямо у два буфери, виділені на старті: з `requests`
(`r.content` + копія, ~50 КБ вільної купи разом) перша ж картинка 2026-12-20 валила весь дашборд `MemoryError`.
У `secrets.py`: `KIRA_BRIDGE = "http://zen4.lan:8790"`, `KIRA_AUTH = "Bearer <токен містка>"`; місток пускає лише
дозволені адреси (`BRIDGE_ALLOW_IPS=…,picodvi.lan`). Без `KIRA_BRIDGE` смуга як раніше.
Перегляд на ПК: `python3 tools/preview.py out.png --event listening|thinking|reply|card|message|picture|media [--img картинка.png]`.

Якщо дашборд падає (будь-яке виключення в `main.py`), він пише причину в `/crash.txt` (`./ota.sh cat /crash.txt`)
і за 3 с перезавантажує плату: інакше на екрані застигав останній кадр (DVI на core1 працює далі), а OTA мовчав.

Пристрій публікує `picodvi/status` = `online`/`offline` (last will). MQTT-клієнт — `umqtt.simple`
(вшитий у прошивку).

## API

```python
import picodvi, framebuf
W, H = picodvi.start()                # MODE_400x240 (295.2 МГц) за замовчуванням
# W, H = picodvi.start(picodvi.MODE_320x240)   # 640x480, 252 МГц
buf = picodvi.framebuffer()           # bytearray W*H, живий кадровий буфер
fb = framebuf.FrameBuffer(buf, W, H, picodvi.FORMAT)   # RGB565 (RP2350) / GS8 (RP2040)
fb.text("Hello", 10, 10, picodvi.rgb(255, 255, 0))
picodvi.size()                        # (W, H) поточного режиму
picodvi.active()                      # True, якщо DVI запущено
picodvi.draw_text(font, "Привіт", x, y, color, bg=-1)   # згладжений текст/піктограма, -> x після тексту
picodvi.text_width(font, s); picodvi.font_metrics(font)   # (line_height, ascent)
picodvi.blit(pim, x, y)               # кольорове зображення PIM1 (RGB565 + альфа)
picodvi.julia(...); picodvi.effect(kind, x, y, w, h, t_ms, palette, radius)   # анімації
picodvi.debug()                       # (stage, lines, irqs, encoded, q_tmds_valid, q_tmds_free, q_col_valid, q_col_free, late)
```

DVI після `start()` працює до апаратного ресету, переживає Ctrl-C / soft reset і запис файлів.
Режим обирається один раз на завантаження: інший режим → `RuntimeError`, потрібен `machine.reset()`.
Здоровий стан: `debug()[1]` росте на ~14300/с у 400×240 (59.5 Гц) і ~14400/с у 320×240.

## Обмеження, поки DVI активний

- `machine.freq()` не міняти (sys clock = TMDS bit clock: 295.2 або 252 МГц).
- `_thread` вимкнено у прошивці: core1 повністю віддано DVI (інакше кожен soft reset робить `multicore_reset_core1()`).
- Зайнято: PIO0 SM0–2, піни GP8–GP15, PWM slice 4, DMA_IRQ_1, 6 DMA-каналів.
- `machine.I2S` недоступний (ділить DMA_IRQ_1).
- Wi-Fi: `start()` перераховує дільник PIO-SPI для CYW43 під нову частоту, тому **DVI треба запускати до `WLAN.active(True)`**. Перевірено на Pico 2 W.

## Пінаут (з Waveshare `common_dvi_pin_configs.h`, `pico_sock_cfg`)

| Сигнал | GPIO |
|---|---|
| CLK± | GP8/9 |
| D0± (blue) | GP10/11 |
| D1± (green) | GP12/13 |
| D2± (red) | GP14/15 |

Пари інвертовані (`invert_diffpairs = true`).

## Збірка

Потрібні `arm-none-eabi-gcc`, `cmake`, `git`.

```bash
./build.sh                  # Pico 2 W; клонує MicroPython v1.29.0 у ./micropython
./build.sh PICO_W_DVI       # Pico W
```

Увага: генератор qstr у MicroPython створює файли з іменами з повного шляху, тому
дуже довгий шлях до проєкту дає `File name too long`. Після зміни конфігу плати
(`mpconfigboard.*`) видаліть `micropython/ports/rp2/build-PICO_W_DVI`.

## Що змінено в libdvi / чому

- `__scratch_x/__scratch_y` → `__not_in_flash` (у MicroPython SCRATCH_X має розмір 0).
- TMDS-буфери статичні замість `malloc` (C-heap MicroPython за замовчуванням 0; для черг виділено 4 КБ).
- Прибрано `interp_save/restore` (core1 повністю наш; а ці функції живуть у флеші).
- `util_queue_u32_inline.h`: `static inline` → `__force_inline`, файли DVI збираються з `-O2`.
  MicroPython збирає з `-Os`, і без цього хелпери черг/DMA лягали у флеш; IRQ на core1
  запізнювався через XIP-конкуренцію з core0, DMA-ланцюжок збивався і вивід зупинявся
  через ~10 кадрів.
- Лічильники `dvi_dbg_irq` / `dvi_dbg_enc` для `picodvi.debug()`.
- PIO-заголовки згенеровані заздалегідь (`*.pio.h`), бо qstr-прохід MicroPython іде до генерації.

## Корпус (`case/`)

Параметричний корпус для 7" PICO-DVI-LCD, FreeCAD: `case/make_case.FCMacro` будує
`case.FCStd` (таблиця `Params` з усіма розмірами), `bezel.stl`, `back.stl`, `cap.stl`,
`feet.stl`, `case.step`.

```bash
freecadcmd -c "__file__='case/make_case.FCMacro'; exec(open(__file__).read())"
```

- Тонкий корпус: 184,2 × 116,8 × 16,5 мм, стінки 1,5 мм; над Pico окремий ковпачок (+10,5 мм).
- Рамка (5,6 мм) лягає в задню частину, як кришка в пенал: боковини суцільні, шов прихований.
- Спинка лежить прямо на стійках плати (13 мм від лиця дисплея); радіатор виходить у вікно.
- Ковпачок над Pico защіпається в проріз (4 защіпки). Штекер USB-C лежить під спинкою,
  кабель виходить через отвір 13 × 8 мм за штекером у щілину між корпусом і стіною.
- Гвинти M3 × 8: 4 у кутах (глибокі потаї, у рамку), 2 у нижні стійки плати
  (M3 × 6 або M3 × 8 з шайбою).
- Друк без підтримок: рамка лицем на стіл, задня частина спинкою, ковпачок дахом;
  притискна рамка панелі — порожниста скошена 45° пластина.
- Вікно точно за виміряними рамками екрана (5,6 / 9,2 / 2,9 / 5,6 мм); корпус розширено на
  2,7 мм з боку вузької рамки, тож видима біла рамка однакова ліворуч і праворуч (12,75 мм);
  виїмка під шлейф панелі на нижньому краю.
- Кріплення на стіну: два «ключі» на 140 мм (гвинти виступають зі стіни на ~13 мм);
  до стіни притуляються ковпачок і дві ніжки (`feet.stl`) унизу; кожну
  притягує гвинт M3 × 8 зсередини корпусу (до встановлення рамки).
- Щілина 18 мм під палець до кнопок OSD (вони натискаються вбік).
- Вигляд ззаду: `case/rear.png`.

## Пастка RP2350: таблиця розділів

Якщо на платі лишилась таблиця розділів (`picotool partition info` показує partition 0 з
`00002000`), MicroPython стартує зі зсувом і **файлова система не працює** (`ENODEV`,
`mkfs` → `ENOSPC`): читання йде через трансляцію адрес, запис — за фізичними адресами.
Лікується повним стиранням (видаляє все з флешу):

```bash
picotool erase -a
# плата сама повернеться в BOOTSEL; потім
picotool load -v firmware/micropython-pico2-w-dvi.uf2 && picotool reboot
```
