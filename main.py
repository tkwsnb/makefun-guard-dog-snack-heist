"""World's Worst Guard Dog: The Snack Heist - wordless pure-stdlib rasterizer."""

import math
import os
import struct
import zlib

OUT_W = 1024
OUT_H = 1024
SS = 2
W = OUT_W * SS
H = OUT_H * SS

INK = (26, 20, 36)
OUT_PATH = "/output/entry.png"


def clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def lerp_c(c0, c1, t):
    return (
        int(c0[0] + (c1[0] - c0[0]) * t + 0.5),
        int(c0[1] + (c1[1] - c0[1]) * t + 0.5),
        int(c0[2] + (c1[2] - c0[2]) * t + 0.5),
    )


class Canvas:
    def __init__(self, w=W, h=H, bg=(22, 39, 69)):
        self.w = w
        self.h = h
        self.r = bytearray([bg[0]]) * (w * h)
        self.g = bytearray([bg[1]]) * (w * h)
        self.b = bytearray([bg[2]]) * (w * h)
        self._sol = {}
        self._lut = {}

    def _solid(self, v):
        b = self._sol.get(v)
        if b is None:
            b = bytes([v]) * self.w
            self._sol[v] = b
        return b

    def _alpha_lut(self, v, a):
        key = (v, a)
        t = self._lut.get(key)
        if t is None:
            ia = 255 - a
            t = bytes((bg * ia + v * a + 127) // 255 for bg in range(256))
            self._lut[key] = t
        return t

    def span(self, y, x0, x1, col, alpha=255):
        if y < 0 or y >= self.h or alpha <= 0:
            return
        if x0 < 0:
            x0 = 0
        if x1 > self.w:
            x1 = self.w
        if x1 <= x0:
            return
        o = y * self.w
        s = o + x0
        e = o + x1
        n = x1 - x0
        if alpha >= 255:
            self.r[s:e] = self._solid(col[0])[:n]
            self.g[s:e] = self._solid(col[1])[:n]
            self.b[s:e] = self._solid(col[2])[:n]
        else:
            lr = self._alpha_lut(col[0], alpha)
            lg = self._alpha_lut(col[1], alpha)
            lb = self._alpha_lut(col[2], alpha)
            self.r[s:e] = self.r[s:e].translate(lr)
            self.g[s:e] = self.g[s:e].translate(lg)
            self.b[s:e] = self.b[s:e].translate(lb)

    def rect(self, x, y, w, h, col, alpha=255, outline=None, ow=0):
        if outline is not None and ow > 0:
            self.rect(x - ow, y - ow, w + 2 * ow, h + 2 * ow, outline, alpha)
        x0 = int(round(x * SS))
        y0 = int(round(y * SS))
        x1 = int(round((x + w) * SS))
        y1 = int(round((y + h) * SS))
        for py in range(max(0, y0), min(self.h, y1)):
            self.span(py, x0, x1, col, alpha)

    def vgrad_rect(self, x, y, w, h, c0, c1, alpha=255):
        x0 = int(round(x * SS))
        y0 = int(round(y * SS))
        x1 = int(round((x + w) * SS))
        y1 = int(round((y + h) * SS))
        dy = max(1, y1 - y0 - 1)
        for py in range(max(0, y0), min(self.h, y1)):
            t = (py - y0) / dy
            self.span(py, x0, x1, lerp_c(c0, c1, t), alpha)

    def round_rect(self, x, y, w, h, r, col, alpha=255, outline=None, ow=0):
        if outline is not None and ow > 0:
            self.round_rect(
                x - ow, y - ow, w + 2 * ow, h + 2 * ow, r + ow, outline, alpha
            )
        r = min(r, w * 0.5, h * 0.5)
        fx0, fy0 = x * SS, y * SS
        fx1, fy1 = (x + w) * SS, (y + h) * SS
        fr = r * SS
        y_start = max(0, int(math.floor(fy0)))
        y_end = min(self.h, int(math.ceil(fy1)))
        for py in range(y_start, y_end):
            yc = py + 0.5
            if yc < fy0 + fr:
                dy = (fy0 + fr) - yc
                ins = fr - math.sqrt(max(0.0, fr * fr - dy * dy))
            elif yc > fy1 - fr:
                dy = yc - (fy1 - fr)
                ins = fr - math.sqrt(max(0.0, fr * fr - dy * dy))
            else:
                ins = 0.0
            sx0 = int(math.floor(fx0 + ins + 0.5))
            sx1 = int(math.ceil(fx1 - ins - 0.5))
            self.span(py, sx0, sx1, col, alpha)

    def ellipse(self, cx, cy, rx, ry, col, alpha=255, outline=None, ow=0):
        if outline is not None and ow > 0:
            self.ellipse(cx, cy, rx + ow, ry + ow, outline, alpha)
        fcx, fcy = cx * SS, cy * SS
        frx, fry = rx * SS, ry * SS
        if frx <= 0 or fry <= 0:
            return
        y0 = max(0, int(math.floor(fcy - fry)))
        y1 = min(self.h, int(math.ceil(fcy + fry)))
        inv_ry = 1.0 / fry
        for py in range(y0, y1):
            u = ((py + 0.5) - fcy) * inv_ry
            if abs(u) >= 1.0:
                continue
            dx = frx * math.sqrt(1.0 - u * u)
            self.span(py, int(round(fcx - dx)), int(round(fcx + dx)), col, alpha)

    def circle(self, cx, cy, r, col, alpha=255, outline=None, ow=0):
        self.ellipse(cx, cy, r, r, col, alpha, outline, ow)

    def poly(self, pts, col, alpha=255, outline=None, ow=0):
        n = len(pts)
        if n < 3:
            return
        sp = [(p[0] * SS, p[1] * SS) for p in pts]
        ys = [p[1] for p in sp]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(self.h, int(math.ceil(max(ys))))
        edges = []
        for i in range(n):
            x0, yy0 = sp[i]
            x1, yy1 = sp[(i + 1) % n]
            if yy0 == yy1:
                continue
            if yy0 > yy1:
                x0, yy0, x1, yy1 = x1, yy1, x0, yy0
            edges.append((yy0, yy1, x0, (x1 - x0) / (yy1 - yy0)))
        for py in range(y0, y1):
            yc = py + 0.5
            xs = [
                x0 + (yc - yy0) * inv
                for yy0, yy1, x0, inv in edges
                if yy0 <= yc < yy1
            ]
            if len(xs) < 2:
                continue
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                sx0 = int(round(xs[i]))
                sx1 = int(round(xs[i + 1]))
                if sx1 > sx0:
                    self.span(py, sx0, sx1, col, alpha)
        if outline is not None and ow > 0:
            self.polyline(pts, ow, outline, alpha, closed=True)

    def thick_line(self, x0, y0, x1, y1, w, col, alpha=255, cap=True):
        dx = x1 - x0
        dy = y1 - y0
        dist = math.hypot(dx, dy)
        r = w * 0.5
        if dist < 1e-4:
            self.circle(x0, y0, r, col, alpha)
            return
        nx = -dy / dist * r
        ny = dx / dist * r
        self.poly(
            [
                (x0 + nx, y0 + ny),
                (x1 + nx, y1 + ny),
                (x1 - nx, y1 - ny),
                (x0 - nx, y0 - ny),
            ],
            col,
            alpha,
        )
        if cap:
            self.circle(x0, y0, r, col, alpha)
            self.circle(x1, y1, r, col, alpha)

    def polyline(self, pts, w, col, alpha=255, closed=False):
        n = len(pts)
        if n < 2:
            return
        cnt = n if closed else n - 1
        r = w * 0.5
        for i in range(cnt):
            p0 = pts[i]
            p1 = pts[(i + 1) % n]
            self.thick_line(p0[0], p0[1], p1[0], p1[1], w, col, alpha, cap=False)
        for p in pts:
            self.circle(p[0], p[1], r, col, alpha)

    def rot_ellipse(self, cx, cy, rx, ry, deg, col, alpha=255, outline=None, ow=0):
        pts = ellipse_pts(cx, cy, rx, ry, deg, 48)
        self.poly(pts, col, alpha, outline, ow)

    def arc(self, cx, cy, rx, ry, a0, a1, w, col, alpha=255, steps=28):
        pts = []
        for i in range(steps + 1):
            t = i / steps
            rad = math.radians(a0 + (a1 - a0) * t)
            pts.append((cx + math.cos(rad) * rx, cy + math.sin(rad) * ry))
        self.polyline(pts, w, col, alpha, closed=False)

    def radial_glow(self, cx, cy, rx, ry, col, max_a, rings=38):
        for i in range(rings, 0, -1):
            f = i / rings
            a = max(1, int(round(max_a * (1.25 - 0.85 * f) / rings * 1.45)))
            self.ellipse(cx, cy, rx * f, ry * f, col, min(255, a))

    def light_cone(self, x_tl, x_tr, y_top, x_bl, x_br, y_bot, col, top_a):
        sy0 = max(0, int(round(y_top * SS)))
        sy1 = min(self.h, int(round(y_bot * SS)))
        span_y = max(1, sy1 - sy0)
        for py in range(sy0, sy1):
            t = (py - sy0) / span_y
            # Smooth fade out toward bottom (no hard horizontal edge!)
            a = int(round(top_a * ((1.0 - t) ** 1.65)))
            if a <= 0:
                continue
            lx = int(round((x_tl + (x_bl - x_tl) * t) * SS))
            rx = int(round((x_tr + (x_br - x_tr) * t) * SS))
            self.span(py, lx, rx, col, a)

    def _down_plane(self, plane):
        m7f = int.from_bytes(b"\x7f" * OUT_W, "little")
        out = bytearray(OUT_W * OUT_H)
        w = self.w
        for y in range(OUT_H):
            r0 = plane[(2 * y) * w : (2 * y + 1) * w]
            r1 = plane[(2 * y + 1) * w : (2 * y + 2) * w]
            ia = int.from_bytes(r0[0::2], "little")
            ib = int.from_bytes(r0[1::2], "little")
            ic = int.from_bytes(r1[0::2], "little")
            id_ = int.from_bytes(r1[1::2], "little")
            ab = (ia & ib) + (((ia ^ ib) >> 1) & m7f)
            cd = (ic & id_) + (((ic ^ id_) >> 1) & m7f)
            res = (ab | cd) - (((ab ^ cd) >> 1) & m7f)
            out[y * OUT_W : (y + 1) * OUT_W] = res.to_bytes(OUT_W, "little")
        return out

    def save_png(self, path):
        dr = self._down_plane(self.r)
        dg = self._down_plane(self.g)
        db = self._down_plane(self.b)
        stride = OUT_W * 3
        raw = bytearray((stride + 1) * OUT_H)
        row = bytearray(stride)
        for y in range(OUT_H):
            s = y * OUT_W
            e = s + OUT_W
            row[0::3] = dr[s:e]
            row[1::3] = dg[s:e]
            row[2::3] = db[s:e]
            o = y * (stride + 1)
            raw[o] = 0
            raw[o + 1 : o + 1 + stride] = row

        def chunk(tag, data):
            crc = zlib.crc32(tag + data) & 0xFFFFFFFF
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

        ihdr = struct.pack(">IIBBBBB", OUT_W, OUT_H, 8, 2, 0, 0, 0)
        idat = zlib.compress(bytes(raw), 9)
        png = (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", idat)
            + chunk(b"IEND", b"")
        )
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(path, "wb") as f:
            f.write(png)


def rot_pts(pts, cx, cy, deg):
    rad = math.radians(deg)
    ca, sa = math.cos(rad), math.sin(rad)
    return [
        (cx + (x - cx) * ca - (y - cy) * sa, cy + (x - cx) * sa + (y - cy) * ca)
        for x, y in pts
    ]


def ellipse_pts(cx, cy, rx, ry, deg=0.0, steps=44):
    pts = []
    for i in range(steps):
        a = 2.0 * math.pi * i / steps
        pts.append((cx + math.cos(a) * rx, cy + math.sin(a) * ry))
    return rot_pts(pts, cx, cy, deg) if deg else pts


def bezier(p0, p1, p2, p3=None, steps=22):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        u = 1.0 - t
        if p3 is None:
            x = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0]
            y = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]
        else:
            x = (
                u * u * u * p0[0]
                + 3 * u * u * t * p1[0]
                + 3 * u * t * t * p2[0]
                + t * t * t * p3[0]
            )
            y = (
                u * u * u * p0[1]
                + 3 * u * u * t * p1[1]
                + 3 * u * t * t * p2[1]
                + t * t * t * p3[1]
            )
        pts.append((x, y))
    return pts


