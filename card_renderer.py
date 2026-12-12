"""High-DPI resolution-independent vector card & casino-table renderer (PyQt5).

Renders every card at native physical pixel density (devicePixelRatio aware):
  * Custom cubic-Bezier suit glyphs (Spades, Hearts, Diamonds, Clubs)
  * Authentic casino pip layouts + ornate Ace of Spades medallion
  * High-resolution (460x740) transparent royal court portraits framed in antique gold
  * Intricate vector ornamental filigree card backs (never blurry at any zoom)
  * Rich woven-felt casino table backgrounds across 4 luxury themes
"""
import math
import os

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import (
    QBrush,
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)

from card import Card, SUITS, SUIT_NAMES

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSET_DIR = os.path.join(BASE_DIR, "assets")
COURT_DIR = os.path.join(ASSET_DIR, "court")
CARDS_DIR = os.path.join(ASSET_DIR, "cards")

RANK_WORDS = {1: "Ace", 11: "Jack", 12: "Queen", 13: "King"}
COURT_RANK_FILES = {11: "jack", 12: "queen", 13: "king"}

# Classic card proportions (matches 64:92 = 0.6956 aspect ratio)
CARD_ASPECT = 64.0 / 92.0

CARD_RED = QColor("#C81E25")
CARD_BLACK = QColor("#181A1F")
GOLD_LIGHT = QColor("#F0CF7B")
GOLD_MID = QColor("#C99E3D")
GOLD_DARK = QColor("#8F6B20")

# Authentic playing-card pip coordinates: (x_norm in [-1, 1], y_norm in [-1, 1], inverted)
PIP_LAYOUTS = {
    2:  [(0, -0.78, False), (0, 0.78, True)],
    3:  [(0, -0.78, False), (0, 0.0, False), (0, 0.78, True)],
    4:  [(-0.56, -0.78, False), (0.56, -0.78, False),
         (-0.56,  0.78, True),  (0.56,  0.78, True)],
    5:  [(-0.56, -0.78, False), (0.56, -0.78, False),
         (0.0, 0.0, False),
         (-0.56,  0.78, True),  (0.56,  0.78, True)],
    6:  [(-0.56, -0.78, False), (0.56, -0.78, False),
         (-0.56,  0.0,  False), (0.56,  0.0,  False),
         (-0.56,  0.78, True),  (0.56,  0.78, True)],
    7:  [(-0.56, -0.78, False), (0.56, -0.78, False),
         (0.0,   -0.39, False),
         (-0.56,  0.0,  False), (0.56,  0.0,  False),
         (-0.56,  0.78, True),  (0.56,  0.78, True)],
    8:  [(-0.56, -0.78, False), (0.56, -0.78, False),
         (0.0,   -0.39, False),
         (-0.56,  0.0,  False), (0.56,  0.0,  False),
         (0.0,    0.39, True),
         (-0.56,  0.78, True),  (0.56,  0.78, True)],
    9:  [(-0.56, -0.80, False), (0.56, -0.80, False),
         (-0.56, -0.27, False), (0.56, -0.27, False),
         (0.0,    0.0,  False),
         (-0.56,  0.27, True),  (0.56,  0.27, True),
         (-0.56,  0.80, True),  (0.56,  0.80, True)],
    10: [(-0.56, -0.80, False), (0.56, -0.80, False),
         (0.0,   -0.53, False),
         (-0.56, -0.27, False), (0.56, -0.27, False),
         (-0.56,  0.27, True),  (0.56,  0.27, True),
         (0.0,    0.53, True),
         (-0.56,  0.80, True),  (0.56,  0.80, True)],
}

