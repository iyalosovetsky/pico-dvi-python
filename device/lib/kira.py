# Subscriber to the screen events of Kira's bridge (repo house-voice, bridge/screen.py): the bridge decides
# what to show (a conversation: what was heard, the reply, a number card; a bot message; a picture; the
# gallery; the cover of what plays) and for how long; we only draw it, with our own fonts (screen.py,
# the top band). Polls GET /api/screen/state?have=<seq> every POLL_S (304 -> unchanged); the event's
# picture comes from GET /api/screen/image/<id> already scaled to IMG_W x IMG_H with rounded corners.
# secrets.py: KIRA_BRIDGE = "http://zen4.lan:8790", KIRA_AUTH = "Bearer <bridge token>".
# The bridge only answers addresses on its allow list (BRIDGE_ALLOW_IPS, here picodvi.lan).
#
# Plain socket instead of requests, the picture read straight into two buffers allocated once at start:
# requests' r.content (+ a copy) needs ~50 KB of free heap at once and, after the weather forecast
# fragmented it, the first picture (2026-12-20 11:59) killed the whole dashboard with MemoryError.
import asyncio
import json
import socket

import framebuf

import net
import ota
import secrets

POLL_S = 1
FAILS_TO_CLEAR = 5  # bridge unreachable this many polls in a row -> drop the event


def _read_into(s, mv):
    got = 0
    while got < len(mv):
        n = s.readinto(mv[got:])
        if not n:
            raise OSError("short read %d/%d" % (got, len(mv)))
        got += n


class KiraEvents:
    def __init__(self, img_w, img_h, radius, bg_rgb, on_event):
        """on_event(ev, fb): ev is the bridge's event dict or None, fb its picture
        (framebuf.FrameBuffer img_w x img_h, RGB565) or None."""
        self.w, self.h = img_w, img_h
        self.on_event = on_event
        url = secrets.KIRA_BRIDGE.rstrip("/")
        assert url.startswith("http://")
        self.host, _, port = url[7:].split("/")[0].partition(":")
        self.port = int(port or 80)
        self.img_q = "?w=%d&h=%d&r=%d&bg=%02x%02x%02x" % (img_w, img_h, radius, bg_rgb[0], bg_rgb[1], bg_rgb[2])
        self.auth = secrets.KIRA_AUTH
        self.bufs = [bytearray(img_w * img_h * 2), bytearray(img_w * img_h * 2)]
        self.fbs = [framebuf.FrameBuffer(b, img_w, img_h, framebuf.RGB565) for b in self.bufs]
        self.back = 0
        self.addr = None
        self.seq = -1
        self.img = None  # id of the picture in the front buffer
        self.shown = False

    def _get(self, path):
        """(socket, code, content length); the caller reads the body and closes."""
        if self.addr is None:
            self.addr = socket.getaddrinfo(self.host, self.port)[0][-1]
        s = socket.socket()
        try:
            s.settimeout(3)
            s.connect(self.addr)
            s.write(("GET %s HTTP/1.0\r\nHost: %s\r\nAuthorization: %s\r\n\r\n"
                     % (path, self.host, self.auth)).encode())
            status = s.readline().split()
            code = int(status[1]) if len(status) > 1 else 0
            length = -1
            while True:
                h = s.readline()
                if not h or h == b"\r\n":
                    break
                if h[:15].lower() == b"content-length:":
                    length = int(h[15:])
            return s, code, length
        except Exception:
            s.close()
            raise

    def _image(self, iid):
        """Fetches picture iid into the back buffer; returns its framebuf or None."""
        s, code, length = self._get("/api/screen/image/%s%s" % (iid, self.img_q))
        try:
            if code != 200 or length != self.w * self.h * 2:
                print("kira: image", iid, code, length)
                return None
            _read_into(s, memoryview(self.bufs[self.back]))
        finally:
            s.close()
        fb = self.fbs[self.back]
        self.back ^= 1
        return fb

    def _poll(self):
        s, code, length = self._get("/api/screen/state?have=%d" % self.seq)
        try:
            if code == 304:
                return
            if code != 200 or not 0 < length < 4096:
                print("kira: state", code, length)
                return
            body = bytearray(length)
            _read_into(s, memoryview(body))
        finally:
            s.close()
        st = json.loads(body)
        body = None
        ev = st if st.get("kind") else None
        fb = None
        if ev is not None and ev.get("img"):
            if ev["img"] == self.img:
                fb = self.fbs[self.back ^ 1]
            else:
                fb = self._image(ev["img"])
                if fb is None:
                    return  # keep the old seq: the next poll tries again
                self.img = ev["img"]
        self.seq = st["seq"]
        if ev is None and not self.shown:
            return
        self.shown = ev is not None
        self.on_event(ev, fb)

    async def run(self):
        fails = 0
        while True:
            if ota.busy or not net.wlan.isconnected():
                await asyncio.sleep(POLL_S)
                continue
            try:
                self._poll()
                fails = 0
            except Exception as e:  # never let the band take the dashboard down
                fails += 1
                self.addr = None
                print("kira:", repr(e))
                if fails >= FAILS_TO_CLEAR and self.shown:
                    self.shown = False
                    self.seq = -1
                    self.on_event(None, None)
            await asyncio.sleep(POLL_S)