def star_pts(cx, cy, r_out, r_in, n=5, deg=-90.0):
    pts = []
    for i in range(n * 2):
        r = r_out if i % 2 == 0 else r_in
        a = math.radians(deg + i * 180.0 / n)
        pts.append((cx + math.cos(a) * r, cy + math.sin(a) * r))
    return pts


def draw_background(cv):
    # Deep night kitchen wall with subtle vertical depth
    cv.vgrad_rect(0, 0, 1024, 780, (16, 30, 56), (28, 49, 86))
    # Subtle warm ambient glow on wall behind counter from lamp
    cv.radial_glow(740, 340, 460, 390, (255, 198, 92), 54, rings=44)

    # Subtle kitchen backsplash tile grid on right wall above counter
    cv.rect(445, 340, 579, 175, (32, 56, 94), alpha=150)
    for ty in range(340, 515, 28):
        cv.rect(445, ty, 579, 2, (20, 36, 66), alpha=130)
    for idx, ty in enumerate(range(340, 515, 28)):
        off = 24 if idx % 2 else 0
        for tx in range(445 + off, 1024, 48):
            cv.rect(tx, ty, 2, 28, (20, 36, 66), alpha=130)
    cv.rect(445, 336, 579, 8, (46, 74, 118), outline=INK, ow=3)

    # Subtle framed wall shelf / utensils silhouette upper-center-right
    cv.round_rect(845, 155, 165, 18, 5, (52, 78, 116), outline=INK, ow=3)
    cv.round_rect(875, 92, 42, 62, 10, (70, 102, 146), outline=INK, ow=3)
    cv.round_rect(928, 108, 34, 46, 8, (88, 116, 154), outline=INK, ow=3)
    cv.circle(896, 86, 8, (70, 102, 146), outline=INK, ow=3)

    # Baseboard trim along left wall
    cv.rect(0, 748, 460, 28, (35, 58, 96), outline=INK, ow=4)


