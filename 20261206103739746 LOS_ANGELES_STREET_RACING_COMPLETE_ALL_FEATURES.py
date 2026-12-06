import sys

# ONE-FILE TABRIZ ONLINE SERVER MODE
# Run this same file with: python LOS_ANGELES_STREET_RACING_COMPLETE.py --server
# On a public Python host, expose PORT over HTTPS (recommended via host proxy).
if "--server" in sys.argv:
    import json as _srv_json
    import os as _srv_os
    import re as _srv_re
    import time as _srv_time
    import uuid as _srv_uuid
    import threading as _srv_threading
    from http.server import BaseHTTPRequestHandler as _SrvBaseHandler, ThreadingHTTPServer as _SrvHTTPServer
    from urllib.parse import urlparse as _srv_urlparse, parse_qs as _srv_parse_qs

    _SRV_HOST = "0.0.0.0"
    _SRV_PORT = int(_srv_os.environ.get("PORT", "8765"))
    _SRV_ONLINE_TTL = 25
    _SRV_REQUEST_TTL = 180
    _srv_players = {}
    _srv_requests = {}
    _srv_lock = _srv_threading.RLock()

    def _srv_clean(value, limit, fallback):
        value = str(value or "")
        value = "".join(ch for ch in value if ch.isalnum() or ch in " _-.")
        return value.strip()[:limit] or fallback

    def _srv_prune():
        now = _srv_time.time()
        for pid in [pid for pid, item in _srv_players.items() if now-item["last_seen"] > _SRV_ONLINE_TTL]:
            _srv_players.pop(pid, None)
        for rid in [rid for rid, item in _srv_requests.items() if now-item["created"] > _SRV_REQUEST_TTL]:
            _srv_requests.pop(rid, None)

    class _TabrizEmbeddedHandler(_SrvBaseHandler):
        server_version = "TabrizRacing/1.0"
        def log_message(self, fmt, *args):
            return  # Do not log request addresses or personal metadata.
        def send_json(self, status, payload):
            raw = _srv_json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(raw)
        def read_json(self):
            try:
                length = min(int(self.headers.get("Content-Length", "0")), 8192)
                return _srv_json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            except Exception:
                return {}
        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()
        def do_GET(self):
            parsed = _srv_urlparse(self.path)
            query = _srv_parse_qs(parsed.query)
            pid = str((query.get("player_id") or [""])[0])[:64]
            with _srv_lock:
                _srv_prune()
                if parsed.path == "/health":
                    return self.send_json(200, {"ok": True, "service": "TABRIZ ONLINE"})
                if parsed.path == "/players":
                    if pid in _srv_players: _srv_players[pid]["last_seen"] = _srv_time.time()
                    listing = [{"player_id": key, "nickname": val["nickname"], "car": val["car"], "status": "ONLINE"}
                               for key, val in _srv_players.items() if key != pid]
                    listing.sort(key=lambda item: item["nickname"].casefold())
                    return self.send_json(200, {"players": listing[:30]})
                if parsed.path == "/requests":
                    if pid in _srv_players: _srv_players[pid]["last_seen"] = _srv_time.time()
                    incoming = []
                    for rid, req in _srv_requests.items():
                        if req["to_id"] == pid and req["status"] == "pending":
                            incoming.append({"request_id": rid, "from_nickname": _srv_players.get(req["from_id"], {}).get("nickname", "Player")})
                    return self.send_json(200, {"requests": incoming[:10]})
                if parsed.path == "/outgoing":
                    outgoing = []
                    for rid, req in _srv_requests.items():
                        if req["from_id"] == pid:
                            outgoing.append({"request_id": rid, "status": req["status"],
                                             "to_nickname": _srv_players.get(req["to_id"], {}).get("nickname", "Player"),
                                             "room_id": req.get("room_id", "")})
                    return self.send_json(200, {"requests": outgoing[-10:]})
            return self.send_json(404, {"error": "not found"})
        def do_POST(self):
            parsed = _srv_urlparse(self.path)
            data = self.read_json()
            now = _srv_time.time()
            with _srv_lock:
                _srv_prune()
                if parsed.path == "/join":
                    pid = str(data.get("player_id", ""))[:64]
                    if not _srv_re.fullmatch(r"[a-fA-F0-9-]{16,64}", pid):
                        return self.send_json(400, {"error": "invalid player id"})
                    _srv_players[pid] = {"nickname": _srv_clean(data.get("nickname"), 16, "Racer"),
                                         "car": _srv_clean(data.get("car"), 48, "Racing car"),
                                         "city": "tabriz", "last_seen": now}
                    return self.send_json(200, {"ok": True, "message": "Joined Tabriz lobby."})
                if parsed.path == "/leave":
                    pid = str(data.get("player_id", ""))[:64]
                    _srv_players.pop(pid, None)
                    for rid in [rid for rid, req in _srv_requests.items() if pid in (req["from_id"], req["to_id"])]:
                        _srv_requests.pop(rid, None)
                    return self.send_json(200, {"ok": True, "message": "You left the online lobby."})
                if parsed.path == "/request":
                    source, target = str(data.get("from_id", ""))[:64], str(data.get("to_id", ""))[:64]
                    if source == target or source not in _srv_players or target not in _srv_players:
                        return self.send_json(400, {"error": "player is no longer online"})
                    if any(req["from_id"] == source and req["to_id"] == target and req["status"] == "pending" for req in _srv_requests.values()):
                        return self.send_json(200, {"ok": True, "message": "A request is already pending."})
                    rid = _srv_uuid.uuid4().hex
                    _srv_requests[rid] = {"from_id": source, "to_id": target, "status": "pending", "created": now}
                    return self.send_json(200, {"ok": True, "message": "Race request sent."})
                if parsed.path == "/respond":
                    pid, rid = str(data.get("player_id", ""))[:64], str(data.get("request_id", ""))[:64]
                    req = _srv_requests.get(rid)
                    if not req or req["to_id"] != pid or req["status"] != "pending":
                        return self.send_json(404, {"error": "request expired"})
                    req["status"] = "accepted" if bool(data.get("accept")) else "declined"
                    req["room_id"] = _srv_uuid.uuid4().hex[:10].upper() if req["status"] == "accepted" else ""
                    message = ("Request accepted. Room code: " + req["room_id"] if req["status"] == "accepted" else "Request declined.")
                    return self.send_json(200, {"ok": True, "message": message, "room_id": req["room_id"]})
            return self.send_json(404, {"error": "not found"})

    print("TABRIZ ONLINE server listening on port", _SRV_PORT)
    print("Health endpoint: /health")
    print("Use a public HTTPS host/proxy for players outside this machine.")
    _SrvHTTPServer((_SRV_HOST, _SRV_PORT), _TabrizEmbeddedHandler).serve_forever()
    raise SystemExit(0)

try:
    import pygame
except ImportError:
    print("Pygame is not installed. In PyCharm, open Terminal and run: python -m pip install pygame")
    print("Then run this game again with the same Python interpreter.")
    raise SystemExit(1)

import random
import math
import json
import os
import datetime
import shutil
from functools import lru_cache

# ============================================================
# CROSS-PLATFORM DISPLAY INITIALIZATION
# ============================================================

WIDTH = 1000
HEIGHT = 700
FPS = 60

try:
    pygame.init()
    try:
        pygame.font.init()
    except Exception:
        pass
except Exception as init_error:
    print("Pygame could not initialize:", init_error)
    print("Check that Pygame is installed in the Python environment used to run this file.")
    raise SystemExit(1)

# Draw on a logical canvas, but use the full device display on phones.
# Desktop remains resizable; iOS/Android try fullscreen first so the game is
# not trapped in a small embedded window.
_IS_MOBILE_PLATFORM = sys.platform in ("ios", "android")
_DISPLAY_FLAGS = 0
_DISPLAY_SURFACE = None
if _IS_MOBILE_PLATFORM:
    try:
        _DISPLAY_FLAGS = pygame.FULLSCREEN
        _DISPLAY_SURFACE = pygame.display.set_mode((0, 0), _DISPLAY_FLAGS)
    except Exception:
        _DISPLAY_FLAGS = 0
        try:
            _DISPLAY_SURFACE = pygame.display.set_mode((WIDTH, HEIGHT))
        except Exception as display_error:
            print("Pygame could not create a fullscreen mobile display:", display_error)
            raise SystemExit(1)
else:
    try:
        _DISPLAY_FLAGS = pygame.RESIZABLE
        _DISPLAY_SURFACE = pygame.display.set_mode((WIDTH, HEIGHT), _DISPLAY_FLAGS)
    except Exception:
        _DISPLAY_FLAGS = 0
        try:
            _DISPLAY_SURFACE = pygame.display.set_mode((WIDTH, HEIGHT))
        except Exception as display_error:
            print("Pygame could not create a display:", display_error)
            print("On desktop, try running the file from PyCharm or a terminal with a graphical session.")
            raise SystemExit(1)

SCREEN = pygame.Surface((WIDTH, HEIGHT)).convert()
pygame.display.set_caption("LOS ANGELES STREET RACING - SEASONAL EDITION")

def _display_size():
    """Return the real display surface size, with safe fallbacks."""
    try:
        surface = pygame.display.get_surface()
        if surface is not None:
            w, h = surface.get_size()
            if w > 0 and h > 0:
                return int(w), int(h)
    except Exception:
        pass
    return WIDTH, HEIGHT

