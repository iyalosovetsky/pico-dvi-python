#!/usr/bin/env python3
"""Renders the dashboard on the PC with the real device code + host stubs.

Usage: tools/preview.py [out.png] [--scale N]
Shows: clock 14:37:24 on 2026-10-17, battery 76 %, discharging 1840 W, load 612 W, no grid.
--event <kind> [--img <image>]: a screen event of Kira's bridge in the top band
(kind: listening, thinking, reply, card, message, picture, media; the picture scaled
and rounded like the bridge does it, house-voice bridge/screen.py).
"""
import os
import sys
import time
from pathlib import Path

os.environ["TZ"] = "UTC"
time.tzset()

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools" / "hoststub"), str(ROOT / "device" / "lib"), str(ROOT / "device")]

from PIL import Image  # noqa: E402

import picodvi  # noqa: E402
import tz  # noqa: E402
from display import Display  # noqa: E402
from screen import Dashboard  # noqa: E402


def to_png(path, scale):
    w, h = picodvi.size()
    buf = picodvi.framebuffer()
    img = Image.new("RGB", (w, h))
    px = img.load()
    for y in range(h):
        for x in range(w):
            i = 2 * (y * w + x)
            c = buf[i] | (buf[i + 1] << 8)
            r, g, b = (c >> 11) & 31, (c >> 5) & 63, c & 31
            px[x, y] = (r * 255 // 31, g * 255 // 63, b * 255 // 31)
    if scale != 1:
        img = img.resize((w * scale, h * scale), Image.NEAREST)
    img.save(path)


def kira_image(path, ui):
    """The picture as bridge/screen.py serves it: fitted, rounded corners on BG."""
    from PIL import ImageDraw
    import framebuf
    w, h, r = ui.IMG_W, ui.IMG_H, ui.IMG_R
    img = Image.open(path).convert("RGB")
    img = img.resize((240, 280), Image.LANCZOS)  # what Kira's screen shows
    k = min(w / 240, h / 280)
    iw, ih = round(240 * k), round(280 * k)
    img = img.resize((iw, ih), Image.LANCZOS)
    m = Image.new("L", (iw * 4, ih * 4), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, iw * 4 - 1, ih * 4 - 1), radius=r * 4, fill=255)
    m = m.resize((iw, ih), Image.LANCZOS)
    out = Image.new("RGB", (w, h), (14, 17, 22))
    out.paste(img, ((w - iw) // 2, (h - ih) // 2), m)
    buf = bytearray(w * h * 2)
    for i, (rr, gg, bb) in enumerate(out.getdata()):
        v = ((rr >> 3) << 11) | ((gg >> 2) << 5) | (bb >> 3)
        buf[2 * i], buf[2 * i + 1] = v & 0xFF, v >> 8
    return framebuf.FrameBuffer(buf, w, h, framebuf.RGB565)


EVENTS = {
    "listening": {"kind": "talk", "phase": "listening", "head": "", "text": "Слухаю…"},
    "thinking": {"kind": "talk", "phase": "thinking", "head": "Яка буде погода завтра вранці?", "text": "Думаю…"},
    "reply": {"kind": "talk", "phase": "reply", "head": "Яка буде погода завтра вранці?",
              "text": "Завтра вранці хмарно, близько мінус двох, вітер північно-західний, до восьми метрів за "
                      "секунду. Опадів не очікується, а вдень розпогодиться й потеплішає до плюс одного."},
    "card": {"kind": "talk", "phase": "reply", "head": "Скільки надворі?",
             "text": "Надворі мінус чотири, хмарно.",
             "card": {"value": "-4", "unit": "°C", "icon": "cloudy", "caption": "надворі"}},
    "message": {"kind": "message", "head": "Повідомлення",
                "text": "Пральна машина закінчила прання. Не забудь розвісити речі."},
    "picture": {"kind": "picture", "head": "Намалювала", "text": "Намалюй кота-космонавта на шматку піци"},
    "media": {"kind": "media", "head": "Океан Ельзи", "text": "Без бою"},
}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    scale = 2
    if "--scale" in sys.argv:
        scale = int(sys.argv[sys.argv.index("--scale") + 1])
        args = [a for a in args if a != str(scale)]
    out = args[0] if args else str(ROOT / "preview.png")

    d = Display(rom=str(ROOT / "romfs"))
    ui = Dashboard(d)
    ui.draw_all()
    utc = time.mktime((2026, 10, 17, 11, 37, 24, 0, 0, 0))
    ui.set_wifi(True, -58)
    ui.set_time(tz.localtime(utc), True)
    ui.set_battery(76, charging=False)
    ui.set_power(1840, charging=False)
    ui.set_load(612)
    ui.set_grid(False)
    ui.set_mqtt(True)
    ui.set_weather("partlycloudy", 11.2)
    if "--event" in sys.argv:
        kind = sys.argv[sys.argv.index("--event") + 1]
        args = [a for a in args if a != kind]
        fb = None
        if "--img" in sys.argv:
            src = sys.argv[sys.argv.index("--img") + 1]
            args = [a for a in args if a != src]
            fb = kira_image(src, ui)
        out = args[0] if args else str(ROOT / "preview.png")
        ui.set_battery(64, charging=False, volts=52.4)
        ui.set_event(EVENTS[kind], fb)
        ui.animate(0)
    elif "--anim" in sys.argv:
        ui.set_battery(64, charging=False, volts=52.4)
        ui.set_warning(None)
        ui.animate(int(sys.argv[sys.argv.index("--anim") + 1]) if sys.argv[-1].isdigit() else 2400)
    elif "--solar" in sys.argv:
        ui.set_solar(1840, 6.4)
        ui.animate(0)
    else:
        ui.set_warning({"icon": "rainy", "title": "Дощ", "detail": "3,4 мм/год", "when": "о 15:00"})
        ui.animate(0)
    to_png(out, scale)
    print(out)


if __name__ == "__main__":
    main()