def draw_window(cv):
    wx, wy, ww, wh = 44, 52, 212, 232
    # Outer wood/slate frame
    cv.round_rect(wx - 14, wy - 14, ww + 28, wh + 28, 12, (62, 86, 124), outline=INK, ow=5)
    # Night sky inside window
    cv.vgrad_rect(wx, wy, ww, wh, (10, 18, 42), (22, 42, 84))
    # Subtle soft cloud wisps
    cv.ellipse(wx + 148, wy + 188, 52, 16, (44, 72, 122), alpha=120)
    cv.ellipse(wx + 62, wy + 206, 48, 14, (44, 72, 122), alpha=110)

    # Crescent moon with warm glow halo
    mx, my = wx + 76, wy + 74
    cv.radial_glow(mx, my, 54, 54, (255, 244, 178), 75, rings=12)
    cv.circle(mx, my, 32, (255, 240, 162), outline=INK, ow=3)
    # Cut out crescent with sky color
    cv.circle(mx + 14, my - 9, 27, (14, 25, 55))

    # Twinkling 4-point stars + tiny dots
    for sx, sy, sr in [(198, 92, 11), (220, 148, 8), (156, 140, 7), (96, 178, 9)]:
        cv.poly(star_pts(sx, sy, sr, sr * 0.32, n=4, deg=0), (255, 247, 198))
    for sx, sy, sr in [(170, 76, 3), (232, 114, 2.5), (72, 134, 3), (186, 212, 3)]:
        cv.circle(sx, sy, sr, (235, 242, 255))

    # Window mullions (cross bars)
    cv.rect(wx + ww // 2 - 6, wy, 12, wh, (62, 86, 124), outline=INK, ow=4)
    cv.rect(wx, wy + wh // 2 - 6, ww, 12, (62, 86, 124), outline=INK, ow=4)
    # Inner frame outline
    cv.polyline(
        [(wx, wy), (wx + ww, wy), (wx + ww, wy + wh), (wx, wy + wh)],
        5,
        INK,
        closed=True,
    )
    # Cute curtains on top/sides
    c_col = (186, 74, 72)
    c_shd = (146, 52, 54)
    left_c = [(wx - 14, wy - 12), (wx + 44, wy - 12)] + bezier(
        (wx + 44, wy - 12), (wx + 24, wy + 72), (wx - 14, wy + 135), steps=14
    )
    right_c = [(wx + ww + 14, wy - 12), (wx + ww - 44, wy - 12)] + bezier(
        (wx + ww - 44, wy - 12),
        (wx + ww - 24, wy + 72),
        (wx + ww + 14, wy + 135),
        steps=14,
    )
    cv.poly(left_c, c_col, outline=INK, ow=4)
    cv.poly(right_c, c_col, outline=INK, ow=4)
    cv.thick_line(wx - 22, wy - 16, wx + ww + 22, wy - 16, 8, (112, 74, 48))
    cv.polyline([(wx - 22, wy - 16), (wx + ww + 22, wy - 16)], 3, INK)
    cv.circle(wx - 24, wy - 16, 7, (224, 174, 72), outline=INK, ow=3)
    cv.circle(wx + ww + 24, wy - 16, 7, (224, 174, 72), outline=INK, ow=3)
    # Window sill
    cv.round_rect(wx - 22, wy + wh + 6, ww + 44, 22, 6, (86, 114, 152), outline=INK, ow=5)
    # Soft fading diagonal moonlight shaft
    cv.light_cone(wx + 4, wx + ww - 4, wy + wh + 26, wx + 65, wx + ww + 215, 860, (186, 218, 255), 24)


def draw_floor(cv):
    fy = 772
    cv.rect(0, fy, 1024, 1024 - fy, (36, 54, 82))
    # Perspective checkered tiles
    vx, vy = 512.0, 445.0
    rows = [772, 804, 842, 888, 944, 1012, 1050]
    cols = 12
    for r in range(len(rows) - 1):
        y0, y1 = rows[r], rows[r + 1]
        s0 = (y0 - vy) / (772 - vy)
        s1 = (y1 - vy) / (772 - vy)
        for c in range(-3, cols + 3):
            u0 = (c - cols / 2) * 86.0
            u1 = (c + 1 - cols / 2) * 86.0
            p0 = (vx + u0 * s0, y0)
            p1 = (vx + u1 * s0, y0)
            p2 = (vx + u1 * s1, y1)
            p3 = (vx + u0 * s1, y1)
            is_light = (r + c) % 2 == 0
            # Subtle warmth toward right side under lamp
            warm = clamp((p0[0] + p2[0]) / 2048.0, 0.0, 1.0)
            if is_light:
                col = lerp_c((196, 184, 162), (228, 206, 168), warm)
            else:
                col = lerp_c((35, 53, 82), (48, 66, 94), warm)
            cv.poly([p0, p1, p2, p3], col, outline=(26, 36, 56), ow=2.5)
    # Wall-floor horizon line
    cv.thick_line(0, fy, 1024, fy, 5, INK)


def draw_counter(cv):
    # Cast shadow on floor beneath counter
    cv.poly([(415, 818), (1024, 818), (1024, 868), (385, 868)], (16, 22, 38), alpha=95)
    # Counter main cabinet body
    cx = 438
    cv.rect(cx, 576, 1024 - cx, 244, (44, 82, 112), outline=INK, ow=5)
    # Side bevel on left edge of counter
    cv.rect(cx, 576, 26, 244, (32, 62, 88), outline=INK, ow=4)
    # Toe-kick recessed base
    cv.rect(cx + 12, 796, 1024 - cx - 12, 26, (24, 44, 66), outline=INK, ow=4)

    # Top drawers (2 drawers)
    for dx, dw in [(482, 246), (748, 258)]:
        cv.round_rect(dx, 594, dw, 52, 6, (56, 102, 136), outline=INK, ow=4)
        cv.round_rect(dx + 8, 600, dw - 16, 14, 4, (74, 126, 162), alpha=130)
        # Brass pull handle
        mx = dx + dw * 0.5
        cv.round_rect(mx - 22, 615, 44, 11, 5, (236, 184, 72), outline=INK, ow=3.5)

    # Lower cabinet doors (2 doors)
    for dx, dw in [(482, 246), (748, 258)]:
        cv.round_rect(dx, 660, dw, 126, 7, (54, 98, 132), outline=INK, ow=4)
        cv.round_rect(dx + 16, 676, dw - 32, 94, 5, (44, 82, 112), outline=INK, ow=3)
        cv.circle(dx + 28 if dx > 600 else dx + dw - 28, 720, 8, (236, 184, 72), outline=INK, ow=3.5)

    # Countertop surface (warm butcher-block wood in 3/4 view)
    top_pts = [(420, 560), (456, 496), (1024, 496), (1024, 560)]
    cv.poly(top_pts, (218, 148, 82), outline=INK, ow=5)
    # Wood plank highlight lines
    cv.thick_line(450, 514, 1024, 514, 2.5, (186, 118, 58), alpha=150)
    cv.thick_line(436, 536, 1024, 536, 2.5, (186, 118, 58), alpha=150)
    # Front wooden lip of counter
    cv.round_rect(418, 554, 612, 28, 6, (176, 104, 48), outline=INK, ow=5)
    cv.rect(424, 558, 600, 7, (238, 178, 114), alpha=130)


def draw_paw_print(cv, cx, cy, scale, deg, col=(56, 46, 52), alpha=155):
    pts = [(0, 4), (-9, -10), (0, -14), (9, -10)]
    r_main = (9.5 * scale, 7.5 * scale)
    cv.rot_ellipse(cx, cy, r_main[0], r_main[1], deg, col, alpha)
    for tx, ty in [(-10, -10), (-3.5, -14), (3.5, -14), (10, -10)]:
        rx, ry = rot_pts([(tx * scale, ty * scale)], 0, 0, deg)[0]
        cv.rot_ellipse(cx + rx, cy + ry, 3.3 * scale, 4.4 * scale, deg, col, alpha)


def draw_floor_gags(cv):
    # Paw prints trail positioned clearly on checkered tiles (big dog + tiny raccoon)
    for px, py, sc, dg in [
        (76, 816, 1.35, 34),
        (178, 862, 1.4, 24),
        (338, 962, 1.45, 14),
        (456, 916, 1.0, 48),
        (536, 976, 1.0, 34),
        (572, 916, 0.96, 56),
        (658, 862, 0.94, 30),
        (648, 966, 0.98, 42),
    ]:
        draw_paw_print(cv, px, py, sc, dg, col=(48, 36, 44), alpha=185)

    # Overturned dog food bowl (lower-left, NO TEXT - cute bone silhouette only!)
    bx, by = 118, 916
    cv.ellipse(bx + 6, by + 26, 78, 22, (16, 22, 38), alpha=90)
    # Spilled kibble nuggets around bowl
    for kx, ky, kr in [
        (42, 935, 6), (56, 952, 5.5), (82, 962, 6), (168, 954, 6),
        (196, 944, 5.5), (218, 926, 5), (186, 916, 5.5), (232, 950, 5),
        (142, 966, 5.5), (108, 972, 5),
    ]:
        cv.rot_ellipse(kx, ky, kr * 1.25, kr * 0.85, (kx * 13) % 180, (124, 72, 36), outline=INK, ow=2.5)
    # Upside-down bowl trapezoid + rounded rim
    bowl_pts = [(bx - 64, by + 14), (bx - 46, by - 36), (bx + 46, by - 36), (bx + 64, by + 14)]
    cv.poly(bowl_pts, (214, 66, 62), outline=INK, ow=5)
    # Darker shading on right side of bowl
    cv.poly([(bx + 12, by - 34), (bx + 44, by - 34), (bx + 60, by + 12), (bx + 22, by + 12)], (166, 42, 42), alpha=160)
    # Highlight stripe on left
    cv.poly([(bx - 42, by - 30), (bx - 28, by - 30), (bx - 40, by + 8), (bx - 54, by + 8)], (248, 128, 114), alpha=150)
    # Top (originally bottom) rim and bottom lip
    cv.ellipse(bx, by - 36, 46, 11, (176, 46, 44), outline=INK, ow=4.5)
    cv.ellipse(bx, by + 14, 65, 16, (230, 82, 74), outline=INK, ow=5)
    # Tiny bone icon on side of bowl (wordless!)
    cv.thick_line(bx - 13, by - 10, bx + 13, by - 10, 7, (252, 242, 214))
    for ex, ey in [(-14, -13), (-14, -7), (14, -13), (14, -7)]:
        cv.circle(bx + ex, by + ey, 4.5, (252, 242, 214))


def draw_toppled_chair(cv):
    # Toppled wooden kitchen chair fallen on its right side (lower right)
    # Ground shadow
    cv.rot_ellipse(845, 922, 138, 38, -8, (16, 22, 38), alpha=95)
    w_main = (186, 114, 54)
    w_dark = (142, 80, 34)
    w_lite = (224, 152, 86)

    def wood_bar(p0, p1, th, col=w_main):
        cv.thick_line(p0[0], p0[1], p1[0], p1[1], th + 8, INK)
        cv.thick_line(p0[0], p0[1], p1[0], p1[1], th, col)

    # Back-side legs (extending leftward into the air/floor)
    wood_bar((824, 838), (712, 808), 11, w_dark)
    wood_bar((822, 916), (702, 932), 12, w_dark)
    # Cross rung between back legs
    wood_bar((748, 820), (740, 924), 8, w_dark)

    # Backrest frame extending rightwards along floor
    wood_bar((862, 816), (986, 780), 13, w_dark)
    wood_bar((862, 922), (998, 902), 14, w_main)
    # Backrest spindles (3 rungs)
    for t in (0.34, 0.58, 0.82):
        ax = 862 + (986 - 862) * t
        ay = 816 + (780 - 816) * t
        bx = 862 + (998 - 862) * t
        by = 922 + (902 - 922) * t
        wood_bar((ax, ay), (bx, by), 7, w_lite)
    # Top crest rail of backrest
    wood_bar((984, 774), (998, 906), 16, w_main)

    # Seat slab tilted upright on its edge
    seat = [(814, 796), (866, 788), (874, 936), (820, 944)]
    cv.poly(seat, w_main, outline=INK, ow=5)
    cv.poly([(820, 802), (836, 800), (842, 934), (826, 936)], w_lite, alpha=170)

    # Front-side legs sticking up/left
    wood_bar((822, 818), (696, 764), 13, w_main)
    wood_bar((826, 930), (686, 962), 14, w_main)
    wood_bar((742, 784), (736, 948), 9, w_lite)


def draw_cookie(cv, cx, cy, r, deg=0.0, ow=5.0):
    cv.rot_ellipse(cx, cy, r, r * 0.92, deg, (218, 150, 70), outline=INK, ow=ow)
    cv.rot_ellipse(cx - r * 0.14, cy - r * 0.14, r * 0.66, r * 0.57, deg, (244, 186, 104), alpha=165)
    chips = [
        (-0.42, -0.25, 0.20), (0.32, -0.35, 0.18), (-0.05, 0.05, 0.21),
        (-0.38, 0.35, 0.17), (0.42, 0.24, 0.19), (0.08, 0.45, 0.16),
    ]
    for dx, dy, cr in chips:
        rx, ry = rot_pts([(dx * r, dy * r)], 0, 0, deg)[0]
        cv.circle(cx + rx, cy + ry, max(2.5, cr * r), (64, 34, 22))


def draw_cookie_jar(cv):
    jx, jy = 486, 464
    # Counter shadow under jar
    cv.ellipse(jx + 4, jy + 56, 52, 14, (108, 62, 28), alpha=115)
    # Glass jar back wall
    cv.round_rect(jx - 46, jy - 52, 92, 108, 26, (206, 232, 248), alpha=140, outline=INK, ow=6.5)
    # Cookies visible inside and brimming up to open mouth
    for cx, cy, cr, dg in [
        (jx - 17, jy + 32, 20, 10), (jx + 17, jy + 30, 20, -15),
        (jx - 1, jy + 12, 21, 22), (jx - 20, jy - 6, 19, -8),
        (jx + 19, jy - 8, 19, 14), (jx - 2, jy - 26, 20, -20),
        (jx + 15, jy - 44, 18, 18), (jx - 16, jy - 42, 18, -12),
    ]:
        draw_cookie(cv, cx, cy, cr, dg, ow=4.2)
    # Glass jar front sheen + glossy reflections
    cv.round_rect(jx - 46, jy - 52, 92, 108, 26, (224, 244, 255), alpha=66, outline=INK, ow=6.5)
    cv.arc(jx - 25, jy + 2, 11, 34, 130, 235, 6.5, (255, 255, 255), alpha=195)
    cv.arc(jx + 26, jy + 10, 9, 26, -40, 40, 4.5, (255, 255, 255), alpha=135)
    # Open glass jar rim at top
    cv.ellipse(jx, jy - 52, 41, 11, (224, 245, 255), alpha=215, outline=INK, ow=5.5)
    cv.ellipse(jx, jy - 52, 33, 7, (124, 88, 56), alpha=165)


def draw_cookie_jar_lid(cv):
    # Lifted & tilted knobbed jar lid (held high by dog's far paw!)
    lx, ly, deg = 486, 338, -22
    cv.rot_ellipse(lx, ly + 8, 44, 12, deg, (190, 222, 242), outline=INK, ow=5.5)
    cv.rot_ellipse(lx - 2, ly + 2, 40, 11, deg, (228, 246, 255), outline=INK, ow=5)
    kx, ky = rot_pts([(lx, ly - 13)], lx, ly, deg)[0]
    cv.circle(kx, ky, 13, (214, 238, 252), outline=INK, ow=5)
    cv.circle(kx - 3.5, ky - 3.5, 4.5, (255, 255, 255), alpha=220)


def draw_cake_and_dome(cv):
    cx, cy = 838, 496
    # Shadow on counter
    cv.ellipse(cx + 4, cy + 28, 68, 16, (108, 62, 28), alpha=110)
    # Cake pedestal stand (ceramic white/cream)
    cv.ellipse(cx, cy + 22, 42, 11, (230, 224, 212), outline=INK, ow=4)
    cv.poly([(cx - 14, cy + 18), (cx - 10, cy + 2), (cx + 10, cy + 2), (cx + 14, cy + 18)], (238, 232, 220), outline=INK, ow=4)
    cv.ellipse(cx, cy, 68, 18, (248, 244, 234), outline=INK, ow=4.5)
    cv.ellipse(cx, cy - 3, 56, 12, (224, 218, 206), alpha=150)

    # Frosted layer cake (chocolate sponge + creamy berry-pink frosting & drips)
    cv.ellipse(cx, cy - 8, 48, 14, (132, 74, 48), outline=INK, ow=5.5)
    cv.rect(cx - 48, cy - 62, 96, 54, (138, 78, 50), outline=INK, ow=5.5)
    # Middle cream filling stripe
    cv.rect(cx - 46, cy - 36, 92, 11, (255, 240, 198))
    # Top frosting cap + scalloped drips
    cv.ellipse(cx, cy - 62, 50, 16, (255, 138, 166), outline=INK, ow=5.5)
    for dx, dh in [(-36, 20), (-18, 28), (0, 22), (18, 30), (36, 19)]:
        cv.round_rect(cx + dx - 9, cy - 60, 18, dh, 9, (255, 138, 166), outline=INK, ow=4.5)
    # Cover upper outline seam of drips smoothly
    cv.ellipse(cx, cy - 62, 48, 14, (255, 166, 188))
    cv.ellipse(cx - 12, cy - 66, 22, 6, (255, 218, 228), alpha=180)
    # Whipped cream swirl + bright red cherry on top
    cv.ellipse(cx, cy - 72, 16, 8, (255, 248, 234), outline=INK, ow=4.5)
    cv.circle(cx, cy - 85, 12, (234, 38, 48), outline=INK, ow=4.5)
    cv.circle(cx - 3.5, cy - 88, 3.8, (255, 198, 202))
    cv.arc(cx + 8, cy - 97, 10, 10, 160, 270, 4.2, (72, 124, 52))

    # Translucent glass cloche dome - LIFTED & ASKEW (~25 deg tilted right!)
    dx, dy, deg = 860, 428, 25
    dome_pts = []
    for i in range(25):
        a = math.radians(180 + i * 180 / 24)
        dome_pts.append((dx + math.cos(a) * 66, dy + math.sin(a) * 74))
    dome_pts.append((dx + 66, dy + 16))
    dome_pts.append((dx - 66, dy + 16))
    dome_r = rot_pts(dome_pts, dx, dy, deg)
    cv.poly(dome_r, (214, 242, 255), alpha=82, outline=INK, ow=5.8)
    # Bottom rim ellipse of askew glass dome
    rim_c = rot_pts([(dx, dy + 16)], dx, dy, deg)[0]
    cv.rot_ellipse(rim_c[0], rim_c[1], 66, 15, deg, (220, 244, 255), alpha=115, outline=INK, ow=5.8)
    # Glass knob at apex of dome
    knob_c = rot_pts([(dx, dy - 82)], dx, dy, deg)[0]
    cv.circle(knob_c[0], knob_c[1], 11.5, (218, 244, 255), alpha=195, outline=INK, ow=5)
    cv.circle(knob_c[0] - 3, knob_c[1] - 3, 3.5, (255, 255, 255))
    # Glossy curved white shine on glass dome
    shine = rot_pts(bezier((dx - 44, dy + 4), (dx - 46, dy - 46), (dx - 12, dy - 60)), dx, dy, deg)
    cv.polyline(shine, 6.5, (255, 255, 255), alpha=195)


def draw_loot_sack(cv):
    # Bulging tan cloth loot sack right beside raccoon on counter, overflowing with snacks!
    sx, sy = 724, 500
    cv.ellipse(sx + 2, sy + 34, 42, 11, (108, 62, 28), alpha=110)
    # Cookies & a cheese bit sticking out of open sack mouth
    draw_cookie(cv, sx - 14, sy - 42, 17, -18, ow=4.2)
    draw_cookie(cv, sx + 14, sy - 46, 18, 16, ow=4.2)
    cv.poly([(sx - 4, sy - 64), (sx + 22, sy - 46), (sx - 8, sy - 34)], (255, 212, 58), outline=INK, ow=4.5)
    # Plump bulging sack belly
    sack_pts = (
        bezier((sx - 24, sy - 26), (sx - 50, sy + 8), (sx - 34, sy + 34), steps=14)
        + bezier((sx - 34, sy + 34), (sx, sy + 44), (sx + 34, sy + 34), steps=12)
        + bezier((sx + 34, sy + 34), (sx + 50, sy + 8), (sx + 24, sy - 26), steps=14)
    )
    cv.poly(sack_pts, (216, 186, 136), outline=INK, ow=6)
    cv.ellipse(sx + 14, sy + 12, 18, 22, (182, 148, 100), alpha=135)
    cv.arc(sx - 16, sy + 8, 16, 20, 130, 220, 4, (242, 220, 178), alpha=165)
    # Open ruffled collar & rope drawstring
    cv.poly(
        [(sx - 28, sy - 38), (sx + 28, sy - 38), (sx + 22, sy - 20), (sx - 22, sy - 20)],
        (228, 198, 148),
        outline=INK,
        ow=4.5,
    )
    cv.round_rect(sx - 25, sy - 25, 50, 10, 5, (168, 92, 44), outline=INK, ow=3.5)
    cv.polyline(bezier((sx + 20, sy - 18), (sx + 32, sy - 6), (sx + 26, sy + 8)), 4.5, (168, 92, 44))


def draw_snacks(cv):
    # 1. Crinkled spilled foil snack bag (wordless! zigzag crimp + wavy spilled chips)
    bx, by, dg = 788, 546, -9
    cv.ellipse(bx + 2, by + 20, 56, 12, (108, 62, 28), alpha=105)
    # Puffy pillow-shaped bag silhouette with crimped right seal
    bag_raw = [
        (bx - 38, by - 20), (bx - 8, by - 28), (bx + 24, by - 25),
        (bx + 44, by - 27), (bx + 49, by - 18), (bx + 43, by - 9),
        (bx + 49, by), (bx + 43, by + 9), (bx + 49, by + 18),
        (bx + 44, by + 27), (bx + 24, by + 25), (bx - 8, by + 28),
        (bx - 38, by + 20),
    ]
    cv.poly(rot_pts(bag_raw, bx, by, dg), (232, 68, 52), outline=INK, ow=5.5)
    # Wordless decorative yellow band + graphic dots (zero text!)
    band = rot_pts([(bx - 28, by - 9), (bx + 36, by - 10), (bx + 36, by + 9), (bx - 28, by + 10)], bx, by, dg)
    cv.poly(band, (254, 206, 56), outline=INK, ow=3)
    for dx in (-12, 4, 20):
        px, py = rot_pts([(bx + dx, by)], bx, by, dg)[0]
        cv.circle(px, py, 4.5, (232, 68, 52))
    # Glossy foil sheen along top curve
    cv.polyline(rot_pts([(bx - 24, by - 19), (bx + 26, by - 19)], bx, by, dg), 4, (255, 162, 138), alpha=170)
    # Open dark ruffled mouth on left of bag
    cv.rot_ellipse(bx - 37, by + 5, 9, 20, dg, (68, 28, 32), outline=INK, ow=4)
    # Wavy crunchy golden chips spilling out onto counter & tumbling off edge!
    for cx, cy, ang in [
        (736, 554, 18), (716, 564, -32), (754, 568, 52), (696, 556, 12),
        (724, 544, 38), (674, 566, -24), (744, 598, 26), (722, 636, -42),
        (756, 658, 15),
    ]:
        cv.rot_ellipse(cx, cy, 11.5, 6.5, ang, (250, 198, 58), outline=INK, ow=2.8)
        cv.rot_ellipse(cx - 1, cy - 1, 6, 2.5, ang, (255, 232, 138), alpha=180)


def draw_cheese_and_sausages(cv):
    # 2. Classic yellow Swiss cheese wedge (front-right of counter)
    qx, qy = 898, 536
    cv.ellipse(qx + 4, qy + 24, 48, 12, (108, 62, 28), alpha=110)
    # Top face of wedge
    top_f = [(qx - 46, qy - 6), (qx + 32, qy - 28), (qx + 48, qy - 2)]
    cv.poly(top_f, (255, 226, 84), outline=INK, ow=5.5)
    # Front triangular/rectangular face of wedge
    front_f = [(qx - 46, qy - 6), (qx + 48, qy - 2), (qx + 48, qy + 24), (qx - 46, qy + 20)]
    cv.poly(front_f, (244, 186, 42), outline=INK, ow=5.5)
    # Classic Swiss cheese holes
    for hx, hy, hr in [(qx - 18, qy + 8, 7.5), (qx + 10, qy + 12, 9), (qx + 32, qy + 5, 6)]:
        cv.circle(hx, hy, hr, (206, 134, 24), outline=INK, ow=2.5)
    cv.ellipse(qx + 10, qy - 12, 9, 4.5, (226, 166, 36), outline=INK, ow=2.2)

    # 3. Glossy cartoon sausage links draping playfully over right front edge of counter!
    links = [
        (952, 524, 24, 11, 18),
        (984, 554, 24, 11, 68),
        (986, 598, 25, 11.5, 96),
        (974, 642, 24, 11, 112),
        (956, 682, 22, 10.5, 126),
    ]
    # Connecting twine twists between links
    for i in range(len(links) - 1):
        cv.thick_line(links[i][0], links[i][1], links[i + 1][0], links[i + 1][1], 5, INK)
    for sx, sy, rx, ry, dg in links:
        cv.rot_ellipse(sx, sy, rx, ry, dg, (204, 68, 52), outline=INK, ow=5.5)
        # Glossy curved highlight on each sausage
        hx, hy = rot_pts([(sx - 4, sy - 3)], sx, sy, dg)[0]
        cv.rot_ellipse(hx, hy, rx * 0.55, ry * 0.3, dg, (242, 140, 118), alpha=185)
    # Cute knotted string end on bottom link
    cv.circle(944, 700, 4.5, (236, 214, 164), outline=INK, ow=2.5)


def draw_dog_back(cv):
    g_main = (244, 180, 56)
    g_dark = (204, 132, 32)
    g_lite = (255, 218, 114)
    cream = (255, 242, 198)

    # Floor shadow under standing dog
    cv.ellipse(298, 882, 132, 28, (16, 22, 38), alpha=95)

    # Wagging fluffy golden tail curving joyfully up-left
    tail_top = bezier((214, 704), (134, 692), (90, 610), steps=18)
    tail_bot = bezier((90, 610), (124, 598), (222, 666), steps=18)
    cv.poly(tail_top + tail_bot[1:], g_main, outline=INK, ow=7.5)
    cv.rot_ellipse(140, 644, 24, 9, 44, g_lite, alpha=170)
    # Bold cartoon tail-wagging motion arcs!
    for r_off, a0, a1, w in [
        (4, 196, 254, 6.5),
        (26, 204, 248, 5.2),
        (-16, 126, 168, 5.8),
    ]:
        cv.arc(178, 664, 98 + r_off, 86 + r_off, a0, a1, w, (255, 246, 202), alpha=225)

    # Far hind leg (right side, slightly back)
    cv.rot_ellipse(362, 770, 42, 72, -10, g_dark, outline=INK, ow=7.5)
    cv.rot_ellipse(386, 858, 44, 24, 6, g_dark, outline=INK, ow=7.5)
    cv.thick_line(402, 854, 408, 876, 4.5, INK)

    # Big plump golden torso + sturdy golden neck rising cleanly into head
    body_pts = (
        bezier((256, 356), (222, 425), (176, 535), (194, 688), steps=18)
        + bezier((194, 688), (234, 782), (344, 796), (408, 738), steps=16)
        + bezier((408, 738), (434, 642), (424, 495), (380, 356), steps=18)
    )
    cv.poly(body_pts, g_main, outline=INK, ow=8)
    # Back caramel shading
    shd_pts = bezier((254, 384), (218, 448), (186, 548), (202, 684), steps=16) + [
        (266, 756), (278, 718), (242, 610), (254, 444)
    ]
    cv.poly(shd_pts, g_dark, alpha=150)
    # Fluffy cream belly & chest patch
    cv.rot_ellipse(358, 598, 58, 134, -7, cream)
    cv.rot_ellipse(348, 568, 36, 94, -7, (255, 248, 224), alpha=150)

    # Near hind leg blended organically into haunch + big planted paw
    cv.rot_ellipse(258, 766, 48, 74, 14, g_main, outline=INK, ow=8)
    cv.rot_ellipse(244, 710, 42, 34, 12, g_main)
    cv.arc(270, 742, 36, 46, -55, 35, 6.5, INK)
    cv.rot_ellipse(276, 866, 52, 26, 4, g_main, outline=INK, ow=8)
    cv.rot_ellipse(294, 866, 22, 14, 4, g_lite, alpha=165)
    cv.thick_line(302, 856, 308, 882, 4.8, INK)
    cv.thick_line(284, 860, 288, 886, 4.8, INK)


def draw_dog_lid_arm(cv):
    # Dog's far (left) front arm reaching up to hold the cookie jar lid wide open!
    g_dark = (220, 152, 42)
    g_main = (244, 180, 56)
    arm_pts = (
        bezier((374, 434), (428, 408), (466, 370), steps=12)
        + bezier((466, 370), (482, 352), (460, 336), steps=10)
        + bezier((460, 336), (420, 372), (366, 394), steps=12)
    )
    cv.poly(arm_pts, g_dark, outline=INK, ow=7)
    draw_cookie_jar_lid(cv)
    # Paw fingers curled clearly over the lid's knob & rim
    cv.rot_ellipse(478, 332, 28, 19, -24, g_main, outline=INK, ow=6.5)
    cv.thick_line(486, 322, 496, 336, 4.2, INK)
    cv.thick_line(474, 328, 484, 342, 4.2, INK)
    cv.arc(492, 330, 70, 46, 212, 278, 5, (255, 244, 188), alpha=215)


def draw_dog_boost_arm_and_collar(cv):
    g_main = (244, 180, 56)
    g_lite = (255, 218, 114)
    # Near (right) front arm sweeping forward & up to BOOST the raccoon right onto the counter!
    top_edge = bezier((288, 494), (366, 530), (474, 526), (564, 506), steps=18)
    bot_edge = bezier((582, 544), (478, 568), (354, 562), (258, 518), steps=18)
    cv.poly(top_edge + bot_edge, g_main)
    cv.polyline(bezier((296, 508), (410, 538), (558, 522)), 10, g_lite, alpha=155)
    cv.polyline(top_edge, 7.5, INK)
    cv.polyline(bot_edge, 7.5, INK)
    cv.polyline(bezier((260, 492), (252, 505), (258, 518)), 6, INK)

    # Big chunky upturned golden boosting palm cradling BOTH raccoon feet!
    cv.rot_ellipse(592, 522, 48, 21, -7, g_main, outline=INK, ow=7.5)
    cv.rot_ellipse(598, 517, 24, 10, -7, g_lite, alpha=175)
    # Helpful upward-curled fingers + boost lift motion arcs!
    cv.thick_line(616, 508, 632, 518, 4.5, INK)
    cv.thick_line(612, 522, 628, 528, 4.5, INK)
    cv.arc(592, 540, 56, 26, 20, 72, 4.8, (255, 246, 202), alpha=220)
    cv.arc(592, 540, 56, 26, 112, 162, 4.8, (255, 246, 202), alpha=220)

    # Thick crimson GUARD-DOG collar hugging neck snugly
    c_top = bezier((240, 374), (322, 418), (402, 384), steps=16)
    c_bot = bezier((406, 420), (322, 456), (236, 412), steps=16)
    cv.poly(c_top + c_bot, (220, 44, 52), outline=INK, ow=7.5)
    cv.polyline(bezier((252, 388), (322, 428), (394, 396)), 6.5, (252, 110, 108), alpha=165)
    for sx, sy in [(268, 408), (306, 428), (382, 408)]:
        cv.circle(sx, sy, 6.5, (252, 212, 72), outline=INK, ow=3.8)
    # Gold ring + BIG SHINY 5-POINTED GUARD STAR BADGE (unobstructed & bold!)
    cv.circle(346, 434, 9.5, (252, 212, 72), outline=INK, ow=4.2)
    bx, by = 348, 474
    cv.poly(star_pts(bx, by, 40, 18, n=5, deg=-82), (255, 214, 52), outline=INK, ow=6.8)
    cv.poly(star_pts(bx, by, 24, 10.5, n=5, deg=-82), (255, 244, 152), alpha=210)
    cv.circle(bx - 6, by - 7, 5.2, (255, 255, 236))


def draw_dog_head(cv):
    g_main = (244, 180, 56)
    g_dark = (196, 122, 28)
    g_lite = (255, 220, 118)
    cream = (255, 242, 198)
    dy = 12

    # Far (right) floppy ear behind head (bigger & bolder)
    ear_r = (
        bezier((372, 214 + dy), (434, 194 + dy), (458, 266 + dy), (434, 332 + dy), steps=16)
        + bezier((434, 332 + dy), (406, 352 + dy), (376, 310 + dy), (366, 250 + dy), steps=14)
    )
    cv.poly(ear_r, g_dark, outline=INK, ow=7.5)

    # Bigger expressive golden head & fluffy cheeks
    cv.rot_ellipse(308, 282 + dy, 98, 92, -6, g_main, outline=INK, ow=8)
    # Top head tuft (bold cartoon hair swoop)
    tuft = [
        (276, 198 + dy), (290, 166 + dy), (310, 188 + dy),
        (330, 164 + dy), (344, 194 + dy), (308, 206 + dy),
    ]
    cv.poly(tuft, g_main, outline=INK, ow=7)
    cv.ellipse(310, 214 + dy, 54, 24, g_main)
    cv.rot_ellipse(294, 238 + dy, 58, 38, -12, g_lite, alpha=155)

    # Big warm cream muzzle & jowls
    cv.rot_ellipse(358, 324 + dy, 66, 48, 6, cream, outline=INK, ow=7.5)
    cv.ellipse(310, 314 + dy, 48, 36, g_main)
    cv.rot_ellipse(354, 320 + dy, 56, 36, 6, cream)

    # HUGE goofy open proud grin + big floppy pink lolling tongue!
    mouth_top = bezier((304, 338 + dy), (356, 356 + dy), (412, 336 + dy), steps=14)
    mouth_bot = bezier((412, 336 + dy), (400, 396 + dy), (334, 394 + dy), (304, 338 + dy), steps=16)
    cv.poly(mouth_top + mouth_bot[1:], (94, 26, 42), outline=INK, ow=6.8)
    # Cute white cartoon fang peeking at top of grin
    cv.poly([(324, 345 + dy), (339, 348 + dy), (331, 365 + dy)], (255, 255, 252), outline=INK, ow=3.8)
    # BIG juicy happy pink tongue hanging blissfully over collar
    t_pts = (
        bezier((346, 356 + dy), (348, 412 + dy), (378, 430 + dy), (404, 408 + dy), steps=16)
        + bezier((404, 408 + dy), (418, 386 + dy), (406, 352 + dy), (376, 348 + dy), steps=14)
    )
    cv.poly(t_pts, (248, 108, 140), outline=INK, ow=6.8)
    cv.polyline(bezier((376, 358 + dy), (382, 386 + dy), (378, 410 + dy)), 4.8, (192, 64, 96))
    cv.ellipse(388, 380 + dy, 9, 15, (255, 174, 192), alpha=165)

    # Upper smile curve & cute upper muzzle puffs
    cv.rot_ellipse(336, 332 + dy, 30, 18, -6, cream)
    cv.rot_ellipse(388, 328 + dy, 26, 17, 12, cream)
    cv.polyline(bezier((300, 334 + dy), (342, 356 + dy), (374, 334 + dy)), 7, INK)
    cv.polyline(bezier((374, 334 + dy), (394, 348 + dy), (416, 332 + dy)), 7, INK)
    for fx, fy in [(324, 330 + dy), (338, 336 + dy), (396, 324 + dy)]:
        cv.circle(fx, fy, 3.3, (182, 118, 48))


def draw_dog_face_details(cv):
    g_dark = (196, 122, 28)
    g_main = (244, 180, 56)
    dy = 12

    # Big glossy black dog nose
    cv.rot_ellipse(390, 300 + dy, 27, 20, 10, (30, 24, 38), outline=INK, ow=6)
    cv.rot_ellipse(382, 293 + dy, 9.5, 6, -18, (248, 250, 255), alpha=220)
    cv.circle(396, 294 + dy, 3.2, (220, 228, 245), alpha=185)

    # Rosy cheerful cheek blushes
    cv.ellipse(274, 316 + dy, 21, 13, (246, 124, 112), alpha=135)
    cv.ellipse(400, 308 + dy, 14, 9, (246, 124, 112), alpha=110)

    # BIG dopey proud cartoon eyes looking warmly at the viewer!
    for ex, ey, px, py in [(306, 266 + dy, 311, 268 + dy), (366, 260 + dy, 363, 262 + dy)]:
        cv.ellipse(ex, ey, 25, 28, (255, 255, 255), outline=INK, ow=6.5)
        cv.ellipse(px, py, 12.5, 15, (28, 20, 34))
        cv.circle(px - 5, py - 6, 5.5, (255, 255, 255))
        cv.circle(px + 5, py + 5, 2.8, (255, 255, 255))
    cv.ellipse(306, 296 + dy, 28, 12, g_main)
    cv.ellipse(366, 290 + dy, 25, 11, (255, 242, 198))
    cv.arc(306, 294 + dy, 27, 13, 204, 336, 6.5, INK)
    cv.arc(366, 288 + dy, 25, 12, 204, 336, 6.5, INK)

    # Bold expressive happy arched eyebrows
    cv.polyline(bezier((278, 232 + dy), (302, 212 + dy), (328, 224 + dy)), 8.5, (156, 88, 20))
    cv.polyline(bezier((344, 220 + dy), (368, 208 + dy), (392, 222 + dy)), 8.5, (156, 88, 20))

    # Near (left) big floppy golden-caramel ear!
    ear_l = (
        bezier((244, 224 + dy), (176, 234 + dy), (154, 326 + dy), (190, 376 + dy), steps=18)
        + bezier((190, 376 + dy), (232, 392 + dy), (254, 322 + dy), (254, 256 + dy), steps=16)
    )
    cv.poly(ear_l, g_dark, outline=INK, ow=8)
    cv.rot_ellipse(198, 304 + dy, 21, 48, 16, (224, 152, 46), alpha=155)


def draw_raccoon_body(cv):
    rc_grey = (146, 158, 178)
    rc_dark = (44, 50, 64)
    rc_lite = (218, 226, 238)

    # Big bushy ringed/striped raccoon tail curling dramatically up-right!
    tail_spine = bezier((642, 468), (748, 446), (780, 356), (724, 290), steps=24)
    left_side, right_side = [], []
    n = len(tail_spine)
    for i, (px, py) in enumerate(tail_spine):
        t = i / (n - 1)
        nx_p = tail_spine[min(n - 1, i + 1)][0] - tail_spine[max(0, i - 1)][0]
        ny_p = tail_spine[min(n - 1, i + 1)][1] - tail_spine[max(0, i - 1)][1]
        ln = max(1e-4, math.hypot(nx_p, ny_p))
        nx, ny = -ny_p / ln, nx_p / ln
        rad = 18 + 18 * math.sin(t * math.pi * 0.85)
        left_side.append((px + nx * rad, py + ny * rad))
        right_side.append((px - nx * rad, py - ny * rad))
    tail_poly = left_side + list(reversed(right_side))
    cv.poly(tail_poly, rc_grey, outline=INK, ow=7)
    for idx in (4, 10, 16, 22):
        i0 = max(0, idx - 2)
        i1 = min(n - 1, idx + 1)
        band = left_side[i0 : i1 + 1] + list(reversed(right_side[i0 : i1 + 1]))
        cv.poly(band, rc_dark)
    cv.polyline(tail_poly, 7.2, INK, closed=True)

    # Cute dark raccoon hind feet perched RIGHT ON TOP of the dog's boosting paw!
    cv.rot_ellipse(568, 506, 21, 12, -10, rc_dark, outline=INK, ow=5.5)
    cv.rot_ellipse(626, 508, 22, 12, 8, rc_dark, outline=INK, ow=5.5)

    # Bigger plump furry raccoon body boosted right above the counter!
    cv.rot_ellipse(602, 448, 55, 62, -3, rc_grey, outline=INK, ow=7.5)
    cv.rot_ellipse(602, 454, 37, 46, -3, rc_lite, alpha=185)


def draw_raccoon_head_and_cookie(cv):
    rc_grey = (146, 158, 178)
    rc_dark = (36, 40, 52)
    rc_white = (246, 249, 255)

    hx, hy = 602, 346
    # Bigger pointy raccoon ears (white rim + dark inside)
    for sx in (-1, 1):
        ear = [(hx + sx * 26, hy - 38), (hx + sx * 56, hy - 78), (hx + sx * 60, hy - 18)]
        cv.poly(ear, rc_white, outline=INK, ow=6.5)
        inner = [(hx + sx * 33, hy - 36), (hx + sx * 50, hy - 62), (hx + sx * 53, hy - 24)]
        cv.poly(inner, rc_dark)

    # Bigger wide tufted raccoon head silhouette
    head_pts = [
        (hx - 62, hy + 2), (hx - 74, hy + 18), (hx - 55, hy + 28),
        (hx - 28, hy + 48), (hx, hy + 52), (hx + 28, hy + 48),
        (hx + 55, hy + 28), (hx + 74, hy + 18), (hx + 62, hy + 2),
        (hx + 54, hy - 30), (hx + 26, hy - 50), (hx, hy - 52),
        (hx - 26, hy - 50), (hx - 54, hy - 30),
    ]
    cv.poly(head_pts, rc_grey, outline=INK, ow=7.5)
    # Crisp white cheek fluff & snout
    cv.rot_ellipse(hx - 42, hy + 18, 24, 15, 18, rc_white)
    cv.rot_ellipse(hx + 42, hy + 18, 24, 15, -18, rc_white)
    cv.ellipse(hx, hy + 22, 30, 23, rc_white)

    # Bold high-contrast dark charcoal BANDIT MASK across eyes!
    cv.rot_ellipse(hx - 27, hy - 2, 30, 20, -14, rc_dark)
    cv.rot_ellipse(hx + 27, hy - 2, 30, 20, 14, rc_dark)
    cv.rect(hx - 16, hy - 12, 32, 18, rc_dark)
    cv.arc(hx - 26, hy - 17, 21, 9, 200, 330, 5.2, rc_white)
    cv.arc(hx + 26, hy - 17, 21, 9, 210, 340, 5.2, rc_white)

    # Bright gleeful eyes glancing smugly right at the viewer!
    for ex in (hx - 23, hx + 23):
        cv.ellipse(ex, hy - 2, 13.5, 14.5, (255, 255, 255), outline=INK, ow=4.2)
        cv.circle(ex - 2, hy - 1, 7, (22, 18, 30))
        cv.circle(ex - 5, hy - 4.5, 3, (255, 255, 255))
        cv.poly([(ex - 15, hy - 16), (ex + 15, hy - 16), (ex + 15, hy - 8), (ex - 15, hy - 10)], rc_dark)

    # Cute black button nose + smug pleased grin
    cv.ellipse(hx, hy + 17, 10.5, 7.5, (24, 20, 32), outline=INK, ow=3.5)
    cv.circle(hx - 3, hy + 15, 2.8, (240, 245, 255))
    cv.polyline(bezier((hx - 17, hy + 29), (hx, hy + 40), (hx + 19, hy + 27)), 5, INK)
    cv.circle(hx + 20, hy + 26, 2.5, INK)

    # MASSIVE CHOCOLATE-CHIP COOKIE hugged right in front of belly!
    draw_cookie(cv, 602, 452, 49, -14, ow=6.2)
    # Both chunky dark raccoon arms & paws wrapping enthusiastically around the huge cookie!
    cv.rot_ellipse(550, 448, 23, 14.5, 26, rc_dark, outline=INK, ow=6)
    cv.rot_ellipse(654, 446, 23, 14.5, -26, rc_dark, outline=INK, ow=6)
    for dx in (-1, 1):
        px = 602 + dx * 40
        cv.circle(px, 452, 10.5, rc_dark, outline=INK, ow=5)
        cv.thick_line(px - dx * 2, 446, px - dx * 2, 458, 3, (110, 118, 136))


def draw_lamp_and_glow(cv):
    lx, ly = 736, 152
    # Silky smooth fading warm golden spotlight cones (zero hard cutoff!)
    cv.light_cone(lx - 72, lx + 72, ly + 14, 290, 1080, 860, (255, 214, 112), 34)
    cv.light_cone(lx - 48, lx + 48, ly + 14, 410, 995, 760, (255, 234, 156), 28)
    # Soft warm radial glow right under bulb
    cv.radial_glow(lx, ly + 22, 185, 138, (255, 224, 128), 58, rings=40)

    # Ceiling mount & pendant cord
    cv.round_rect(lx - 26, -6, 52, 22, 8, (46, 56, 76), outline=INK, ow=4.5)
    cv.rect(lx - 4, 14, 8, ly - 88, (34, 40, 56), outline=INK, ow=3.5)
    # Brass socket cap
    cv.round_rect(lx - 22, ly - 76, 44, 24, 8, (226, 170, 62), outline=INK, ow=5)
    # Glowing light bulb peeking beneath dome
    cv.circle(lx, ly + 16, 26, (255, 248, 198), outline=INK, ow=4.5)
    cv.circle(lx - 6, ly + 12, 9, (255, 255, 240))
    # Retro terracotta-red enamel pendant lampshade dome
    shade = []
    for i in range(25):
        a = math.radians(180 + i * 180 / 24)
        shade.append((lx + math.cos(a) * 84, ly + 10 + math.sin(a) * 68))
    shade.append((lx + 84, ly + 14))
    shade.append((lx - 84, ly + 14))
    cv.poly(shade, (218, 84, 56), outline=INK, ow=6.5)
    cv.ellipse(lx, ly + 14, 84, 12, (255, 222, 132), alpha=165, outline=INK, ow=5)
    cv.arc(lx - 30, ly - 24, 34, 24, 195, 260, 7, (252, 158, 126), alpha=185)

    # Crisp cartoon twinkle sparkles near gold guard star & snacks
    for sx, sy, sr in [(394, 464, 12), (306, 456, 9), (534, 326, 10), (838, 374, 11)]:
        cv.poly(star_pts(sx, sy, sr, sr * 0.28, n=4, deg=0), (255, 250, 212))


def render():
    cv = Canvas()
    draw_background(cv)
    draw_window(cv)
    draw_floor(cv)
    draw_counter(cv)
    draw_floor_gags(cv)
    draw_toppled_chair(cv)
    draw_dog_back(cv)
    draw_cookie_jar(cv)
    draw_dog_lid_arm(cv)
    draw_cake_and_dome(cv)
    draw_dog_boost_arm_and_collar(cv)
    draw_raccoon_body(cv)
    draw_loot_sack(cv)
    draw_raccoon_head_and_cookie(cv)
    draw_dog_head(cv)
    draw_dog_face_details(cv)
    draw_snacks(cv)
    draw_cheese_and_sausages(cv)
    draw_lamp_and_glow(cv)
    return cv


def main():
    cv = render()
    cv.save_png(OUT_PATH)


if __name__ == "__main__":
    main()