def _fit_rect():
    """Calculate an aspect-preserving destination rectangle for the game canvas."""
    window_w, window_h = _display_size()
    scale = min(window_w / float(WIDTH), window_h / float(HEIGHT))
    view_w = max(1, int(WIDTH * scale))
    view_h = max(1, int(HEIGHT * scale))
    return window_w, window_h, pygame.Rect((window_w-view_w)//2, (window_h-view_h)//2, view_w, view_h)

_PRESENT_CACHE_SIZE = None
_PRESENT_CACHE_SURFACE = None

def present_frame():
    """Scale the logical canvas to the full available device window."""
    global _PRESENT_CACHE_SIZE, _PRESENT_CACHE_SURFACE
    try:
        target = pygame.display.get_surface()
        if target is None:
            return
        window_w, window_h, dest = _fit_rect()
        target.fill((7, 9, 17))
        if dest.size == (WIDTH, HEIGHT):
            target.blit(SCREEN, dest.topleft)
        else:
            # Reuse the scaled surface instead of allocating one every frame.
            if _PRESENT_CACHE_SIZE != dest.size or _PRESENT_CACHE_SURFACE is None:
                _PRESENT_CACHE_SURFACE = pygame.Surface(dest.size).convert()
                _PRESENT_CACHE_SIZE = dest.size
            pygame.transform.scale(SCREEN, dest.size, _PRESENT_CACHE_SURFACE)
            target.blit(_PRESENT_CACHE_SURFACE, dest.topleft)
        pygame.display.flip()
    except (pygame.error, AttributeError, TypeError):
        try:
            pygame.display.flip()
        except Exception:
            pass

def _logical_position(px, py):
    """Convert physical window coordinates to the fixed 1000x700 game canvas."""
    window_w, window_h, dest = _fit_rect()
    if not dest.collidepoint(int(px), int(py)):
        return (-10000, -10000)
    gx = int((float(px) - dest.x) * WIDTH / max(1, dest.width))
    gy = int((float(py) - dest.y) * HEIGHT / max(1, dest.height))
    return max(0, min(WIDTH-1, gx)), max(0, min(HEIGHT-1, gy))

def logical_touch_position(normalized_x, normalized_y):
    """Convert normalized multitouch coordinates into logical game coordinates."""
    window_w, window_h = _display_size()
    return _logical_position(float(normalized_x) * window_w,
                             float(normalized_y) * window_h)

def logical_mouse_position(position):
    """Convert mouse/touch-synthesized mouse coordinates to logical coordinates."""
    try:
        return _logical_position(position[0], position[1])
    except Exception:
        return (-10000, -10000)

def toggle_desktop_fullscreen():
    """Toggle desktop fullscreen; mobile platforms stay fullscreen."""
    global _DISPLAY_FLAGS, _DISPLAY_SURFACE
    if _IS_MOBILE_PLATFORM:
        return
    try:
        current = pygame.display.get_surface()
        is_fullscreen = bool(current and (current.get_flags() & pygame.FULLSCREEN))
        if is_fullscreen:
            _DISPLAY_FLAGS = pygame.RESIZABLE
            _DISPLAY_SURFACE = pygame.display.set_mode((WIDTH, HEIGHT), _DISPLAY_FLAGS)
        else:
            _DISPLAY_FLAGS = pygame.FULLSCREEN
            try:
                _DISPLAY_SURFACE = pygame.display.set_mode((0, 0), _DISPLAY_FLAGS)
            except Exception:
                _DISPLAY_SURFACE = pygame.display.set_mode((WIDTH, HEIGHT), _DISPLAY_FLAGS)
    except Exception:
        try:
            _DISPLAY_FLAGS = 0
            _DISPLAY_SURFACE = pygame.display.set_mode((WIDTH, HEIGHT), 0)
        except Exception:
            pass

CLOCK = pygame.time.Clock()

# Colors
WHITE = (245, 245, 245)
BLACK = (15, 18, 25)
GRAY = (65, 70, 78)
DARK_GRAY = (35, 39, 46)
GREEN = (35, 115, 65)
YELLOW = (255, 215, 60)
RED = (235, 65, 65)
BLUE = (55, 145, 255)
CYAN = (50, 220, 230)
ORANGE = (255, 145, 45)
BABY_PINK = (255, 182, 193)
BABY_BLUE = (173, 216, 230)
PASTEL_PURPLE = (205, 180, 219)
PASTEL_MINT = (181, 234, 215)
PASTEL_PEACH = (255, 218, 185)
PASTEL_YELLOW = (255, 245, 180)
DARK_CHERRY = (92, 12, 38)

def easter_sunday(year):
    """Return Gregorian Easter Sunday using the Meeus/Jones/Butcher algorithm."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return datetime.date(year, month, day)


def get_calendar_event(today=None):
    """Choose an automatic seasonal theme from the device's Gregorian date."""
    today = today or datetime.date.today()
    year = today.year
    easter = easter_sunday(year)
    events = [
        (datetime.date(year, 2, 12), datetime.date(year, 2, 15), "VALENTINE'S DAY", (255, 105, 160)),
        (datetime.date(year, 3, 17), datetime.date(year, 3, 17), "ST. PATRICK'S DAY", (100, 220, 130)),
        (easter - datetime.timedelta(days=3), easter + datetime.timedelta(days=1), "EASTER", (205, 180, 245)),
        (datetime.date(year, 10, 25), datetime.date(year, 11, 1), "HALLOWEEN", (255, 145, 55)),
        (datetime.date(year, 12, 15), datetime.date(year, 12, 26), "CHRISTMAS", (80, 220, 150)),
        (datetime.date(year, 12, 30), datetime.date(year + 1, 1, 2), "NEW YEAR", (255, 215, 80)),
    ]
    # New Year window crosses the calendar-year boundary.
    if today.month == 1 and today.day <= 2:
        return "NEW YEAR", (255, 215, 80)
    for start, end, name, colour in events:
        if start <= today <= end:
            return name, colour
    return "", CYAN


def get_season_palette(today=None):
    """Return a coordinated background palette for the current real-world event."""
    event, accent = get_calendar_event(today)
    palettes = {
        "VALENTINE'S DAY": ((38, 17, 35), (76, 25, 55)),
        "ST. PATRICK'S DAY": ((13, 37, 29), (24, 78, 48)),
        "EASTER": ((38, 31, 58), (75, 58, 105)),
        "HALLOWEEN": ((30, 18, 35), (78, 35, 28)),
        "CHRISTMAS": ((12, 38, 39), (24, 76, 65)),
        "NEW YEAR": ((17, 24, 54), (55, 42, 93)),
    }
    return palettes.get(event, ((15, 20, 32), (27, 38, 57))), event, accent


@lru_cache(maxsize=128)
def make_font(size, bold=True):
    """Use Pygame's built-in font; avoids system-font lookup via subprocess on iOS."""
    font = pygame.font.Font(None, size)
    font.set_bold(bold)
    return font


@lru_cache(maxsize=64)
def make_menu_font(size, bold=False, italic=False):
    """Try a clean modern menu font, then safely fall back on iOS/Pygame."""
    font_path = None
    for family in ("Montserrat", "Avenir Next", "Arial"):
        try:
            font_path = pygame.font.match_font(family, bold=bold, italic=italic)
        except Exception:
            font_path = None
        if font_path:
            break
    font = pygame.font.Font(font_path, size) if font_path else pygame.font.Font(None, size)
    font.set_bold(bold)
    font.set_italic(italic)
    return font


MENU_TITLE_FONT = make_menu_font(68, bold=True, italic=True)
MENU_SUBTITLE_FONT = make_menu_font(25, bold=True)
MENU_BUTTON_FONT = make_menu_font(16, bold=True)
MENU_SMALL_FONT = make_menu_font(17, bold=True)
MENU_TINY_FONT = make_menu_font(13, bold=True)


def build_luxury_menu_background():
    """Create an original neon coastal sunset backdrop with a Vice-City-at-dusk mood."""
    bg = pygame.Surface((WIDTH, HEIGHT)).convert()

    # Rich tropical sunset: violet night above, hot pink and orange at the horizon.
    stops = [
        (0.00, (28, 22, 65)),
        (0.22, (77, 40, 105)),
        (0.48, (174, 65, 116)),
        (0.68, (246, 112, 111)),
        (0.83, (255, 166, 112)),
        (1.00, (76, 48, 83)),
    ]
    for y in range(HEIGHT):
        t = y / max(1, HEIGHT - 1)
        for i in range(len(stops) - 1):
            if stops[i][0] <= t <= stops[i + 1][0]:
                t0, c0 = stops[i]
                t1, c1 = stops[i + 1]
                f = (t - t0) / max(0.0001, t1 - t0)
                colour = tuple(int(c0[k] * (1 - f) + c1[k] * f) for k in range(3))
                break
        pygame.draw.line(bg, colour, (0, y), (WIDTH, y))

    # Soft luminous sun and atmospheric haze.
    haze = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    for radius, alpha in ((245, 9), (195, 13), (145, 18), (105, 25)):
        pygame.draw.circle(haze, (255, 177, 142, alpha), (505, 365), radius)
    bg.blit(haze, (0, 0))
    pygame.draw.circle(bg, (255, 206, 164), (505, 355), 83)
    pygame.draw.circle(bg, (255, 220, 184), (505, 355), 73)
    # Horizontal sunset cuts across the sun, a graphic retro sunset treatment.
    for y, h in ((365, 5), (378, 7), (394, 9), (413, 12)):
        pygame.draw.rect(bg, (232, 119, 130), (420, y, 170, h))

    # Layered distant clouds, softly streaked across the sky.
    cloud_layer = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    cloud_specs = [
        (80, 175, 180, 18), (260, 220, 220, 15), (720, 185, 240, 18),
        (850, 255, 190, 13), (145, 285, 210, 12), (570, 125, 185, 10),
    ]
    for x, y, w, h in cloud_specs:
        pygame.draw.ellipse(cloud_layer, (255, 172, 190, 38), (x, y, w, h))
        pygame.draw.ellipse(cloud_layer, (255, 207, 183, 26), (x + 25, y - 5, int(w * .65), h))
    bg.blit(cloud_layer, (0, 0))

    # Distant coastal skyline with varied silhouettes and illuminated windows.
    pygame.draw.polygon(bg, (68, 43, 82), [
        (0, 390), (75, 365), (150, 385), (235, 350), (315, 378),
        (410, 340), (500, 372), (610, 345), (700, 378), (810, 345),
        (900, 372), (1000, 350), (1000, 505), (0, 505)
    ])
    buildings = [
        (12, 340, 58, 135), (78, 315, 65, 160), (151, 360, 48, 115),
        (208, 300, 75, 190), (292, 330, 58, 160), (360, 275, 72, 220),
        (442, 325, 55, 170), (510, 290, 82, 205), (603, 335, 60, 160),
        (675, 305, 66, 190), (750, 345, 58, 150), (820, 285, 76, 210),
        (905, 325, 72, 175), (965, 355, 35, 145)
    ]
    for idx, (x, y, w, h) in enumerate(buildings):
        shade = (37 + (idx % 3) * 7, 31, 68 + (idx % 4) * 5)
        pygame.draw.rect(bg, shade, (x, y, w, h))
        pygame.draw.rect(bg, (221, 112, 145), (x, y, w, 3))
        # Art-deco stepped roof details.
        if idx % 3 == 0:
            pygame.draw.rect(bg, (49, 35, 67), (x + w // 3, y - 12, w // 3, 12))
        for wy in range(y + 13, y + h - 7, 18):
            for wx in range(x + 8, x + w - 5, 13):
                if ((wx * 5 + wy * 3 + idx) % 9) < 4:
                    win = (255, 190, 135) if (wx + wy) % 3 else (255, 132, 174)
                    pygame.draw.rect(bg, win, (wx, wy, 4, 7))

    # Low waterfront strip and reflected sunset shimmer.
    pygame.draw.rect(bg, (50, 39, 72), (0, 470, WIDTH, 62))
    for i in range(42):
        x = (i * 83 + 17) % WIDTH
        y = 474 + (i * 19) % 48
        length = 12 + (i * 7) % 42
        pygame.draw.line(bg, (255, 164, 155), (x, y), (min(WIDTH - 1, x + length), y), 1)

    # Decorative palm trees framing the view, with layered fronds.
    def palm(px, py, scale, flip=1):
        crown = (int(px + flip * 9 * scale), int(py - 126 * scale))
        trunk_end = (int(px), int(py + 55 * scale))
        pygame.draw.line(bg, (28, 24, 43), trunk_end, crown, max(3, int(9 * scale)))
        pygame.draw.line(bg, (104, 54, 75), (px - 2 * scale, py + 30 * scale), crown, max(1, int(2 * scale)))
        fronds = [(-78, -24), (-63, -54), (-34, -72), (0, -78), (35, -68), (67, -48), (82, -17), (-18, -37)]
        for dx, dy in fronds:
            ex = int(crown[0] + dx * scale)
            ey = int(crown[1] + dy * scale)
            pygame.draw.line(bg, (24, 25, 43), crown, (ex, ey), max(2, int(6 * scale)))
            # Tiny leaf strokes give each frond a feathery silhouette.
            for step in (0.38, 0.58, 0.76):
                lx = int(crown[0] + dx * scale * step)
                ly = int(crown[1] + dy * scale * step)
                pygame.draw.line(bg, (31, 29, 48), (lx, ly), (lx - int(10 * scale), ly - int(7 * scale)), max(1, int(2 * scale)))
                pygame.draw.line(bg, (31, 29, 48), (lx, ly), (lx + int(10 * scale), ly - int(6 * scale)), max(1, int(2 * scale)))

    palm(48, 455, 1.15, 1)
    palm(945, 450, 1.22, -1)
    palm(175, 475, .63, 1)
    palm(830, 475, .68, -1)

    # Art-deco boulevard foreground with neon edge lighting and perspective lanes.
    pygame.draw.polygon(bg, (22, 23, 38), [(355, 440), (645, 440), (970, 700), (30, 700)])
    pygame.draw.polygon(bg, (42, 31, 52), [(355, 440), (370, 440), (90, 700), (30, 700)])
    pygame.draw.polygon(bg, (42, 31, 52), [(630, 440), (645, 440), (970, 700), (910, 700)])
    pygame.draw.line(bg, (255, 112, 166), (355, 440), (30, 700), 4)
    pygame.draw.line(bg, (255, 112, 166), (645, 440), (970, 700), 4)
    pygame.draw.line(bg, (119, 93, 132), (500, 445), (500, 700), 2)
    for y in (475, 525, 585, 655):
        half = int(5 + (y - 440) * .22)
        pygame.draw.polygon(bg, (255, 197, 180), [
            (500 - half, y), (500 + half, y),
            (500 + half + 3, y + 13), (500 - half - 3, y + 13)
        ])

    # Small neon signs and distant street lights add a lively coastal-night feel.
    for x, y in ((110, 430), (245, 420), (745, 420), (885, 430)):
        pygame.draw.line(bg, (36, 27, 47), (x, y), (x, y + 58), 4)
        pygame.draw.circle(bg, (255, 177, 166), (x, y), 5)
        pygame.draw.circle(bg, (255, 130, 180), (x, y), 10, 1)

    return bg

LUXURY_MENU_BACKGROUND = build_luxury_menu_background()

FONT = make_font(24)
SMALL_FONT = make_font(17)
BIG_FONT = make_font(55)
TITLE_FONT = make_font(75)

# Road configuration
ROAD_LEFT = 230
ROAD_RIGHT = 770
ROAD_WIDTH = ROAD_RIGHT - ROAD_LEFT

LANES = 6
LANE_WIDTH = ROAD_WIDTH // LANES

# Game configuration
TARGET_LAPS = 31
DISTANCE_PER_LAP = 25000

# On-screen controls for touch devices (iPad/iPhone)
TOUCH_BUTTONS = {
    "left": pygame.Rect(24, 565, 92, 92),
    "right": pygame.Rect(128, 565, 92, 92),
    "brake": pygame.Rect(785, 565, 88, 92),
    "gas": pygame.Rect(885, 565, 92, 92),
    "nitro": pygame.Rect(785, 465, 192, 76),
    "cloak": pygame.Rect(785, 385, 92, 62),
    "fly": pygame.Rect(885, 385, 92, 62),
    "pause": pygame.Rect(900, 110, 80, 52),
    "resume": pygame.Rect(390, 390, 220, 72),
}


# ============================================================
# HELPER FUNCTIONS
# ============================================================

@lru_cache(maxsize=2048)
def _cached_text_surface(font, text, color):
    # Text surfaces are immutable after rendering; reuse them across frames.
    return font.render(text, True, color).convert_alpha()


def draw_text(surface, text, font, color, x, y, center=False):
    image = _cached_text_surface(font, str(text), tuple(color))
    rect = image.get_rect()

    if center:
        rect.center = (x, y)
    else:
        rect.topleft = (x, y)

    surface.blit(image, rect)


def draw_bar(surface, x, y, width, height, value, maximum, color):
    pygame.draw.rect(surface, DARK_GRAY, (x, y, width, height), border_radius=5)

    if maximum > 0:
        fill_width = int(width * max(0, min(value / maximum, 1)))
        pygame.draw.rect(
            surface, color,
            (x, y, fill_width, height),
            border_radius=5
        )

    pygame.draw.rect(surface, WHITE, (x, y, width, height), 2, border_radius=5)


# ============================================================
# CLASS: CAR
# ============================================================

class Car:
    # Class variable
    has_fuel = True

    def __init__(self, name, brand, colour, max_speed, acceleration):
        # Attributes
        self.name = name
        self.brand = brand
        self.colour = colour
        self.max_speed = max_speed
        self.acceleration = acceleration

        self.speed = 0
        self.fuel = 100
        self.fuel_distance = 0.0

        self.width = 62
        self.height = 108

        self.rect = pygame.Rect(0, 0, self.width, self.height)

    # Method
    def accelerate(self, dt=1):
        if self.fuel > 0:
            self.speed = min(
                self.max_speed,
                self.speed + self.acceleration * dt
            )

        return f"{self.brand} {self.name} is accelerating!"

    def brake(self, dt=1):
        self.speed = max(0, self.speed - 140 * dt)

    def refuel(self, amount):
        self.fuel = min(100, self.fuel + amount)

    def __str__(self):
        return self.name

    def draw(self, surface, x, y):
        self.rect.topleft = (int(x), int(y))

        # Wheels
        pygame.draw.rect(
            surface, BLACK,
            (x - 5, y + 17, 10, 27),
            border_radius=3
        )
        pygame.draw.rect(
            surface, BLACK,
            (x + self.width - 5, y + 17, 10, 27),
            border_radius=3
        )
        pygame.draw.rect(
            surface, BLACK,
            (x - 5, y + 70, 10, 27),
            border_radius=3
        )
        pygame.draw.rect(
            surface, BLACK,
            (x + self.width - 5, y + 70, 10, 27),
            border_radius=3
        )

        # Car body
        pygame.draw.rect(
            surface, self.colour,
            self.rect,
            border_radius=14
        )

        # Windows
        pygame.draw.rect(
            surface, (30, 45, 65),
            (x + 9, y + 20, 44, 27),
            border_radius=6
        )

        pygame.draw.rect(
            surface, (30, 45, 65),
            (x + 9, y + 58, 44, 24),
            border_radius=5
        )

        # Windshield reflection
        pygame.draw.line(
            surface, (120, 190, 220),
            (x + 13, y + 23),
            (x + 48, y + 23), 2
        )

        # Headlights
        pygame.draw.rect(
            surface, YELLOW,
            (x + 7, y + 3, 13, 7),
            border_radius=3
        )
        pygame.draw.rect(
            surface, YELLOW,
            (x + 42, y + 3, 13, 7),
            border_radius=3
        )

        # Rear lights
        pygame.draw.rect(
            surface, RED,
            (x + 7, y + 96, 13, 7),
            border_radius=3
        )
        pygame.draw.rect(
            surface, RED,
            (x + 42, y + 96, 13, 7),
            border_radius=3
        )

        # Brand stripe
        pygame.draw.line(
            surface, WHITE,
            (x + 5, y + 51),
            (x + 57, y + 51), 2
        )


# ============================================================
# CLASS: PLAYER CAR (INHERITANCE)
# ============================================================

class PlayerCar(Car):

    def __init__(self, name, brand, colour, max_speed, acceleration):
        super().__init__(
            name, brand, colour, max_speed, acceleration
        )

        self.nitro = 100
        self.x = WIDTH // 2 - self.width // 2
        self.y = HEIGHT - 150

        self.base_speed = 0
        self.nitro_active = False
        self.nitro_particles = []
        self.pattern = None
        self.pattern_colour = WHITE
        self.invisible_timer = 0.0
        self.flight_timer = 0.0
        self.invulnerable_timer = 0.0

    def move(self, keys, dt, touch=None):
        touch = touch or {}
        movement_speed = 370 * dt

        if keys[pygame.K_LEFT] or keys[pygame.K_a] or touch.get("left", False):
            self.x -= movement_speed

        if keys[pygame.K_RIGHT] or keys[pygame.K_d] or touch.get("right", False):
            self.x += movement_speed

        self.x = max(
            ROAD_LEFT + 12,
            min(ROAD_RIGHT - self.width - 12, self.x)
        )

        if keys[pygame.K_UP] or keys[pygame.K_w] or touch.get("gas", False):
            self.accelerate(dt)

        elif keys[pygame.K_DOWN] or keys[pygame.K_s] or touch.get("brake", False):
            self.brake(dt)

        else:
            self.speed = max(0, self.speed - 45 * dt)

        # Nitro boost
        self.nitro_active = False

        if (keys[pygame.K_SPACE] or touch.get("nitro", False)) and self.nitro > 0:
            self.nitro_active = True
            self.nitro = max(0, self.nitro - 12 * dt)
            self.speed = min(self.max_speed + 260, self.speed + 330 * dt)
            # Short-lived exhaust sparks for a more dramatic boost effect.
            if len(self.nitro_particles) < 12:
                self.nitro_particles.append([
                    self.x + random.randint(17, 45),
                    self.y + self.height - 2,
                    random.uniform(-35, 35),
                    random.uniform(90, 190),
                    random.randint(8, 16)
                ])
        else:
            self.nitro = min(100, self.nitro + 12 * dt)

        for particle in self.nitro_particles[:]:
            particle[0] += particle[2] * dt
            particle[1] += particle[3] * dt
            particle[4] -= 28 * dt
            if particle[4] <= 0:
                self.nitro_particles.remove(particle)

        if self.fuel <= 0:
            self.speed = max(0, self.speed - 100 * dt)

        self.nitro = max(0, self.nitro)

        self.rect.topleft = (int(self.x), int(self.y))

    def draw(self, surface, x=None, y=None):
        if self.invisible_timer <= 0 and self.flight_timer <= 0:
            super().draw(surface, self.x, self.y)
        else:
            ghost = pygame.Surface((self.width + 12, self.height + 8), pygame.SRCALPHA)
            pygame.draw.rect(ghost, (*self.colour, 105), (6, 4, self.width, self.height), border_radius=14)
            pygame.draw.rect(ghost, (30, 45, 65, 110), (15, 24, 44, 27), border_radius=6)
            surface.blit(ghost, (int(self.x - 6), int(self.y - (24 if self.flight_timer > 0 else 0))))

        if self.pattern and self.invisible_timer <= 0:
            if self.pattern.startswith("dots"):
                for py in range(int(self.y + 14), int(self.y + 92), 19):
                    for px in range(int(self.x + 14), int(self.x + 55), 18):
                        pygame.draw.circle(surface, self.pattern_colour, (px, py), 4)
            elif self.pattern.startswith("stripes"):
                for offset in range(-20, 90, 18):
                    pygame.draw.line(surface, self.pattern_colour,
                                     (int(self.x + 8), int(self.y + offset)),
                                     (int(self.x + 54), int(self.y + offset + 22)), 5)
            elif self.pattern == "cherries":
                pygame.draw.circle(surface, (190, 20, 55), (int(self.x + 22), int(self.y + 55)), 9)
                pygame.draw.circle(surface, (190, 20, 55), (int(self.x + 40), int(self.y + 65)), 9)
                pygame.draw.line(surface, GREEN, (int(self.x + 22), int(self.y + 46)), (int(self.x + 34), int(self.y + 30)), 3)
                pygame.draw.line(surface, GREEN, (int(self.x + 40), int(self.y + 56)), (int(self.x + 34), int(self.y + 30)), 3)
            elif self.pattern == "hearts":
                for hx, hy in ((22, 57), (42, 72)):
                    pygame.draw.circle(surface, self.pattern_colour, (int(self.x + hx - 4), int(self.y + hy)), 5)
                    pygame.draw.circle(surface, self.pattern_colour, (int(self.x + hx + 4), int(self.y + hy)), 5)
                    pygame.draw.polygon(surface, self.pattern_colour, [(int(self.x + hx - 9), int(self.y + hy)), (int(self.x + hx + 9), int(self.y + hy)), (int(self.x + hx), int(self.y + hy + 12))])

        if self.nitro_active:
            flame_points = [
                (self.x + 14, self.y + 105),
                (self.x + 31, self.y + random.randint(125, 145)),
                (self.x + 48, self.y + 105)
            ]

            pygame.draw.polygon(surface, ORANGE, flame_points)

            inner_points = [
                (self.x + 22, self.y + 105),
                (self.x + 31, self.y + 128),
                (self.x + 40, self.y + 105)
            ]

            pygame.draw.polygon(surface, YELLOW, inner_points)

        for px, py, _vx, _vy, radius in self.nitro_particles:
            pygame.draw.circle(
                surface, random.choice((ORANGE, YELLOW, CYAN)),
                (int(px), int(py)), max(1, int(radius))
            )


# ============================================================
# CLASS: DRIVER
# ============================================================

class Driver:

    def __init__(self, name, team, age):
        self.name = name
        self.team = team
        self.age = age
        self.car = None

    def enter_a_car(self, car):
        self.car = car
        return f"{self.name} entered {car.name}!"

    def exit_a_car(self):
        if self.car:
            car_name = self.car.name
            self.car = None
            return f"{self.name} exited {car_name}!"

        return "The driver is not in a car."

    def __str__(self):
        return f"{self.name} - {self.team}"


# ============================================================
# CLASS: TRAFFIC CAR
# ============================================================

class TrafficCar(Car):

    # All traffic cars use soft pastel shades, including the three requested.
    TRAFFIC_COLOURS = [
        BABY_PINK, BABY_BLUE, PASTEL_PURPLE,
        PASTEL_MINT, PASTEL_PEACH, PASTEL_YELLOW,
        (196, 205, 225), (220, 198, 220)
    ]

    def __init__(self, lane):
        colour = random.choice(self.TRAFFIC_COLOURS)

        super().__init__(
            "Traffic",
            "Unknown",
            colour,
            300,
            0
        )

        self.width = 58  # 58
        self.height = 100  # 100

        self.lane = lane
        self.x = (
            ROAD_LEFT + lane * LANE_WIDTH
            + (LANE_WIDTH - self.width) // 2
        )

        self.y = random.randint(-300, -110)
        self.speed = random.randint(35, 110)

        self.rect = pygame.Rect(
            self.x, self.y, self.width, self.height
        )

    def update(self, road_speed, dt):
        self.y += (road_speed - self.speed) * dt
        self.rect.topleft = (int(self.x), int(self.y))

    def draw(self, surface):
        super().draw(surface, self.x, self.y)


# ============================================================
# CLASS: COIN
# ============================================================

class Coin:
    def __init__(self):
        self.radius = 13
        self.lane = random.randrange(LANES)
        self.x = ROAD_LEFT + self.lane * LANE_WIDTH + LANE_WIDTH // 2
        self.y = -30
        self.rect = pygame.Rect(self.x - self.radius, self.y - self.radius,
                                self.radius * 2, self.radius * 2)
        self.spin = 0

    def update(self, road_speed, dt):
        self.y += (road_speed + 150) * dt
        self.spin += 8 * dt
        self.rect.center = (int(self.x), int(self.y))

    def draw(self, surface):
        width = max(4, int(self.radius * abs(math.cos(self.spin))))
        pygame.draw.ellipse(surface, (255, 205, 35),
                            (self.x - width, self.y - self.radius,
                             width * 2, self.radius * 2))
        pygame.draw.ellipse(surface, (255, 239, 130),
                            (self.x - max(2, width // 2), self.y - 8,
                             max(4, width), 16), 2)


# ============================================================
# CLASS: WEATHER
# ============================================================

class Weather:
    MODES = ("CLEAR", "RAIN", "SNOW", "FOG", "NIGHT", "CLOUDY", "STORM", "SUNSET", "SUNRISE")

    def __init__(self, mode=None):
        self.mode = mode if mode in self.MODES else "CLEAR"
        self.particles = []
        self.spawn_accumulator = 0.0
        self.elapsed = 0.0
        self.snow_layer_timer = 0.0
        self.snow_layers = 0
        self.santa_active = False
        self.santa_x = -180.0
        self.santa_y = 115.0
        self.santa_done = False
        self.puddles = []
        # Reuse full-screen weather overlays instead of allocating them every frame.
        self.rain_tint = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        self.rain_tint.fill((80, 105, 145, 22))
        self.fog_overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        self.fog_overlay.fill((190, 205, 215, 48))
        for band in range(3):
            y = 125 + band * 190
            pygame.draw.ellipse(self.fog_overlay, (225, 232, 235, 26), (-80, y, WIDTH + 160, 80))
        self.night_overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        self.night_overlay.fill((5, 10, 35, 82))
        self.mood_overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        mood_tints = {
            "CLOUDY": (85, 95, 115, 34), "STORM": (28, 35, 58, 90),
            "SUNSET": (255, 105, 45, 38), "SUNRISE": (255, 175, 105, 28)
        }
        if self.mode in mood_tints:
            self.mood_overlay.fill(mood_tints[self.mode])
        if self.mode == "RAIN":
            for _ in range(3):
                self.puddles.append([random.randint(ROAD_LEFT + 25, ROAD_RIGHT - 25),
                                     random.randint(0, HEIGHT), random.uniform(0.75, 1.25)])

    def update(self, dt):
        self.elapsed += dt
        if self.mode not in ("RAIN", "SNOW"):
            return
        self.spawn_accumulator += dt
        # A capped particle pool prevents weather effects from overloading mobile GPUs.
        interval = 0.055 if self.mode == "RAIN" else 0.16
        max_particles = 12 if self.mode == "RAIN" else 8
        while self.spawn_accumulator >= interval and len(self.particles) < max_particles:
            self.spawn_accumulator -= interval
            self.particles.append([
                random.randint(0, WIDTH), random.randint(-20, 0),
                random.uniform(-75, -30) if self.mode == "RAIN" else random.uniform(-18, 18),
                random.uniform(430, 650) if self.mode == "RAIN" else random.uniform(55, 105),
                random.randint(7, 13) if self.mode == "RAIN" else random.randint(2, 4)
            ])
        alive = []
        for particle in self.particles:
            particle[0] += particle[2] * dt
            particle[1] += particle[3] * dt
            if particle[1] <= HEIGHT + 20:
                alive.append(particle)
        self.particles = alive

        if self.mode == "SNOW":
            self.snow_layer_timer += dt
            if self.snow_layer_timer >= 7.0:
                self.snow_layer_timer -= 7.0
                self.snow_layers = min(6, self.snow_layers + 1)
            # Santa makes one festive pass, beginning at race second 12.
            if self.elapsed >= 12.0 and not self.santa_done:
                self.santa_active = True
                self.santa_done = True
            if self.santa_active:
                self.santa_x += 330 * dt
                if self.santa_x > WIDTH + 190:
                    self.santa_active = False

        if self.mode == "RAIN":
            for puddle in self.puddles:
                puddle[1] += 95 * dt
                if puddle[1] > HEIGHT + 30:
                    puddle[1] = random.randint(-180, -30)
                    puddle[0] = random.randint(ROAD_LEFT + 25, ROAD_RIGHT - 25)

    def draw(self, surface):
        if self.mode == "RAIN":
            # Reflective puddles on the road.
            for x, y, scale in self.puddles:
                w, h = int(52 * scale), int(17 * scale)
                pygame.draw.ellipse(surface, (45, 70, 88), (int(x-w//2), int(y-h//2), w, h))
                pygame.draw.arc(surface, (145, 190, 205), (int(x-w//2), int(y-h//2), w, h), 0.15, 2.8, 2)
            for x, y, _vx, _vy, length in self.particles:
                pygame.draw.line(surface, (155, 190, 220), (int(x), int(y)), (int(x - 5), int(y + length)), 2)
        elif self.mode == "SNOW":
            for x, y, _vx, _vy, radius in self.particles:
                pygame.draw.circle(surface, (245, 250, 255), (int(x), int(y)), max(1, int(radius)))
            # Snow accumulates in visible layers along both road shoulders every 7 seconds.
            for layer in range(self.snow_layers):
                band = 5 + layer * 5
                pygame.draw.rect(surface, (225, 238, 250), (ROAD_LEFT - band, 0, band, HEIGHT))
                pygame.draw.rect(surface, (225, 238, 250), (ROAD_RIGHT, 0, band, HEIGHT))
            if self.santa_active:
                self.draw_santa_sleigh(surface, int(self.santa_x), int(self.santa_y))
        # Static fog/night/rain tint is pre-composited into the cached race backdrop.

    @staticmethod
    def draw_santa_sleigh(surface, x, y):
        # Friendly cartoon Santa and sleigh; decorative only.
        pygame.draw.ellipse(surface, (150, 25, 35), (x, y + 28, 118, 28))
        pygame.draw.arc(surface, (235, 205, 95), (x + 5, y + 43, 120, 25), 3.2, 6.1, 4)
        pygame.draw.circle(surface, (245, 205, 165), (x + 48, y + 18), 14)
        pygame.draw.circle(surface, (210, 35, 40), (x + 48, y + 8), 15)
        pygame.draw.rect(surface, WHITE, (x + 34, y + 18, 28, 7), border_radius=3)
        pygame.draw.circle(surface, WHITE, (x + 60, y - 1), 5)
        pygame.draw.line(surface, (120, 75, 45), (x + 70, y + 16), (x + 104, y + 2), 3)
        pygame.draw.circle(surface, (125, 80, 45), (x + 110, y), 9)
        pygame.draw.circle(surface, (210, 35, 40), (x + 110, y - 7), 7)


# ============================================================
# CLASS: ROAD
# ============================================================

class Road:
    """Road renderer with a pre-drawn static background to reduce per-frame work."""
    def __init__(self):
        self.line_offset = 0.0
        self.side_offset = 0.0
        self.scenery_velocity = 0.0
        self._scenery_overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        self._scenery_cached_offset = None
        self._scenery_font = pygame.font.Font(None, 17)
        self.base_surface = pygame.Surface((WIDTH, HEIGHT)).convert()
        self.base_surface.fill((48, 82, 62))
        # Detailed fixed roadside layers: grass, sidewalks, gutters and curbs.
        pygame.draw.rect(self.base_surface, (63, 91, 67), (0, 0, ROAD_LEFT, HEIGHT))
        pygame.draw.rect(self.base_surface, (63, 91, 67), (ROAD_RIGHT, 0, WIDTH - ROAD_RIGHT, HEIGHT))
        pygame.draw.rect(self.base_surface, (105, 108, 104), (ROAD_LEFT - 43, 0, 35, HEIGHT))
        pygame.draw.rect(self.base_surface, (105, 108, 104), (ROAD_RIGHT + 8, 0, 35, HEIGHT))
        pygame.draw.rect(self.base_surface, (177, 174, 158), (ROAD_LEFT - 8, 0, 8, HEIGHT))
        pygame.draw.rect(self.base_surface, (177, 174, 158), (ROAD_RIGHT, 0, 8, HEIGHT))
        # Fine sidewalk seams and drainage details are baked into the cached surface.
        for yy in range(0, HEIGHT, 72):
            pygame.draw.line(self.base_surface, (128, 128, 119), (ROAD_LEFT - 42, yy), (ROAD_LEFT - 9, yy), 1)
            pygame.draw.line(self.base_surface, (128, 128, 119), (ROAD_RIGHT + 9, yy), (ROAD_RIGHT + 42, yy), 1)
        pygame.draw.rect(self.base_surface, DARK_GRAY, (ROAD_LEFT, 0, ROAD_WIDTH, HEIGHT))
        pygame.draw.rect(self.base_surface, (225, 222, 205), (ROAD_LEFT, 0, 5, HEIGHT))
        pygame.draw.rect(self.base_surface, (225, 222, 205), (ROAD_RIGHT - 5, 0, 5, HEIGHT))
        pygame.draw.rect(self.base_surface, (245, 205, 80), (ROAD_LEFT + 9, 0, 3, HEIGHT))
        pygame.draw.rect(self.base_surface, (245, 205, 80), (ROAD_RIGHT - 12, 0, 3, HEIGHT))

    def update(self, speed, dt):
        # Smoothly ease the visual scenery speed toward the car's current speed.
        # This is visual-only: race physics, fuel, collisions and scoring are untouched.
        dt = max(0.0, min(float(dt), 0.05))
        # Keep roadside props moving at a readable, frame-friendly pace.
        # The previous multiplier made palms/buildings jump a large distance
        # between frames at high car speeds, especially on 30 FPS mobile devices.
        target_velocity = min(520.0, max(0.0, float(speed)) * 0.42)
        blend = 1.0 - math.exp(-4.5 * dt)
        self.scenery_velocity += (target_velocity - self.scenery_velocity) * blend

        travel = self.scenery_velocity * dt
        self.line_offset = (self.line_offset + travel) % 100.0

        # The scenery layout contains six 210px modules. Use their full 1260px
        # cycle so props wrap off-screen smoothly instead of jumping every 180px.
        self.side_offset = (self.side_offset + travel) % 1260.0

    def _render_scrolling_scenery_uncached(self, surface):
        """Render roadside props into a transparent cache surface."""
        offset = self.side_offset
        font = self._scenery_font

        # Six repeating modules form one seamless 1260px loop. Each prop keeps
        # its identity and spacing while it travels down the screen.
        scenery_period = 1260.0
        for index, base_y in enumerate(range(-240, HEIGHT + 240, 210)):
            yy = base_y + offset
            if yy > HEIGHT + 150:
                yy -= scenery_period * math.ceil((yy - (HEIGHT + 150)) / scenery_period)
            if yy < -240:
                yy += scenery_period * math.ceil((-240 - yy) / scenery_period)
            yy = int(round(yy))
            for side in (-1, 1):
                left_side = side < 0
                anchor = 0 if left_side else WIDTH
                inward = 1 if left_side else -1
                seed = (index * 7 + (0 if left_side else 3)) % 8

                # Small landscaped patches and layered shrubs.
                patch_x = 48 if left_side else 952
                pygame.draw.ellipse(surface, (45, 70, 49), (patch_x - 37, yy + 66, 76, 20))
                for j in range(3):
                    bx = patch_x + (j - 1) * 17
                    by = yy + 55 + (j % 2) * 5
                    pygame.draw.circle(surface, (34, 91 + j * 7, 52), (bx, by), 13 - j)
                    pygame.draw.circle(surface, (67, 133 + j * 5, 72), (bx - 4, by - 5), 6)

                # Alternating concrete crash barriers close to the roadway.
                barrier_x = ROAD_LEFT - 24 if left_side else ROAD_RIGHT + 9
                pygame.draw.rect(surface, (105, 111, 116), (barrier_x, yy + 82, 15, 58), border_radius=3)
                pygame.draw.rect(surface, (175, 180, 180), (barrier_x + 2, yy + 84, 11, 5), border_radius=2)
                for stripe_y in (yy + 98, yy + 119):
                    pygame.draw.polygon(surface, (230, 190, 75), [
                        (barrier_x + 2, stripe_y), (barrier_x + 8, stripe_y),
                        (barrier_x + 13, stripe_y + 7), (barrier_x + 7, stripe_y + 7)
                    ])
                pygame.draw.line(surface, (70, 75, 80), (barrier_x + 3, yy + 139), (barrier_x + 12, yy + 139), 2)

                # Architecture / street furniture farther from the road.
                if seed in (0, 5):
                    # Tall LA palm with textured trunk and layered fronds.
                    tx = 104 if left_side else 896
                    pygame.draw.ellipse(surface, (38, 58, 42), (tx - 27, yy + 126, 54, 13))
                    pygame.draw.polygon(surface, (125, 91, 57), [
                        (tx - 5, yy + 133), (tx + 5, yy + 133),
                        (tx + 2, yy + 30), (tx - 2, yy + 30)
                    ])
                    for bark_y in range(yy + 48, yy + 128, 15):
                        pygame.draw.line(surface, (158, 116, 72), (tx - 3, bark_y), (tx + 3, bark_y + 4), 2)
                    crown = (tx, yy + 28)
                    for dx, dy in ((-42, 4), (-34, -13), (-18, -24), (0, -30), (19, -24), (36, -12), (43, 5)):
                        pygame.draw.line(surface, (35, 112, 67), crown, (tx + dx, yy + 28 + dy), 7)
                        pygame.draw.line(surface, (80, 151, 77), crown, (tx + dx, yy + 28 + dy), 2)
                    pygame.draw.circle(surface, (125, 78, 42), crown, 7)
                elif seed in (1, 6):
                    # Art-deco / modern low-rise storefront with lit windows.
                    bx = 8 if left_side else 906
                    bw = 82
                    pygame.draw.rect(surface, (39, 45, 57), (bx + 4, yy + 22, bw, 124), border_radius=3)
                    pygame.draw.rect(surface, (174, 137, 103), (bx, yy + 17, bw, 9))
                    pygame.draw.rect(surface, (77, 89, 105), (bx + 8, yy + 31, bw - 16, 105))
                    pygame.draw.rect(surface, (35, 42, 54), (bx + 35, yy + 94, 17, 42))
                    for wx in (bx + 14, bx + 34, bx + 57):
                        pygame.draw.rect(surface, (245, 202, 119), (wx, yy + 43, 12, 24), border_radius=2)
                        pygame.draw.line(surface, (112, 111, 108), (wx + 6, yy + 44), (wx + 6, yy + 66), 1)
                    pygame.draw.rect(surface, (30, 34, 43), (bx + 18, yy + 76, 48, 13), border_radius=2)
                    label = font.render("MOTEL" if seed == 1 else "AUTO", True, (255, 220, 145))
                    surface.blit(label, label.get_rect(center=(bx + 42, yy + 82)))
                    pygame.draw.line(surface, (206, 178, 126), (bx + 5, yy + 18), (bx + 78, yy + 18), 2)
                elif seed in (2, 7):
                    # Curved street lamp with a warm LED head and subtle halo.
                    lx = 170 if left_side else 830
                    pygame.draw.ellipse(surface, (40, 59, 43), (lx - 17, yy + 143, 34, 9))
                    pygame.draw.line(surface, (65, 72, 76), (lx, yy + 145), (lx, yy + 13), 5)
                    pygame.draw.line(surface, (125, 132, 132), (lx - 1, yy + 80), (lx + 1, yy + 13), 2)
                    pygame.draw.arc(surface, (65, 72, 76), (lx - 2, yy + 2, 37, 27), 0.1, 1.65, 5)
                    pygame.draw.ellipse(surface, (255, 222, 145), (lx + 23, yy + 9, 17, 8))
                    pygame.draw.ellipse(surface, (255, 220, 135), (lx + 17, yy + 3, 29, 19), 1)
                else:
                    # Roadside billboard with layered frame and changing local message.
                    sx = 12 if left_side else 900
                    pygame.draw.line(surface, (72, 75, 78), (sx + 36, yy + 75), (sx + 36, yy + 151), 6)
                    pygame.draw.rect(surface, (28, 31, 39), (sx, yy + 23, 76, 53), border_radius=4)
                    pygame.draw.rect(surface, (190, 174, 139), (sx + 3, yy + 26, 70, 47), 2, border_radius=3)
                    pygame.draw.rect(surface, (54, 66, 83), (sx + 7, yy + 30, 62, 39))
                    words = ("LOS ANGELES", "SUNSET BLVD", "BEACH EXIT", "NIGHT RUN")
                    msg = font.render(words[(index + (0 if left_side else 2)) % len(words)], True, (255, 221, 151))
                    if msg.get_width() > 58:
                        msg = pygame.transform.smoothscale(msg, (58, msg.get_height()))
                    surface.blit(msg, msg.get_rect(center=(sx + 38, yy + 49)))
                    pygame.draw.circle(surface, (255, 196, 90), (sx + 8, yy + 28), 3)
                    pygame.draw.circle(surface, (255, 196, 90), (sx + 68, yy + 28), 3)

                # Decorative road signs, posts and reflective markers.
                sign_x = 190 if left_side else 810
                pygame.draw.line(surface, (105, 111, 115), (sign_x, yy + 118), (sign_x, yy + 158), 3)
                pygame.draw.rect(surface, (36, 82, 111), (sign_x - 19, yy + 103, 38, 18), border_radius=3)
                pygame.draw.rect(surface, (205, 225, 225), (sign_x - 17, yy + 105, 34, 14), 1, border_radius=2)
                pygame.draw.circle(surface, (245, 210, 105), (sign_x, yy + 112), 3)

    def draw_scrolling_scenery(self, surface):
        """Reuse a cached roadside layer; rebuild only after visible scenery moves 8px."""
        offset = self.side_offset
        cached = self._scenery_cached_offset
        if cached is None or abs(offset - cached) >= 8.0 or offset < cached:
            self._scenery_overlay.fill((0, 0, 0, 0))
            self._render_scrolling_scenery_uncached(self._scenery_overlay)
            self._scenery_cached_offset = offset
        surface.blit(self._scenery_overlay, (0, 0))

    def draw_markings(self, surface):
        # Dashed lane markings scroll faster than before for clearer speed cues.
        offset = int(self.line_offset)
        for lane in range(1, LANES):
            x = ROAD_LEFT + lane * LANE_WIDTH
            for y in range(-100, HEIGHT, 100):
                yy = (y + offset) % (HEIGHT + 100) - 100
                pygame.draw.rect(surface, WHITE, (x - 3, yy, 6, 50))

    def draw(self, surface):
        surface.blit(self.base_surface, (0, 0))
        self.draw_scrolling_scenery(surface)
        self.draw_markings(surface)


# ============================================================
# CLASS: RACE
# ============================================================

class Race:

    def __init__(self, location, number_of_laps, race_time):
        self.location = location
        self.number_of_laps = number_of_laps
        self.race_time = race_time

        self.distance = 0
        self.laps_completed = 0
        self.score = 0
        self.elapsed_time = 0

        self.started = False
        self.finished = False

    def start(self):
        self.started = True
        return f"Race at {self.location} has started!"

    def update(self, speed, dt):
        if self.started and not self.finished:
            self.elapsed_time += dt
            self.distance += speed * dt * 2.0

            self.laps_completed = int(
                self.distance // DISTANCE_PER_LAP
            )

            if self.laps_completed >= self.number_of_laps:
                self.laps_completed = self.number_of_laps
                self.finished = True

    def add_score(self, points):
        self.score += points

    def end(self):
        self.started = False
        return "Race has ended!"

    def __str__(self):
        return f"{self.location} Race"


# ============================================================
# CLASS: GAME
# ============================================================

class Game:

    def __init__(self):
        self.road = Road()
        self._city_surfaces = {}
        self._race_backgrounds = {}
        self._calendar_surfaces = {}
        self._touch_button_cache = {}
        self._touch_label_cache = {}

        self.cars = [
            ("Land Cruiser", "Toyota", (240, 240, 240), 1700, 115),
            ("G-Class", "Mercedes", (15, 15, 20), 1800, 130),
            ("Ferrari", "Ferrari", (220, 25, 35), 2000, 155),
            ("AMG GT 63 S E Performance", "Mercedes-Benz", DARK_CHERRY, 2150, 175),
            ("M4 Competition", "BMW", (75, 55, 150), 2100, 168),
            ("G80 Electrified", "Genesis", (185, 155, 215), 2050, 162)
        ]

        self.selected_car = 0

        self.driver_names = ["Michele Mouton", "Danica Patrick", "Jamie Chadwick", "Susie Wolff", "Lella Lombardi", "Sarah Bovy", "Sophia Floersch"]
        self.driver_choice = 0
        self.custom_driver_name = ""
        self.player_name = ""
        self.signup_name = ""
        self.name_input_active = False
        self.driver = Driver(self.driver_names[0], "LOS ANGELES RACING", 25)
        self.wallet = 0
        self.owned_colours = set()
        self.owned_patterns = set()
        self.driver_records = {}
        self.selected_colour = None
        self.location_names = ["Downtown LA", "Hollywood", "Beverly Hills", "Santa Monica", "Sunset Boulevard"]
        self.selected_location = "Downtown LA"
        self.races_completed = 0
        self.total_coins_collected = 0
        self.total_score = 0
        self.achievement_ids = set()
        self.daily_mission_date = datetime.date.today().isoformat()
        self.daily_missions = []
        self.daily_mission_progress = {}
        self.limited_editions = {
            "CHRISTMAS GT": {"event": "CHRISTMAS", "cost": 180, "colour": (35, 145, 95), "car": ("Christmas GT", "LA Special", (35, 145, 95), 2250, 180)},
            "VALENTINE COUPE": {"event": "VALENTINE'S DAY", "cost": 160, "colour": (235, 90, 145), "car": ("Valentine Coupe", "LA Special", (235, 90, 145), 2180, 178)},
            "HALLOWEEN RX": {"event": "HALLOWEEN", "cost": 170, "colour": (235, 115, 35), "car": ("Halloween RX", "LA Special", (235, 115, 35), 2220, 182)},
            "NEW YEAR X": {"event": "NEW YEAR", "cost": 200, "colour": (225, 195, 75), "car": ("New Year X", "LA Special", (225, 195, 75), 2300, 190)},
        }
        self.owned_limited_editions = set()
        self.equipped_limited_edition = "" 
        self.sound_enabled = True
        self.music_enabled = True
        self.sound_ready = False
        self.background_music = None
        self.race_recorded = False
        self.selected_pattern = None
        self.selected_pattern_colour = WHITE
        self.revive_available = False
        self.difficulty = "MEDIUM"
        self.selected_weather = "CLEAR"
        self.difficulty_settings = {"EASY": 2.35, "MEDIUM": 1.55, "HARD": 0.85}
        self.pending_revive = False
        self.cloak_charges = 0
        self.flight_charges = 0

        self.traffic = []
        self.coins = []
        self.coin_timer = 0
        self.weather = Weather(self.selected_weather)
        self._race_backgrounds.clear()

        self.race = None
        self.player = None

        self.state = "menu"

        self.spawn_timer = 0
        self.paused = False

        self.high_score = 0
        # Give each Python game file its own save/profile file.
        # Reopening the SAME .py file keeps its player name and progress,
        # while running a DIFFERENTLY NAMED .py file starts a fresh sign-up.
        try:
            script_path = os.path.abspath(__file__)
            app_folder = os.path.dirname(script_path)
            script_id = os.path.splitext(os.path.basename(script_path))[0]
        except NameError:
            app_folder = os.getcwd()
            script_id = "los_angeles_street_racing"
        safe_script_id = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in script_id)
        self.save_filename = safe_script_id + "_profile_save.json"
        self.save_path = os.path.join(app_folder, self.save_filename)
        self.load_progress()
        # Every launch begins with the title screen; returning players skip sign-up.
        self.state = "intro"
        self.signup_name = self.player_name
        self.daily_bonus_message = ""
        self.claim_calendar_rewards()
        self.refresh_daily_missions()
        self.touch_points = {}
        self.mouse_position = None
        self.mouse_held = False
        self.touch_controls = {}
        # iOS/Pygame can emit both FINGER* and synthetic MOUSE* events for
        # one tap. Suppress the synthetic mouse event after a real touch so
        # one tap cannot skip the difficulty screen or trigger two buttons.
        self.last_finger_event_ms = -10000

        self.setup_game()

    def refresh_daily_missions(self):
        """Create a stable set of three daily goals and reset them each date."""
        today = datetime.date.today().isoformat()
        if getattr(self, "daily_mission_date", "") != today:
            self.daily_mission_date = today
            self.daily_missions = [
                ("RACE RUNNER", "Complete 2 races", "races", 2, 45),
                ("COIN HUNTER", "Collect 15 coins", "coins", 15, 35),
                ("HIGH SCORE", "Earn 5000 race points", "score", 5000, 55),
            ]
            self.daily_mission_progress = {m[2]: 0 for m in self.daily_missions}
            self.save_progress()
        else:
            self.daily_missions = [
                ("RACE RUNNER", "Complete 2 races", "races", 2, 45),
                ("COIN HUNTER", "Collect 15 coins", "coins", 15, 35),
                ("HIGH SCORE", "Earn 5000 race points", "score", 5000, 55),
            ]

    def update_mission(self, key, amount=1):
        self.refresh_daily_missions()
        for title, description, mission_key, target, reward in self.daily_missions:
            if mission_key == key:
                old = self.daily_mission_progress.get(key, 0)
                new = min(target, old + int(amount))
                self.daily_mission_progress[key] = new
                if old < target and new >= target:
                    self.wallet += reward
                    self.daily_bonus_message = f"MISSION COMPLETE: +{reward} COINS"
                    self.play_sound("reward")
                    self.check_achievements()
                self.save_progress()
                return

    def unlock_achievement(self, achievement_id, reward):
        if achievement_id not in self.achievement_ids:
            self.achievement_ids.add(achievement_id)
            self.wallet += reward
            self.daily_bonus_message = f"ACHIEVEMENT UNLOCKED: +{reward} COINS"
            self.play_sound("reward")
            self.save_progress()

    def check_achievements(self):
        if self.races_completed >= 1: self.unlock_achievement("FIRST_RACE", 25)
        if self.races_completed >= 10: self.unlock_achievement("TEN_RACES", 100)
        if self.total_coins_collected >= 50: self.unlock_achievement("COIN_COLLECTOR", 75)
        if self.wallet >= 500: self.unlock_achievement("SAVING_STAR", 100)
        if self.high_score >= 10000: self.unlock_achievement("SPEED_LEGEND", 150)
        if len(self.owned_colours) + len(self.owned_patterns) >= 5: self.unlock_achievement("STYLE_ICON", 80)
        if len(self.owned_limited_editions) >= 2: self.unlock_achievement("LIMITED_COLLECTOR", 150)

    def record_race_result(self):
        if self.race is None or self.race_recorded:
            return
        self.race_recorded = True
        self.races_completed += 1
        self.total_score += int(self.race.score)
        self.update_mission("races", 1)
        self.update_mission("score", int(self.race.score))
        self.check_achievements()
        self.save_progress()

    def update_music(self):
        """Play a quiet original synthesized loop when music is enabled."""
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            if not self.music_enabled:
                if self.background_music is not None:
                    self.background_music.stop()
                    self.background_music = None
                return
            if self.background_music is None:
                import array
                sample_rate = 22050
                notes = [220, 277, 330, 277, 247, 330, 370, 330]
                samples = array.array("h")
                note_length = sample_rate // 2
                for note_index, frequency in enumerate(notes):
                    for i in range(note_length):
                        t = i / sample_rate
                        fade = min(1.0, i / 500, (note_length - i) / 900)
                        wave = (math.sin(2 * math.pi * frequency * t) * 0.55 +
                                math.sin(2 * math.pi * frequency * 2 * t) * 0.12)
                        samples.append(int(2600 * fade * wave))
                self.background_music = pygame.mixer.Sound(buffer=samples.tobytes())
                self.background_music.set_volume(0.16)
                self.background_music.play(loops=-1)
        except Exception:
            self.background_music = None

    def play_sound(self, sound_name):
        """Small optional synthesized UI/game sound; safely no-ops if mixer is unavailable."""
        if not self.sound_enabled:
            return
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            import array
            sample_rate = 22050
            frequencies = {"start": 660, "coin": 880, "crash": 130, "reward": 1040, "click": 520}
            freq = frequencies.get(sound_name, 520)
            duration = 0.12 if sound_name != "crash" else 0.22
            samples = array.array("h")
            for i in range(int(sample_rate * duration)):
                envelope = 1.0 - i / (sample_rate * duration)
                value = int(9000 * envelope * math.sin(2 * math.pi * freq * i / sample_rate))
                samples.append(value)
            sound = pygame.mixer.Sound(buffer=samples.tobytes())
            sound.play()
            self.sound_ready = True
        except Exception:
            self.sound_ready = False

    def load_progress(self):
        """Load wallet, best score and purchases from a small JSON save file."""
        try:
            with open(self.save_path, "r", encoding="utf-8") as save_file:
                data = json.load(save_file)
            self.wallet = max(0, int(data.get("wallet", 0)))
            # Load showroom ownership in the core save loader as well as the
            # expansion loader, so purchased cars survive every launch path.
            self.s10_owned_car_ids = set(data.get("s10_owned_car_ids", []))
            self.s10_active_car_id = str(data.get("s10_active_car_id", "starter:0"))
            self.s10_purchase_history = data.get("s10_purchase_history", [])[-40:]
            self.s10_car_page = max(0, int(data.get("s10_car_page", 0)))
            self.high_score = max(0, int(data.get("high_score", 0)))
            self.owned_colours = set(data.get("owned_colours", []))
            self.owned_patterns = set(data.get("owned_patterns", []))
            self.driver_records = {str(k): max(0, int(v)) for k, v in data.get("driver_records", {}).items()}
            self.selected_location = data.get("selected_location", "Downtown LA")
            if self.selected_location not in self.location_names:
                self.selected_location = "Downtown LA"
            self.races_completed = max(0, int(data.get("races_completed", 0)))
            self.total_coins_collected = max(0, int(data.get("total_coins_collected", 0)))
            self.total_score = max(0, int(data.get("total_score", 0)))
            self.achievement_ids = set(data.get("achievement_ids", []))
            self.daily_mission_date = str(data.get("daily_mission_date", datetime.date.today().isoformat()))
            self.daily_mission_progress = {str(k): max(0, int(v)) for k, v in data.get("daily_mission_progress", {}).items()}
            self.owned_limited_editions = set(data.get("owned_limited_editions", []))
            self.equipped_limited_edition = str(data.get("equipped_limited_edition", ""))
            self.sound_enabled = bool(data.get("sound_enabled", True))
            self.music_enabled = bool(data.get("music_enabled", True))
            self.cloak_charges = max(0, int(data.get("cloak_charges", 0)))
            self.flight_charges = max(0, int(data.get("flight_charges", 0)))
            self.revive_available = bool(data.get("revive_available", False))
            self.selected_car = min(max(0, int(data.get("selected_car", 0))), len(self.cars)-1)
            self.difficulty = data.get("difficulty", "MEDIUM")
            self.selected_weather = data.get("selected_weather", "CLEAR")
            if self.selected_weather not in Weather.MODES:
                self.selected_weather = "CLEAR"
            if self.difficulty not in self.difficulty_settings:
                self.difficulty = "MEDIUM"
            saved_colour = data.get("selected_colour")
            self.selected_colour = tuple(saved_colour) if isinstance(saved_colour, list) and len(saved_colour) == 3 else None
            saved_pattern = data.get("selected_pattern")
            if isinstance(saved_pattern, list) and len(saved_pattern) == 2 and isinstance(saved_pattern[1], list):
                self.selected_pattern = (saved_pattern[0], tuple(saved_pattern[1]))
            self.custom_driver_name = str(data.get("custom_driver_name", ""))[:22]
            self.player_name = str(data.get("player_name", ""))[:16].strip()
            self.last_daily_reward = str(data.get("last_daily_reward", ""))
            self.claimed_event_rewards = list(data.get("claimed_event_rewards", []))
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass

    def claim_calendar_rewards(self):
        """Give a modest daily login bonus and a once-per-year event bonus."""
        if not hasattr(self, "last_daily_reward"):
            self.last_daily_reward = ""
        if not hasattr(self, "claimed_event_rewards"):
            self.claimed_event_rewards = []
        today = datetime.date.today()
        today_key = today.isoformat()
        event_name, _ = get_calendar_event(today)
        bonus = 0
        if getattr(self, "last_daily_reward", "") != today_key:
            bonus += 25
            self.last_daily_reward = today_key
            self.daily_bonus_message = "+25 DAILY LOGIN COINS"
        if event_name:
            event_key = f"{today.year}:{event_name}"
            if getattr(self, "claimed_event_rewards", []) is None:
                self.claimed_event_rewards = []
            if event_key not in self.claimed_event_rewards:
                bonus += 100
                self.claimed_event_rewards.append(event_key)
                self.daily_bonus_message = f"{self.daily_bonus_message}  +100 {event_name} BONUS".strip()
        if bonus:
            self.wallet += bonus
            self.save_progress()

    def save_progress(self):
        """Persist progress immediately so coins and records survive closing the game."""
        data = {
            "wallet": int(self.wallet),
            # Keep purchased showroom cars in the primary save payload.
            "s10_owned_car_ids": sorted(getattr(self, "s10_owned_car_ids", set())),
            "s10_active_car_id": getattr(self, "s10_active_car_id", "starter:0"),
            "s10_purchase_history": getattr(self, "s10_purchase_history", [])[-40:],
            "s10_car_page": int(getattr(self, "s10_car_page", 0)),
            "high_score": int(self.high_score),
            "owned_colours": sorted(self.owned_colours),
            "owned_patterns": sorted(self.owned_patterns),
            "driver_records": self.driver_records,
            "selected_location": self.selected_location,
            "races_completed": self.races_completed,
            "total_coins_collected": self.total_coins_collected,
            "total_score": self.total_score,
            "achievement_ids": sorted(self.achievement_ids),
            "daily_mission_date": self.daily_mission_date,
            "daily_mission_progress": self.daily_mission_progress,
            "owned_limited_editions": sorted(self.owned_limited_editions),
            "equipped_limited_edition": self.equipped_limited_edition,
            "sound_enabled": self.sound_enabled,
            "music_enabled": self.music_enabled,
            "cloak_charges": int(self.cloak_charges),
            "flight_charges": int(self.flight_charges),
            "revive_available": bool(self.revive_available),
            "selected_car": int(self.selected_car),
            "difficulty": self.difficulty,
            "selected_weather": self.selected_weather,
            "selected_colour": list(self.selected_colour) if self.selected_colour is not None else None,
            "selected_pattern": [self.selected_pattern[0], list(self.selected_pattern[1])] if self.selected_pattern is not None else None,
            "custom_driver_name": self.custom_driver_name,
            "player_name": str(getattr(self, "player_name", ""))[:16],
            "last_daily_reward": getattr(self, "last_daily_reward", ""),
            "claimed_event_rewards": getattr(self, "claimed_event_rewards", []),
        }
        try:
            temp_path = self.save_path + ".tmp"
            with open(temp_path, "w", encoding="utf-8") as save_file:
                json.dump(data, save_file, ensure_ascii=False)
            os.replace(temp_path, self.save_path)
        except OSError:
            # Some restricted app sandboxes may block writing beside the script.
            try:
                fallback = os.path.join(os.getcwd(), getattr(self, "save_filename", "los_angeles_street_racing_profile_save.json"))
                with open(fallback, "w", encoding="utf-8") as save_file:
                    json.dump(data, save_file, ensure_ascii=False)
                self.save_path = fallback
            except OSError:
                pass

    def setup_game(self):
        car_data = self.cars[self.selected_car]
        if self.equipped_limited_edition in self.limited_editions and self.equipped_limited_edition in self.owned_limited_editions:
            car_data = self.limited_editions[self.equipped_limited_edition]["car"]
        self.player = PlayerCar(*car_data)
        if self.selected_colour is not None:
            self.player.colour = self.selected_colour
        if self.selected_pattern is not None:
            self.player.pattern, self.player.pattern_colour = self.selected_pattern
        self.driver = Driver(self.custom_driver_name.strip() or self.driver_names[self.driver_choice], "LOS ANGELES RACING", 25)
        self.driver.enter_a_car(self.player)

        self.race = Race(self.selected_location, TARGET_LAPS, "18:00")

        self.traffic = []
        self.coins = []
        self.coin_timer = 0
        self.weather = Weather(self.selected_weather)
        if hasattr(self, "_race_backgrounds"):
            self._race_backgrounds.clear()

        self.spawn_timer = 0
        self.paused = False

    def start_game(self):
        self.name_input_active = False
        try:
            pygame.key.stop_text_input()
        except Exception:
            pass
        self.setup_game()
        self.race.start()
        self.state = "playing"
        self.race_recorded = False
        self.play_sound("start")

    def spawn_traffic(self):
        available_lanes = list(range(LANES))

        random.shuffle(available_lanes)

        lane = available_lanes[0]

        # Avoid spawning a car directly next to another
        for traffic_car in self.traffic:
            if traffic_car.lane == lane and traffic_car.y < 180:
                return

        self.traffic.append(TrafficCar(lane))

    def update(self, dt):
        if self.state != "playing" or self.paused:
            return

        keys = pygame.key.get_pressed()

        self.refresh_touch_controls()
        self.player.move(keys, dt, self.touch_controls)

        road_speed = self.player.speed
        travelled = road_speed * dt * 2.0
        self.player.fuel_distance += travelled
        while self.player.fuel_distance >= 1800:
            self.player.fuel_distance -= 1800
            self.player.fuel = max(0, self.player.fuel - 3)
        self.player.invisible_timer = max(0, self.player.invisible_timer - dt)
        self.player.flight_timer = max(0, self.player.flight_timer - dt)
        self.player.invulnerable_timer = max(0, self.player.invulnerable_timer - dt)

        self.road.update(road_speed, dt)

        self.race.update(road_speed, dt)

        # Spawn traffic
        self.spawn_timer += dt

        spawn_delay = max(0.85, self.difficulty_settings[self.difficulty] - self.player.speed / 2400)

        if self.spawn_timer >= spawn_delay and len(self.traffic) < 4:
            self.spawn_timer = 0
            self.spawn_traffic()

        # Update traffic
        for car in self.traffic[:]:
            car.update(road_speed, dt)

            if car.y > HEIGHT + 30:
                self.traffic.remove(car)
                self.race.add_score(100)

        # Coins are only spawned and collectible while the player is actively
        # pressing the accelerator. This prevents farming coins while parked.
        accelerating_now = bool(
            keys[pygame.K_UP] or keys[pygame.K_w] or
            self.touch_controls.get("gas", False)
        )
        if accelerating_now and road_speed > 80:
            self.coin_timer += dt
            if self.coin_timer >= 1.15 and len(self.coins) < 4:
                self.coin_timer = 0
                self.coins.append(Coin())

            for coin in self.coins[:]:
                coin.update(road_speed, dt)
                if self.player.rect.inflate(12, 12).colliderect(coin.rect):
                    self.coins.remove(coin)
                    self.wallet += 1
                    self.total_coins_collected += 1
                    self.update_mission("coins", 1)
                    self.check_achievements()
                    self.play_sound("coin")
                    self.race.add_score(250)
                    self.save_progress()
                elif coin.y > HEIGHT + 25:
                    self.coins.remove(coin)
        else:
            # Freeze the spawn timer and remove coins already on screen when
            # the accelerator is released, so coasting cannot be exploited.
            self.coin_timer = 0
            self.coins.clear()

        self.weather.update(dt)

        # Collision detection
        for car in self.traffic:
            if self.player.invisible_timer <= 0 and self.player.flight_timer <= 0 and self.player.invulnerable_timer <= 0 and self.player.rect.inflate(-15, -15).colliderect(
                car.rect.inflate(-10, -10)
            ):
                self.state = "game_over"
                self.update_driver_record()
                self.record_race_result()
                self.play_sound("crash")
                return

        # Passive score
        self.race.add_score(int(road_speed * dt / 8))

        # Fuel empty: end the race immediately, even if the car is still coasting.
        if self.player.fuel <= 0:
            self.player.fuel = 0
            self.player.speed = 0
            self.state = "game_over"
            self.update_driver_record()
            self.record_race_result()
            self.play_sound("crash")
            return

        # Finish
        if self.race.finished:
            self.state = "victory"
            self.update_driver_record()
            self.record_race_result()

    def draw_city_environment(self):
        """Draw one pre-composited opaque scene background per city/weather pair."""
        city = self.selected_location
        weather_mode = self.weather.mode if self.weather else "CLEAR"
        key = (city, weather_mode)
        background = self._race_backgrounds.get(key)
        if background is None:
            # Start from the already-rendered road. This avoids two full-screen blits
            # and avoids alpha-blending a transparent city layer every frame.
            background = self.road.base_surface.copy()
            if city == "Downtown LA":
                for i, x in enumerate((28, 82, 132, 835, 890, 940)):
                    h = 150 + (i * 37) % 115
                    pygame.draw.rect(background, (48, 62, 82), (x, HEIGHT - h, 34, h))
                    for wy in range(HEIGHT - h + 14, HEIGHT - 12, 24):
                        pygame.draw.rect(background, (235, 190, 95), (x + 8, wy, 5, 7))
                        pygame.draw.rect(background, (120, 185, 220), (x + 20, wy, 5, 7))
            elif city == "Hollywood":
                for x in (45, 115, 850, 925):
                    pygame.draw.rect(background, (105, 65, 75), (x, 430, 42, 270))
                    pygame.draw.rect(background, (235, 205, 145), (x + 5, 455, 32, 35), 2)
                    pygame.draw.circle(background, (255, 215, 90), (x + 21, 420), 8)
            elif city == "Beverly Hills":
                for x in (50, 125, 845, 925):
                    pygame.draw.rect(background, (210, 190, 160), (x, 485, 45, 215))
                    pygame.draw.polygon(background, (70, 120, 75), [(x-12, 490), (x+22, 430), (x+57, 490)])
                    pygame.draw.rect(background, (95, 65, 45), (x + 17, 570, 12, 55))
            elif city == "Santa Monica":
                for x in (55, 125, 850, 930):
                    pygame.draw.line(background, (105, 75, 45), (x, 700), (x + 4, 465), 8)
                    pygame.draw.arc(background, (45, 135, 80), (x - 48, 430, 100, 75), 0.2, 2.9, 8)
                    pygame.draw.arc(background, (45, 135, 80), (x - 35, 405, 90, 75), 0.2, 2.9, 8)
            else:
                for x in (42, 110, 855, 925):
                    pygame.draw.rect(background, (95, 65, 80), (x, 510, 48, 190))
                    pygame.draw.circle(background, (255, 120, 95), (x + 24, 500), 13)
                    pygame.draw.circle(background, (255, 210, 110), (x + 24, 500), 5)

            # Blend static weather effects once, not on every frame.
            if weather_mode == "RAIN":
                tint = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
                tint.fill((80, 105, 145, 22))
                background.blit(tint, (0, 0))
            elif weather_mode == "FOG":
                background.blit(self.weather.fog_overlay, (0, 0))
            elif weather_mode == "NIGHT":
                background.blit(self.weather.night_overlay, (0, 0))
            elif weather_mode in ("CLOUDY", "STORM", "SUNSET", "SUNRISE"):
                background.blit(self.weather.mood_overlay, (0, 0))
                for x in (ROAD_LEFT - 65, ROAD_RIGHT + 65):
                    for y in range(80, HEIGHT, 150):
                        pygame.draw.circle(background, (255, 225, 145), (x, y), 5)
                        pygame.draw.circle(background, (255, 225, 145), (x, y), 19, 1)
            self._race_backgrounds[key] = background

        SCREEN.blit(background, (0, 0))
        self.road.draw_scrolling_scenery(SCREEN)
        self.road.draw_markings(SCREEN)

    def draw_hud(self):
        # Top panel
        pygame.draw.rect(
            SCREEN, BLACK,
            (0, 0, WIDTH, 105)
        )

        draw_text(
            SCREEN, "LOS ANGELES RACING",
            FONT, CYAN, 25, 12
        )

        draw_text(
            SCREEN, f"DRIVER: {self.driver.name}",
            SMALL_FONT, WHITE, 25, 48
        )

        draw_text(
            SCREEN, f"SCORE: {self.race.score}",
            FONT, YELLOW, 420, 15
        )

        draw_text(
            SCREEN,
            f"LAP: {min(self.race.laps_completed + 1, TARGET_LAPS)}/{TARGET_LAPS}",
            FONT, WHITE, 420, 55
        )

        # Speed
        draw_text(
            SCREEN, "SPEED",
            SMALL_FONT, WHITE, 790, 12
        )

        draw_text(
            SCREEN,
            int(self.player.speed),
            BIG_FONT, CYAN, 860, 10
        )

        draw_text(
            SCREEN, "KM/H",
            SMALL_FONT, WHITE, 930, 45
        )

        # Fuel
        draw_text(
            SCREEN, "FUEL",
            SMALL_FONT, WHITE, 25, 115
        )

        fuel_color = GREEN if self.player.fuel > 30 else RED

        draw_bar(
            SCREEN, 25, 140, 180, 18,
            self.player.fuel, 100, fuel_color
        )

        # Nitro
        draw_text(
            SCREEN, "NITRO",
            SMALL_FONT, WHITE, 25, 175
        )

        draw_bar(
            SCREEN, 25, 200, 180, 18,
            self.player.nitro, 100, CYAN
        )

        # Controls
        draw_text(
            SCREEN, "WASD / ARROWS: DRIVE",
            SMALL_FONT, WHITE, 790, 120
        )

        draw_text(
            SCREEN, "SPACE: NITRO",
            SMALL_FONT, CYAN, 790, 150
        )

        draw_text(
            SCREEN, "P: PAUSE",
            SMALL_FONT, WHITE, 790, 180
        )

        draw_text(
            SCREEN, f"WEATHER: {self.weather.mode}",
            SMALL_FONT, BABY_BLUE, 790, 210
        )
        if self.player.speed > 0:
            draw_text(SCREEN, f"WALLET: {self.wallet} COINS", SMALL_FONT, YELLOW, 790, 240)
        draw_text(SCREEN, f"BEST: {self.high_score}", SMALL_FONT, YELLOW, 790, 320)
        draw_text(SCREEN, f"CLOAK: {self.player.invisible_timer:.1f}s  FLIGHT: {self.player.flight_timer:.1f}s", SMALL_FONT, CYAN, 790, 270)
        draw_text(SCREEN, f"I:{self.cloak_charges}  F:{self.flight_charges}", SMALL_FONT, WHITE, 790, 295)

    def refresh_touch_controls(self):
        """Update held touch buttons from current finger/mouse positions."""
        points = list(self.touch_points.values())
        if self.mouse_held and self.mouse_position is not None:
            points.append(self.mouse_position)
        self.touch_controls = {
            name: any(rect.collidepoint(point) for point in points)
            for name, rect in TOUCH_BUTTONS.items()
        }

    def draw_touch_button(self, name, label, color=WHITE):
        rect = TOUCH_BUTTONS[name]
        active = self.touch_controls.get(name, False)
        key = (name, active, color)
        layer = self._touch_button_cache.get(key)
        if layer is None:
            fill = (35, 155, 175, 210) if active else (15, 20, 32, 175)
            layer = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
            pygame.draw.rect(layer, fill, (0, 0, rect.width, rect.height), border_radius=16)
            pygame.draw.rect(layer, color, (0, 0, rect.width, rect.height), 3, border_radius=16)
            self._touch_button_cache[key] = layer
        SCREEN.blit(layer, rect.topleft)
        label_key = (label, color)
        label_image = self._touch_label_cache.get(label_key)
        if label_image is None:
            label_image = FONT.render(label, True, color)
            self._touch_label_cache[label_key] = label_image
        SCREEN.blit(label_image, label_image.get_rect(center=rect.center))

    def draw_touch_controls(self):
        self.draw_touch_button("left", "â", CYAN)
        self.draw_touch_button("right", "â¶", CYAN)
        self.draw_touch_button("brake", "BRAKE", WHITE)
        self.draw_touch_button("gas", "GAS", YELLOW)
        self.draw_touch_button("nitro", "NITRO  â¡", CYAN)
        self.draw_touch_button("cloak", "CLOAK", BABY_BLUE)
        self.draw_touch_button("fly", "FLY", PASTEL_PURPLE)
        self.draw_touch_button("pause", "PAUSE", WHITE)

    def draw_calendar_theme(self):
        """Draw only a compact cached seasonal badge; keep the race view unobstructed."""
        event_name, accent = get_calendar_event()
        if not event_name:
            return
        badge = self._calendar_surfaces.get(event_name)
        if badge is None:
            badge = pygame.Surface((235, 36), pygame.SRCALPHA)
            rect = pygame.Rect(0, 0, 235, 36)
            pygame.draw.rect(badge, (12, 15, 27), rect, border_radius=10)
            pygame.draw.rect(badge, accent, rect, 2, border_radius=10)
            label = SMALL_FONT.render(event_name, True, accent)
            badge.blit(label, label.get_rect(center=rect.center))
            self._calendar_surfaces[event_name] = badge
        SCREEN.blit(badge, (WIDTH - 255, 12))

    def draw_menu(self):
        """Pink-luxury/Y2K main menu, designed for the existing touch flow."""
        (top_colour, bottom_colour), event_name, accent = get_season_palette()
        SCREEN.blit(LUXURY_MENU_BACKGROUND, (0, 0))

        # Soft seasonal wash keeps calendar events while preserving the game's identity.
        if event_name:
            wash_cache = getattr(self, "_seasonal_menu_washes", None)
            if wash_cache is None:
                wash_cache = {}
                self._seasonal_menu_washes = wash_cache
            wash = wash_cache.get(tuple(accent))
            if wash is None:
                wash = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
                wash.fill((*accent, 22))
                wash_cache[tuple(accent)] = wash
            SCREEN.blit(wash, (0, 0))

        # Header / chrome wordmark.
        shadow = MENU_TITLE_FONT.render("LOS ANGELES", True, (28, 12, 27))
        SCREEN.blit(shadow, shadow.get_rect(center=(WIDTH // 2 + 3, 73)))
        title = MENU_TITLE_FONT.render("LOS ANGELES", True, (255, 224, 239))
        SCREEN.blit(title, title.get_rect(center=(WIDTH // 2, 69)))
        pygame.draw.line(SCREEN, (229, 139, 180), (315, 105), (685, 105), 2)
        draw_text(SCREEN, "S T R E E T   R A C I N G", MENU_SUBTITLE_FONT, (255, 176, 211), WIDTH // 2, 130, True)
        draw_text(SCREEN, "CALIFORNIA • EST. 2026", MENU_TINY_FONT, (225, 190, 211), WIDTH // 2, 158, True)

        # Glass-style selected-car showcase.
        showcase = pygame.Rect(300, 183, 400, 275)
        glass = pygame.Surface((showcase.width, showcase.height), pygame.SRCALPHA)
        pygame.draw.rect(glass, (17, 14, 29, 118), glass.get_rect(), border_radius=24)
        pygame.draw.rect(glass, (239, 155, 195, 115), glass.get_rect(), 2, border_radius=24)
        SCREEN.blit(glass, showcase.topleft)
        pygame.draw.ellipse(SCREEN, (233, 124, 177), (390, 405, 220, 22), 2)
        pygame.draw.ellipse(SCREEN, (233, 124, 177, 80), (410, 410, 180, 12), 1)

        car_data = self.cars[self.selected_car]
        name, brand, colour, speed, acceleration = car_data
        preview = Car(name, brand, colour, speed, acceleration)
        preview_surface = pygame.Surface((82, 132), pygame.SRCALPHA)
        preview.draw(preview_surface, 10, 8)
        preview_surface = pygame.transform.smoothscale(preview_surface, (132, 212))
        SCREEN.blit(preview_surface, preview_surface.get_rect(center=(500, 310)))

        # Car selector arrows remain large enough for touch screens.
        left_arrow = pygame.Rect(320, 285, 58, 66)
        right_arrow = pygame.Rect(622, 285, 58, 66)
        for rect, symbol in ((left_arrow, "‹"), (right_arrow, "›")):
            pygame.draw.rect(SCREEN, (52, 29, 52), rect, border_radius=18)
            pygame.draw.rect(SCREEN, (237, 150, 193), rect, 2, border_radius=18)
            draw_text(SCREEN, symbol, make_menu_font(48, bold=True), (255, 218, 235), rect.centerx, rect.centery - 3, True)

        draw_text(SCREEN, f"{brand.upper()}  {name.upper()}", MENU_SUBTITLE_FONT, (255, 226, 239), WIDTH // 2, 429, True)
        draw_text(SCREEN, f"TOP SPEED  {speed}     •     ACCELERATION  {acceleration}", MENU_TINY_FONT, (228, 185, 207), WIDTH // 2, 450, True)
        draw_text(SCREEN, f"CAR {self.selected_car + 1} / {len(self.cars)}  •  TAP ARROWS TO CHANGE", MENU_TINY_FONT, (244, 151, 190), WIDTH // 2, 478, True)

        if getattr(self, "daily_bonus_message", ""):
            draw_text(SCREEN, self.daily_bonus_message, MENU_SMALL_FONT, (255, 224, 239), WIDTH // 2, 184, True)

        # Compact navigation dock.
        nav_items = [("MISSIONS", "missions"), ("AWARDS", "achievements"), ("GARAGE", "garage"), ("CITY", "city"), ("RECORDS", "leaderboard"), ("SETTINGS", "settings"), ("MORE", "feature_hub")]
        nav_y = 520
        nav_width = 132
        gap = 8
        total = len(nav_items) * nav_width + (len(nav_items) - 1) * gap
        start_x = (WIDTH - total) // 2
        for i, (label, _state) in enumerate(nav_items):
            rect = pygame.Rect(start_x + i * (nav_width + gap), nav_y, nav_width, 43)
            pygame.draw.rect(SCREEN, (30, 20, 38), rect, border_radius=13)
            pygame.draw.rect(SCREEN, (192, 112, 153), rect, 1, border_radius=13)
            draw_text(SCREEN, label, MENU_BUTTON_FONT, (255, 220, 236), rect.centerx, rect.centery, True)

        # Wallet/status capsule and primary call-to-action.
        status = pygame.Rect(280, 579, 440, 31)
        pygame.draw.rect(SCREEN, (27, 19, 34), status, border_radius=15)
        pygame.draw.rect(SCREEN, (151, 91, 126), status, 1, border_radius=15)
        draw_text(SCREEN, f"WALLET  {self.wallet}     |     BEST SCORE  {self.high_score}", MENU_TINY_FONT, (255, 214, 231), status.centerx, status.centery, True)

        next_rect = pygame.Rect(300, 625, 400, 55)
        pygame.draw.rect(SCREEN, (91, 30, 62), (next_rect.x + 3, next_rect.y + 4, next_rect.width, next_rect.height), border_radius=17)
        pygame.draw.rect(SCREEN, (229, 128, 174), next_rect, border_radius=17)
        pygame.draw.rect(SCREEN, (255, 218, 237), next_rect, 2, border_radius=17)
        draw_text(SCREEN, "START  •  CHOOSE YOUR DRIVER", MENU_BUTTON_FONT, WHITE, next_rect.centerx, next_rect.centery, True)

    def draw_feature_screen(self, title, rows, back_label="BACK"):
        (top_colour, bottom_colour), event_name, accent = get_season_palette()
        SCREEN.fill(top_colour)
        pygame.draw.rect(SCREEN, bottom_colour, (0, 125, WIDTH, HEIGHT - 125))
        draw_text(SCREEN, title, BIG_FONT, CYAN, WIDTH // 2, 58, True)
        for i, row in enumerate(rows[:8]):
            y = 135 + i * 55
            rect = pygame.Rect(70, y, 860, 43)
            pygame.draw.rect(SCREEN, (43, 55, 75), rect, border_radius=9)
            draw_text(SCREEN, row, SMALL_FONT, WHITE, rect.x + 18, rect.centery, False)
        back_rect = pygame.Rect(65, 620, 210, 62)
        pygame.draw.rect(SCREEN, (75, 80, 95), back_rect, border_radius=12)
        draw_text(SCREEN, back_label, FONT, WHITE, back_rect.centerx, back_rect.centery, True)
        self.draw_calendar_theme()

    def draw_missions_screen(self):
        self.refresh_daily_missions()
        rows = []
        for title, desc, key, target, reward in self.daily_missions:
            progress = self.daily_mission_progress.get(key, 0)
            status = "CLAIMED" if progress >= target else f"{progress}/{target}"
            rows.append(f"{title}  |  {desc}  |  {status}  |  REWARD: {reward} COINS")
        rows.append(f"DAILY RESET: {self.daily_mission_date}")
        self.draw_feature_screen("DAILY MISSIONS", rows)

    def draw_achievements_screen(self):
        achievements = [
            ("FIRST_RACE", "FIRST RACE - Complete your first race (+25)"),
            ("TEN_RACES", "RACE VETERAN - Complete 10 races (+100)"),
            ("COIN_COLLECTOR", "COIN COLLECTOR - Collect 50 coins (+75)"),
            ("SAVING_STAR", "SAVING STAR - Hold 500 coins (+100)"),
            ("SPEED_LEGEND", "SPEED LEGEND - Score 10,000 (+150)"),
            ("STYLE_ICON", "STYLE ICON - Own 5 custom styles (+80)"),
            ("LIMITED_COLLECTOR", "LIMITED COLLECTOR - Own 2 special cars (+150)"),
        ]
        rows = [f"{'UNLOCKED' if key in self.achievement_ids else 'LOCKED'}  |  {desc}" for key, desc in achievements]
        self.draw_feature_screen("ACHIEVEMENTS", rows)

    def draw_garage_screen(self):
        rows = [f"STANDARD FLEET: {len(self.cars)} VEHICLES | SELECTED: {self.cars[self.selected_car][1]} {self.cars[self.selected_car][0]}"]
        rows.append(f"SPECIAL VEHICLES OWNED: {len(self.owned_limited_editions)}/{len(self.limited_editions)}")
        for name, data in self.limited_editions.items():
            status = "OWNED" if name in self.owned_limited_editions else f"LOCKED - {data['cost']} COINS"
            equipped = " - EQUIPPED" if self.equipped_limited_edition == name else ""
            rows.append(f"TAP TO UNLOCK/EQUIP: {name}  |  {status}{equipped}")
        rows.append("Special editions are saved to your collection.")
        self.draw_feature_screen("GARAGE COLLECTION", rows)

    def draw_city_screen(self):
        rows = [f"{'SELECTED' if city == self.selected_location else 'TAP TO SELECT'}  |  {city}" for city in self.location_names]
        rows.append("Each race uses your selected city as its event location.")
        self.draw_feature_screen("LOS ANGELES CITY TOUR", rows)

    def draw_leaderboard_screen(self):
        rows = [f"RACES COMPLETED: {self.races_completed}", f"TOTAL SCORE: {self.total_score}", f"TOTAL COINS COLLECTED: {self.total_coins_collected}", f"WALLET: {self.wallet}", f"BEST OVERALL SCORE: {self.high_score}"]
        ranked = sorted(self.driver_records.items(), key=lambda item: item[1], reverse=True)[:3]
        rows += [f"TOP DRIVER #{i+1}: {name} - {score}" for i, (name, score) in enumerate(ranked)]
        self.draw_feature_screen("CAREER LEADERBOARD", rows)

    def draw_settings_screen(self):
        rows = [f"SOUND EFFECTS: {'ON' if self.sound_enabled else 'OFF'}  |  TAP TO TOGGLE", f"MUSIC: {'ON' if self.music_enabled else 'OFF'}  |  TAP TO TOGGLE ORIGINAL GAME LOOP", f"WEATHER: {self.selected_weather}", f"CITY: {self.selected_location}"]
        self.draw_feature_screen("GAME SETTINGS", rows)

    def draw_driver_screen(self):
        (top_colour, bottom_colour), event_name, accent = get_season_palette()
        SCREEN.fill(top_colour)
        pygame.draw.rect(SCREEN, bottom_colour, (0, 130, WIDTH, HEIGHT - 130))
        draw_text(SCREEN, "CHOOSE YOUR DRIVER", BIG_FONT, CYAN, WIDTH // 2, 55, True)
        draw_text(SCREEN, "Choose a racing legend or enter your own name", SMALL_FONT, WHITE, WIDTH // 2, 105, True)

        for i, name in enumerate(self.driver_names):
            col, row = i % 2, i // 2
            rect = pygame.Rect(95 + col * 410, 145 + row * 78, 365, 58)
            pygame.draw.rect(SCREEN, (45, 55, 75), rect, border_radius=12)
            if i == self.driver_choice and not self.custom_driver_name:
                pygame.draw.rect(SCREEN, CYAN, rect, 3, border_radius=12)
            draw_text(SCREEN, name, SMALL_FONT, WHITE, rect.centerx, rect.centery - 9, True)
            record = self.driver_records.get(name, 0)
            draw_text(SCREEN, f"RECORD: {record}", make_font(14), YELLOW, rect.centerx, rect.centery + 14, True)

        custom_rect = pygame.Rect(105, 475, 790, 58)
        pygame.draw.rect(SCREEN, (35, 42, 58), custom_rect, border_radius=10)
        pygame.draw.rect(SCREEN, YELLOW if self.name_input_active else WHITE, custom_rect, 2, border_radius=10)
        shown = self.custom_driver_name if self.custom_driver_name else "TAP TO TYPE YOUR NAME"
        draw_text(SCREEN, shown, SMALL_FONT, WHITE, custom_rect.centerx, custom_rect.centery, True)
        draw_text(SCREEN, "Your name will replace the selected driver", SMALL_FONT, CYAN, WIDTH // 2, 550, True)

        back_rect = pygame.Rect(65, 605, 210, 62)
        next_rect = pygame.Rect(650, 605, 285, 62)
        pygame.draw.rect(SCREEN, (75, 80, 95), back_rect, border_radius=12)
        pygame.draw.rect(SCREEN, GREEN, next_rect, border_radius=12)
        draw_text(SCREEN, "BACK", FONT, WHITE, back_rect.centerx, back_rect.centery, True)
        draw_text(SCREEN, "CONTINUE: SHOP", FONT, WHITE, next_rect.centerx, next_rect.centery, True)

    def draw_shop_screen(self):
        (top_colour, bottom_colour), event_name, accent = get_season_palette()
        SCREEN.fill(top_colour)
        pygame.draw.rect(SCREEN, bottom_colour, (0, 125, WIDTH, HEIGHT - 125))
        draw_text(SCREEN, "RACING SHOP", BIG_FONT, CYAN, WIDTH // 2, 48, True)
        draw_text(SCREEN, f"WALLET: {self.wallet} COINS", FONT, YELLOW, WIDTH // 2, 95, True)
        items = [
            ("COLOURS - 10 COINS", ["Pastel yellow", "Peach", "Light green", "Sky blue", "Burgundy", "Cherry"]),
            ("CAR DESIGNS - 20 COINS", ["Black dots", "White dots", "Black stripes", "White stripes", "Cherry pattern", "Pink hearts", "Red hearts"]),
            ("POWER-UPS", ["Revive - 35", "Invisibility 10s - 45", "Flight 15s - 60"])
        ]
        y = 145
        for heading, options in items:
            draw_text(SCREEN, heading, FONT, WHITE, 45, y, False)
            y += 30
            for i, option in enumerate(options):
                col, row = i % 3, i // 3
                rect = pygame.Rect(45 + col * 310, y + row * 47, 285, 38)
                label = option
                already_owned = False
                if heading.startswith("COLOURS"):
                    item_name = option
                    already_owned = item_name in self.owned_colours
                    if already_owned:
                        label = f"{item_name} - OWNED"
                elif heading.startswith("CAR DESIGNS"):
                    item_name = option
                    already_owned = item_name in self.owned_patterns
                    if already_owned:
                        label = f"{item_name} - OWNED"
                button_colour = (35, 105, 75) if already_owned else (48, 58, 78)
                pygame.draw.rect(SCREEN, button_colour, rect, border_radius=8)
                draw_text(SCREEN, label, make_font(16), YELLOW if not already_owned else WHITE, rect.centerx, rect.centery, True)
            y += ((len(options) + 2) // 3) * 47 + 15
        back_rect = pygame.Rect(65, 620, 210, 62)
        pygame.draw.rect(SCREEN, (75, 80, 95), back_rect, border_radius=12)
        draw_text(SCREEN, "BACK", FONT, WHITE, back_rect.centerx, back_rect.centery, True)
        next_rect = pygame.Rect(650, 620, 285, 62)
        pygame.draw.rect(SCREEN, GREEN, next_rect, border_radius=12)
        draw_text(SCREEN, "CONTINUE: WEATHER", SMALL_FONT, WHITE, next_rect.centerx, next_rect.centery, True)

    def draw_weather_screen(self):
        (top_colour, bottom_colour), event_name, accent = get_season_palette()
        SCREEN.fill(top_colour)
        pygame.draw.rect(SCREEN, bottom_colour, (0, 190, WIDTH, HEIGHT - 190))
        draw_text(SCREEN, "CHOOSE WEATHER", BIG_FONT, CYAN, WIDTH // 2, 125, True)
        draw_text(SCREEN, "Choose clear, snow, rain, fog or night conditions", FONT, WHITE, WIDTH // 2, 195, True)
        options = [("CLEAR", "SUNNY", (245, 190, 65)), ("SNOW", "SNOWY", (180, 220, 255)), ("RAIN", "RAINY", (100, 170, 220)), ("FOG", "FOGGY", (205, 215, 220)), ("NIGHT", "NIGHT", (145, 155, 230)), ("CLOUDY", "CLOUDY", (175, 190, 205)), ("STORM", "STORM", (150, 155, 190)), ("SUNSET", "SUNSET", (255, 135, 80)), ("SUNRISE", "SUNRISE", (255, 195, 130))]
        for i, (mode, label, colour) in enumerate(options):
            col, row = i % 3, i // 3
            rect = pygame.Rect(75 + col * 290, 235 + row * 112, 250, 92)
            pygame.draw.rect(SCREEN, (45, 55, 75), rect, border_radius=14)
            pygame.draw.rect(SCREEN, YELLOW if self.selected_weather == mode else WHITE, rect, 4 if self.selected_weather == mode else 2, border_radius=14)
            draw_text(SCREEN, label, BIG_FONT, colour, rect.centerx, rect.centery, True)
        back_rect = pygame.Rect(65, 590, 210, 70)
        next_rect = pygame.Rect(650, 590, 285, 70)
        pygame.draw.rect(SCREEN, (75, 80, 95), back_rect, border_radius=12)
        pygame.draw.rect(SCREEN, GREEN, next_rect, border_radius=12)
        draw_text(SCREEN, "BACK", FONT, WHITE, back_rect.centerx, back_rect.centery, True)
        draw_text(SCREEN, "CONTINUE: DIFFICULTY", SMALL_FONT, WHITE, next_rect.centerx, next_rect.centery, True)

    def draw_difficulty_screen(self):
        (top_colour, bottom_colour), event_name, accent = get_season_palette()
        SCREEN.fill(top_colour)
        pygame.draw.rect(SCREEN, bottom_colour, (0, 205, WIDTH, HEIGHT - 205))
        draw_text(SCREEN, "CHOOSE DIFFICULTY", BIG_FONT, CYAN, WIDTH // 2, 115, True)
        draw_text(SCREEN, "How busy should the traffic be?", FONT, WHITE, WIDTH // 2, 185, True)
        descriptions = {"EASY": "FEWER TRAFFIC CARS", "MEDIUM": "NORMAL TRAFFIC", "HARD": "MORE TRAFFIC CARS"}
        for i, level in enumerate(("EASY", "MEDIUM", "HARD")):
            rect = pygame.Rect(85 + i * 280, 270, 250, 150)
            pygame.draw.rect(SCREEN, (45, 55, 75), rect, border_radius=14)
            pygame.draw.rect(SCREEN, YELLOW if self.difficulty == level else WHITE, rect, 4 if self.difficulty == level else 2, border_radius=14)
            draw_text(SCREEN, level, BIG_FONT, WHITE, rect.centerx, rect.centery - 20, True)
            draw_text(SCREEN, descriptions[level], SMALL_FONT, CYAN, rect.centerx, rect.centery + 35, True)

        back_rect = pygame.Rect(65, 590, 210, 70)
        start_rect = pygame.Rect(650, 590, 285, 70)
        pygame.draw.rect(SCREEN, (75, 80, 95), back_rect, border_radius=12)
        pygame.draw.rect(SCREEN, GREEN, start_rect, border_radius=12)
        draw_text(SCREEN, "BACK", FONT, WHITE, back_rect.centerx, back_rect.centery, True)
        draw_text(SCREEN, "START RACE", FONT, WHITE, start_rect.centerx, start_rect.centery, True)

    def draw_end_screen(self, victory=False):
        (top_colour, bottom_colour), event_name, accent = get_season_palette()
        SCREEN.fill(top_colour)
        pygame.draw.rect(SCREEN, bottom_colour, (0, 220, WIDTH, HEIGHT - 220))

        if victory:
            title = "YOU WIN!"
            color = YELLOW
            subtitle = "YOU ARE THE STAR OF LOS ANGELES!"
        else:
            title = "GAME OVER"
            color = RED
            subtitle = "YOUR CAR HAS BEEN DESTROYED!"

        draw_text(
            SCREEN, title,
            TITLE_FONT, color,
            WIDTH // 2, 170, True
        )

        draw_text(SCREEN, f"PERSONAL RECORD: {self.high_score}", FONT, YELLOW, WIDTH // 2, 315, True)

        draw_text(
            SCREEN, subtitle,
            FONT, WHITE,
            WIDTH // 2, 265, True
        )

        draw_text(
            SCREEN,
            f"FINAL SCORE: {self.race.score}",
            BIG_FONT, CYAN,
            WIDTH // 2, 365, True
        )

        draw_text(
            SCREEN,
            f"DRIVER: {self.driver.name}",
            FONT, WHITE,
            WIDTH // 2, 435, True
        )

        draw_text(
            SCREEN,
            f"CAR: {self.player.brand} {self.player.name}",
            FONT, WHITE,
            WIDTH // 2, 475, True
        )

        if not victory and self.revive_available:
            draw_text(SCREEN, "TAP HERE: REVIVE (1 USE)", FONT, YELLOW, WIDTH // 2, 535, True)
        draw_text(SCREEN, "TAP HERE OR PRESS R TO RACE AGAIN", FONT, GREEN, WIDTH // 2, 585, True)

        draw_text(
            SCREEN, "PRESS ESC TO EXIT",
            SMALL_FONT, WHITE,
            WIDTH // 2, 610, True
        )

    def draw(self):
        if self.state == "menu":
            self.draw_menu()
            self.draw_calendar_theme()
            return
        if self.state == "driver_select":
            self.draw_driver_screen()
            self.draw_calendar_theme()
            return
        if self.state == "shop":
            self.draw_shop_screen()
            self.draw_calendar_theme()
            return
        if self.state == "weather_select":
            self.draw_weather_screen()
            self.draw_calendar_theme()
            return
        if self.state == "missions":
            self.draw_missions_screen(); return
        if self.state == "achievements":
            self.draw_achievements_screen(); return
        if self.state == "garage":
            self.draw_garage_screen(); return
        if self.state == "city":
            self.draw_city_screen(); return
        if self.state == "leaderboard":
            self.draw_leaderboard_screen(); return
        if self.state == "settings":
            self.draw_settings_screen(); return
        if self.state == "difficulty":
            self.draw_difficulty_screen()
            self.draw_calendar_theme()
            return

        if self.state in ("game_over", "victory"):
            self.draw_end_screen(self.state == "victory")
            self.draw_calendar_theme()
            return

        self.draw_city_environment()
        self.draw_calendar_theme()

        for car in self.traffic:
            car.draw(SCREEN)

        self.player.draw(SCREEN)

        for coin in self.coins:
            coin.draw(SCREEN)

        self.weather.draw(SCREEN)
        self.draw_hud()
        self.draw_touch_controls()

        if self.paused:
            overlay = getattr(self, "_pause_overlay", None)
            if overlay is None:
                overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
                overlay.fill((0, 0, 0, 175))
                self._pause_overlay = overlay
            SCREEN.blit(overlay, (0, 0))

            draw_text(
                SCREEN, "PAUSED",
                TITLE_FONT, YELLOW,
                WIDTH // 2, HEIGHT // 2, True
            )

            draw_text(
                SCREEN, "TAP RESUME OR PRESS P",
                FONT, WHITE,
                WIDTH // 2, HEIGHT // 2 + 75, True
            )
            self.draw_touch_button("resume", "RESUME", YELLOW)
            home_rect = pygame.Rect(390, 480, 220, 65)
            pygame.draw.rect(SCREEN, (75, 80, 95), home_rect, border_radius=12)
            draw_text(SCREEN, "HOME", FONT, WHITE, home_rect.centerx, home_rect.centery, True)

    def update_driver_record(self):
        """Keep the best score for the driver used in the current race."""
        if self.race is None or self.driver is None:
            return
        driver_name = self.driver.name
        self.driver_records[driver_name] = max(
            self.driver_records.get(driver_name, 0), int(self.race.score)
        )
        self.high_score = max(self.high_score, int(self.race.score))
        self.check_achievements()
        self.save_progress()

    def buy_or_equip_limited_edition(self, name):
        if name not in self.limited_editions:
            return
        data = self.limited_editions[name]
        if name not in self.owned_limited_editions:
            if self.wallet < data["cost"]:
                self.daily_bonus_message = "NOT ENOUGH COINS"
                return
            self.wallet -= data["cost"]
            self.owned_limited_editions.add(name)
            self.play_sound("reward")
        self.equipped_limited_edition = name
        self.check_achievements()
        self.save_progress()

    def revive(self):
        if self.revive_available and self.state == "game_over":
            self.revive_available = False
            self.save_progress()
            self.player.x = WIDTH // 2 - self.player.width // 2
            self.player.y = HEIGHT - 150
            self.player.speed = max(500, self.player.speed)
            self.player.invulnerable_timer = 4.0
            self.state = "playing"

    def buy_colour(self, name):
        palette = {
            "Pastel yellow": PASTEL_YELLOW, "Peach": PASTEL_PEACH,
            "Light green": PASTEL_MINT, "Sky blue": BABY_BLUE,
            "Burgundy": (128, 0, 45), "Cherry": (190, 20, 55)
        }
        if name in palette and name not in self.owned_colours and self.wallet >= 10:
            self.wallet -= 10
            self.selected_colour = palette[name]
            self.owned_colours.add(name)
            self.check_achievements()
            self.save_progress()

    def buy_pattern(self, name):
        patterns = {
            "Black dots": ("dots", BLACK), "White dots": ("dots", WHITE),
            "Black stripes": ("stripes", BLACK), "White stripes": ("stripes", WHITE),
            "Cherry pattern": ("cherries", (190, 20, 55)),
            "Pink hearts": ("hearts", BABY_PINK), "Red hearts": ("hearts", RED)
        }
        if name in patterns and name not in self.owned_patterns and self.wallet >= 20:
            self.wallet -= 20
            self.selected_pattern = patterns[name]
            self.owned_patterns.add(name)
            self.check_achievements()
            self.save_progress()

    def handle_shop_tap(self, x, y):
        """Handle shop buttons using the exact rectangles used by draw_shop_screen."""
        colour_names = ["Pastel yellow", "Peach", "Light green", "Sky blue", "Burgundy", "Cherry"]
        pattern_names = ["Black dots", "White dots", "Black stripes", "White stripes", "Cherry pattern", "Pink hearts", "Red hearts"]

        for i, name in enumerate(colour_names):
            rect = pygame.Rect(45 + (i % 3) * 310, 175 + (i // 3) * 47, 285, 38)
            if rect.collidepoint(x, y):
                self.buy_colour(name)
                return

        for i, name in enumerate(pattern_names):
            rect = pygame.Rect(45 + (i % 3) * 310, 314 + (i // 3) * 47, 285, 38)
            if rect.collidepoint(x, y):
                self.buy_pattern(name)
                return

        power_rects = [
            (pygame.Rect(45, 500, 285, 38), "revive"),
            (pygame.Rect(355, 500, 285, 38), "cloak"),
            (pygame.Rect(665, 500, 285, 38), "flight"),
        ]
        for rect, power in power_rects:
            if rect.collidepoint(x, y):
                if power == "revive" and self.wallet >= 35:
                    self.wallet -= 35
                    self.revive_available = True
                elif power == "cloak" and self.wallet >= 45:
                    self.wallet -= 45
                    self.cloak_charges += 1
                elif power == "flight" and self.wallet >= 60:
                    self.wallet -= 60
                    self.flight_charges += 1
                self.save_progress()
                return

    def handle_menu_tap(self, x, y):
        # Career/collection features are available directly from the main menu.
        if self.state in ("missions", "achievements", "garage", "city", "leaderboard", "settings"):
            if pygame.Rect(65, 620, 210, 62).collidepoint(x, y):
                self.state = "menu"
                return
            if self.state == "garage":
                for i, name in enumerate(self.limited_editions):
                    row_rect = pygame.Rect(70, 135 + (i + 2) * 55, 860, 43)
                    if row_rect.collidepoint(x, y):
                        self.buy_or_equip_limited_edition(name)
                        return
            elif self.state == "city":
                for i, city in enumerate(self.location_names):
                    if pygame.Rect(70, 135 + i * 55, 860, 43).collidepoint(x, y):
                        self.selected_location = city
                        self.save_progress()
                        return
            elif self.state == "settings":
                if pygame.Rect(70, 135, 860, 43).collidepoint(x, y):
                    self.sound_enabled = not self.sound_enabled
                    self.save_progress()
                    return
                if pygame.Rect(70, 190, 860, 43).collidepoint(x, y):
                    self.music_enabled = not self.music_enabled
                    if not self.music_enabled and self.background_music is not None:
                        self.background_music.stop(); self.background_music = None
                    self.save_progress()
                    return
            return

        # Required screen flow: car -> driver/name -> shop -> weather -> difficulty -> race.
        if self.state == "menu":
            nav_items = ["missions", "achievements", "garage", "city", "leaderboard", "settings", "feature_hub"]
            nav_width, gap = 132, 8
            start_x = (WIDTH - (len(nav_items) * nav_width + (len(nav_items) - 1) * gap)) // 2
            for i, target_state in enumerate(nav_items):
                nav_rect = pygame.Rect(start_x + i * (nav_width + gap), 520, nav_width, 43)
                if nav_rect.collidepoint(x, y):
                    self.state = target_state
                    return
            if pygame.Rect(320, 285, 58, 66).collidepoint(x, y):
                self.selected_car = (self.selected_car - 1) % len(self.cars)
                self.save_progress()
                return
            if pygame.Rect(622, 285, 58, 66).collidepoint(x, y):
                self.selected_car = (self.selected_car + 1) % len(self.cars)
                self.save_progress()
                return
            if pygame.Rect(300, 625, 400, 55).collidepoint(x, y):
                self.driver_choice = 0
                self.custom_driver_name = ""
                self.name_input_active = False
                self.state = "driver_select"
                return

        elif self.state == "driver_select":
            # Driver cards
            for i in range(len(self.driver_names)):
                col, row = i % 2, i // 2
                rect = pygame.Rect(95 + col * 410, 145 + row * 78, 365, 58)
                if rect.collidepoint(x, y):
                    self.driver_choice = i
                    self.custom_driver_name = ""
                    self.name_input_active = False
                    pygame.key.stop_text_input()
                    return

            # Custom name field
            if pygame.Rect(105, 475, 790, 58).collidepoint(x, y):
                self.name_input_active = True
                try:
                    pygame.key.start_text_input()
                except Exception:
                    pass
                return

            # Back and continue buttons
            if pygame.Rect(65, 605, 210, 62).collidepoint(x, y):
                self.name_input_active = False
                pygame.key.stop_text_input()
                self.state = "menu"
                return
            if pygame.Rect(650, 605, 285, 62).collidepoint(x, y):
                self.name_input_active = False
                pygame.key.stop_text_input()
                self.save_progress()
                self.state = "shop"
                return

        elif self.state == "shop":
            if pygame.Rect(65, 620, 210, 62).collidepoint(x, y):
                self.state = "driver_select"
            elif pygame.Rect(650, 620, 285, 62).collidepoint(x, y):
                self.state = "weather_select"
            else:
                self.handle_shop_tap(x, y)

        elif self.state == "weather_select":
            options = [(mode, pygame.Rect(75 + (i % 3) * 290, 235 + (i // 3) * 112, 250, 92)) for i, mode in enumerate(("CLEAR", "SNOW", "RAIN", "FOG", "NIGHT", "CLOUDY", "STORM", "SUNSET", "SUNRISE"))]
            for mode, rect in options:
                if rect.collidepoint(x, y):
                    self.selected_weather = mode
                    self.save_progress()
                    return
            if pygame.Rect(65, 590, 210, 70).collidepoint(x, y):
                self.state = "shop"
                return
            if pygame.Rect(650, 590, 285, 70).collidepoint(x, y):
                self.state = "difficulty"
                return

        elif self.state == "difficulty":
            for i, level in enumerate(("EASY", "MEDIUM", "HARD")):
                rect = pygame.Rect(85 + i * 280, 270, 250, 150)
                if rect.collidepoint(x, y):
                    self.difficulty = level
                    self.save_progress()
                    return
            if pygame.Rect(65, 590, 210, 70).collidepoint(x, y):
                self.state = "weather_select"
                return
            if pygame.Rect(650, 590, 285, 70).collidepoint(x, y):
                self.start_game()
                return

        elif self.state in ("game_over", "victory"):
            if self.state == "game_over" and self.revive_available and pygame.Rect(300, 505, 400, 58).collidepoint(x, y):
                self.revive()
            else:
                # Every new race returns to driver selection so the player can
                # choose a different racing name each time.
                self.driver_choice = 0
                self.custom_driver_name = ""
                self.name_input_active = False
                self.state = "driver_select"

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.VIDEORESIZE:
                # Older desktop Pygame backends need an explicit resize call.
                try:
                    global _DISPLAY_SURFACE
                    _DISPLAY_SURFACE = pygame.display.set_mode(
                        (max(320, int(event.w)), max(240, int(event.h))),
                        pygame.RESIZABLE
                    )
                except Exception:
                    pass
            if event.type == pygame.QUIT:
                self.save_progress()
                pygame.quit(); sys.exit()
            if event.type == pygame.TEXTINPUT and self.state == "signup":
                cleaned = "".join(ch for ch in event.text if ch.isalnum() or ch in " _-")
                self.signup_name = (self.signup_name + cleaned)[:16]
            elif event.type == pygame.TEXTINPUT and self.state == "driver_select" and self.name_input_active:
                self.custom_driver_name = (self.custom_driver_name + event.text)[:22]
            if event.type == pygame.KEYDOWN:
                # F11 toggles fullscreen on laptops/desktops. Touch devices
                # simply ignore this shortcut and keep their native window.
                if event.key == pygame.K_F11:
                    toggle_desktop_fullscreen()
                    continue
                if event.key == pygame.K_ESCAPE:
                    if self.name_input_active:
                        self.name_input_active = False
                        pygame.key.stop_text_input()
                    else:
                        self.save_progress()
                        pygame.quit(); sys.exit()
                if self.state == "signup":
                    if event.key == pygame.K_BACKSPACE:
                        self.signup_name = self.signup_name[:-1]
                    elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        self.complete_signup()
                    continue
                if self.state == "driver_select" and self.name_input_active:
                    if event.key == pygame.K_BACKSPACE:
                        self.custom_driver_name = self.custom_driver_name[:-1]
                elif self.state == "menu":
                    if event.key in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4):
                        self.selected_car = int(event.unicode) - 1
                    elif event.key == pygame.K_RETURN:
                        self.state = "driver_select"
                elif self.state == "playing":
                    if event.key == pygame.K_p: self.paused = not self.paused
                    if event.key == pygame.K_h and self.paused:
                        self.paused = False
                        self.state = "menu"
                    if event.key == pygame.K_i and getattr(self, "cloak_charges", 0) > 0:
                        self.cloak_charges -= 1; self.player.invisible_timer = 10; self.save_progress()
                    if event.key == pygame.K_f and getattr(self, "flight_charges", 0) > 0:
                        self.flight_charges -= 1; self.player.flight_timer = 15; self.save_progress()
                elif self.state in ("game_over", "victory") and event.key == pygame.K_r:
                    self.driver_choice = 0
                    self.custom_driver_name = ""
                    self.name_input_active = False
                    self.state = "driver_select"

            # Mouse is useful for simulators; touch IDs below preserve simultaneous multi-touch.
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                # Ignore the mouse event generated from the same iOS touch.
                if pygame.time.get_ticks() - self.last_finger_event_ms < 700:
                    continue
                logical_pos = logical_mouse_position(event.pos)
                self.mouse_position = logical_pos; self.mouse_held = True
                x, y = logical_pos
                if self.state in ("intro", "signup", "menu", "driver_select", "shop", "new_store", "item_select", "weather_select", "environment_select", "difficulty", "game_over", "victory", "missions", "achievements", "garage", "city", "leaderboard", "settings", "feature_hub", "car_showroom", "performance_lab", "race_modes", "open_world", "driver_ai", "career_profile", "seasonal_events", "social_photo", "settings_save", "tabriz_online"):
                    self.handle_menu_tap(x, y)
                elif self.state == "playing":
                    if self.paused and TOUCH_BUTTONS["resume"].collidepoint((x, y)):
                        self.paused = False
                    elif self.paused and pygame.Rect(390, 480, 220, 65).collidepoint((x, y)):
                        self.paused = False
                        self.state = "menu"
                        self.driver_choice = 0
                        self.custom_driver_name = ""
                        self.name_input_active = False
                        self.touch_points.clear()
                    elif TOUCH_BUTTONS["pause"].collidepoint((x, y)):
                        self.paused = not self.paused
            elif event.type == pygame.MOUSEMOTION and self.mouse_held:
                self.mouse_position = logical_mouse_position(event.pos)
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self.mouse_held = False; self.mouse_position = None

            if event.type == pygame.FINGERDOWN:
                self.last_finger_event_ms = pygame.time.get_ticks()
                pos = logical_touch_position(event.x, event.y)
                self.touch_points[event.finger_id] = pos
                x, y = pos
                if self.state in ("intro", "signup", "menu", "driver_select", "shop", "new_store", "item_select", "weather_select", "environment_select", "difficulty", "game_over", "victory", "missions", "achievements", "garage", "city", "leaderboard", "settings", "feature_hub", "car_showroom", "performance_lab", "race_modes", "open_world", "driver_ai", "career_profile", "seasonal_events", "social_photo", "settings_save", "tabriz_online"):
                    self.handle_menu_tap(x, y)
                elif self.state == "playing":
                    if self.paused and TOUCH_BUTTONS["resume"].collidepoint(pos):
                        self.paused = False
                    elif self.paused and pygame.Rect(390, 480, 220, 65).collidepoint(pos):
                        self.paused = False
                        self.state = "menu"
                        self.driver_choice = 0
                        self.custom_driver_name = ""
                        self.name_input_active = False
                        self.touch_points.clear()
                    elif TOUCH_BUTTONS["pause"].collidepoint(pos):
                        self.paused = not self.paused
            elif event.type == pygame.FINGERMOTION:
                self.last_finger_event_ms = pygame.time.get_ticks()
                self.touch_points[event.finger_id] = logical_touch_position(event.x, event.y)
            elif event.type == pygame.FINGERUP:
                self.last_finger_event_ms = pygame.time.get_ticks()
                self.touch_points.pop(event.finger_id, None)

            # Activate purchased powers with dedicated touch buttons.
            if event.type in (pygame.FINGERDOWN, pygame.MOUSEBUTTONDOWN) and self.state == "playing":
                pos = logical_touch_position(event.x, event.y) if event.type == pygame.FINGERDOWN else logical_mouse_position(event.pos)
                if TOUCH_BUTTONS["cloak"].collidepoint(pos) and getattr(self, "cloak_charges", 0) > 0:
                    self.cloak_charges -= 1; self.player.invisible_timer = 10; self.save_progress()
                elif TOUCH_BUTTONS["fly"].collidepoint(pos) and getattr(self, "flight_charges", 0) > 0:
                    self.flight_charges -= 1; self.player.flight_timer = 15; self.save_progress()

    def run(self):
        while True:
            # Do not cap dt to 1/30: that made the whole race run in slow motion
            # whenever rendering fell below 30 FPS. Preserve real elapsed time.
            dt = min(CLOCK.tick(FPS) / 1000.0, 0.05)

            self.handle_events()
            self.update_music()
            self.update(dt)
            self.draw()

            present_frame()



# ============================================================
# SEASON 10 EXPANSION LAYER
# Adds persistent car ownership/upgrades, feature hub, race profiles,
# player progression, seasonal overview, and safer save recovery.
# ============================================================

S10_CAR_CATALOG = [
    ("Apex S", "LA Motors", (70, 160, 235), 1980, 165, 260),
    ("Vortex GT", "Vortex", (220, 45, 65), 2240, 195, 420),
    ("Night Runner", "Blackline", (35, 40, 58), 2160, 188, 390),
    ("Coastal R", "Pacific", (60, 190, 175), 2050, 172, 310),
    ("Thunder V8", "Westside", (225, 155, 45), 2100, 180, 340),
    ("Mirage X", "Mirage", (175, 115, 225), 2380, 205, 560),
    ("Classic 68", "Heritage", (195, 185, 155), 1840, 150, 220),
    ("Hyperion", "Hyperion", (235, 235, 245), 2520, 220, 850),
    ("Track Phantom", "Trackworks", (120, 130, 145), 2320, 215, 620),
    ("2026 Obsidian RS", "Obsidian", (35, 75, 135), 2580, 228, 980),
    ("2026 Apex Hyper GT", "Apex", (185, 205, 225), 2680, 238, 1150),
    ("2026 Neon V12", "Neon Works", (25, 45, 85), 2750, 245, 1300),
    ("Porsche 911 Turbo S", "Porsche", (205, 205, 215), 2820, 252, 1500),
    ("McLaren 750S", "McLaren", (235, 115, 35), 2910, 265, 2200),
    ("Ferrari SF90 Stradale", "Ferrari", (205, 35, 45), 2980, 275, 3000),
    ("Lamborghini Revuelto", "Lamborghini", (225, 195, 35), 3050, 282, 3500),
    ("Bugatti Chiron Super Sport", "Bugatti", (35, 85, 155), 3150, 290, 4500),
    ("Koenigsegg Jesko Absolut", "Koenigsegg", (185, 195, 205), 3220, 300, 4800),
    ("Tesla Roadster X-Fly", "Tesla", (185, 205, 220), 3300, 310, 5000),
]
S10_UPGRADES = {
    "ENGINE": ("Acceleration", 125, 9),
    "TURBO": ("Top speed", 150, 12),
    "GEARBOX": ("Acceleration", 135, 7),
    "BRAKES": ("Handling / control", 110, 1),
    "TYRES": ("Grip / handling", 115, 1),
    "NITRO": ("Nitro capacity", 140, 10),
}
S10_RACE_MODES = ["STREET RACE", "DRAG RACE", "DRIFT CHALLENGE", "TIME TRIAL", "CIRCUIT RACE", "CHAMPIONSHIP", "FREE DRIVE", "ELIMINATION", "SPEED CHALLENGE", "TRAFFIC CHALLENGE", "ENDURANCE", "KNOCKOUT"]
S10_HUB = [
    ("CAR SHOWROOM", "car_showroom", "Buy and equip additional cars"),
    ("PERFORMANCE LAB", "performance_lab", "Purchase permanent performance upgrades"),
    ("RACE MODES", "race_modes", "Choose a race challenge profile"),
    ("OPEN WORLD", "open_world", "Choose a Los Angeles district and weather"),
    ("DRIVER & AI", "driver_ai", "Driver records and opponent difficulty"),
    ("CAREER PROFILE", "career_profile", "Level, XP, reputation and records"),
    ("SEASONAL EVENTS", "seasonal_events", "Calendar events and reward status"),
    ("TABRIZ ONLINE", "tabriz_online", "Find local players and send race requests"),
    ("SETTINGS & SAVE", "settings_save", "Audio, backup and device options"),
]

_s10_original_init = Game.__init__
_s10_original_save = Game.save_progress
_s10_original_setup = Game.setup_game
_s10_original_record = Game.record_race_result
_s10_original_draw = Game.draw
_s10_original_tap = Game.handle_menu_tap


def _s10_read_save(game):
    try:
        with open(game.save_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        game.s10_owned_car_ids = set(data.get("s10_owned_car_ids", []))
        game.s10_active_car_id = str(data.get("s10_active_car_id", "starter:0"))
        raw_upgrades = data.get("s10_upgrades", {})
        game.s10_upgrades = {}
        if isinstance(raw_upgrades, dict):
            for car_key, levels in raw_upgrades.items():
                if isinstance(levels, dict):
                    cleaned = {}
                    for key, value in levels.items():
                        if key in S10_UPGRADES:
                            try: cleaned[str(key)] = min(5, max(0, int(value)))
                            except (ValueError, TypeError): pass
                    game.s10_upgrades[str(car_key)] = cleaned
        game.s10_race_mode = str(data.get("s10_race_mode", "STREET RACE"))
        game.s10_xp = max(0, int(data.get("s10_xp", 0)))
        game.s10_reputation = max(0, int(data.get("s10_reputation", 0)))
        game.s10_opponents = min(7, max(1, int(data.get("s10_opponents", 3))))
        game.s10_purchase_history = data.get("s10_purchase_history", [])[-40:]
        game.s10_best_times = data.get("s10_best_times", {}) if isinstance(data.get("s10_best_times", {}), dict) else {}
        game.s10_car_page = max(0, int(data.get("s10_car_page", 0)))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        pass


def _s10_init(self):
    # Defaults must exist BEFORE the original constructor calls setup/save methods.
    self.s10_owned_car_ids = set()
    self.s10_active_car_id = "starter:0"
    self.s10_upgrades = {}
    self.s10_race_mode = "STREET RACE"
    self.s10_xp = 0
    self.s10_reputation = 0
    self.s10_opponents = 3
    self.s10_purchase_history = []
    self.s10_best_times = {}
    self.s10_car_page = 0
    self.s10_free_drive = False
    _s10_original_init(self)
    _s10_read_save(self)
    self.s10_owned_car_ids.update(f"starter:{i}" for i in range(len(self.cars)))
    if self.s10_active_car_id not in self.s10_owned_car_ids:
        self.s10_active_car_id = f"starter:{self.selected_car}"
    self.setup_game()


def _s10_save(self):
    _s10_original_save(self)
    try:
        with open(self.save_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        data.update({
            "s10_owned_car_ids": sorted(self.s10_owned_car_ids),
            "s10_active_car_id": self.s10_active_car_id,
            "s10_upgrades": self.s10_upgrades,
            "s10_race_mode": self.s10_race_mode,
            "s10_xp": self.s10_xp,
            "s10_reputation": self.s10_reputation,
            "s10_opponents": self.s10_opponents,
            "s10_purchase_history": self.s10_purchase_history[-40:],
            "s10_best_times": self.s10_best_times,
            "s10_car_page": self.s10_car_page,
        })
        tmp = self.save_path + ".s10tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        # Preserve last known good save before replacing it.
        if os.path.exists(self.save_path):
            try:
                shutil.copy2(self.save_path, self.save_path + ".bak")
            except OSError:
                pass
        os.replace(tmp, self.save_path)
    except (OSError, ValueError, TypeError):
        pass


def _s10_active_car_data(self):
    car_id = self.s10_active_car_id
    if car_id.startswith("starter:"):
        try:
            return self.cars[int(car_id.split(":", 1)[1])]
        except (ValueError, IndexError):
            return self.cars[self.selected_car]
    try:
        return S10_CAR_CATALOG[int(car_id.split(":", 1)[1])][:5]
    except (ValueError, IndexError):
        return self.cars[self.selected_car]


def _s10_setup(self):
    _s10_original_setup(self)
    if not self.s10_active_car_id.startswith("starter:"):
        data = _s10_active_car_data(self)
        self.player = PlayerCar(*data)
        self.driver.enter_a_car(self.player)
    car_key = self.s10_active_car_id
    levels = self.s10_upgrades.get(car_key, {})
    self.player.max_speed += int(levels.get("TURBO", 0)) * S10_UPGRADES["TURBO"][2]
    self.player.acceleration += int(levels.get("ENGINE", 0)) * S10_UPGRADES["ENGINE"][2]
    self.player.acceleration += int(levels.get("GEARBOX", 0)) * S10_UPGRADES["GEARBOX"][2]
    self.player.nitro = min(100, 70 + int(levels.get("NITRO", 0)) * S10_UPGRADES["NITRO"][2])


def _s10_record(self):
    before = self.races_completed
    _s10_original_record(self)
    if self.races_completed > before:
        earned = max(25, int(self.race.score // 12))
        self.s10_xp += earned
        self.s10_reputation += max(5, earned // 4)
        self.s10_best_times[self.s10_race_mode] = max(int(self.s10_best_times.get(self.s10_race_mode, 0)), int(self.race.score))
        self.save_progress()


def _s10_level(self):
    return 1 + self.s10_xp // 500


def _s10_feature_screen(self, title, rows, hint="Tap a row to interact"):
    palette, _event, accent = get_season_palette()
    SCREEN.fill(palette[0])
    pygame.draw.rect(SCREEN, palette[1], (0, 118, WIDTH, HEIGHT - 118))
    draw_text(SCREEN, title, BIG_FONT, CYAN, WIDTH // 2, 55, True)
    draw_text(SCREEN, hint, SMALL_FONT, accent, WIDTH // 2, 103, True)
    for i, row in enumerate(rows[:8]):
        rect = pygame.Rect(65, 135 + i * 54, 870, 44)
        pygame.draw.rect(SCREEN, (38, 51, 72), rect, border_radius=9)
        pygame.draw.rect(SCREEN, (80, 105, 135), rect, 1, border_radius=9)
        draw_text(SCREEN, row, SMALL_FONT, WHITE, rect.x + 16, rect.centery, False)
    back = pygame.Rect(65, 620, 210, 62)
    pygame.draw.rect(SCREEN, (75, 80, 95), back, border_radius=12)
    draw_text(SCREEN, "BACK", FONT, WHITE, back.centerx, back.centery, True)
    self.draw_calendar_theme()


def _s10_draw_hub(self):
    palette, _event, accent = get_season_palette()
    SCREEN.fill(palette[0]); pygame.draw.rect(SCREEN, palette[1], (0, 115, WIDTH, HEIGHT - 115))
    draw_text(SCREEN, "FEATURE CONTROL CENTER", BIG_FONT, CYAN, WIDTH // 2, 52, True)
    draw_text(SCREEN, f"LEVEL { _s10_level(self) }   |   XP {self.s10_xp}   |   REPUTATION {self.s10_reputation}   |   WALLET {self.wallet}", SMALL_FONT, YELLOW, WIDTH // 2, 100, True)
    for i, (title, state, desc) in enumerate(S10_HUB):
        col, row = i % 3, i // 3
        rect = pygame.Rect(35 + col * 310, 145 + row * 145, 290, 125)
        pygame.draw.rect(SCREEN, (34, 47, 68), rect, border_radius=14)
        pygame.draw.rect(SCREEN, accent if i == 0 else (88, 110, 140), rect, 2, border_radius=14)
        draw_text(SCREEN, title, make_font(20), WHITE, rect.centerx, rect.y + 38, True)
        draw_text(SCREEN, desc, make_font(14), CYAN, rect.centerx, rect.y + 78, True)
    back = pygame.Rect(65, 610, 210, 60)
    pygame.draw.rect(SCREEN, (75, 80, 95), back, border_radius=12)
    draw_text(SCREEN, "MAIN MENU", SMALL_FONT, WHITE, back.centerx, back.centery, True)
    self.draw_calendar_theme()


def _s10_draw(self):
    if self.state == "feature_hub":
        _s10_draw_hub(self); return
    if self.state == "car_showroom":
        rows = [f"ACTIVE: {_s10_active_car_data(self)[1]} {_s10_active_car_data(self)[0]}  |  OWNED CARS: {len(self.s10_owned_car_ids)}"]
        first = self.s10_car_page * 6
        for i in range(first, min(first + 6, len(S10_CAR_CATALOG))):
            car = S10_CAR_CATALOG[i]; car_id = f"catalog:{i}"
            status = "EQUIPPED" if self.s10_active_car_id == car_id else ("OWNED - TAP TO EQUIP" if car_id in self.s10_owned_car_ids else f"BUY - {car[5]} COINS")
            rows.append(f"{i+1}. {car[1]} {car[0]}  |  SPEED {car[3]}  |  ACCEL {car[4]}  |  {status}")
        rows.append(f"SHOWROOM PAGE {self.s10_car_page + 1} / {max(1, (len(S10_CAR_CATALOG) + 5) // 6)}  |  USE PAGE BUTTONS BELOW")
        _s10_feature_screen(self, "CAR SHOWROOM", rows, "Tap a car row to buy or equip it. Permanent cars cannot be bought twice."); return
    if self.state == "performance_lab":
        levels = self.s10_upgrades.get(self.s10_active_car_id, {})
        rows = [f"ACTIVE CAR: {_s10_active_car_data(self)[1]} {_s10_active_car_data(self)[0]}"]
        for name, (effect, cost, amount) in S10_UPGRADES.items():
            level = int(levels.get(name, 0))
            rows.append(f"{name} LV.{level}/5  |  {effect} +{amount} per level  |  NEXT COST {cost * (level+1)} COINS")
        rows.append("UPGRADES APPLY WHEN THE NEXT RACE STARTS")
        _s10_feature_screen(self, "PERFORMANCE LAB", rows, "Tap an upgrade row to purchase the next level."); return
    if self.state == "race_modes":
        selected = S10_RACE_MODES.index(self.s10_race_mode) if self.s10_race_mode in S10_RACE_MODES else 0
        visible = [(selected + i) % len(S10_RACE_MODES) for i in range(1, 7)]
        rows = [f"SELECTED CHALLENGE PROFILE: {self.s10_race_mode}"] + [f"{idx+1}. {S10_RACE_MODES[idx]}" + ("  | SELECTED" if S10_RACE_MODES[idx] == self.s10_race_mode else "  | TAP TO SELECT") for idx in visible]
        rows.append("NEXT 6 MODES / CYCLE LIST")
        _s10_feature_screen(self, "RACE MODES", rows, "Profiles are saved; unique race rules are a future gameplay phase."); return
    if self.state == "open_world":
        rows = [f"DISTRICT: {self.selected_location}  | TAP A ROW TO CHANGE"]
        rows += [f"DISTRICT: {city}" for city in self.location_names]
        rows += [f"WEATHER: {self.selected_weather}  | TAP TO CYCLE WEATHER", "START CITY DRIVE (CURRENT CORE TRAFFIC RACE)" ]
        _s10_feature_screen(self, "LOS ANGELES WORLD", rows, "District selection changes the race environment; full free-roam map is a future phase."); return
    if self.state == "driver_ai":
        rows = [f"DRIVER: {self.custom_driver_name or self.driver_names[self.driver_choice]}", f"PERSONAL BEST: {self.driver_records.get(self.custom_driver_name or self.driver_names[self.driver_choice], 0)}", f"TRAFFIC DIFFICULTY: {self.difficulty}  | TAP TO CYCLE", f"OPPONENT COUNT SETTING: {self.s10_opponents}  | TAP TO CYCLE (AI GRID NOT YET ACTIVE)"]
        _s10_feature_screen(self, "DRIVER & AI", rows, "Driver record is tracked locally. Full rival AI remains a development phase."); return
    if self.state == "career_profile":
        rows = [f"LEVEL: {_s10_level(self)}  | XP: {self.s10_xp}/{_s10_level(self)*500}", f"REPUTATION: {self.s10_reputation}", f"RACES COMPLETED: {self.races_completed}", f"TOTAL SCORE: {self.total_score}", f"BEST SCORE: {self.high_score}", f"DRIVER RECORD: {self.driver_records.get(self.driver.name, 0)}", f"COINS COLLECTED: {self.total_coins_collected}"]
        _s10_feature_screen(self, "CAREER PROFILE", rows); return
    if self.state == "seasonal_events":
        event, accent = get_calendar_event()
        rows = [f"DEVICE DATE: {datetime.date.today().isoformat()}", f"ACTIVE EVENT: {event or 'NO LIVE EVENT'}", "AUTOMATIC THEMES: CHRISTMAS / NEW YEAR / VALENTINE / EASTER / HALLOWEEN", f"CLAIMED EVENT REWARDS: {len(getattr(self, 'claimed_event_rewards', []))}", "LIMITED EDITION CARS: CHRISTMAS GT / VALENTINE COUPE / HALLOWEEN RX / NEW YEAR X"]
        _s10_feature_screen(self, "SEASONAL CALENDAR", rows, "Event theme and login rewards use the real Gregorian calendar."); return
    if self.state == "social_photo":
        rows = [f"LOCAL DRIVER PROFILE: {self.driver.name}", f"ACTIVE CAR: {_s10_active_car_data(self)[1]} {_s10_active_car_data(self)[0]}", f"CAREER LEVEL: {_s10_level(self)}", "LOCAL CAR MEET: DISPLAY / COMPARE COLLECTIONS (BASIC PROFILE ONLY)", "PHOTO MODE / FILTERS / GALLERY EXPORT: PLANNED", "ONLINE MULTIPLAYER / GLOBAL LEADERBOARD: REQUIRES SERVER BACKEND"]
        _s10_feature_screen(self, "SOCIAL & PHOTO", rows, "Offline profile is available; online features need a server."); return
    if self.state == "settings_save":
        rows = [f"SOUND EFFECTS: {'ON' if self.sound_enabled else 'OFF'}  | TAP TO TOGGLE", f"MUSIC: {'ON' if self.music_enabled else 'OFF'}  | TAP TO TOGGLE", f"FPS CAP: {FPS}  | MOBILE PERFORMANCE PRESET", "SAVE NOW / CREATE BACKUP", "LANDSCAPE LAYOUT: 1000 x 700 LOGICAL RESOLUTION", "GRAPHICS QUALITY: CACHED BACKGROUNDS + LIMITED PARTICLES"]
        _s10_feature_screen(self, "SETTINGS & SAVE", rows, "Tap audio rows to toggle; tap save row to save and back up."); return
    _s10_original_draw(self)


def _s10_tap(self, x, y):
    states = {state for _title, state, _desc in S10_HUB}
    if self.state == "feature_hub":
        if pygame.Rect(65, 610, 210, 60).collidepoint(x, y):
            self.state = "menu"; return
        for i, (_title, state, _desc) in enumerate(S10_HUB):
            col, row = i % 3, i // 3
            if pygame.Rect(35 + col * 310, 145 + row * 145, 290, 125).collidepoint(x, y):
                self.state = state; return
        return
    if self.state in states:
        if pygame.Rect(65, 620, 210, 62).collidepoint(x, y):
            self.state = "feature_hub"; return
        row_index = (y - 135) // 54
        if y < 135 or row_index < 0: return
        if self.state == "car_showroom":
            first = self.s10_car_page * 6
            if 1 <= row_index <= 6 and first + row_index - 1 < len(S10_CAR_CATALOG):
                idx = first + row_index - 1; car_id = f"catalog:{idx}"; car = S10_CAR_CATALOG[idx]
                if car_id in self.s10_owned_car_ids:
                    self.s10_active_car_id = car_id; self.daily_bonus_message = f"EQUIPPED: {car[0]}"
                elif self.wallet >= car[5]:
                    self.wallet -= car[5]; self.s10_owned_car_ids.add(car_id); self.s10_active_car_id = car_id
                    self.s10_purchase_history.append({"item": car[0], "cost": car[5], "date": datetime.date.today().isoformat()})
                    self.daily_bonus_message = f"PURCHASED: {car[0]}"
                else: self.daily_bonus_message = "NOT ENOUGH COINS"
                self.save_progress(); return
            if row_index == 7:
                pages = max(1, (len(S10_CAR_CATALOG) + 5) // 6)
                self.s10_car_page = (self.s10_car_page + 1) % pages
                self.save_progress(); return
        if self.state == "performance_lab" and 1 <= row_index <= len(S10_UPGRADES):
            name = list(S10_UPGRADES)[row_index-1]; effect, base_cost, amount = S10_UPGRADES[name]
            levels = self.s10_upgrades.setdefault(self.s10_active_car_id, {})
            level = int(levels.get(name, 0)); cost = base_cost * (level + 1)
            if level >= 5: self.daily_bonus_message = f"{name} MAX LEVEL"
            elif self.wallet < cost: self.daily_bonus_message = "NOT ENOUGH COINS"
            else:
                self.wallet -= cost; levels[name] = level + 1
                self.s10_purchase_history.append({"item": f"{name} UPGRADE", "cost": cost, "date": datetime.date.today().isoformat()})
                self.daily_bonus_message = f"{name} UPGRADED TO LEVEL {level+1}"
            self.save_progress(); return
        if self.state == "race_modes":
            selected = S10_RACE_MODES.index(self.s10_race_mode) if self.s10_race_mode in S10_RACE_MODES else 0
            if 1 <= row_index <= 6:
                self.s10_race_mode = S10_RACE_MODES[(selected + row_index) % len(S10_RACE_MODES)]
                self.save_progress(); return
            if row_index == 7:
                self.s10_race_mode = S10_RACE_MODES[(selected + 6) % len(S10_RACE_MODES)]
                self.save_progress(); return
        if self.state == "open_world":
            if row_index in range(1, 1 + len(self.location_names)):
                self.selected_location = self.location_names[row_index-1]; self.save_progress(); return
            if row_index == 6:
                modes = list(Weather.MODES); self.selected_weather = modes[(modes.index(self.selected_weather)+1) % len(modes)]; self.save_progress(); return
            if row_index == 7:
                self.start_game(); return
        if self.state == "driver_ai":
            if row_index == 2:
                levels = ["EASY", "MEDIUM", "HARD"]; self.difficulty = levels[(levels.index(self.difficulty)+1)%3]; self.save_progress(); return
            if row_index == 3:
                self.s10_opponents = self.s10_opponents % 7 + 1; self.save_progress(); return
        if self.state == "settings_save":
            if row_index == 0: self.sound_enabled = not self.sound_enabled; self.save_progress(); return
            if row_index == 1:
                self.music_enabled = not self.music_enabled
                if not self.music_enabled and self.background_music is not None: self.background_music.stop(); self.background_music = None
                self.save_progress(); return
            if row_index == 3: self.save_progress(); self.daily_bonus_message = "SAVE + BACKUP CREATED"; return
        return
    _s10_original_tap(self, x, y)

Game.__init__ = _s10_init
Game.save_progress = _s10_save
Game.setup_game = _s10_setup
Game.record_race_result = _s10_record
Game.draw = _s10_draw
Game.handle_menu_tap = _s10_tap


# ============================================================
# PINK CHROME UI PASS - all secondary screens
# ============================================================
# This visual pass keeps the existing screen states and tap coordinates intact.
# It gives menus/cards a coordinated rose-pink + brushed-silver identity.

PINK_UI = (238, 151, 190)
PALE_PINK_UI = (255, 220, 237)
DEEP_PLUM_UI = (38, 19, 39)
SILVER_UI = (202, 211, 224)
CHROME_DARK_UI = (105, 113, 132)


def _pink_ui_background():
    """Build and cache a subtle plum-to-rose vertical gradient."""
    cached = globals().get('_PINK_UI_BG_CACHE')
    if cached is not None:
        return cached
    bg = pygame.Surface((WIDTH, HEIGHT)).convert()
    # Full-page rose-to-silver dusk gradient (not just coloured outlines).
    top = (111, 58, 86)
    bottom = (48, 48, 66)
    for y in range(HEIGHT):
        t = y / max(1, HEIGHT - 1)
        colour = tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3))
        pygame.draw.line(bg, colour, (0, y), (WIDTH, y))
    # Soft decorative glow pools, baked once for performance.
    glow = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    pygame.draw.circle(glow, (255, 155, 198, 58), (110, 150), 240)
    pygame.draw.circle(glow, (205, 215, 235, 48), (900, 520), 270)
    pygame.draw.circle(glow, (245, 180, 210, 24), (520, 360), 310)
    bg.blit(glow, (0, 0))
    globals()['_PINK_UI_BG_CACHE'] = bg
    return bg


def _pink_chrome_card(rect, fill=(31, 24, 42, 218), radius=15, accent=True):
    """Draw a layered glass card with a soft shadow and chrome edge."""
    shadow = pygame.Surface((rect.width + 12, rect.height + 12), pygame.SRCALPHA)
    pygame.draw.rect(shadow, (0, 0, 0, 85), (6, 6, rect.width, rect.height), border_radius=radius + 2)
    SCREEN.blit(shadow, (rect.x - 6, rect.y - 6))
    layer = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
    pygame.draw.rect(layer, fill, layer.get_rect(), border_radius=radius)
    pygame.draw.rect(layer, (198, 205, 220, 185), layer.get_rect(), 1, border_radius=radius)
    pygame.draw.line(layer, (255, 220, 239, 170), (radius, 2), (rect.width - radius, 2), 1)
    if accent:
        pygame.draw.line(layer, (239, 139, 184, 220), (13, rect.height - 3), (rect.width - 13, rect.height - 3), 2)
    SCREEN.blit(layer, rect.topleft)


def _pink_chrome_button(rect, label, font=None, primary=False):
    font = font or FONT
    layer = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
    fill = (207, 105, 157, 245) if primary else (116, 83, 111, 238)
    pygame.draw.rect(layer, fill, layer.get_rect(), border_radius=14)
    pygame.draw.rect(layer, (236, 190, 214, 235), layer.get_rect(), 2, border_radius=14)
    pygame.draw.line(layer, (255, 235, 245, 180), (14, 3), (rect.width - 14, 3), 1)
    SCREEN.blit(layer, rect.topleft)
    draw_text(SCREEN, label, font, (255, 238, 246) if primary else PALE_PINK_UI,
              rect.centerx, rect.centery, True)


def _pink_feature_screen(self, title, rows, hint='Tap a row to interact'):
    SCREEN.blit(_pink_ui_background(), (0, 0))
    # Framed title plate.
    title_plate = pygame.Rect(38, 20, WIDTH - 76, 82)
    _pink_chrome_card(title_plate, fill=(105, 55, 82, 225), radius=19, accent=False)
    draw_text(SCREEN, title, BIG_FONT, PALE_PINK_UI, WIDTH // 2, 53, True)
    draw_text(SCREEN, hint, SMALL_FONT, SILVER_UI, WIDTH // 2, 86, True)

    for i, row in enumerate(rows[:8]):
        rect = pygame.Rect(65, 135 + i * 54, 870, 44)
        _pink_chrome_card(rect, fill=(112, 62, 91, 225), radius=11)
        # A tiny metallic marker makes the list feel like a premium dashboard.
        pygame.draw.circle(SCREEN, PINK_UI, (rect.x + 17, rect.centery), 4)
        draw_text(SCREEN, row, SMALL_FONT, (248, 237, 244), rect.x + 31, rect.centery, False)

    back = pygame.Rect(65, 620, 210, 62)  # Original tap target retained.
    _pink_chrome_button(back, 'BACK', FONT)
    # Small wallet capsule adds consistency to all feature pages.
    wallet = pygame.Rect(755, 625, 180, 48)
    _pink_chrome_card(wallet, fill=(25, 21, 36, 210), radius=13, accent=False)
    draw_text(SCREEN, f'COINS  {getattr(self, "wallet", 0)}', SMALL_FONT,
              PALE_PINK_UI, wallet.centerx, wallet.centery, True)
    if hasattr(self, 'draw_calendar_theme'):
        self.draw_calendar_theme()


def _pink_draw_hub(self):
    SCREEN.blit(_pink_ui_background(), (0, 0))
    title_plate = pygame.Rect(35, 17, 930, 92)
    _pink_chrome_card(title_plate, fill=(105, 55, 83, 230), radius=20, accent=False)
    draw_text(SCREEN, 'FEATURE CONTROL CENTER', BIG_FONT, PALE_PINK_UI, WIDTH // 2, 49, True)
    draw_text(SCREEN,
              f'LEVEL {_s10_level(self)}   |   XP {self.s10_xp}   |   REPUTATION {self.s10_reputation}   |   WALLET {self.wallet}',
              SMALL_FONT, SILVER_UI, WIDTH // 2, 86, True)
    for i, (title, state, desc) in enumerate(S10_HUB):
        col, row = i % 3, i // 3
        rect = pygame.Rect(35 + col * 310, 145 + row * 145, 290, 125)  # Hitboxes unchanged.
        _pink_chrome_card(rect, fill=(112, 64, 94, 230), radius=18)
        # Chrome inset frame and pink corner accents.
        inner = rect.inflate(-12, -12)
        pygame.draw.rect(SCREEN, (180, 190, 207), inner, 1, border_radius=13)
        pygame.draw.line(SCREEN, PINK_UI, (rect.x + 20, rect.y + 13), (rect.x + 76, rect.y + 13), 3)
        draw_text(SCREEN, title, make_font(20), PALE_PINK_UI, rect.centerx, rect.y + 42, True)
        draw_text(SCREEN, desc, make_font(14), SILVER_UI, rect.centerx, rect.y + 83, True)
    back = pygame.Rect(65, 610, 210, 60)  # Original tap target retained.
    _pink_chrome_button(back, 'MAIN MENU', SMALL_FONT)
    if hasattr(self, 'draw_calendar_theme'):
        self.draw_calendar_theme()


# Replace only the drawing helpers; all gameplay and input logic stays unchanged.
_s10_feature_screen = _pink_feature_screen
_s10_draw_hub = _pink_draw_hub

# The remaining legacy selection/result screens receive a light rose-and-chrome
# finish after their original drawing, including a full-page rose/silver colour grade.
# No controls are moved or resized.
_s10_draw_before_pink_skin = Game.draw
_PINK_SKIN_STATES = {'driver_select', 'shop', 'weather_select', 'difficulty', 'victory', 'game_over'}


def _pink_skin_legacy_screens(self):
    _s10_draw_before_pink_skin(self)
    if self.state not in _PINK_SKIN_STATES:
        return
    # Full-screen pink + silver colour grade. The translucent gradient colours
    # the entire page and its original artwork, rather than only outlining it.
    wash = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    rose_top = (231, 139, 181)
    silver_bottom = (142, 153, 177)
    for y in range(HEIGHT):
        t = y / max(1, HEIGHT - 1)
        colour = tuple(int(rose_top[i] * (1 - t) + silver_bottom[i] * t) for i in range(3))
        pygame.draw.line(wash, (*colour, 92), (0, y), (WIDTH, y))
    # Add a soft blush glow and a cool metallic sheen across the whole screen.
    pygame.draw.ellipse(wash, (255, 190, 218, 34), (-130, -120, 650, 420))
    pygame.draw.ellipse(wash, (215, 225, 242, 30), (540, 390, 650, 420))
    SCREEN.blit(wash, (0, 0))
    # Double chrome frame and top/bottom accent rails.
    pygame.draw.rect(SCREEN, (205, 211, 225), (8, 8, WIDTH - 16, HEIGHT - 16), 2, border_radius=18)
    pygame.draw.rect(SCREEN, (226, 151, 190), (14, 14, WIDTH - 28, HEIGHT - 28), 1, border_radius=15)
    pygame.draw.line(SCREEN, (245, 190, 216), (70, 18), (300, 18), 2)
    pygame.draw.line(SCREEN, (245, 190, 216), (700, HEIGHT - 18), (930, HEIGHT - 18), 2)

    # Add metallic outlines to the existing touch targets without changing them.
    if self.state == 'driver_select':
        for i in range(len(getattr(self, 'driver_names', []))):
            col, row = i % 2, i // 2
            rect = pygame.Rect(95 + col * 410, 145 + row * 78, 365, 58)
            pygame.draw.rect(SCREEN, (202, 207, 220), rect, 1, border_radius=12)
        pygame.draw.rect(SCREEN, PINK_UI, pygame.Rect(105, 475, 790, 58), 2, border_radius=10)
        pygame.draw.rect(SCREEN, SILVER_UI, pygame.Rect(65, 605, 210, 62), 2, border_radius=12)
        pygame.draw.rect(SCREEN, PINK_UI, pygame.Rect(650, 605, 285, 62), 2, border_radius=12)
    elif self.state == 'shop':
        for rect in (pygame.Rect(65, 620, 210, 62), pygame.Rect(650, 620, 285, 62)):
            pygame.draw.rect(SCREEN, SILVER_UI, rect, 2, border_radius=12)
    elif self.state == 'weather_select':
        for i in range(9):
            col, row = i % 3, i // 3
            rect = pygame.Rect(75 + col * 290, 235 + row * 112, 250, 92)
            pygame.draw.rect(SCREEN, (198, 205, 220), rect, 1, border_radius=14)
        for rect in (pygame.Rect(65, 590, 210, 70), pygame.Rect(650, 590, 285, 70)):
            pygame.draw.rect(SCREEN, PINK_UI if rect.x > 500 else SILVER_UI, rect, 2, border_radius=14)
    elif self.state == 'difficulty':
        for i in range(3):
            rect = pygame.Rect(85 + i * 280, 270, 250, 150)
            pygame.draw.rect(SCREEN, (198, 205, 220), rect, 1, border_radius=14)
        for rect in (pygame.Rect(65, 590, 210, 70), pygame.Rect(650, 590, 285, 70)):
            pygame.draw.rect(SCREEN, PINK_UI if rect.x > 500 else SILVER_UI, rect, 2, border_radius=14)
    else:
        pygame.draw.line(SCREEN, PINK_UI, (270, 215), (730, 215), 2)


Game.draw = _pink_skin_legacy_screens


# Feature screens are also accepted by both mouse and iOS touch event paths.
# The main menu's new FEATURE button opens the expansion hub.


# ============================================================
# PLAYER STYLE, DRIVER ROSTER & EXTRA SHOP EXPANSION
# ============================================================
# Gender is used only as a visual theme preference. It does not restrict
# drivers, cars, gameplay, or purchases.

FEMALE_CAR_PALETTE = [
    (244, 154, 193), (226, 190, 235), (255, 205, 220),
    (190, 177, 225), (238, 190, 207), (205, 202, 232)
]
MALE_CAR_PALETTE = [
    (65, 135, 205), (45, 55, 75), (190, 200, 215),
    (35, 95, 145), (150, 165, 185), (75, 105, 145)
]
MALE_TINT = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
MALE_TINT.fill((75, 145, 215, 42))

EXTRA_STORE_ITEMS = [
    ("CHROME RIMS", 55, "A polished silver wheel finish"),
    ("PINK NEON KIT", 65, "A soft neon underglow"),
    ("BLUE NEON KIT", 65, "A cool blue underglow"),
    ("SPORT SPOILER", 80, "A sharper racing silhouette"),
    ("RAINBOW TRAIL", 95, "A colourful visual trail"),
    ("PREMIUM PLATE", 110, "A custom LA number plate")
]

# Keep the roster even: seven established women plus seven fictional male racers.
_MALE_DRIVERS = [
    "Alex Mercer", "Nico Reyes", "Jordan Blake", "Kai Bennett",
    "Mason Cole", "Leo Carter", "Adrian Vale"
]

_original_init_gender = Game.__init__
_original_save_gender = Game.save_progress
_original_draw_gender = Game.draw
_original_tap_gender = Game.handle_menu_tap
_original_shop_tap_gender = Game.handle_shop_tap


def _apply_gender_car_palette(game):
    # Defensive default: this can be called from nested setup wrappers during startup.
    gender = getattr(game, "player_gender", "GIRL")
    game.player_gender = gender if gender in ("GIRL", "BOY") else "GIRL"
    palette = FEMALE_CAR_PALETTE if game.player_gender == "GIRL" else MALE_CAR_PALETTE
    updated = []
    for i, car in enumerate(game.cars):
        updated.append((car[0], car[1], palette[i % len(palette)], car[3], car[4]))
    game.cars = updated


def _gender_init(self):
    # Set this before the original initializer: its setup_game chain can run
    # before the rest of the gender initializer has assigned this attribute.
    self.player_gender = "GIRL"
    self.gender_chosen = True
    _original_init_gender(self)
    self.driver_names = list(self.driver_names) + list(_MALE_DRIVERS)
    self.player_gender = "GIRL"
    self.gender_chosen = False
    self.extra_store_owned = set()
    try:
        with open(self.save_path, "r", encoding="utf-8") as f:
            saved = json.load(f)
        gender = str(saved.get("player_gender", "")).upper()
        if gender in ("GIRL", "BOY"):
            self.player_gender = gender
            self.gender_chosen = True
        self.extra_store_owned = set(saved.get("extra_store_owned", []))
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    _apply_gender_car_palette(self)
    # Always ask for the visual theme at the start of every new app launch.
    # The previous choice remains saved, but never skips this screen.
    self.gender_chosen = False
    self.state = "gender_select"


def _gender_save(self):
    _original_save_gender(self)
    try:
        data = {}
        if os.path.exists(self.save_path):
            with open(self.save_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        data["player_gender"] = getattr(self, "player_gender", "GIRL")
        data["extra_store_owned"] = sorted(getattr(self, "extra_store_owned", set()))
        tmp = self.save_path + ".gender_tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, self.save_path)
    except (OSError, ValueError, TypeError):
        pass


def _draw_gender_select(self):
    if self.player_gender == "GIRL":
        SCREEN.blit(_pink_ui_background(), (0, 0))
        title_colour = PALE_PINK_UI
        accent = PINK_UI
        subtitle = "PINK LUXURY  •  CHROME EDITION"
        choices = [("GIRL", pygame.Rect(155, 285, 300, 150), (222, 125, 170)),
                   ("BOY", pygame.Rect(545, 285, 300, 150), (95, 145, 205))]
    else:
        SCREEN.fill((25, 38, 58))
        title_colour = (225, 238, 255)
        accent = (110, 175, 235)
        subtitle = "CHOOSE YOUR VISUAL STYLE"
        choices = [("GIRL", pygame.Rect(155, 285, 300, 150), (222, 125, 170)),
                   ("BOY", pygame.Rect(545, 285, 300, 150), (65, 125, 195))]
    draw_text(SCREEN, "WELCOME TO LOS ANGELES", TITLE_FONT, title_colour, WIDTH//2, 115, True)
    draw_text(SCREEN, "CHOOSE YOUR STYLE", BIG_FONT, accent, WIDTH//2, 205, True)
    draw_text(SCREEN, subtitle, SMALL_FONT, title_colour, WIDTH//2, 245, True)
    for label, rect, colour in choices:
        pygame.draw.rect(SCREEN, colour, rect, border_radius=24)
        pygame.draw.rect(SCREEN, (225, 230, 240), rect, 3, border_radius=24)
        draw_text(SCREEN, label, TITLE_FONT, WHITE, rect.centerx, rect.centery, True)
    draw_text(SCREEN, "This only changes the game's colour theme.", SMALL_FONT,
              title_colour, WIDTH//2, 490, True)
    draw_text(SCREEN, "You can race with any driver and any car.", SMALL_FONT,
              title_colour, WIDTH//2, 520, True)


def _draw_extra_shop(self):
    # Keep the existing shop's colours, patterns and power-ups, then add a
    # clearly separated premium accessories row above the navigation buttons.
    _original_draw_gender(self)
    if self.state != "shop":
        return
    # Repaint a compact lower accessory shelf without moving original buttons.
    shelf = pygame.Rect(35, 548, 930, 70)
    if self.player_gender == "BOY":
        fill, edge, text_colour = (43, 68, 96), (125, 180, 230), (235, 245, 255)
    else:
        fill, edge, text_colour = (130, 72, 105), (245, 180, 215), (255, 238, 247)
    pygame.draw.rect(SCREEN, fill, shelf, border_radius=13)
    pygame.draw.rect(SCREEN, edge, shelf, 2, border_radius=13)
    draw_text(SCREEN, "NEW ACCESSORIES  •  TAP TO BUY", SMALL_FONT, text_colour, 500, 559, True)
    for i, (name, cost, _desc) in enumerate(EXTRA_STORE_ITEMS):
        rect = pygame.Rect(48 + (i % 3)*305, 572 + (i // 3)*25, 285, 22)
        owned = name in self.extra_store_owned
        pygame.draw.rect(SCREEN, (72, 112, 145) if self.player_gender == "BOY" else (183, 105, 147), rect, border_radius=8)
        label = f"{name}  {'OWNED' if owned else str(cost)+' COINS'}"
        draw_text(SCREEN, label, make_font(12), WHITE, rect.centerx, rect.centery, True)



def _draw_driver_expanded(self):
    SCREEN.blit(_pink_ui_background(), (0, 0))
    title_colour = PALE_PINK_UI if self.player_gender == "GIRL" else (235, 244, 255)
    accent = PINK_UI if self.player_gender == "GIRL" else (115, 180, 235)
    draw_text(SCREEN, "CHOOSE YOUR DRIVER", BIG_FONT, title_colour, WIDTH//2, 48, True)
    draw_text(SCREEN, "14 RACING DRIVERS  •  WOMEN & MEN", SMALL_FONT, accent, WIDTH//2, 91, True)
    for i, name in enumerate(self.driver_names):
        col, row = i % 2, i // 2
        rect = pygame.Rect(95 + col*410, 120 + row*45, 365, 38)
        fill = (128, 72, 105) if self.player_gender == "GIRL" else (48, 77, 108)
        pygame.draw.rect(SCREEN, fill, rect, border_radius=9)
        if i == self.driver_choice and not self.custom_driver_name:
            pygame.draw.rect(SCREEN, accent, rect, 3, border_radius=9)
        else:
            pygame.draw.rect(SCREEN, SILVER_UI, rect, 1, border_radius=9)
        draw_text(SCREEN, name, make_font(17, bold=True), WHITE, rect.centerx, rect.centery-5, True)
        draw_text(SCREEN, f"RECORD: {self.driver_records.get(name, 0)}", make_font(12),
                  (255, 220, 237) if self.player_gender == "GIRL" else (210, 230, 250),
                  rect.centerx, rect.centery+11, True)
    custom_rect = pygame.Rect(105, 455, 790, 52)
    pygame.draw.rect(SCREEN, (104, 69, 94) if self.player_gender == "GIRL" else (45, 70, 100), custom_rect, border_radius=10)
    pygame.draw.rect(SCREEN, accent if self.name_input_active else SILVER_UI, custom_rect, 2, border_radius=10)
    draw_text(SCREEN, self.custom_driver_name or "TAP TO TYPE YOUR NAME", SMALL_FONT, WHITE,
              custom_rect.centerx, custom_rect.centery, True)
    draw_text(SCREEN, "Your name replaces the selected driver", make_font(14), title_colour, WIDTH//2, 530, True)
    back_rect = pygame.Rect(65, 605, 210, 62)
    next_rect = pygame.Rect(650, 605, 285, 62)
    _pink_chrome_button(back_rect, "BACK", FONT)
    _pink_chrome_button(next_rect, "CONTINUE: SHOP", SMALL_FONT, primary=True)


def _draw_gender_aware(self):
    if self.state == "driver_select":
        _draw_driver_expanded(self)
        if self.player_gender == "BOY": SCREEN.blit(MALE_TINT, (0, 0))
        return
    if self.state == "gender_select":
        _draw_gender_select(self)
        return
    _draw_extra_shop(self)
    if self.player_gender == "BOY" and self.state not in ("playing", "paused", "gender_select"):
        # Cool blue/silver colour grade across every menu and selection page.
        SCREEN.blit(MALE_TINT, (0, 0))


def _tap_gender_aware(self, x, y):
    if self.state == "gender_select":
        if pygame.Rect(155, 285, 300, 150).collidepoint(x, y):
            self.player_gender = "GIRL"
        elif pygame.Rect(545, 285, 300, 150).collidepoint(x, y):
            self.player_gender = "BOY"
        else:
            return
        self.gender_chosen = True
        _apply_gender_car_palette(self)
        self.state = "menu"
        self.save_progress()
        return
    if self.state == "driver_select":
        for i in range(len(self.driver_names)):
            col, row = i % 2, i // 2
            rect = pygame.Rect(95 + col*410, 120 + row*45, 365, 38)
            if rect.collidepoint(x, y):
                self.driver_choice = i
                self.custom_driver_name = ""
                self.name_input_active = False
                try: pygame.key.stop_text_input()
                except Exception: pass
                return
        if pygame.Rect(105, 455, 790, 52).collidepoint(x, y):
            self.name_input_active = True
            try: pygame.key.start_text_input()
            except Exception: pass
            return
        if pygame.Rect(65, 605, 210, 62).collidepoint(x, y):
            self.name_input_active = False
            self.state = "menu"
            return
        if pygame.Rect(650, 605, 285, 62).collidepoint(x, y):
            self.name_input_active = False
            self.save_progress()
            self.state = "shop"
            return
        return
    if self.state == "shop":
        # The six new shelf items are permanent, one-time purchases.
        for i, (name, cost, _desc) in enumerate(EXTRA_STORE_ITEMS):
            rect = pygame.Rect(48 + (i % 3)*305, 572 + (i // 3)*25, 285, 22)
            if rect.collidepoint(x, y):
                if name not in self.extra_store_owned and self.wallet >= cost:
                    self.wallet -= cost
                    self.extra_store_owned.add(name)
                    self.save_progress()
                return
    _original_tap_gender(self, x, y)


def _tap_shop_expanded(self, x, y):
    # Remaining three accessories are offered in the same permanent catalogue
    # through the lower shop shelf on a second tap band when the shelf is clear.
    _original_shop_tap_gender(self, x, y)

# Apply the selected visual theme to the actual in-race PlayerCar.
# The original setup_game can overwrite the showroom palette with a saved
# custom colour or with a separately purchased showroom car, so apply the
# theme after the complete setup chain has finished.
_gender_original_setup_game = Game.setup_game

def _gender_setup_game(self):
    # Ensure this exists before any earlier setup layer reads it.
    if getattr(self, "player_gender", None) not in ("GIRL", "BOY"):
        self.player_gender = "GIRL"
    _gender_original_setup_game(self)
    palette = FEMALE_CAR_PALETTE if getattr(self, "player_gender", "GIRL") == "GIRL" else MALE_CAR_PALETTE
    # Use the selected starter-car index, or the active expanded-car index,
    # to keep the race car consistent with the chosen gender theme.
    car_index = int(getattr(self, "selected_car", 0))
    active_id = str(getattr(self, "s10_active_car_id", "starter:0"))
    if active_id.startswith("catalog:"):
        try:
            car_index = int(active_id.split(":", 1)[1])
        except (ValueError, IndexError):
            pass
    self.player.colour = palette[car_index % len(palette)]
    # Add a subtle silver/blue racing stripe when no purchased pattern is
    # selected. Explicitly selected shop patterns remain untouched.
    if getattr(self, "selected_pattern", None) is not None:
        self.player.pattern, self.player.pattern_colour = self.selected_pattern
    else:
        self.player.pattern = "stripes_gender"
        self.player.pattern_colour = (235, 235, 245) if getattr(self, "player_gender", "GIRL") == "GIRL" else (205, 225, 245)

Game.__init__ = _gender_init
Game.save_progress = _gender_save
Game.setup_game = _gender_setup_game
Game.draw = _draw_gender_aware
Game.handle_menu_tap = _tap_gender_aware
Game.handle_shop_tap = _tap_shop_expanded


# ============================================================
# MAIN PROGRAM
# ============================================================
# FINAL POLISH UPDATE: STORE SELECT, NEW CARS, NIGHT LIGHTS & FONT
# ============================================================

# Keep the established pink/chrome identity. The gender question is removed;
# the three newest showroom cars retain their own cool blue/silver paint.
_FINAL_PREVIOUS_INIT = Game.__init__
_FINAL_PREVIOUS_SAVE = Game.save_progress
_FINAL_PREVIOUS_DRAW = Game.draw
_FINAL_PREVIOUS_TAP = Game.handle_menu_tap
_FINAL_PREVIOUS_SETUP = Game.setup_game

STORE_CUSTOM_COLOURS = [
    (244, 154, 193), (255, 205, 220), (226, 190, 235), (190, 177, 225),
    (255, 145, 180), (205, 202, 232), (65, 135, 205), (45, 55, 75),
    (190, 200, 215), (35, 95, 145), (20, 45, 85), (90, 155, 205),
]
STORE_CUSTOM_PATTERNS = [
    ("stripes", (235, 235, 245)), ("stripes", (45, 55, 75)),
    ("dots", (255, 255, 255)), ("dots", (35, 45, 65)),
    ("hearts", (255, 185, 215)), ("hearts", (90, 155, 220)),
    ("cherries", (190, 20, 55)), ("stripes", (120, 190, 225)),
]

# A modern rounded display face, with safe fallbacks for iOS/Pygame builds.
def _final_modern_font(size, bold=True):
    path = None
    for family in ("Avenir Next", "Avenir", "Montserrat", "Arial", "DejaVu Sans"):
        try:
            path = pygame.font.match_font(family, bold=bold)
        except Exception:
            path = None
        if path:
            break
    font = pygame.font.Font(path, size) if path else pygame.font.Font(None, size)
    font.set_bold(bold)
    return font

make_font = _final_modern_font
FONT = make_font(25, True)
SMALL_FONT = make_font(18, True)
BIG_FONT = make_font(57, True)
TITLE_FONT = make_font(78, True)
MENU_TITLE_FONT = make_font(70, True)
MENU_SUBTITLE_FONT = make_font(26, True)
MENU_BUTTON_FONT = make_font(17, True)
MENU_SMALL_FONT = make_font(18, True)
MENU_TINY_FONT = make_font(14, True)


def _final_init(self):
    _FINAL_PREVIOUS_INIT(self)
    # No gender prompt: retain the game's existing pink/silver visual identity.
    self.player_gender = "GIRL"
    self.gender_chosen = True
    self.state = "menu" if self.state == "gender_select" else self.state
    _apply_gender_car_palette(self)
    self.extra_store_owned = set(getattr(self, "extra_store_owned", set()))
    self.extra_store_customizations = {}
    self.extra_store_selected_index = 0
    self.extra_store_colour_index = 0
    self.extra_store_pattern_index = 0
    self.selected_shop_powerup = ""
    try:
        with open(self.save_path, "r", encoding="utf-8") as f:
            saved = json.load(f)
        raw = saved.get("extra_store_customizations", {})
        if isinstance(raw, dict):
            self.extra_store_customizations = raw
        self.selected_shop_powerup = str(saved.get("selected_shop_powerup", ""))
    except (OSError, ValueError, TypeError):
        pass


def _final_save(self):
    _FINAL_PREVIOUS_SAVE(self)
    try:
        data = {}
        if os.path.exists(self.save_path):
            with open(self.save_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        data["extra_store_customizations"] = getattr(self, "extra_store_customizations", {})
        data["selected_shop_powerup"] = getattr(self, "selected_shop_powerup", "")
        # Do not persist a gender choice or show a gender prompt on future launches.
        data.pop("player_gender_prompt", None)
        tmp = self.save_path + ".final_polish_tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, self.save_path)
    except (OSError, ValueError, TypeError):
        pass


def _final_setup(self):
    _FINAL_PREVIOUS_SETUP(self)
    # The three newest cars keep their showroom paint instead of being recoloured pink.
    active = str(getattr(self, "s10_active_car_id", "starter:0"))
    if active.startswith("catalog:"):
        try:
            idx = int(active.split(":", 1)[1])
            if idx >= 9 and idx < len(S10_CAR_CATALOG):
                self.player.colour = S10_CAR_CATALOG[idx][2]
        except (ValueError, IndexError):
            pass
    # Apply the last selected custom colour/pattern to the active race car.
    if getattr(self, "selected_colour", None) is not None:
        self.player.colour = self.selected_colour
    if getattr(self, "selected_pattern", None) is not None:
        self.player.pattern, self.player.pattern_colour = self.selected_pattern


def _draw_new_store(self):
    # The original store layout remains intact; this button opens a matching
    # catalogue page instead of squeezing extra cards into the old rows.
    SCREEN.blit(_pink_ui_background(), (0, 0))
    title_plate = pygame.Rect(38, 20, WIDTH - 76, 82)
    _pink_chrome_card(title_plate, fill=(105, 55, 82, 225), radius=19, accent=False)
    draw_text(SCREEN, "NEW ARRIVALS", BIG_FONT, PALE_PINK_UI, WIDTH // 2, 53, True)
    draw_text(SCREEN, f"WALLET  {self.wallet} COINS", SMALL_FONT, SILVER_UI, WIDTH // 2, 100, True)
    for i, (name, cost, desc) in enumerate(EXTRA_STORE_ITEMS):
        col, row = i % 2, i // 2
        rect = pygame.Rect(35 + col * 470, 130 + row * 155, 450, 140)
        # Same dark metallic button/card language as the original shop items.
        pygame.draw.rect(SCREEN, (48, 58, 78), rect, border_radius=10)
        pygame.draw.rect(SCREEN, (185, 195, 212), rect, 2, border_radius=10)
        draw_text(SCREEN, name, make_font(19, True), WHITE, rect.x + 16, rect.y + 24, False)
        draw_text(SCREEN, desc, make_font(13, True), (218, 224, 235), rect.x + 16, rect.y + 52, False)
        owned = name in self.extra_store_owned
        draw_text(SCREEN, "OWNED" if owned else f"{cost} COINS", SMALL_FONT,
                  (160, 235, 195) if owned else (255, 220, 125), rect.x + 16, rect.y + 83, False)
        badge = pygame.Rect(rect.right - 112, rect.y + 12, 44, 44)
        pygame.draw.rect(SCREEN, (205, 35, 55), badge, border_radius=4)
        pygame.draw.rect(SCREEN, (255, 220, 225), badge, 2, border_radius=4)
        draw_text(SCREEN, "NEW", make_font(13, True), WHITE, badge.centerx, badge.centery, True)
        draw_text(SCREEN, "NEW!!", make_font(25, True), (255, 230, 235), rect.right - 43, rect.y + 34, True)
        buy_rect = pygame.Rect(rect.x + 145, rect.y + 94, 125, 34)
        select_rect = pygame.Rect(rect.x + 280, rect.y + 94, 145, 34)
        _pink_chrome_button(buy_rect, "OWNED" if owned else "BUY", make_font(15, True), primary=not owned)
        _pink_chrome_button(select_rect, "SELECT", make_font(15, True), primary=False)
    back = pygame.Rect(65, 620, 210, 58)
    _pink_chrome_button(back, "BACK TO SHOP", SMALL_FONT)
    if hasattr(self, "draw_calendar_theme"):
        self.draw_calendar_theme()


def _draw_item_select(self):
    SCREEN.blit(_pink_ui_background(), (0, 0))
    title_plate = pygame.Rect(38, 20, WIDTH - 76, 82)
    _pink_chrome_card(title_plate, fill=(105, 55, 82, 225), radius=19, accent=False)
    item = EXTRA_STORE_ITEMS[self.extra_store_selected_index]
    draw_text(SCREEN, f"SELECT STYLE  •  {item[0]}", make_font(36, True), PALE_PINK_UI, WIDTH // 2, 55, True)
    draw_text(SCREEN, "CHOOSE A PAINT COLOUR", SMALL_FONT, SILVER_UI, WIDTH // 2, 145, True)
    colour = STORE_CUSTOM_COLOURS[self.extra_store_colour_index]
    swatch = pygame.Rect(390, 185, 220, 90)
    pygame.draw.rect(SCREEN, colour, swatch, border_radius=18)
    pygame.draw.rect(SCREEN, (225, 230, 240), swatch, 3, border_radius=18)
    _pink_chrome_button(pygame.Rect(190, 205, 130, 55), "PREVIOUS", SMALL_FONT)
    _pink_chrome_button(pygame.Rect(680, 205, 130, 55), "NEXT", SMALL_FONT)
    draw_text(SCREEN, f"COLOUR {self.extra_store_colour_index + 1}/{len(STORE_CUSTOM_COLOURS)}", SMALL_FONT,
              PALE_PINK_UI, WIDTH // 2, 295, True)
    draw_text(SCREEN, "CHOOSE A BODY DESIGN", SMALL_FONT, SILVER_UI, WIDTH // 2, 365, True)
    pattern, pattern_colour = STORE_CUSTOM_PATTERNS[self.extra_store_pattern_index]
    pattern_rect = pygame.Rect(390, 405, 220, 75)
    pygame.draw.rect(SCREEN, colour, pattern_rect, border_radius=12)
    pygame.draw.rect(SCREEN, (225, 230, 240), pattern_rect, 2, border_radius=12)
    # Small live sample of the chosen design.
    if pattern == "stripes":
        for offset in (45, 105, 165):
            pygame.draw.line(SCREEN, pattern_colour, (pattern_rect.x + offset, 413),
                             (pattern_rect.x + offset - 20, 472), 7)
    elif pattern == "dots":
        for xx in (425, 460, 495, 530, 565):
            pygame.draw.circle(SCREEN, pattern_colour, (xx, 442), 6)
    elif pattern == "hearts":
        for xx in (445, 500, 555):
            pygame.draw.circle(SCREEN, pattern_colour, (xx - 5, 438), 6)
            pygame.draw.circle(SCREEN, pattern_colour, (xx + 5, 438), 6)
            pygame.draw.polygon(SCREEN, pattern_colour, [(xx - 12, 440), (xx + 12, 440), (xx, 457)])
    else:
        pygame.draw.circle(SCREEN, pattern_colour, pattern_rect.center, 13)
    _pink_chrome_button(pygame.Rect(190, 415, 130, 55), "PREVIOUS", SMALL_FONT)
    _pink_chrome_button(pygame.Rect(680, 415, 130, 55), "NEXT", SMALL_FONT)
    draw_text(SCREEN, f"DESIGN {self.extra_store_pattern_index + 1}/{len(STORE_CUSTOM_PATTERNS)}  •  {pattern.upper()}",
              SMALL_FONT, PALE_PINK_UI, WIDTH // 2, 505, True)
    _pink_chrome_button(pygame.Rect(65, 610, 210, 62), "BACK", SMALL_FONT)
    _pink_chrome_button(pygame.Rect(650, 610, 285, 62), "APPLY SELECTED STYLE", SMALL_FONT, primary=True)
    if hasattr(self, "draw_calendar_theme"):
        self.draw_calendar_theme()


def _final_draw(self):
    if self.state == "new_store":
        _draw_new_store(self)
        return
    if self.state == "item_select":
        _draw_item_select(self)
        return
    _FINAL_PREVIOUS_DRAW(self)
    # Button is integrated into the existing shop page, not a separate pink shelf.
    if self.state == "shop":
        rect = pygame.Rect(355, 555, 290, 46)
        _pink_chrome_button(rect, "NEW ARRIVALS  •  OPEN", SMALL_FONT, primary=True)
        badge = pygame.Rect(650, 555, 48, 46)
        pygame.draw.rect(SCREEN, (205, 35, 55), badge, border_radius=4)
        draw_text(SCREEN, "NEW", make_font(13, True), WHITE, badge.centerx, badge.centery, True)
    if self.state == "playing" and getattr(self.weather, "mode", "") == "NIGHT":
        _draw_night_lighting(self)


def _draw_night_lighting(self):
    # Reusable-looking lightweight alpha layer: street lamps and headlight beams.
    layer = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    # Warm street lamps along both shoulders.
    for side_x in (ROAD_LEFT - 48, ROAD_RIGHT + 48):
        for y in (155, 330, 505):
            pygame.draw.circle(layer, (255, 218, 145, 22), (side_x, y), 37)
            pygame.draw.circle(layer, (255, 225, 165, 75), (side_x, y), 16)
            pygame.draw.circle(layer, (255, 244, 205, 230), (side_x, y), 5)
    # Player headlights cast soft cones up the road.
    px = int(self.player.x)
    py = int(self.player.y)
    for hx in (px + 14, px + self.player.width - 14):
        pygame.draw.polygon(layer, (220, 235, 255, 25),
                            [(hx - 5, py + 7), (hx + 5, py + 7),
                             (hx + 78, max(110, py - 260)),
                             (hx - 78, max(110, py - 260))])
        pygame.draw.circle(layer, (255, 245, 210, 80), (hx, py + 8), 18)
        pygame.draw.circle(layer, (255, 255, 235, 230), (hx, py + 8), 6)
    SCREEN.blit(layer, (0, 0))


def _final_tap(self, x, y):
    if self.state == "shop":
        if pygame.Rect(355, 555, 343, 46).collidepoint(x, y):
            self.state = "new_store"
            return
    if self.state == "new_store":
        if pygame.Rect(65, 620, 210, 58).collidepoint(x, y):
            self.state = "shop"
            return
        for i, (name, cost, _desc) in enumerate(EXTRA_STORE_ITEMS):
            col, row = i % 2, i // 2
            rect = pygame.Rect(35 + col * 470, 130 + row * 155, 450, 140)
            buy_rect = pygame.Rect(rect.x + 145, rect.y + 94, 125, 34)
            select_rect = pygame.Rect(rect.x + 280, rect.y + 94, 145, 34)
            if buy_rect.collidepoint(x, y):
                if name in self.extra_store_owned:
                    self.daily_bonus_message = "ALREADY OWNED"
                elif self.wallet >= cost:
                    self.wallet -= cost
                    self.extra_store_owned.add(name)
                    self.daily_bonus_message = f"PURCHASED: {name}"
                    self.save_progress()
                else:
                    self.daily_bonus_message = "NOT ENOUGH COINS"
                return
            if select_rect.collidepoint(x, y):
                if name not in self.extra_store_owned:
                    self.daily_bonus_message = "BUY THIS ITEM BEFORE SELECTING"
                    return
                self.extra_store_selected_index = i
                custom = self.extra_store_customizations.get(name, {})
                self.extra_store_colour_index = int(custom.get("colour_index", 0)) % len(STORE_CUSTOM_COLOURS)
                self.extra_store_pattern_index = int(custom.get("pattern_index", 0)) % len(STORE_CUSTOM_PATTERNS)
                self.state = "item_select"
                return
        return
    if self.state == "item_select":
        if pygame.Rect(65, 610, 210, 62).collidepoint(x, y):
            self.state = "new_store"
            return
        if pygame.Rect(190, 205, 130, 55).collidepoint(x, y):
            self.extra_store_colour_index = (self.extra_store_colour_index - 1) % len(STORE_CUSTOM_COLOURS); return
        if pygame.Rect(680, 205, 130, 55).collidepoint(x, y):
            self.extra_store_colour_index = (self.extra_store_colour_index + 1) % len(STORE_CUSTOM_COLOURS); return
        if pygame.Rect(190, 415, 130, 55).collidepoint(x, y):
            self.extra_store_pattern_index = (self.extra_store_pattern_index - 1) % len(STORE_CUSTOM_PATTERNS); return
        if pygame.Rect(680, 415, 130, 55).collidepoint(x, y):
            self.extra_store_pattern_index = (self.extra_store_pattern_index + 1) % len(STORE_CUSTOM_PATTERNS); return
        if pygame.Rect(650, 610, 285, 62).collidepoint(x, y):
            name = EXTRA_STORE_ITEMS[self.extra_store_selected_index][0]
            self.extra_store_customizations[name] = {
                "colour_index": self.extra_store_colour_index,
                "pattern_index": self.extra_store_pattern_index,
            }
            self.selected_colour = STORE_CUSTOM_COLOURS[self.extra_store_colour_index]
            self.selected_pattern = STORE_CUSTOM_PATTERNS[self.extra_store_pattern_index]
            if getattr(self, "player", None) is not None:
                self.player.colour = self.selected_colour
                self.player.pattern, self.player.pattern_colour = self.selected_pattern
            self.save_progress()
            self.state = "new_store"
            return
        return
    _FINAL_PREVIOUS_TAP(self, x, y)


# Replace the gender prompt with a direct menu launch; the 14-driver roster remains intact.
Game.__init__ = _final_init
Game.save_progress = _final_save
Game.setup_game = _final_setup
Game.draw = _final_draw
Game.handle_menu_tap = _final_tap

# iOS/PythonMotion compatibility: do not use inspect.getsource() here.
# Some embedded Python runtimes cannot retrieve source text for live methods and
# raise OSError("could not get source code"). The event handler already includes
# the new_store and item_select states directly, so no runtime source inspection
# or dynamic rewriting is needed.


# ============================================================
# REQUESTED GAMEPLAY & STORE POLISH
# ============================================================

# Extra feminine and masculine paint options are available in the original
# Racing Shop, not only in the new-arrivals selector.
SHOP_COLOUR_NAMES = [
    "Pastel yellow", "Peach", "Light green", "Sky blue", "Burgundy", "Cherry",
    "Rose Quartz", "Lavender Chrome", "Pearl Pink",
    "Midnight Blue", "Cobalt Blue", "Ice Silver",
]
SHOP_COLOUR_PALETTE = {
    "Pastel yellow": PASTEL_YELLOW,
    "Peach": PASTEL_PEACH,
    "Light green": PASTEL_MINT,
    "Sky blue": BABY_BLUE,
    "Burgundy": (128, 0, 45),
    "Cherry": (190, 20, 55),
    "Rose Quartz": (236, 145, 180),
    "Lavender Chrome": (177, 157, 215),
    "Pearl Pink": (255, 215, 230),
    "Midnight Blue": (25, 42, 78),
    "Cobalt Blue": (35, 92, 190),
    "Ice Silver": (190, 205, 220),
}

_original_buy_colour_polish = Game.buy_colour

def _buy_colour_polish(self, name):
    if name not in SHOP_COLOUR_PALETTE:
        return _original_buy_colour_polish(self, name)
    if name in self.owned_colours:
        self.daily_bonus_message = "ALREADY OWNED"
        return
    if self.wallet < 10:
        self.daily_bonus_message = "NOT ENOUGH COINS"
        return
    self.wallet -= 10
    self.selected_colour = SHOP_COLOUR_PALETTE[name]
    self.owned_colours.add(name)
    if getattr(self, "player", None) is not None:
        self.player.colour = self.selected_colour
    self.check_achievements()
    self.save_progress()

Game.buy_colour = _buy_colour_polish


def _draw_shop_expanded_polish(self):
    (top_colour, bottom_colour), event_name, accent = get_season_palette()
    SCREEN.fill(top_colour)
    pygame.draw.rect(SCREEN, bottom_colour, (0, 125, WIDTH, HEIGHT - 125))
    title_colour = PALE_PINK_UI
    draw_text(SCREEN, "RACING SHOP", BIG_FONT, title_colour, WIDTH // 2, 43, True)
    draw_text(SCREEN, f"WALLET: {self.wallet} COINS", FONT, SILVER_UI, WIDTH // 2, 91, True)

    # Every permanent visual item now has its own SELECT button beside BUY.
    draw_text(SCREEN, "PAINT COLOURS  •  GIRL & BOY PALETTES", SMALL_FONT, WHITE, 45, 130, False)
    for i, name in enumerate(SHOP_COLOUR_NAMES):
        col, row = i % 3, i // 3
        rect = pygame.Rect(45 + col * 310, 157 + row * 37, 285, 31)
        owned = name in self.owned_colours
        selected = getattr(self, "selected_colour", None) == SHOP_COLOUR_PALETTE[name]
        pygame.draw.rect(SCREEN, (48, 58, 78) if not owned else (49, 103, 87), rect, border_radius=8)
        pygame.draw.rect(SCREEN, (190, 198, 215), rect, 1, border_radius=8)
        draw_text(SCREEN, f"{name}  {'OWNED' if owned else '10 COINS'}", make_font(13, True),
                  WHITE if owned else (238, 226, 238), rect.x + 82, rect.centery, True)
        select_rect = pygame.Rect(rect.right - 91, rect.y + 3, 86, 25)
        _pink_chrome_button(select_rect, "SELECTED" if selected else "SELECT", make_font(11, True), primary=selected)

    draw_text(SCREEN, "BODY DESIGNS", SMALL_FONT, WHITE, 45, 310, False)
    pattern_names = ["Black dots", "White dots", "Black stripes", "White stripes", "Cherry pattern", "Pink hearts", "Red hearts"]
    pattern_map = {
        "Black dots": ("dots", BLACK), "White dots": ("dots", WHITE),
        "Black stripes": ("stripes", BLACK), "White stripes": ("stripes", WHITE),
        "Cherry pattern": ("cherries", (190, 20, 55)),
        "Pink hearts": ("hearts", BABY_PINK), "Red hearts": ("hearts", RED)
    }
    for i, name in enumerate(pattern_names):
        col, row = i % 3, i // 3
        rect = pygame.Rect(45 + col * 310, 335 + row * 36, 285, 30)
        owned = name in self.owned_patterns
        selected = getattr(self, "selected_pattern", None) == pattern_map[name]
        pygame.draw.rect(SCREEN, (48, 58, 78) if not owned else (49, 103, 87), rect, border_radius=8)
        pygame.draw.rect(SCREEN, (190, 198, 215), rect, 1, border_radius=8)
        draw_text(SCREEN, f"{name}  {'OWNED' if owned else '20 COINS'}", make_font(12, True), WHITE,
                  rect.x + 82, rect.centery, True)
        select_rect = pygame.Rect(rect.right - 91, rect.y + 2, 86, 25)
        _pink_chrome_button(select_rect, "SELECTED" if selected else "SELECT", make_font(11, True), primary=selected)

    draw_text(SCREEN, "POWER-UPS", SMALL_FONT, WHITE, 45, 450, False)
    power_rows = [
        (pygame.Rect(45, 475, 285, 34), "REVIVE", "revive", 35, bool(getattr(self, "revive_available", False))),
        (pygame.Rect(355, 475, 285, 34), "INVISIBILITY", "cloak", 45, getattr(self, "cloak_charges", 0) > 0),
        (pygame.Rect(665, 475, 285, 34), "FLIGHT", "flight", 60, getattr(self, "flight_charges", 0) > 0),
    ]
    for rect, label, key, cost, available in power_rows:
        pygame.draw.rect(SCREEN, (48, 58, 78), rect, border_radius=8)
        pygame.draw.rect(SCREEN, (190, 198, 215), rect, 1, border_radius=8)
        qty = "READY" if available else f"{cost} COINS"
        draw_text(SCREEN, f"{label}  {qty}", make_font(12, True), WHITE, rect.x + 82, rect.centery, True)
        is_equipped = getattr(self, "selected_shop_powerup", "") == key
        select_rect = pygame.Rect(rect.right - 91, rect.y + 4, 86, 26)
        _pink_chrome_button(select_rect, "EQUIPPED" if is_equipped else "SELECT", make_font(10, True), primary=is_equipped)

    back_rect = pygame.Rect(65, 620, 210, 62)
    _pink_chrome_button(back_rect, "BACK", FONT)
    next_rect = pygame.Rect(650, 620, 285, 62)
    _pink_chrome_button(next_rect, "CONTINUE: WEATHER", SMALL_FONT, primary=True)
    if hasattr(self, "draw_calendar_theme"):
        self.draw_calendar_theme()

Game.draw_shop_screen = _draw_shop_expanded_polish


_prev_final_tap_polish = Game.handle_menu_tap

def _handle_shop_expanded_polish(self, x, y):
    if self.state != "shop":
        return _prev_final_tap_polish(self, x, y)

    # Paint: BUY is the left side; SELECT is the right-side button.
    for i, name in enumerate(SHOP_COLOUR_NAMES):
        col, row = i % 3, i // 3
        rect = pygame.Rect(45 + col * 310, 157 + row * 37, 285, 31)
        select_rect = pygame.Rect(rect.right - 91, rect.y + 3, 86, 25)
        if rect.collidepoint(x, y):
            if select_rect.collidepoint(x, y):
                if name not in self.owned_colours:
                    self.daily_bonus_message = "BUY THIS COLOUR BEFORE SELECTING"
                else:
                    self.selected_colour = SHOP_COLOUR_PALETTE[name]
                    if getattr(self, "player", None) is not None:
                        self.player.colour = self.selected_colour
                    self.daily_bonus_message = f"SELECTED: {name}"
                    self.save_progress()
                return
            self.buy_colour(name)
            return

    pattern_names = ["Black dots", "White dots", "Black stripes", "White stripes", "Cherry pattern", "Pink hearts", "Red hearts"]
    pattern_map = {
        "Black dots": ("dots", BLACK), "White dots": ("dots", WHITE),
        "Black stripes": ("stripes", BLACK), "White stripes": ("stripes", WHITE),
        "Cherry pattern": ("cherries", (190, 20, 55)),
        "Pink hearts": ("hearts", BABY_PINK), "Red hearts": ("hearts", RED)
    }
    for i, name in enumerate(pattern_names):
        col, row = i % 3, i // 3
        rect = pygame.Rect(45 + col * 310, 335 + row * 36, 285, 30)
        select_rect = pygame.Rect(rect.right - 91, rect.y + 2, 86, 25)
        if rect.collidepoint(x, y):
            if select_rect.collidepoint(x, y):
                if name not in self.owned_patterns:
                    self.daily_bonus_message = "BUY THIS DESIGN BEFORE SELECTING"
                else:
                    self.selected_pattern = pattern_map[name]
                    if getattr(self, "player", None) is not None:
                        self.player.pattern, self.player.pattern_colour = self.selected_pattern
                    self.daily_bonus_message = f"SELECTED: {name}"
                    self.save_progress()
                return
            self.buy_pattern(name)
            return

    power_rows = [
        (pygame.Rect(45, 475, 285, 34), "revive", 35),
        (pygame.Rect(355, 475, 285, 34), "cloak", 45),
        (pygame.Rect(665, 475, 285, 34), "flight", 60),
    ]
    for rect, power, cost in power_rows:
        select_rect = pygame.Rect(rect.right - 91, rect.y + 4, 86, 26)
        if rect.collidepoint(x, y):
            if select_rect.collidepoint(x, y):
                available = (self.revive_available if power == "revive" else
                             self.cloak_charges > 0 if power == "cloak" else self.flight_charges > 0)
                if not available:
                    self.daily_bonus_message = "BUY THIS POWER-UP BEFORE SELECTING"
                else:
                    self.selected_shop_powerup = power
                    self.daily_bonus_message = f"EQUIPPED: {power.upper()}"
                    self.save_progress()
                return
            if power == "revive" and self.wallet >= cost:
                self.wallet -= cost; self.revive_available = True
            elif power == "cloak" and self.wallet >= cost:
                self.wallet -= cost; self.cloak_charges += 1
            elif power == "flight" and self.wallet >= cost:
                self.wallet -= cost; self.flight_charges += 1
            else:
                self.daily_bonus_message = "NOT ENOUGH COINS"
            self.save_progress()
            return

    if pygame.Rect(65, 620, 210, 62).collidepoint(x, y):
        self.state = "menu"
        return
    if pygame.Rect(650, 620, 285, 62).collidepoint(x, y):
        self.state = "weather_select"
        return
    if pygame.Rect(355, 555, 343, 46).collidepoint(x, y):
        self.state = "new_store"
        return

# Preserve the final new-store and item-select handlers, while expanding the
# original shop's colour/pattern/power-up hitboxes.
Game.handle_menu_tap = _handle_shop_expanded_polish

# Restore the selected customization after relaunch and keep it on every race car.
_prev_final_init_polish = Game.__init__
_prev_final_save_polish = Game.save_progress
_prev_final_setup_polish = Game.setup_game

def _init_polish_persistence(self):
    _prev_final_init_polish(self)
    try:
        with open(self.save_path, "r", encoding="utf-8") as f:
            saved = json.load(f)
        rgb = saved.get("active_custom_colour")
        if isinstance(rgb, list) and len(rgb) == 3:
            self.selected_colour = tuple(max(0, min(255, int(v))) for v in rgb)
        pat = saved.get("active_custom_pattern")
        if isinstance(pat, list) and len(pat) == 2 and isinstance(pat[1], list):
            self.selected_pattern = (str(pat[0]), tuple(pat[1]))
    except (OSError, ValueError, TypeError):
        pass


def _save_polish_persistence(self):
    _prev_final_save_polish(self)
    try:
        with open(self.save_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        data["active_custom_colour"] = list(self.selected_colour) if self.selected_colour is not None else None
        data["active_custom_pattern"] = [self.selected_pattern[0], list(self.selected_pattern[1])] if self.selected_pattern is not None else None
        tmp = self.save_path + ".custom_style_tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, self.save_path)
    except (OSError, ValueError, TypeError):
        pass


def _setup_polish_persistence(self):
    _prev_final_setup_polish(self)
    if getattr(self, "selected_colour", None) is not None:
        self.player.colour = self.selected_colour
    if getattr(self, "selected_pattern", None) is not None:
        self.player.pattern, self.player.pattern_colour = self.selected_pattern

Game.__init__ = _init_polish_persistence
Game.save_progress = _save_polish_persistence
Game.setup_game = _setup_polish_persistence

# Add level + XP progress to the live race HUD. Progression is awarded by the
# existing Season 10 race-result system (500 XP per level).
_prev_final_draw_polish = Game.draw

def _draw_level_hud_polish(self):
    _prev_final_draw_polish(self)
    if self.state == "playing" and hasattr(self, "s10_xp"):
        level = 1 + max(0, int(self.s10_xp)) // 500
        progress = max(0, int(self.s10_xp)) % 500
        draw_text(SCREEN, f"LEVEL {level}", make_font(18, True), PALE_PINK_UI, 500, 94, True)
        draw_bar(SCREEN, 445, 112, 110, 10, progress, 500, PINK_UI)
        draw_text(SCREEN, f"{progress}/500 XP", make_font(12, True), WHITE, 500, 130, True)

Game.draw = _draw_level_hud_polish

# Make night illumination visible but inexpensive: street lamps, soft road glow,
# and headlights remain confined to the playfield, with no full-screen tint flash.
_prev_night_lighting_polish = _draw_night_lighting

def _draw_night_lighting_polish(self):
    layer = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    # Pool of warm street lamps along both sides of the boulevard.
    for side_x in (ROAD_LEFT - 48, ROAD_RIGHT + 48):
        for y in (155, 330, 505):
            pygame.draw.circle(layer, (255, 210, 130, 18), (side_x, y), 58)
            pygame.draw.circle(layer, (255, 225, 165, 42), (side_x, y), 29)
            pygame.draw.circle(layer, (255, 244, 205, 235), (side_x, y), 5)
    # Two headlight beams point forward from the player car.
    px = int(self.player.x); py = int(self.player.y)
    for hx in (px + 14, px + self.player.width - 14):
        pygame.draw.polygon(layer, (220, 235, 255, 24),
            [(hx - 4, py + 7), (hx + 4, py + 7), (hx + 95, max(95, py - 280)), (hx - 95, max(95, py - 280))])
        pygame.draw.circle(layer, (255, 245, 210, 65), (hx, py + 8), 18)
        pygame.draw.circle(layer, (255, 255, 235, 245), (hx, py + 8), 6)
    SCREEN.blit(layer, (0, 0))

_draw_night_lighting = _draw_night_lighting_polish

# ============================================================
# GARAGE OWNERSHIP + FAIR COIN COLLECTION PATCH
# ============================================================

def _garage_owned_vehicle_rows(self):
    """Return the original fleet plus purchased showroom and limited cars."""
    items = []
    # The six original cars belong in the garage too. They were omitted by
    # the previous garage replacement, which only listed expansion vehicles.
    for idx, car in enumerate(self.cars):
        car_id = f"starter:{idx}"
        if car_id in getattr(self, "s10_owned_car_ids", set()):
            items.append((car_id, car[0], car[1], car[3], car[4]))
    for idx, car in enumerate(S10_CAR_CATALOG):
        car_id = f"catalog:{idx}"
        if car_id in getattr(self, "s10_owned_car_ids", set()):
            items.append((car_id, car[0], car[1], car[3], car[4]))
    for name in getattr(self, "owned_limited_editions", set()):
        data = self.limited_editions.get(name)
        if data:
            car = data["car"]
            items.append((f"limited:{name}", car[0], car[1], car[3], car[4]))
    return items


def _draw_garage_with_purchased_cars(self):
    palette, _event, accent = get_season_palette()
    SCREEN.fill(palette[0])
    pygame.draw.rect(SCREEN, palette[1], (0, 118, WIDTH, HEIGHT - 118))
    draw_text(SCREEN, "GARAGE COLLECTION", BIG_FONT, PALE_PINK_UI, WIDTH // 2, 48, True)
    active = _s10_active_car_data(self)
    draw_text(SCREEN, f"ACTIVE: {active[1]} {active[0]}", SMALL_FONT, SILVER_UI, WIDTH // 2, 96, True)

    items = _garage_owned_vehicle_rows(self)
    page_size = 6
    pages = max(1, (len(items) + page_size - 1) // page_size)
    page = max(0, min(int(getattr(self, "garage_collection_page", 0)), pages - 1))
    self.garage_collection_page = page
    start = page * page_size
    visible = items[start:start + page_size]
    if not visible:
        draw_text(SCREEN, "NO EXTRA PURCHASED CARS YET", FONT, WHITE, WIDTH // 2, 280, True)
        draw_text(SCREEN, "Visit CAR SHOWROOM to purchase vehicles.", SMALL_FONT, SILVER_UI, WIDTH // 2, 325, True)
    for i, (car_id, name, brand, speed, accel) in enumerate(visible):
        y = 135 + i * 68
        rect = pygame.Rect(65, y, 870, 56)
        _pink_chrome_card(rect, fill=(57, 48, 69, 235), radius=11, accent=False)
        is_active = self.s10_active_car_id == car_id
        draw_text(SCREEN, f"{brand} {name}", make_font(19, True), PALE_PINK_UI, rect.x + 18, rect.y + 13, False)
        draw_text(SCREEN, f"SPEED {speed}  •  ACCEL {accel}", make_font(13, True), SILVER_UI, rect.x + 18, rect.y + 37, False)
        _pink_chrome_button(pygame.Rect(rect.right - 175, rect.y + 10, 155, 36),
                            "EQUIPPED" if is_active else "SELECT CAR", make_font(13, True), primary=not is_active)
    draw_text(SCREEN, f"PURCHASED CARS: {len(items)}  •  PAGE {page + 1}/{pages}", SMALL_FONT, SILVER_UI, WIDTH // 2, 565, True)
    if pages > 1:
        _pink_chrome_button(pygame.Rect(650, 580, 285, 42), "NEXT GARAGE PAGE", SMALL_FONT, primary=True)
    _pink_chrome_button(pygame.Rect(65, 620, 210, 58), "BACK", SMALL_FONT)
    if hasattr(self, "draw_calendar_theme"):
        self.draw_calendar_theme()


def _draw_dispatch_garage_owned(self):
    if self.state == "garage":
        _draw_garage_with_purchased_cars(self)
        return
    _GARAGE_OWNED_PREVIOUS_DRAW(self)


_GARAGE_OWNED_PREVIOUS_DRAW = Game.draw
Game.draw = _draw_dispatch_garage_owned

_GARAGE_OWNED_PREVIOUS_TAP = Game.handle_menu_tap

def _tap_garage_owned_cars(self, x, y):
    if self.state != "garage":
        return _GARAGE_OWNED_PREVIOUS_TAP(self, x, y)
    if pygame.Rect(65, 620, 210, 58).collidepoint(x, y):
        self.state = "menu"
        return
    items = _garage_owned_vehicle_rows(self)
    page_size = 6
    pages = max(1, (len(items) + page_size - 1) // page_size)
    page = max(0, min(int(getattr(self, "garage_collection_page", 0)), pages - 1))
    if pages > 1 and pygame.Rect(650, 580, 285, 42).collidepoint(x, y):
        self.garage_collection_page = (page + 1) % pages
        return
    row_index = (y - 135) // 68
    if 0 <= row_index < min(page_size, len(items) - page * page_size):
        car_id, name, _brand, _speed, _accel = items[page * page_size + row_index]
        if car_id.startswith("starter:"):
            starter_index = int(car_id.split(":", 1)[1])
            self.selected_car = starter_index
            self.s10_active_car_id = car_id
            self.equipped_limited_edition = ""
        elif car_id.startswith("catalog:"):
            self.s10_active_car_id = car_id
            self.equipped_limited_edition = ""
        elif car_id.startswith("limited:"):
            limited_name = car_id.split(":", 1)[1]
            self.equipped_limited_edition = limited_name
            # Return to the standard fleet if the selected special car is equipped.
            self.s10_active_car_id = "starter:0"
        self.setup_game()
        self.daily_bonus_message = f"EQUIPPED: {name}"
        self.save_progress()
        return

Game.handle_menu_tap = _tap_garage_owned_cars

# Ensure launch happens only after every extension/wrapper above has been applied.

# ============================================================
# ENVIRONMENT SELECTOR + RESPONSIVE DISPLAY + SHOWROOM PAGINATION FIX
# ============================================================

_ENV_OPTIONS = ("BEACH", "FOREST", "MOUNTAIN", "LOS ANGELES")
_ENV_LABELS = {
    "BEACH": "BEACH - SAND, OCEAN & PALMS",
    "FOREST": "FOREST - DENSE TREES & GREENERY",
    "MOUNTAIN": "MOUNTAIN - PEAKS & ROCKY DETAILS",
    "LOS ANGELES": "LOS ANGELES - CITY STREETS",
}

_prev_env_init = Game.__init__
def _env_init(self):
    _prev_env_init(self)
    self.selected_environment = getattr(self, "selected_environment", "LOS ANGELES")
    if self.selected_environment not in _ENV_OPTIONS:
        self.selected_environment = "LOS ANGELES"
Game.__init__ = _env_init

_prev_env_save = Game.save_progress
def _env_save(self):
    _prev_env_save(self)
    try:
        with open(self.save_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        data["selected_environment"] = getattr(self, "selected_environment", "LOS ANGELES")
        tmp = self.save_path + ".environment_tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, self.save_path)
    except (OSError, ValueError, TypeError):
        pass
Game.save_progress = _env_save

_prev_env_draw = Game.draw
def _env_draw(self):
    if self.state == "environment_select":
        palette, _event, accent = get_season_palette()
        SCREEN.fill(palette[0])
        pygame.draw.rect(SCREEN, palette[1], (0, 145, WIDTH, HEIGHT - 145))
        draw_text(SCREEN, "CHOOSE DRIVING LOCATION", BIG_FONT, CYAN, WIDTH // 2, 70, True)
        draw_text(SCREEN, "Pick the world you want to explore", SMALL_FONT, accent, WIDTH // 2, 125, True)
        cards = [
            ("BEACH", "SAND • OCEAN • PALM TREES", (35, 115, 145)),
            ("FOREST", "DENSE TREES • GREEN CANOPY", (40, 105, 70)),
            ("MOUNTAIN", "TALL PEAKS • ROCKY SLOPES", (100, 105, 120)),
            ("LOS ANGELES", "DOWNTOWN • HOLLYWOOD • COAST", (125, 65, 105)),
        ]
        for i, (name, subtitle, colour) in enumerate(cards):
            col, row = i % 2, i // 2
            rect = pygame.Rect(95 + col * 420, 190 + row * 155, 370, 125)
            pygame.draw.rect(SCREEN, colour, rect, border_radius=18)
            pygame.draw.rect(SCREEN, YELLOW if self.selected_environment == name else WHITE, rect, 4 if self.selected_environment == name else 2, border_radius=18)
            draw_text(SCREEN, name, make_font(28, True), WHITE, rect.centerx, rect.y + 43, True)
            draw_text(SCREEN, subtitle, make_font(14, True), WHITE, rect.centerx, rect.y + 83, True)
        _pink_chrome_button(pygame.Rect(65, 610, 210, 62), "BACK", SMALL_FONT)
        _pink_chrome_button(pygame.Rect(650, 610, 285, 62), "CONTINUE: DIFFICULTY", SMALL_FONT, primary=True)
        if hasattr(self, "draw_calendar_theme"):
            self.draw_calendar_theme()
        return
    _prev_env_draw(self)
Game.draw = _env_draw

_prev_env_tap = Game.handle_menu_tap
def _env_tap(self, x, y):
    if self.state == "environment_select":
        cards = [pygame.Rect(95, 190, 370, 125), pygame.Rect(515, 190, 370, 125),
                 pygame.Rect(95, 345, 370, 125), pygame.Rect(515, 345, 370, 125)]
        for rect, name in zip(cards, _ENV_OPTIONS):
            if rect.collidepoint(x, y):
                self.selected_environment = name
                self.save_progress()
                return
        if pygame.Rect(65, 610, 210, 62).collidepoint(x, y):
            self.state = "weather_select"
            return
        if pygame.Rect(650, 610, 285, 62).collidepoint(x, y):
            self.state = "difficulty"
            return
        return
    if self.state == "weather_select" and pygame.Rect(650, 590, 285, 70).collidepoint(x, y):
        self.state = "environment_select"
        return
    if self.state == "difficulty" and pygame.Rect(65, 590, 210, 70).collidepoint(x, y):
        self.state = "environment_select"
        return
    # Showroom has an arbitrary number of pages, with explicit PREVIOUS/NEXT controls.
    if self.state == "car_showroom":
        pages = max(1, (len(S10_CAR_CATALOG) + 5) // 6)
        page = max(0, min(int(getattr(self, "s10_car_page", 0)), pages - 1))
        if pygame.Rect(65, 560, 250, 48).collidepoint(x, y):
            self.s10_car_page = max(0, page - 1)
            self.save_progress()
            return
        if pygame.Rect(685, 560, 250, 48).collidepoint(x, y) or (459 <= y < 515 and x > 315):
            self.s10_car_page = min(pages - 1, page + 1)
            self.save_progress()
            return
        if 515 <= y < 620:
            return
    return _prev_env_tap(self, x, y)
Game.handle_menu_tap = _env_tap

# Draw showroom paging controls over its original screen.
_prev_showroom_draw = Game.draw
def _showroom_paging_draw(self):
    _prev_showroom_draw(self)
    if self.state == "car_showroom":
        pages = max(1, (len(S10_CAR_CATALOG) + 5) // 6)
        page = max(0, min(int(getattr(self, "s10_car_page", 0)), pages - 1))
        draw_text(SCREEN, f"PAGE {page + 1} / {pages}", SMALL_FONT, YELLOW, WIDTH // 2, 548, True)
        _pink_chrome_button(pygame.Rect(65, 560, 250, 48), "PREVIOUS PAGE", SMALL_FONT, primary=(page > 0))
        _pink_chrome_button(pygame.Rect(685, 560, 250, 48), "NEXT PAGE", SMALL_FONT, primary=(page < pages - 1))
Game.draw = _showroom_paging_draw

# Extend the existing race backdrop with location-specific scenic layers.
_prev_city_environment = Game.draw_city_environment
def _draw_selected_environment(self):
    # Draw the existing LA district scene for the city choice, or the road plus
    # a distinct landscape for the three new environments.
    env = getattr(self, "selected_environment", "LOS ANGELES")
    if env == "LOS ANGELES":
        return _prev_city_environment(self)
    weather_mode = self.weather.mode if self.weather else "CLEAR"
    key = ("SCENIC", env, weather_mode)
    background = self._race_backgrounds.get(key)
    if background is None:
        background = self.road.base_surface.copy()
        if env == "BEACH":
            pygame.draw.rect(background, (225, 190, 130), (0, 0, WIDTH, HEIGHT))
            pygame.draw.rect(background, (35, 145, 190), (0, 0, WIDTH, 205))
            pygame.draw.rect(background, (55, 175, 205), (0, 125, WIDTH, 80))
            # Sand shoulders, foamy water and distant horizon.
            pygame.draw.rect(background, (235, 207, 151), (0, 205, ROAD_LEFT, HEIGHT-205))
            pygame.draw.rect(background, (235, 207, 151), (ROAD_RIGHT, 205, WIDTH-ROAD_RIGHT, HEIGHT-205))
            for yy in (145, 165, 185):
                pygame.draw.arc(background, (220, 245, 240), (15, yy, 245, 24), 0.1, 3.0, 3)
                pygame.draw.arc(background, (220, 245, 240), (740, yy, 245, 24), 0.1, 3.0, 3)
            for tx in (35, 125, 865, 960):
                pygame.draw.line(background, (115, 75, 43), (tx, 480), (tx+random.randint(-12,12), 275), 12)
                cx = tx + 3
                for dx, dy in ((-38,-15),(-25,-35),(0,-42),(25,-32),(40,-10)):
                    pygame.draw.line(background, (35, 120, 65), (cx, 280), (cx+dx, 280+dy), 9)
        elif env == "FOREST":
            background.fill((35, 82, 62))
            for side in (0, 1):
                base_x = 20 if side == 0 else 830
                for i in range(13):
                    x = base_x + (i % 3) * 55 + random.randint(-10, 10)
                    y = 55 + i * 48
                    pygame.draw.rect(background, (83, 58, 39), (x+18, y+80, 18, 180))
                    pygame.draw.circle(background, (24, 83, 48), (x+25, y+65), 55)
                    pygame.draw.circle(background, (35, 112, 62), (x, y+95), 37)
                    pygame.draw.circle(background, (28, 95, 55), (x+52, y+105), 40)
            pygame.draw.rect(background, (62, 105, 65), (0, 0, ROAD_LEFT, HEIGHT))
            pygame.draw.rect(background, (62, 105, 65), (ROAD_RIGHT, 0, WIDTH-ROAD_RIGHT, HEIGHT))
            # Layered tree silhouettes at the far edges.
            for x in (8, 75, 145, 850, 925, 985):
                pygame.draw.polygon(background, (20, 70, 43), [(x, 330), (x+42, 105), (x+84, 330)])
        else:  # MOUNTAIN
            background.fill((145, 174, 190))
            pygame.draw.polygon(background, (92, 112, 125), [(0, 330), (145, 65), (300, 330)])
            pygame.draw.polygon(background, (110, 128, 139), [(180, 335), (420, 35), (660, 335)])
            pygame.draw.polygon(background, (82, 105, 119), [(620, 340), (850, 85), (WIDTH, 340)])
            pygame.draw.polygon(background, (235, 240, 238), [(365, 105), (420, 35), (475, 105), (435, 91), (420, 72), (402, 95)])
            pygame.draw.polygon(background, (230, 235, 235), [(110, 125), (145, 65), (180, 125), (148, 110)])
            for x in (25, 95, 760, 940):
                pygame.draw.polygon(background, (57, 91, 67), [(x, 460), (x+32, 365), (x+64, 460)])
                pygame.draw.rect(background, (75, 67, 55), (x+28, 445, 8, 65))
        # Weather tint for scenic routes.
        if weather_mode in ("RAIN", "STORM", "FOG", "NIGHT", "CLOUDY"):
            tint = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
            tint.fill((35, 45, 70, 48 if weather_mode != "NIGHT" else 90))
            background.blit(tint, (0, 0))
        self._race_backgrounds[key] = background
    SCREEN.blit(background, (0, 0))
    self.road.draw_scrolling_scenery(SCREEN)
    self.road.draw_markings(SCREEN)
Game.draw_city_environment = _draw_selected_environment

# Restore saved location choice when the game starts.
_prev_load_env = Game.load_progress if hasattr(Game, "load_progress") else None
if _prev_load_env:
    def _load_environment_choice(self):
        result = _prev_load_env(self)
        try:
            with open(self.save_path, "r", encoding="utf-8") as f:
                saved = json.load(f)
            choice = saved.get("selected_environment", "LOS ANGELES")
            self.selected_environment = choice if choice in _ENV_OPTIONS else "LOS ANGELES"
        except (OSError, ValueError, TypeError):
            pass
        return result
    Game.load_progress = _load_environment_choice


# ============================================================
# PATCH: restore full showroom + route environment selector input
# ============================================================
# Environment selection was drawn correctly but its state was missing from
# handle_events()' mouse/touch allow-list, so taps never reached _env_tap.
# The state is now included in both input paths above.



# ============================================================
# HOME PAGE: SHOWROOM COLLECTION STRIP
# Displays every purchased showroom car on the main menu in
# browsable pages; tapping a tile equips that car.
# ============================================================
_HOME_COLLECTION_PREV_DRAW = Game.draw
_HOME_COLLECTION_PREV_TAP = Game.handle_menu_tap
_HOME_COLLECTION_PAGE_SIZE = 6


def _home_collection_items(self):
    owned = getattr(self, "s10_owned_car_ids", set())
    items = []
    for index, car in enumerate(S10_CAR_CATALOG):
        car_id = f"catalog:{index}"
        if car_id in owned:
            items.append((car_id, car))
    return items


def _draw_home_collection(self):
    items = _home_collection_items(self)
    page_size = _HOME_COLLECTION_PAGE_SIZE
    pages = max(1, (len(items) + page_size - 1) // page_size)
    page = max(0, min(int(getattr(self, "home_collection_page", 0)), pages - 1))
    self.home_collection_page = page

    # Replace the old car-count caption with a compact owned-car gallery.
    panel = pygame.Rect(68, 476, 864, 40)
    pygame.draw.rect(SCREEN, (24, 17, 34), panel, border_radius=12)
    pygame.draw.rect(SCREEN, (164, 104, 143), panel, 1, border_radius=12)

    if not items:
        draw_text(SCREEN, "YOUR SHOWROOM CARS WILL APPEAR HERE  •  MORE → CAR SHOWROOM",
                  MENU_TINY_FONT, (255, 205, 226), WIDTH // 2, panel.centery, True)
        return

    # Page arrows appear only when the collection needs more than one page.
    if pages > 1:
        for rect, label in ((pygame.Rect(75, 481, 34, 30), "‹"),
                            (pygame.Rect(891, 481, 34, 30), "›")):
            pygame.draw.rect(SCREEN, (65, 36, 61), rect, border_radius=8)
            pygame.draw.rect(SCREEN, (224, 153, 190), rect, 1, border_radius=8)
            draw_text(SCREEN, label, make_menu_font(25, bold=True), PALE_PINK_UI,
                      rect.centerx, rect.centery - 2, True)

    visible = items[page * page_size:(page + 1) * page_size]
    start_x = 119 if pages > 1 else 82
    slot_w = 127 if pages > 1 else 139
    gap = 5
    for slot, (car_id, car) in enumerate(visible):
        x = start_x + slot * (slot_w + gap)
        rect = pygame.Rect(x, 480, slot_w, 32)
        selected = self.s10_active_car_id == car_id
        pygame.draw.rect(SCREEN, (74, 39, 67) if selected else (42, 32, 49), rect, border_radius=8)
        pygame.draw.rect(SCREEN, (255, 196, 224) if selected else (117, 91, 116), rect,
                         2 if selected else 1, border_radius=8)
        colour = tuple(car[2])
        # Tiny cached-cost car silhouette, intentionally drawn with primitives
        # to avoid constructing a full Car object every frame.
        cx, cy = x + 17, rect.centery + 1
        pygame.draw.rect(SCREEN, colour, (cx - 11, cy - 4, 23, 9), border_radius=4)
        pygame.draw.polygon(SCREEN, colour, [(cx - 6, cy - 4), (cx - 2, cy - 9),
                                             (cx + 7, cy - 9), (cx + 10, cy - 4)])
        pygame.draw.circle(SCREEN, (18, 18, 24), (cx - 6, cy + 5), 3)
        pygame.draw.circle(SCREEN, (18, 18, 24), (cx + 7, cy + 5), 3)
        label = car[0]
        if len(label) > 14:
            label = label[:13] + "…"
        draw_text(SCREEN, label, make_font(11, True),
                  (255, 224, 239) if selected else (225, 210, 223),
                  x + 34, rect.centery, False)

    if pages > 1:
        draw_text(SCREEN, f"{page + 1}/{pages}", make_font(10, True), SILVER_UI,
                  WIDTH // 2, 515, True)


def _home_collection_draw(self):
    _HOME_COLLECTION_PREV_DRAW(self)
    if self.state == "menu":
        _draw_home_collection(self)


def _home_collection_tap(self, x, y):
    if self.state == "menu" and 476 <= y <= 518:
        items = _home_collection_items(self)
        if not items:
            return _HOME_COLLECTION_PREV_TAP(self, x, y)
        pages = max(1, (len(items) + _HOME_COLLECTION_PAGE_SIZE - 1) // _HOME_COLLECTION_PAGE_SIZE)
        page = max(0, min(int(getattr(self, "home_collection_page", 0)), pages - 1))
        if pages > 1 and pygame.Rect(75, 481, 34, 30).collidepoint(x, y):
            self.home_collection_page = (page - 1) % pages
            return
        if pages > 1 and pygame.Rect(891, 481, 34, 30).collidepoint(x, y):
            self.home_collection_page = (page + 1) % pages
            return
        start_x = 119 if pages > 1 else 82
        slot_w = 127 if pages > 1 else 139
        gap = 5
        for slot, (car_id, car) in enumerate(items[page * _HOME_COLLECTION_PAGE_SIZE:
                                                    (page + 1) * _HOME_COLLECTION_PAGE_SIZE]):
            rect = pygame.Rect(start_x + slot * (slot_w + gap), 480, slot_w, 32)
            if rect.collidepoint(x, y):
                self.s10_active_car_id = car_id
                self.equipped_limited_edition = ""
                self.daily_bonus_message = f"EQUIPPED: {car[0]}"
                self.save_progress()
                return
        return
    return _HOME_COLLECTION_PREV_TAP(self, x, y)


Game.draw = _home_collection_draw
Game.handle_menu_tap = _home_collection_tap


# ============================================================
# TESLA ROADSTER X-FLY: PERMANENT FLIGHT ABILITY FIX
# The Tesla (catalog:18) hovers continuously and does not consume
# purchasable flight charges. Other cars keep the normal power-up.
# ============================================================
def _tesla_xfly_equipped(game):
    active = str(getattr(game, "s10_active_car_id", ""))
    if active == "catalog:18":
        return True
    # Defensive fallback for older save formats / alternate selection paths.
    player = getattr(game, "player", None)
    return bool(player is not None and getattr(player, "name", "") == "Tesla Roadster X-Fly")

_TESLA_PREVIOUS_SETUP = Game.setup_game
def _tesla_setup_with_permanent_flight(self):
    _TESLA_PREVIOUS_SETUP(self)
    if _tesla_xfly_equipped(self) and getattr(self, "player", None) is not None:
        self.player.flight_timer = 0.30
        self.player.invulnerable_timer = max(self.player.invulnerable_timer, 0.0)
Game.setup_game = _tesla_setup_with_permanent_flight

_TESLA_PREVIOUS_UPDATE = Game.update
def _tesla_update_with_permanent_flight(self, dt):
    tesla_active = _tesla_xfly_equipped(self)
    if tesla_active and getattr(self, "player", None) is not None:
        # Refresh before the original update so collision detection always
        # sees the Tesla as airborne, even on slower devices / long frames.
        self.player.flight_timer = max(self.player.flight_timer, 0.30)
    _TESLA_PREVIOUS_UPDATE(self, dt)
    if tesla_active and getattr(self, "player", None) is not None:
        self.player.flight_timer = 0.30
Game.update = _tesla_update_with_permanent_flight



# ============================================================
# PLAYER SIGN-UP + TITLE SCREEN
# One persistent local profile per Python game file. The save filename is based
# on __file__, so a newly named copy asks for a new player name; reopening the
# same file keeps its name and records.
# ============================================================

_SIGNUP_PREVIOUS_DRAW = Game.draw
_SIGNUP_PREVIOUS_TAP = Game.handle_menu_tap
_SIGNUP_PREVIOUS_SETUP = Game.setup_game

_SIGNUP_BG = pygame.Surface((WIDTH, HEIGHT))
for _sy in range(HEIGHT):
    _t = _sy / max(1, HEIGHT - 1)
    _col = (int(16 + 54*_t), int(12 + 15*_t), int(42 + 47*_t))
    pygame.draw.line(_SIGNUP_BG, _col, (0, _sy), (WIDTH, _sy))
# Stylized Los Angeles sunset skyline (original illustration, not game artwork).
pygame.draw.circle(_SIGNUP_BG, (255, 116, 164), (790, 215), 92)
pygame.draw.circle(_SIGNUP_BG, (255, 190, 180), (790, 215), 68, 3)
random.seed(26)
for _i in range(34):
    _bx = _i * 32 - 12
    _bw = random.randint(18, 38)
    _bh = random.randint(70, 220)
    _by = 560 - _bh
    pygame.draw.rect(_SIGNUP_BG, (18, 18, 38), (_bx, _by, _bw, _bh))
    for _wy in range(_by + 12, 550, 20):
        for _wx in range(_bx + 5, _bx + _bw - 3, 10):
            if random.random() > 0.48:
                pygame.draw.rect(_SIGNUP_BG, (255, 190, 120), (_wx, _wy, 3, 5))
pygame.draw.rect(_SIGNUP_BG, (13, 13, 29), (0, 560, WIDTH, 140))
for _lx in range(-80, WIDTH + 100, 160):
    pygame.draw.line(_SIGNUP_BG, (255, 70, 150), (_lx, 700), (_lx + 230, 560), 2)

_SIGNUP_KEY_ROWS = [
    "QWERTYUIOP",
    "ASDFGHJKL",
    "ZXCVBNM",
]

def _signup_complete(self):
    name = " ".join(str(self.signup_name).strip().split())[:16]
    if len(name) < 2:
        self.signup_error = "PLEASE ENTER AT LEAST 2 CHARACTERS"
        return
    self.player_name = name
    self.custom_driver_name = name
    self.signup_name = name
    self.driver_records.setdefault(name, 0)
    self.signup_error = ""
    self.state = "menu"
    self.name_input_active = False
    try:
        pygame.key.stop_text_input()
    except Exception:
        pass
    self.save_progress()
    self.setup_game()
    self.state = "menu"

Game.complete_signup = _signup_complete


def _signup_draw_screen(self):
    SCREEN.blit(_SIGNUP_BG, (0, 0))
    # Subtle dark overlay keeps the title readable.
    overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    overlay.fill((8, 5, 22, 75))
    SCREEN.blit(overlay, (0, 0))
    if self.state == "intro":
        draw_text(SCREEN, "LOS ANGELES", make_font(58, True), (255, 205, 225), WIDTH//2, 205, True)
        draw_text(SCREEN, "STREET RACING", make_font(54, True), (255, 90, 165), WIDTH//2, 270, True)
        draw_text(SCREEN, "SEASON 10  •  THE CITY IS YOURS", make_font(19, True), (225, 215, 240), WIDTH//2, 330, True)
        pygame.draw.rect(SCREEN, (255, 72, 150), (330, 430, 340, 62), border_radius=18)
        pygame.draw.rect(SCREEN, (255, 220, 235), (330, 430, 340, 62), 2, border_radius=18)
        draw_text(SCREEN, "TAP TO START", make_font(24, True), WHITE, WIDTH//2, 461, True)
        draw_text(SCREEN, "LOS ANGELES • NIGHT DRIVE • YOUR LEGACY", make_font(14, True), (225, 205, 230), WIDTH//2, 635, True)
        return

    draw_text(SCREEN, "CREATE YOUR DRIVER PROFILE", make_font(34, True), (255, 205, 225), WIDTH//2, 72, True)
    draw_text(SCREEN, "ONE-TIME SIGN UP  •  YOUR NAME & RECORDS STAY ON THIS DEVICE", make_font(15, True), (225, 215, 240), WIDTH//2, 112, True)
    pygame.draw.rect(SCREEN, (22, 17, 39), (185, 145, 630, 68), border_radius=14)
    pygame.draw.rect(SCREEN, (255, 105, 175), (185, 145, 630, 68), 2, border_radius=14)
    shown = self.signup_name if self.signup_name else "TYPE YOUR PLAYER NAME"
    draw_text(SCREEN, shown, make_font(28, True), (255, 225, 238) if self.signup_name else (155, 145, 175), WIDTH//2, 179, True)
    if getattr(self, "signup_error", ""):
        draw_text(SCREEN, self.signup_error, make_font(14, True), (255, 130, 155), WIDTH//2, 231, True)

    # Touch-friendly themed keyboard.
    key_h, gap = 39, 7
    y0 = 270
    for row_i, row in enumerate(_SIGNUP_KEY_ROWS):
        key_w = 55
        total = len(row)*key_w + (len(row)-1)*gap
        x0 = (WIDTH-total)//2
        for col_i, char in enumerate(row):
            rect = pygame.Rect(x0 + col_i*(key_w+gap), y0 + row_i*(key_h+gap), key_w, key_h)
            pygame.draw.rect(SCREEN, (42, 30, 60), rect, border_radius=8)
            pygame.draw.rect(SCREEN, (210, 115, 170), rect, 1, border_radius=8)
            draw_text(SCREEN, char, make_font(19, True), WHITE, rect.centerx, rect.centery, True)
    # Utility keys
    utility_y = y0 + 3*(key_h+gap)
    utility = [(pygame.Rect(250, utility_y, 100, 39), "CLEAR"),
               (pygame.Rect(365, utility_y, 270, 39), "SPACE"),
               (pygame.Rect(650, utility_y, 100, 39), "DELETE")]
    for rect, label in utility:
        pygame.draw.rect(SCREEN, (75, 35, 75), rect, border_radius=8)
        pygame.draw.rect(SCREEN, (255, 125, 185), rect, 1, border_radius=8)
        draw_text(SCREEN, label, make_font(15, True), WHITE, rect.centerx, rect.centery, True)
    start = pygame.Rect(330, 535, 340, 58)
    pygame.draw.rect(SCREEN, (255, 72, 150), start, border_radius=16)
    pygame.draw.rect(SCREEN, (255, 225, 240), start, 2, border_radius=16)
    draw_text(SCREEN, "CREATE PROFILE  •  START RACING", make_font(19, True), WHITE, start.centerx, start.centery, True)
    draw_text(SCREEN, "You will not be asked again on this device.", make_font(14), (225, 215, 240), WIDTH//2, 625, True)


def _signup_draw_wrapper(self):
    if self.state in ("intro", "signup"):
        _signup_draw_screen(self)
        return
    _SIGNUP_PREVIOUS_DRAW(self)
Game.draw = _signup_draw_wrapper


def _signup_tap_wrapper(self, x, y):
    if self.state == "intro":
        self.signup_name = getattr(self, "player_name", "")
        if self.player_name:
            self.state = "menu"
        else:
            self.state = "signup"
            self.signup_error = ""
            try:
                pygame.key.start_text_input()
            except Exception:
                pass
        return
    if self.state == "signup":
        if pygame.Rect(330, 535, 340, 58).collidepoint(x, y):
            self.complete_signup(); return
        if 270 <= y < 408:
            row_i = int((y - 270) // 46)
            if 0 <= row_i < len(_SIGNUP_KEY_ROWS):
                row = _SIGNUP_KEY_ROWS[row_i]
                key_w, gap = 55, 7
                total = len(row)*key_w + (len(row)-1)*gap
                x0 = (WIDTH-total)//2
                col_i = int((x-x0)//(key_w+gap))
                if 0 <= col_i < len(row):
                    rect = pygame.Rect(x0 + col_i*(key_w+gap), 270 + row_i*46, key_w, 39)
                    if rect.collidepoint(x, y) and len(self.signup_name) < 16:
                        self.signup_name += row[col_i]
                    return
        utility_y = 408
        if utility_y <= y <= utility_y+39:
            if 250 <= x <= 350: self.signup_name = ""
            elif 365 <= x <= 635 and len(self.signup_name) < 16: self.signup_name += " "
            elif 650 <= x <= 750: self.signup_name = self.signup_name[:-1]
            return
        return
    return _SIGNUP_PREVIOUS_TAP(self, x, y)
Game.handle_menu_tap = _signup_tap_wrapper

# Bind the permanent profile name to the driver used for all race records.
def _signup_setup_wrapper(self):
    if getattr(self, "player_name", ""):
        self.custom_driver_name = self.player_name
    _SIGNUP_PREVIOUS_SETUP(self)
Game.setup_game = _signup_setup_wrapper

# FINAL STARTUP FLOW GUARD -------------------------------------------------
# Apply this after every feature wrapper so no earlier setup layer can leave
# the game on the old main menu before the title/sign-up screens are shown.
_FINAL_PRE_SIGNUP_INIT = Game.__init__
def _final_signup_init(self, *args, **kwargs):
    _FINAL_PRE_SIGNUP_INIT(self, *args, **kwargs)
    self.signup_name = str(getattr(self, "player_name", ""))[:16]
    self.signup_error = ""
    # Every launch shows the title screen. A registered player skips sign-up
    # after tapping Start; a first-time player is sent to the registration page.
    self.state = "intro"
Game.__init__ = _final_signup_init

# Rebind the visible flow at the very end to ensure the title and registration
# screens cannot be bypassed by other menu/draw wrappers.
_FINAL_PRE_SIGNUP_DRAW = Game.draw
_FINAL_PRE_SIGNUP_TAP = Game.handle_menu_tap

def _final_signup_draw(self):
    if getattr(self, "state", "") in ("intro", "signup"):
        _signup_draw_screen(self)
        return
    _FINAL_PRE_SIGNUP_DRAW(self)
Game.draw = _final_signup_draw

def _final_signup_tap(self, x, y):
    if self.state == "intro":
        if getattr(self, "player_name", "").strip():
            self.state = "menu"
        else:
            self.signup_name = ""
            self.signup_error = ""
            self.state = "signup"
            try:
                pygame.key.start_text_input()
            except Exception:
                pass
        return
    if self.state == "signup":
        if pygame.Rect(330, 535, 340, 58).collidepoint(x, y):
            self.complete_signup()
            return
        if 270 <= y < 408:
            row_i = int((y - 270) // 46)
            if 0 <= row_i < len(_SIGNUP_KEY_ROWS):
                row = _SIGNUP_KEY_ROWS[row_i]
                key_w, gap = 55, 7
                total = len(row) * key_w + (len(row) - 1) * gap
                x0 = (WIDTH - total) // 2
                col_i = int((x - x0) // (key_w + gap))
                if 0 <= col_i < len(row):
                    rect = pygame.Rect(x0 + col_i * (key_w + gap), 270 + row_i * 46, key_w, 39)
                    if rect.collidepoint(x, y) and len(self.signup_name) < 16:
                        self.signup_name += row[col_i]
                return
        utility_y = 408
        if utility_y <= y <= utility_y + 39:
            if 250 <= x <= 350:
                self.signup_name = ""
            elif 365 <= x <= 635 and len(self.signup_name) < 16:
                self.signup_name += " "
            elif 650 <= x <= 750:
                self.signup_name = self.signup_name[:-1]
            return
        return
    return _FINAL_PRE_SIGNUP_TAP(self, x, y)
Game.handle_menu_tap = _final_signup_tap

# ============================================================
# TABRIZ ONLINE LOBBY - nickname-only player discovery + race requests
# The server implementation is embedded above; set TABRIZ_PUBLIC_SERVER_URL
# after deploying this same file with --server on a public Python host.
# ============================================================
import threading as _tabriz_threading
import queue as _tabriz_queue
import urllib.request as _tabriz_urllib_request
import urllib.parse as _tabriz_urllib_parse
import urllib.error as _tabriz_urllib_error
import uuid as _tabriz_uuid

# Set this to the public HTTPS address of the server after deploying this same file
# in --server mode. Environment variable TABRIZ_SERVER_URL overrides this constant.
TABRIZ_PUBLIC_SERVER_URL = ""

def _tabriz_server_url_for_game(game):
    return (os.environ.get("TABRIZ_SERVER_URL", TABRIZ_PUBLIC_SERVER_URL) or "").strip().rstrip("/")


class _TabrizOnlineClient:
    """Small async HTTP client; networking never blocks the Pygame render loop."""
    def __init__(self, server_url, player_id):
        self.server_url = (server_url or "").rstrip("/")
        self.player_id = player_id
        self.lock = _tabriz_threading.Lock()
        self.commands = _tabriz_queue.Queue()
        self.players = []
        self.incoming = []
        self.outgoing = []
        self.status = "SERVER NOT CONFIGURED"
        self.last_message = "Set TABRIZ_PUBLIC_SERVER_URL after hosting this same file with --server."
        self.active = False
        self.stop_event = _tabriz_threading.Event()
        self.thread = None
        self.nickname = "Racer"
        self.car_name = "Unknown car"

    def _http(self, method, path, payload=None):
        if not self.server_url:
            raise RuntimeError("Server URL is missing")
        url = self.server_url + path
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = _tabriz_urllib_request.Request(url, data=data, method=method,
            headers={"Content-Type": "application/json", "User-Agent": "LAStreetRacing/1.0"})
        with _tabriz_urllib_request.urlopen(req, timeout=4) as response:
            raw = response.read(256000)
            return json.loads(raw.decode("utf-8")) if raw else {}

    def start(self, nickname, car_name):
        self.nickname = (str(nickname).strip() or "Racer")[:16]
        self.car_name = str(car_name)[:48]
        if not self.server_url:
            with self.lock:
                self.status = "SERVER NOT CONFIGURED"
                self.last_message = "Set TABRIZ_PUBLIC_SERVER_URL to your public HTTPS server URL."
            return
        self.active = True
        if self.thread is None or not self.thread.is_alive():
            self.thread = _tabriz_threading.Thread(target=self._worker, daemon=True)
            self.thread.start()
        self.commands.put(("join", {}))

    def refresh(self):
        self.commands.put(("refresh", {}))

    def request_race(self, target_id):
        self.commands.put(("request", {"to_id": str(target_id)}))

    def respond(self, request_id, accept):
        self.commands.put(("respond", {"request_id": str(request_id), "accept": bool(accept)}))

    def leave(self):
        self.active = False
        self.commands.put(("leave", {}))

    def snapshot(self):
        with self.lock:
            return list(self.players), list(self.incoming), list(self.outgoing), self.status, self.last_message

    def _refresh_data(self):
        self._http("POST", "/join", {"player_id": self.player_id,
            "nickname": self.nickname, "car": self.car_name, "city": "tabriz"})
        players = self._http("GET", "/players?player_id=" + _tabriz_urllib_parse.quote(self.player_id))
        requests = self._http("GET", "/requests?player_id=" + _tabriz_urllib_parse.quote(self.player_id))
        outgoing = self._http("GET", "/outgoing?player_id=" + _tabriz_urllib_parse.quote(self.player_id))
        with self.lock:
            self.players = players.get("players", [])[:30]
            self.incoming = requests.get("requests", [])[:10]
            self.outgoing = outgoing.get("requests", [])[:10]
            self.status = "CONNECTED - TABRIZ"
            accepted = next((r for r in self.outgoing if r.get("status") == "accepted"), None)
            if accepted:
                self.last_message = "MATCH ACCEPTED - ROOM CODE: " + str(accepted.get("room_id", ""))
            elif not any(r.get("status") == "pending" for r in self.outgoing):
                self.last_message = "Online list refreshed."

    def _worker(self):
        next_refresh = 0.0
        while not self.stop_event.is_set():
            try:
                command, args = self.commands.get(timeout=0.25)
            except _tabriz_queue.Empty:
                command, args = None, {}
            try:
                if command == "join":
                    self._refresh_data()
                    next_refresh = __import__("time").monotonic() + 5.0
                elif command == "refresh":
                    if self.active:
                        self._refresh_data()
                        next_refresh = __import__("time").monotonic() + 5.0
                elif command == "request":
                    result = self._http("POST", "/request", {"from_id": self.player_id, "to_id": args["to_id"]})
                    with self.lock:
                        self.last_message = result.get("message", "Race request sent.")
                elif command == "respond":
                    result = self._http("POST", "/respond", {"player_id": self.player_id,
                        "request_id": args["request_id"], "accept": args["accept"]})
                    with self.lock:
                        self.last_message = result.get("message", "Response sent.")
                    if self.active:
                        self._refresh_data()
                elif command == "leave":
                    try:
                        self._http("POST", "/leave", {"player_id": self.player_id})
                    except Exception:
                        pass
                if self.active and __import__("time").monotonic() >= next_refresh:
                    self._refresh_data()
                    next_refresh = __import__("time").monotonic() + 5.0
            except Exception as exc:
                with self.lock:
                    self.status = "OFFLINE / CONNECTION ERROR"
                    self.last_message = str(exc)[:110]
                next_refresh = __import__("time").monotonic() + 5.0


def _tabriz_init_wrapper(self, *args, **kwargs):
    _TABRIZ_PREVIOUS_INIT(self, *args, **kwargs)
    try:
        id_path = self.save_path.replace("_profile_save.json", "_tabriz_id.txt")
        if os.path.exists(id_path):
            with open(id_path, "r", encoding="utf-8") as f:
                player_id = f.read().strip()
        else:
            player_id = _tabriz_uuid.uuid4().hex
            with open(id_path, "w", encoding="utf-8") as f:
                f.write(player_id)
    except Exception:
        player_id = _tabriz_uuid.uuid4().hex
    self.tabriz_online_client = _TabrizOnlineClient(_tabriz_server_url_for_game(self), player_id)
    self.tabriz_online_selected = {}


_TABRIZ_PREVIOUS_INIT = Game.__init__
Game.__init__ = _tabriz_init_wrapper


def _tabriz_current_car_name(self):
    try:
        if getattr(self, "s10_active_car_id", "").startswith("catalog:"):
            idx = int(self.s10_active_car_id.split(":", 1)[1])
            return S10_CAR_CATALOG[idx][0]
        return self.cars[self.selected_car][0]
    except Exception:
        return "Racing car"


def _tabriz_draw_screen(self):
    SCREEN.blit(_pink_ui_background(), (0, 0))
    title = pygame.Rect(38, 18, WIDTH - 76, 82)
    _pink_chrome_card(title, fill=(105, 55, 82, 230), radius=18, accent=False)
    draw_text(SCREEN, "TABRIZ ONLINE", BIG_FONT, PALE_PINK_UI, WIDTH // 2, 48, True)
    client = getattr(self, "tabriz_online_client", None)
    if client is None:
        draw_text(SCREEN, "ONLINE CLIENT NOT READY", SMALL_FONT, SILVER_UI, WIDTH // 2, 112, True)
        return
    players, incoming, outgoing, status, message = client.snapshot()
    draw_text(SCREEN, status, SMALL_FONT, (140, 245, 180) if status.startswith("CONNECTED") else (255, 205, 150), WIDTH // 2, 119, True)
    draw_text(SCREEN, "Nickname only • No real names, phone numbers or precise locations", MENU_TINY_FONT, SILVER_UI, WIDTH // 2, 145, True)

    # Player list. Each player row has its own request button.
    self.tabriz_online_selected = {}
    visible = [p for p in players if p.get("player_id") != client.player_id][:5]
    if not visible:
        _pink_chrome_card(pygame.Rect(70, 180, 860, 86), fill=(70, 47, 68, 225))
        draw_text(SCREEN, "NO OTHER PLAYERS ONLINE", SMALL_FONT, PALE_PINK_UI, WIDTH // 2, 210, True)
        draw_text(SCREEN, "When other players join this server, their nicknames appear here.", MENU_TINY_FONT, SILVER_UI, WIDTH // 2, 240, True)
    else:
        for i, player in enumerate(visible):
            y = 174 + i * 70
            row = pygame.Rect(58, y, 884, 60)
            _pink_chrome_card(row, fill=(78, 48, 73, 230), radius=12)
            nickname = str(player.get("nickname", "Racer"))[:16]
            car = str(player.get("car", "Car"))[:32]
            state = str(player.get("status", "ONLINE"))[:18]
            draw_text(SCREEN, nickname, SMALL_FONT, PALE_PINK_UI, 82, y + 20, False)
            draw_text(SCREEN, f"{car}  •  {state}", MENU_TINY_FONT, SILVER_UI, 82, y + 43, False)
            btn = pygame.Rect(755, y + 10, 168, 40)
            _pink_chrome_button(btn, "REQUEST RACE", SMALL_FONT, primary=True)
            self.tabriz_online_selected[i] = (str(player.get("player_id", "")), btn)

    # Show up to two incoming requests with accept / decline actions.
    incoming_y = 545
    if incoming:
        req = incoming[0]
        _pink_chrome_card(pygame.Rect(58, incoming_y, 884, 52), fill=(66, 55, 78, 235), radius=11)
        sender = str(req.get("from_nickname", "Player"))[:16]
        draw_text(SCREEN, f"RACE INVITATION FROM: {sender}", SMALL_FONT, PALE_PINK_UI, 78, incoming_y + 25, False)
        _pink_chrome_button(pygame.Rect(625, incoming_y + 7, 130, 38), "ACCEPT", SMALL_FONT, True)
        _pink_chrome_button(pygame.Rect(770, incoming_y + 7, 150, 38), "DECLINE", SMALL_FONT, False)
        self.tabriz_incoming_visible = req.get("request_id", "")
    else:
        self.tabriz_incoming_visible = ""
        draw_text(SCREEN, "NO PENDING INVITATIONS", MENU_TINY_FONT, SILVER_UI, WIDTH // 2, incoming_y + 22, True)

    draw_text(SCREEN, message[:105], MENU_TINY_FONT, (255, 220, 180), WIDTH // 2, 610, True)
    _pink_chrome_button(pygame.Rect(55, 638, 180, 45), "BACK", SMALL_FONT)
    _pink_chrome_button(pygame.Rect(265, 638, 190, 45), "REFRESH", SMALL_FONT, True)
    _pink_chrome_button(pygame.Rect(485, 638, 220, 45), "JOIN / REJOIN", SMALL_FONT)
    _pink_chrome_button(pygame.Rect(735, 638, 210, 45), "LEAVE ONLINE", SMALL_FONT)


def _tabriz_draw_wrapper(self):
    if getattr(self, "state", "") == "tabriz_online":
        _tabriz_draw_screen(self)
        return
    _TABRIZ_PREVIOUS_DRAW(self)


_TABRIZ_PREVIOUS_DRAW = Game.draw
Game.draw = _tabriz_draw_wrapper


def _tabriz_tap_wrapper(self, x, y):
    if getattr(self, "state", "") == "tabriz_online":
        client = getattr(self, "tabriz_online_client", None)
        if client is None:
            return
        if pygame.Rect(55, 638, 180, 45).collidepoint(x, y):
            client.leave()
            self.state = "feature_hub"
            return
        if pygame.Rect(265, 638, 190, 45).collidepoint(x, y):
            client.refresh()
            return
        if pygame.Rect(485, 638, 220, 45).collidepoint(x, y):
            nickname = getattr(self, "player_name", "") or getattr(self, "custom_driver_name", "") or getattr(getattr(self, "driver", None), "name", "Racer")
            client.start(nickname, _tabriz_current_car_name(self))
            return
        if pygame.Rect(735, 638, 210, 45).collidepoint(x, y):
            client.leave()
            return
        if 174 <= y < 524:
            row_i = int((y - 174) // 70)
            item = self.tabriz_online_selected.get(row_i)
            if item and item[1].collidepoint(x, y):
                client.request_race(item[0])
                return
        if 545 <= y <= 597 and getattr(self, "tabriz_incoming_visible", ""):
            accept = pygame.Rect(625, 552, 130, 38).collidepoint(x, y)
            decline = pygame.Rect(770, 552, 150, 38).collidepoint(x, y)
            if accept or decline:
                client.respond(self.tabriz_incoming_visible, accept)
                return
        return
    if getattr(self, "state", "") == "feature_hub":
        # The TABRIZ ONLINE card is the 8th card (index 7) in the existing hub.
        if pygame.Rect(35 + (7 % 3) * 310, 145 + (7 // 3) * 145, 290, 125).collidepoint(x, y):
            self.state = "tabriz_online"
            nickname = getattr(self, "player_name", "") or getattr(self, "custom_driver_name", "") or getattr(getattr(self, "driver", None), "name", "Racer")
            client = getattr(self, "tabriz_online_client", None)
            if client:
                client.start(nickname, _tabriz_current_car_name(self))
            return
    return _TABRIZ_PREVIOUS_TAP(self, x, y)


_TABRIZ_PREVIOUS_TAP = Game.handle_menu_tap
Game.handle_menu_tap = _tabriz_tap_wrapper


if __name__ == "__main__":
    # Normal mode starts the game. Add --server to run the embedded lobby server
    # from this exact same file on a public Python host.
    game = Game()
    game.run()
