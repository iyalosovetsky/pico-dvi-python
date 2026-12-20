# Picture from the screen of Kira (the voice assistant, repo house-voice) for the right slot:
# Kira's board tells its bridge on zen4 what it shows ("draw me", music / radio covers, the book card,
# the gallery); the bridge serves a scaled copy, GET /api/screen/tile (bridge/screen.py).
# secrets.py: KIRA_BRIDGE = "http://zen4.lan:8790", KIRA_AUTH = "Bearer <bridge token>".
# The bridge only answers addresses on its allow list (BRIDGE_ALLOW_IPS, here picodvi.lan).
import asyncio
import struct

import framebuf
import requests

import net
import ota
import secrets

POLL_S = 2
FAILS_TO_CLEAR = 3  # bridge unreachable this many times in a row -> drop the picture


class KiraPicture:
    def __init__(self, w, h, radius, bg_rgb, on_change):
        """on_change(fb or None): fb is a framebuf.FrameBuffer w x h (RGB565)."""
        self.w, self.h = w, h
        self.on_change = on_change
        self.url = "%s/api/screen/tile?w=%d&h=%d&r=%d&bg=%02x%02x%02x&have=" % (
            secrets.KIRA_BRIDGE.rstrip("/"), w, h, radius, bg_rgb[0], bg_rgb[1], bg_rgb[2])
        self.headers = {"Authorization": secrets.KIRA_AUTH}
        self.seq = -1  # what is on the tile now (-1: nothing)

    def _clear(self):
        if self.seq != -1:
            self.seq = -1
            self.on_change(None)

    def _poll(self):
        r = requests.get(self.url + str(self.seq), headers=self.headers, timeout=3)
        try:
            if r.status_code == 200:
                body = r.content
                if len(body) != 4 + self.w * self.h * 2:
                    print("kira: bad tile size", len(body))
                    return
                seq = struct.unpack("<I", body[:4])[0]
                buf = bytearray(memoryview(body)[4:])
                body = None
                self.seq = seq
                self.on_change(framebuf.FrameBuffer(buf, self.w, self.h, framebuf.RGB565))
            elif r.status_code == 204:
                self._clear()
            elif r.status_code != 304:
                print("kira: HTTP", r.status_code)
        finally:
            r.close()

    async def run(self):
        fails = 0
        while True:
            if ota.busy or not net.wlan.isconnected():
                await asyncio.sleep(POLL_S)
                continue
            try:
                self._poll()
                fails = 0
            except (OSError, ValueError) as e:
                fails += 1
                print("kira:", repr(e))
                if fails >= FAILS_TO_CLEAR:
                    self._clear()
            await asyncio.sleep(POLL_S)