THEMES = [
    {
        "id": "emerald",
        "name": "Royal Emerald",
        "felt_center": "#13753B",
        "felt_mid": "#0B5329",
        "felt_edge": "#042613",
        "slot_fill": QColor(2, 22, 10, 78),
        "slot_border": QColor(225, 245, 228, 92),
        "guide_fill": QColor(2, 20, 9, 34),
        "label_color": QColor(214, 238, 218, 185),
        "mark_color": QColor(218, 242, 222, 120),
        "hud_bg": "rgba(5, 28, 15, 205)",
        "hud_border": "rgba(232, 200, 114, 72)",
        "accent": "#E8C872",
        "back_style": "crimson",
    },
    {
        "id": "sapphire",
        "name": "Midnight Sapphire",
        "felt_center": "#18467A",
        "felt_mid": "#0E2D54",
        "felt_edge": "#051428",
        "slot_fill": QColor(4, 15, 34, 88),
        "slot_border": QColor(200, 224, 250, 90),
        "guide_fill": QColor(4, 15, 34, 38),
        "label_color": QColor(204, 225, 248, 185),
        "mark_color": QColor(204, 225, 248, 115),
        "hud_bg": "rgba(6, 18, 38, 210)",
        "hud_border": "rgba(232, 200, 114, 72)",
        "accent": "#E8C872",
        "back_style": "sapphire",
    },
    {
        "id": "burgundy",
        "name": "Burgundy Royale",
        "felt_center": "#7D1E2E",
        "felt_mid": "#54111D",
        "felt_edge": "#26060C",
        "slot_fill": QColor(28, 4, 9, 86),
        "slot_border": QColor(248, 218, 218, 86),
        "guide_fill": QColor(28, 4, 9, 36),
        "label_color": QColor(246, 220, 218, 185),
        "mark_color": QColor(246, 220, 218, 115),
        "hud_bg": "rgba(34, 6, 12, 210)",
        "hud_border": "rgba(238, 206, 122, 82)",
        "accent": "#EECD7A",
        "back_style": "obsidian",
    },
    {
        "id": "obsidian",
        "name": "Obsidian Lounge",
        "felt_center": "#2F353E",
        "felt_mid": "#1E232A",
        "felt_edge": "#0E1014",
        "slot_fill": QColor(8, 10, 14, 100),
        "slot_border": QColor(232, 200, 114, 88),
        "guide_fill": QColor(8, 10, 14, 42),
        "label_color": QColor(232, 216, 176, 185),
        "mark_color": QColor(232, 200, 114, 115),
        "hud_bg": "rgba(14, 16, 20, 215)",
        "hud_border": "rgba(232, 200, 114, 84)",
        "accent": "#E8C872",
        "back_style": "crimson",
    },
]

BACK_PALETTES = {
    "crimson": {
        "center": QColor("#C61D28"),
        "edge": QColor("#7B0C16"),
        "pattern": QColor(248, 226, 176, 70),
        "frame": QColor("#F5DFB0"),
        "gold": QColor("#E4B854"),
        "dark": QColor("#58070F"),
    },
    "sapphire": {
        "center": QColor("#184C8C"),
        "edge": QColor("#0A2145"),
        "pattern": QColor(225, 212, 172, 68),
        "frame": QColor("#EEDAA8"),
        "gold": QColor("#DFB85A"),
        "dark": QColor("#061329"),
    },
    "obsidian": {
        "center": QColor("#2C3038"),
        "edge": QColor("#111317"),
        "pattern": QColor(228, 192, 108, 66),
        "frame": QColor("#E8C872"),
        "gold": QColor("#D8AE48"),
        "dark": QColor("#07080A"),
    },
}


