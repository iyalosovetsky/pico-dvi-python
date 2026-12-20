# Mirror of the screen of Kira (the voice assistant, repo house-voice) in the right slot: while Kira's
# screen shows anything but her screensaver (a conversation, a number card, a bot message, a picture,
# a cover, another page) it pushes the dashboard's own right-slot content (solar, weather warning,
# animation) out, until Kira is back on the screensaver. Kira's board renders its screen and sends it
# to its bridge on zen4 (screen_mirror.h); we poll GET /api/screen/tile (bridge/screen.py):
# 200 -> new frame, 304 -> same, 204 -> screensaver (our own content).
# secrets.py: KIRA_BRIDGE = "http://zen4.lan:8790", KIRA_AUTH = "Bearer <bridge token>".
# The bridge only answers addresses on its allow list (BRIDGE_ALLOW_IPS, here picodvi.lan).
#
# Plain socket instead of requests, read straight into two buffers allocated once at start:
# requests' r.content (+ a copy) needs ~50 KB of free heap at once and, after the weather forecast
# fragmented it, the first picture (2026-12-20 11:59) killed the whole dashboard with MemoryError.
import asyncio
import socket
import struct

import framebuf

import net
import ota
import secrets

POLL_S = 2
FAILS_TO_CLEAR = 3  # bridge unreachable this many times in a row -> drop the picture


def _read_into(s, mv):
    got = 0
    while got < len(mv):
        n = s.readinto(mv[got:])
        if not n:
            raise OSError("short read %d/%d" % (got, len(mv)))
        got += n


class KiraPicture:
    def __init__(self, w, h, radius, bg_rgb, on_change):
        """on_change(fb or None): fb is a framebuf.FrameBuffer w x h (RGB565)."""
        self.w, self.h = w, h
        self.on_change = on_change
        url = secrets.KIRA_BRIDGE.rstrip("/")
        assert url.startswith("http://")
        hostport = url[7:].split("/")[0]
        self.host, _, port = hostport.partition(":")
        self.port = int(port or 80)
        self.path = "/api/screen/tile?w=%d&h=%d&r=%d&bg=%02x%02x%02x&have=" % (
            w, h, radius, bg_rgb[0], bg_rgb[1], bg_rgb[2])
        self.auth = secrets.KIRA_AUTH
        # two buffers: the new picture goes into the one not on screen
        self.bufs = [bytearray(w * h * 2), bytearray(w * h * 2)]
        self.fbs = [framebuf.FrameBuffer(b, w, h, framebuf.RGB565) for b in self.bufs]
        self.back = 0
        self.seq_buf = bytearray(4)
        self.addr = None
        self.seq = -1  # what is on the tile now (-1: nothing)

    def _clear(self):
        if self.seq != -1:
            self.seq = -1
            self.on_change(None)

    def _poll(self):
        if self.addr is None:
            self.addr = socket.getaddrinfo(self.host, self.port)[0][-1]
        s = socket.socket()
        try:
            s.settimeout(3)
            s.connect(self.addr)
            s.write(("GET %s%d HTTP/1.0\r\nHost: %s\r\nAuthorization: %s\r\n\r\n"
                     % (self.path, self.seq, self.host, self.auth)).encode())
            status = s.readline().split()
            code = int(status[1]) if len(status) > 1 else 0
            length = -1
            while True:
                h = s.readline()
                if not h or h == b"\r\n":
                    break
                if h[:15].lower() == b"content-length:":
                    length = int(h[15:])
            if code == 200:
                if length != 4 + self.w * self.h * 2:
                    print("kira: bad tile size", length)
                    return
                _read_into(s, memoryview(self.seq_buf))
                _read_into(s, memoryview(self.bufs[self.back]))
                self.seq = struct.unpack("<I", self.seq_buf)[0]
                fb = self.fbs[self.back]
                self.back ^= 1
                self.on_change(fb)
            elif code == 204:
                self._clear()
            elif code != 304:
                print("kira: HTTP", code)
        finally:
            s.close()

    async def run(self):
        fails = 0
        while True:
            if ota.busy or not net.wlan.isconnected():
                await asyncio.sleep(POLL_S)
                continue
            try:
                self._poll()
                fails = 0
            except Exception as e:  # never let the tile take the dashboard down
                fails += 1
                self.addr = None
                print("kira:", repr(e))
                if fails >= FAILS_TO_CLEAR:
                    self._clear()
            await asyncio.sleep(POLL_S)