# ------------------------------------------------------------------ Vector suits
def make_suit_path(suit, cx, cy, size):
    """Build a crisp, symmetric cubic-Bezier QPainterPath for a playing-card suit."""
    s = size * 0.5
    p = QPainterPath()

    if suit == "♥":
        p.moveTo(cx, cy + s * 0.96)
        p.cubicTo(cx - s * 0.28, cy + s * 0.62,
                  cx - s * 0.98, cy + s * 0.16,
                  cx - s * 0.98, cy - s * 0.34)
        p.cubicTo(cx - s * 0.98, cy - s * 0.86,
                  cx - s * 0.42, cy - s * 1.02,
                  cx, cy - s * 0.46)
        p.cubicTo(cx + s * 0.42, cy - s * 1.02,
                  cx + s * 0.98, cy - s * 0.86,
                  cx + s * 0.98, cy - s * 0.34)
        p.cubicTo(cx + s * 0.98, cy + s * 0.16,
                  cx + s * 0.28, cy + s * 0.62,
                  cx, cy + s * 0.96)
        p.closeSubpath()

    elif suit == "♦":
        # Subtle concave French casino diamond
        p.moveTo(cx, cy - s * 1.02)
        p.quadTo(cx + s * 0.34, cy - s * 0.36, cx + s * 0.84, cy)
        p.quadTo(cx + s * 0.34, cy + s * 0.36, cx, cy + s * 1.02)
        p.quadTo(cx - s * 0.34, cy + s * 0.36, cx - s * 0.84, cy)
        p.quadTo(cx - s * 0.34, cy - s * 0.36, cx, cy - s * 1.02)
        p.closeSubpath()

    elif suit == "♠":
        # Blade (inverted spade leaf)
        p.moveTo(cx, cy - s * 1.00)
        p.cubicTo(cx + s * 0.24, cy - s * 0.64,
                  cx + s * 0.94, cy - s * 0.12,
                  cx + s * 0.94, cy + s * 0.28)
        p.cubicTo(cx + s * 0.94, cy + s * 0.72,
                  cx + s * 0.44, cy + s * 0.76,
                  cx + s * 0.14, cy + s * 0.44)
        # Flared pedestal stem
        p.cubicTo(cx + s * 0.14, cy + s * 0.72,
                  cx + s * 0.26, cy + s * 0.88,
                  cx + s * 0.40, cy + s * 0.96)
        p.lineTo(cx - s * 0.40, cy + s * 0.96)
        p.cubicTo(cx - s * 0.26, cy + s * 0.88,
                  cx - s * 0.14, cy + s * 0.72,
                  cx - s * 0.14, cy + s * 0.44)
        p.cubicTo(cx - s * 0.44, cy + s * 0.76,
                  cx - s * 0.94, cy + s * 0.72,
                  cx - s * 0.94, cy + s * 0.28)
        p.cubicTo(cx - s * 0.94, cy - s * 0.12,
                  cx - s * 0.24, cy - s * 0.64,
                  cx, cy - s * 1.00)
        p.closeSubpath()

    else:  # "♣"
        p.setFillRule(Qt.WindingFill)
        r_top = s * 0.44
        r_side = s * 0.43
        p.addEllipse(QPointF(cx, cy - s * 0.46), r_top, r_top)
        p.addEllipse(QPointF(cx - s * 0.48, cy + s * 0.12), r_side, r_side)
        p.addEllipse(QPointF(cx + s * 0.48, cy + s * 0.12), r_side, r_side)
        # Center bridge + flared pedestal stem
        stem = QPainterPath()
        stem.moveTo(cx - s * 0.20, cy - s * 0.10)
        stem.lineTo(cx + s * 0.20, cy - s * 0.10)
        stem.cubicTo(cx + s * 0.14, cy + s * 0.56,
                     cx + s * 0.28, cy + s * 0.84,
                     cx + s * 0.40, cy + s * 0.96)
        stem.lineTo(cx - s * 0.40, cy + s * 0.96)
        stem.cubicTo(cx - s * 0.28, cy + s * 0.84,
                     cx - s * 0.14, cy + s * 0.56,
                     cx - s * 0.20, cy - s * 0.10)
        stem.closeSubpath()
        p.addPath(stem)

    return p


def draw_suit(painter, suit, cx, cy, size, color, inverted=False):
    painter.save()
    if inverted:
        painter.translate(cx, cy)
        painter.rotate(180)
        painter.translate(-cx, -cy)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QBrush(color))
    painter.drawPath(make_suit_path(suit, cx, cy, size))
    painter.restore()


# ------------------------------------------------------------------ CardRenderer
class CardRenderer:
    """Renders and caches crisp HiDPI card faces, card backs, and felt tables."""

    def __init__(self):
        self._cache = {}
        self._court_images = {}
        self._felt_cache = {}
        self._load_court_art()

    def _load_court_art(self):
        for suit in SUITS:
            sname = SUIT_NAMES[suit].lower()
            for rank, rword in COURT_RANK_FILES.items():
                path = os.path.join(COURT_DIR, f"{rword}_{sname}.png")
                if os.path.exists(path):
                    img = QImage(path)
                    if not img.isNull():
                        self._court_images[(suit, rank)] = img

    def clear_size_cache(self):
        self._cache.clear()
        self._felt_cache.clear()

    def card_pixmap(self, card, w, h, dpr=1.0, back_style="crimson"):
        """Return a razor-sharp HiDPI QPixmap for `card` at logical size (w, h)."""
        if not card.face_up:
            return self.back_pixmap(w, h, dpr=dpr, back_style=back_style)
        key = ("face", card.suit, card.rank, w, h, round(dpr, 2))
        pm = self._cache.get(key)
        if pm is not None:
            return pm
        pm = self._render_face(card, w, h, dpr)
        self._cache[key] = pm
        return pm

    def back_pixmap(self, w, h, dpr=1.0, back_style="crimson"):
        key = ("back", back_style, w, h, round(dpr, 2))
        pm = self._cache.get(key)
        if pm is not None:
            return pm
        pm = self._render_back(w, h, dpr, back_style)
        self._cache[key] = pm
        return pm

    def felt_pixmap(self, w, h, theme, dpr=1.0):
        key = (theme["id"], w, h, round(dpr, 2))
        pm = self._felt_cache.get(key)
        if pm is not None:
            return pm
        pw = max(1, int(round(w * dpr)))
        ph = max(1, int(round(h * dpr)))
        pm = QPixmap(pw, ph)
        pm.setDevicePixelRatio(dpr)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)

        # Rich radial casino felt spotlight
        grad = QRadialGradient(w * 0.50, h * 0.36, max(w, h) * 0.78)
        grad.setColorAt(0.0, QColor(theme["felt_center"]))
        grad.setColorAt(0.58, QColor(theme["felt_mid"]))
        grad.setColorAt(1.0, QColor(theme["felt_edge"]))
        p.fillRect(0, 0, w, h, grad)

        # Subtle diagonal woven felt sheen lines
        p.setPen(QPen(QColor(255, 255, 255, 7), 1))
        step = 6
        for x in range(-h, w + h, step):
            p.drawLine(x, 0, x + h, h)
        p.setPen(QPen(QColor(0, 0, 0, 9), 1))
        for x in range(-h, w + h, step):
            p.drawLine(x + 2, h, x + h + 2, 0)

        # Subtle warm golden decorative inner table rail
        margin = 10
        rail_rect = QRectF(margin, margin, max(1, w - 2 * margin), max(1, h - 2 * margin))
        p.setPen(QPen(QColor(235, 206, 128, 34), 1.2))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(rail_rect, 18, 18)

        p.end()
        self._felt_cache.clear()
        self._felt_cache[key] = pm
        return pm

    # ------------------------------------------------------------ Face card
    def _render_face(self, card, w, h, dpr):
        pw = max(1, int(round(w * dpr)))
        ph = max(1, int(round(h * dpr)))
        pm = QPixmap(pw, ph)
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)

        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)

        radius = max(4.0, w * 0.085)
        card_rect = QRectF(0.6, 0.6, w - 1.2, h - 1.2)

        # Warm luxury linen-ivory card stock with delicate lighting gradient
        stock_grad = QLinearGradient(0, 0, w * 0.3, h)
        stock_grad.setColorAt(0.0, QColor("#FFFFFF"))
        stock_grad.setColorAt(0.45, QColor("#FCFBF6"))
        stock_grad.setColorAt(1.0, QColor("#F2EFE4"))

        card_clip = QPainterPath()
        card_clip.addRoundedRect(card_rect, radius, radius)
        p.setClipPath(card_clip)
        p.fillPath(card_clip, stock_grad)

        color = CARD_RED if card.color == "red" else CARD_BLACK

        # Corner indices (top-left & 180-deg bottom-right)
        self._draw_corner_index(p, card, w, h, color, inverted=False)
        self._draw_corner_index(p, card, w, h, color, inverted=True)

        # Center artwork by rank
        if card.rank == 1:
            self._draw_ace_center(p, card, w, h, color)
        elif card.rank <= 10:
            self._draw_pips(p, card, w, h, color)
        else:
            self._draw_court(p, card, w, h, color)

        # Crisp hairline edge + subtle inner specular rim
        p.setClipping(False)
        p.setPen(QPen(QColor(255, 255, 255, 190), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(card_rect.adjusted(0.8, 0.8, -0.8, -0.8),
                          max(2.0, radius - 0.8), max(2.0, radius - 0.8))
        p.setPen(QPen(QColor("#C6BFB0"), 1.0))
        p.drawRoundedRect(card_rect, radius, radius)

        p.end()
        return pm

    def _draw_corner_index(self, p, card, w, h, color, inverted=False):
        p.save()
        if inverted:
            p.translate(w, h)
            p.rotate(180)

        col_x = w * 0.112
        rank_y = h * 0.098
        pip_y = h * 0.194

        font = QFont("Georgia")
        font.setBold(True)
        pt = max(8.0, w * (0.158 if card.rank != 10 else 0.142))
        font.setPixelSize(int(round(pt)))
        p.setFont(font)
        p.setPen(color)

        box = QRectF(col_x - w * 0.12, rank_y - pt * 0.72, w * 0.24, pt * 1.40)
        if card.rank == 10:
            # Tight condensed "10" for classic playing-card look
            p.save()
            p.translate(col_x, rank_y)
            p.scale(0.80, 1.0)
            p.drawText(QRectF(-w * 0.15, -pt * 0.72, w * 0.30, pt * 1.40),
                       Qt.AlignCenter, "10")
            p.restore()
        else:
            p.drawText(box, Qt.AlignCenter, card.label)

        draw_suit(p, card.suit, col_x, pip_y, w * 0.116, color)
        p.restore()

    def _draw_ace_center(self, p, card, w, h, color):
        cx, cy = w * 0.5, h * 0.5
        if card.suit == "♠":
            # Signature ornate royal Ace of Spades medallion
            rad = w * 0.275
            p.save()
            # Outer delicate gold ring
            p.setPen(QPen(GOLD_MID, max(1.0, w * 0.012)))
            p.setBrush(QColor(246, 240, 224, 130))
            p.drawEllipse(QPointF(cx, cy), rad, rad * 1.08)

            # Inner dashed filigree ring
            inner_pen = QPen(GOLD_DARK, max(0.8, w * 0.007), Qt.DotLine)
            p.setPen(inner_pen)
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), rad * 0.84, rad * 0.92)

            # 12 tiny antique-gold rays around the medallion
            p.setPen(QPen(GOLD_MID, max(0.8, w * 0.008)))
            for k in range(12):
                ang = k * math.pi / 6.0
                x1 = cx + math.cos(ang) * rad * 0.86
                y1 = cy + math.sin(ang) * rad * 0.94
                x2 = cx + math.cos(ang) * rad * 0.99
                y2 = cy + math.sin(ang) * rad * 1.07
                p.drawLine(QPointF(x1, y1), QPointF(x2, y2))

            # Crisp central spade
            draw_suit(p, "♠", cx, cy, w * 0.34, CARD_BLACK)
            # Small gold diamond jewel in the heart of the spade
            draw_suit(p, "♦", cx, cy - w * 0.01, w * 0.075, GOLD_LIGHT)
            p.restore()
        else:
            draw_suit(p, card.suit, cx, cy, w * 0.36, color)

    def _draw_pips(self, p, card, w, h, color):
        cx, cy = w * 0.5, h * 0.5
        rx = w * 0.238
        ry = h * 0.348
        pip_size = w * (0.192 if card.rank <= 6 else 0.174)
        for nx, ny, inv in PIP_LAYOUTS[card.rank]:
            draw_suit(p, card.suit, cx + nx * rx, cy + ny * ry, pip_size, color, inverted=inv)

    def _draw_court(self, p, card, w, h, color):
        # Inner court frame leaving generous room for corner indices
        fx = w * 0.215
        fy = h * 0.105
        fw = w - 2.0 * fx
        fh = h - 2.0 * fy
        frame = QRectF(fx, fy, fw, fh)

        # Soft warm cream backdrop inside the court frame
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FBF8EE"))
        p.drawRoundedRect(frame, w * 0.02, w * 0.02)

        # High-resolution royal court portrait (always downscaled -> zero blur!)
        img = self._court_images.get((card.suit, card.rank))
        if img is not None:
            pad_x = fw * 0.03
            pad_y = fh * 0.025
            target = frame.adjusted(pad_x, pad_y, -pad_x, -pad_y)
            p.drawImage(target, img)
        else:
            # Clean fallback monogram if court art missing
            font = QFont("Georgia")
            font.setBold(True)
            font.setPixelSize(int(round(w * 0.34)))
            p.setFont(font)
            p.setPen(color)
            p.drawText(frame, Qt.AlignCenter, card.label)

        # Crisp miniature suit pips nestled in upper-left & mirrored lower-right of court box
        pip_s = w * 0.115
        draw_suit(p, card.suit, fx + pip_s * 0.68, fy + pip_s * 0.72, pip_s, color)
        draw_suit(p, card.suit, fx + fw - pip_s * 0.68, fy + fh - pip_s * 0.72,
                  pip_s, color, inverted=True)

        # Antique gold double hairline frame
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(GOLD_MID, max(1.0, w * 0.013)))
        p.drawRoundedRect(frame, w * 0.02, w * 0.02)
        p.setPen(QPen(QColor(143, 107, 32, 115), max(0.7, w * 0.006)))
        p.drawRoundedRect(frame.adjusted(2.0, 2.0, -2.0, -2.0), w * 0.015, w * 0.015)
        p.restore()

    # ------------------------------------------------------------ Card back
    def _render_back(self, w, h, dpr, back_style):
        pw = max(1, int(round(w * dpr)))
        ph = max(1, int(round(h * dpr)))
        pm = QPixmap(pw, ph)
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)

        pal = BACK_PALETTES.get(back_style, BACK_PALETTES["crimson"])
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)

        radius = max(4.0, w * 0.085)
        card_rect = QRectF(0.6, 0.6, w - 1.2, h - 1.2)
        clip = QPainterPath()
        clip.addRoundedRect(card_rect, radius, radius)
        p.setClipPath(clip)

        # Crisp ivory outer border
        p.fillPath(clip, QColor("#FCFBF6"))

        # Inner colored ornamental panel
        pad = max(3.0, w * 0.062)
        inner = QRectF(pad, pad, w - 2 * pad, h - 2 * pad)
        inner_r = max(2.0, radius * 0.55)
        inner_path = QPainterPath()
        inner_path.addRoundedRect(inner, inner_r, inner_r)

        bg_grad = QRadialGradient(w * 0.5, h * 0.5, max(w, h) * 0.65)
        bg_grad.setColorAt(0.0, pal["center"])
        bg_grad.setColorAt(1.0, pal["edge"])
        p.fillPath(inner_path, bg_grad)

        # Clip guilloche diamond lattice inside inner panel
        p.save()
        p.setClipPath(inner_path)
        step = max(5.0, w * 0.095)
        p.setPen(QPen(pal["pattern"], max(0.7, w * 0.008)))
        for k in range(-int(h / step) - 2, int((w + h) / step) + 3):
            x0 = k * step
            p.drawLine(QPointF(x0, 0), QPointF(x0 + h, h))
            p.drawLine(QPointF(x0, h), QPointF(x0 + h, 0))

        # Tiny gold diamond intersections at lattice centers
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(245, 223, 176, 48))
        dot_r = max(0.8, w * 0.010)
        y = inner.top() + step * 0.5
        row = 0
        while y < inner.bottom():
            x = inner.left() + (step * 0.5 if row % 2 else 0.0)
            while x < inner.right():
                p.drawEllipse(QPointF(x, y), dot_r, dot_r)
                x += step
            y += step * 0.5
            row += 1
        p.restore()

        # Double ornate filigree inner borders
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(pal["dark"], max(1.0, w * 0.015)))
        p.drawRoundedRect(inner, inner_r, inner_r)

        f1 = inner.adjusted(w * 0.036, w * 0.036, -w * 0.036, -w * 0.036)
        p.setPen(QPen(pal["frame"], max(0.9, w * 0.012)))
        p.drawRoundedRect(f1, max(1.5, inner_r * 0.6), max(1.5, inner_r * 0.6))

        f2 = f1.adjusted(w * 0.028, w * 0.028, -w * 0.028, -w * 0.028)
        p.setPen(QPen(pal["gold"], max(0.7, w * 0.008), Qt.DotLine))
        p.drawRoundedRect(f2, max(1.0, inner_r * 0.4), max(1.0, inner_r * 0.4))

        # Central 8-petal filigree compass rosette (inspired by original red ornamental back)
        cx, cy = w * 0.5, h * 0.5
        R = w * 0.245
        p.save()
        p.setPen(QPen(pal["frame"], max(0.9, w * 0.011)))
        p.setBrush(pal["edge"])
        p.drawEllipse(QPointF(cx, cy), R, R)

        # 8 ornate overlapping petals
        p.setBrush(QColor(245, 223, 176, 42))
        p.setPen(QPen(pal["frame"], max(0.8, w * 0.010)))
        for k in range(8):
            ang = k * math.pi / 4.0
            px = cx + math.cos(ang) * R * 0.46
            py = cy + math.sin(ang) * R * 0.46
            p.drawEllipse(QPointF(px, py), R * 0.42, R * 0.42)

        # Inner 8-pointed antique-gold star
        star = QPainterPath()
        for k in range(16):
            r = R * 0.68 if k % 2 == 0 else R * 0.26
            ang = k * math.pi / 8.0 - math.pi / 2.0
            pt = QPointF(cx + r * math.cos(ang), cy + r * math.sin(ang))
            if k == 0:
                star.moveTo(pt)
            else:
                star.lineTo(pt)
        star.closeSubpath()
        p.setBrush(pal["frame"])
        p.setPen(QPen(pal["dark"], max(0.7, w * 0.008)))
        p.drawPath(star)

        # Center ruby/gold jewel
        p.setBrush(pal["center"])
        p.setPen(QPen(pal["frame"], max(0.8, w * 0.010)))
        p.drawEllipse(QPointF(cx, cy), R * 0.20, R * 0.20)
        p.setBrush(pal["gold"])
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(cx, cy), R * 0.08, R * 0.08)

        # Four delicate corner rosettes inside frame
        cr = w * 0.042
        for ox, oy in (
            (f2.left() + cr * 1.5, f2.top() + cr * 1.5),
            (f2.right() - cr * 1.5, f2.top() + cr * 1.5),
            (f2.left() + cr * 1.5, f2.bottom() - cr * 1.5),
            (f2.right() - cr * 1.5, f2.bottom() - cr * 1.5),
        ):
            p.setBrush(pal["gold"])
            p.setPen(QPen(pal["dark"], max(0.5, w * 0.006)))
            p.drawEllipse(QPointF(ox, oy), cr, cr)
            p.setBrush(pal["center"])
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(ox, oy), cr * 0.42, cr * 0.42)
        p.restore()

        # Outer card hairline edge
        p.setClipping(False)
        p.setPen(QPen(QColor("#C6BFB0"), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(card_rect, radius, radius)

        p.end()
        return pm


def export_highres_card_assets(out_dir=CARDS_DIR, w=320, h=460):
    """Bake all 52 high-resolution face cards + red ornamental back PNGs into assets/cards/."""
    from PyQt5.QtWidgets import QApplication

    app = QApplication.instance()
    created_app = app is None
    if created_app:
        app = QApplication([])

    os.makedirs(out_dir, exist_ok=True)
    renderer = CardRenderer()
    count = 0
    for suit in SUITS:
        sname = SUIT_NAMES[suit].lower()
        for rank in range(1, 14):
            card = Card(suit, rank, face_up=True)
            word = RANK_WORDS.get(rank, str(rank))
            fn = f"{word} of {sname}.png"
            pm = renderer.card_pixmap(card, w, h, dpr=1.0)
            pm.save(os.path.join(out_dir, fn), "PNG")
            count += 1

    back_pm = renderer.back_pixmap(w, h, dpr=1.0, back_style="crimson")
    back_pm.save(os.path.join(out_dir, "Card back — red ornamental.png"), "PNG")
    count += 1
    return count
