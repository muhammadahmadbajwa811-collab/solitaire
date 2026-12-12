"""Phase 4 - Luxury Responsive HiDPI Graphical User Interface (PyQt5).

Features:
  * Fully maximizable, resizable & F11 fullscreen responsive board layout
  * Resolution-independent HiDPI vector cards + 460x740 royal court portraits (zero blur!)
  * 4 selectable casino table themes (Royal Emerald, Midnight Sapphire, Burgundy Royale, Obsidian Lounge)
  * 60fps smooth card flight, draw, snap-back, deal, and cascading Victory animations
  * Tactile drag-and-drop runs, double-click / right-click auto-foundation, Auto-Finish cascade
  * "Rewind to Winnable" button powered by the background DSA solver (Best-First Search + Binary Search)
"""
import math
import random
import time

from PyQt5.QtCore import QPointF, QRectF, Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFont,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt5.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QShortcut,
    QVBoxLayout,
    QWidget,
)

from card import SUITS
from card_renderer import CARD_ASPECT, CardRenderer, THEMES, draw_suit
from game import Game
import solver


# ------------------------------------------------------------------ Background workers
class RewindWorker(QThread):
    """Runs the DSA Klondike solver + binary search off the UI thread."""

    finished = pyqtSignal(dict, int)

    def __init__(self, states, draw_count, request_id):
        super().__init__()
        self.states = states
        self.draw_count = draw_count
        self.request_id = request_id

    def run(self):
        result = solver.find_last_winnable_index(
            self.states,
            draw_count=self.draw_count,
            max_nodes=8500,
            timeout_per_check=0.45,
        )
        self.finished.emit(result, self.request_id)


class WinnableDealWorker(QThread):
    """Finds a solver-verified winnable seed asynchronously."""

    ready = pyqtSignal(int, int)

    def __init__(self, draw_count, request_id):
        super().__init__()
        self.draw_count = draw_count
        self.request_id = request_id

    def run(self):
        seed = solver.find_winnable_seed(Game, draw_count=self.draw_count,
                                         max_attempts=35, max_nodes=3500)
        self.ready.emit(seed, self.request_id)


# ------------------------------------------------------------------ Board Canvas
class BoardWidget(QWidget):
    """Interactive felt playing table with 60fps animations and responsive HiDPI layout."""

    state_changed = pyqtSignal()
    toast_requested = pyqtSignal(str, str)  # (message, style: "info"|"gold"|"success"|"warn")

    def __init__(self, game, renderer, parent=None):
        super().__init__(parent)
        self.game = game
        self.renderer = renderer
        self.theme_idx = 0

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

        # Computed responsive layout geometry
        self.card_w = 110
        self.card_h = 158
        self.stock_xy = (0.0, 0.0)
        self.waste_xy = (0.0, 0.0)
        self.foundation_xy = {}
        self.tableau_x = [0.0] * 7
        self.tableau_y = 0.0
        self.guide_h = 300.0

        # Card geometry & hit boxes
        self.card_pos = {}         # Card -> (x, y)
        self.hits = []             # [(kind, card_or_None, QRectF)]

        # Interaction state
        self.drag = None
        self.hover_card = None
        self.hover_stock = False
        self.drop_highlight = None

        # Hint overlay state
        self.hint_data = None      # (src_rect, dst_rect, expires_at)

        # Animations (60fps)
        self._anims = []           # [{"cards": [...], "starts": [...], "ends": [...], "t0": float, "dur": float, "flip": bool}]
        self._cascade = []         # Victory bouncing card particles
        self._confetti = []        # Victory golden sparkle particles
        self._cascade_next_t = 0.0
        self._cascade_suit_i = 0
        self._cascade_rank = 13
        self._cascade_trails = None  # QPixmap for classic Solitaire card-trail waterfall
        self._cascade_trails_dpr = 1.0

        # Game timer state
        self.started_at = None
        self.finished_at = None

        # 60fps animation & pulse timer
        self._frame_timer = QTimer(self)
        self._frame_timer.setInterval(16)
        self._frame_timer.timeout.connect(self._on_frame)
        self._frame_timer.start()

        # Auto-finish step timer
        self._auto_timer = QTimer(self)
        self._auto_timer.setInterval(78)
        self._auto_timer.timeout.connect(self._auto_finish_step)

        self._compute_layout()
        self.rebuild_positions()

    @property
    def theme(self):
        return THEMES[self.theme_idx]

    def set_theme_index(self, idx):
        self.theme_idx = idx % len(THEMES)
        self.renderer._felt_cache.clear()
        self.update()

    # ------------------------------------------------------------ Responsive Layout
    def resizeEvent(self, event):
        super().resizeEvent(event)
        old_w, old_h = self.card_w, self.card_h
        self._compute_layout()
        if (self.card_w, self.card_h) != (old_w, old_h):
            self.renderer.clear_size_cache()
        self._cascade_trails = None
        self.rebuild_positions()
        self.update()

    def _compute_layout(self):
        w = max(640, self.width())
        h = max(420, self.height())

        # Generous outer padding that scales gently with window size
        side_pad = max(24.0, w * 0.045)
        top_pad = max(28.0, h * 0.052)
        bottom_pad = max(18.0, h * 0.035)

        usable_w = w - 2.0 * side_pad
        usable_h = h - top_pad - bottom_pad

        # 7 columns + 6 gaps (gap = 22% of card width) -> total width = 8.32 * card_w
        cw_from_w = usable_w / 8.38
        # Vertical budget: top row (1.0 card_h) + row gap (0.34 card_h) + tableau (2.82 card_h)
        ch_from_h = usable_h / 4.22
        cw_from_h = ch_from_h * CARD_ASPECT

        self.card_w = max(64, min(198, int(round(min(cw_from_w, cw_from_h)))))
        self.card_h = int(round(self.card_w / CARD_ASPECT))

        gap_x = max(12.0, min(self.card_w * 0.25, (usable_w - 7.0 * self.card_w) / 6.0))
        board_span = 7.0 * self.card_w + 6.0 * gap_x
        left_x = (w - board_span) * 0.5

        self.tableau_x = [left_x + i * (self.card_w + gap_x) for i in range(7)]
        top_y = top_pad + max(16.0, self.card_h * 0.14)
        self.stock_xy = (self.tableau_x[0], top_y)
        self.waste_xy = (self.tableau_x[1], top_y)
        self.foundation_xy = {
            suit: (self.tableau_x[3 + idx], top_y)
            for idx, suit in enumerate(SUITS)
        }
        row_gap = max(28.0, self.card_h * 0.34)
        self.tableau_y = top_y + self.card_h + row_gap
        self.guide_h = max(self.card_h * 1.4, h - self.tableau_y - bottom_pad)

    def rebuild_positions(self):
        """Compute exact logical coordinates and hit rectangles for every card."""
        g = self.game
        self.card_pos = {}
        self.hits = []

        cw, ch = self.card_w, self.card_h

        # Stock hit zone
        sx, sy = self.stock_xy
        for c in g.stock:
            self.card_pos[c] = (sx, sy)
        self.hits.append(("stock", None, QRectF(sx, sy, cw, ch)))

        # Waste (fan up to 3 cards neatly in Draw-3 mode)
        wx, wy = self.waste_xy
        wc = g.waste.to_list()
        fan_count = max(1, min(3, g.waste_batch)) if g.draw_count > 1 else 1
        visible_waste = wc[-fan_count:] if wc else []
        fan_step = max(16.0, cw * 0.24)
        for c in wc:
            self.card_pos[c] = (wx, wy)
        for k, card in enumerate(visible_waste):
            cx = wx + fan_step * k
            self.card_pos[card] = (cx, wy)
            self.hits.append(("card", card, QRectF(cx, wy, cw, ch)))

        # Foundations
        for suit in SUITS:
            fx, fy = self.foundation_xy[suit]
            cards = g.foundations[suit].to_list()
            for c in cards:
                self.card_pos[c] = (fx, fy)
            if cards:
                self.hits.append(("card", cards[-1], QRectF(fx, fy, cw, ch)))

        # Tableau columns (adaptive vertical spacing so tall columns never clip)
        avail_h = max(ch * 0.6, self.height() - self.tableau_y - ch - 18.0)
        base_down_gap = max(8.0, ch * 0.115)
        base_up_gap = max(20.0, ch * 0.255)

        for i, pile in enumerate(g.tableau):
            cards = pile.cards()
            gaps = [base_up_gap if c.face_up else base_down_gap for c in cards[:-1]]
            total_gap = sum(gaps)
            scale = min(1.0, avail_h / total_gap) if total_gap > 0 else 1.0
            y = self.tableau_y
            x = self.tableau_x[i]
            for k, card in enumerate(cards):
                self.card_pos[card] = (x, y)
                self.hits.append(("card", card, QRectF(x, y, cw, ch)))
                if k < len(gaps):
                    y += gaps[k] * scale

    # ------------------------------------------------------------ Animations
    def _animated_card_set(self):
        s = set()
        for anim in self._anims:
            s.update(anim["cards"])
        return s

    def add_flight(self, cards, starts, ends, dur=0.20, flip=False, delay=0.0):
        self._anims.append({
            "cards": list(cards),
            "starts": list(starts),
            "ends": list(ends),
            "t0": time.perf_counter() + delay,
            "dur": dur,
            "flip": flip,
        })

    def animate_deal(self):
        """Play a crisp rapid dealing cascade from Stock onto the 7 tableau columns."""
        self.rebuild_positions()
        self._anims.clear()
        sx, sy = self.stock_xy
        idx = 0
        for col_i, pile in enumerate(self.game.tableau):
            for card in pile.cards():
                ex, ey = self.card_pos[card]
                self.add_flight([card], [(sx, sy)], [(ex, ey)],
                                dur=0.22, delay=idx * 0.012)
                idx += 1

    def _start_victory_celebration(self):
        self._cascade.clear()
        self._confetti.clear()
        self._cascade_next_t = time.perf_counter()
        self._cascade_suit_i = 0
        self._cascade_rank = 13
        dpr = self.devicePixelRatioF()
        self._cascade_trails_dpr = dpr
        pw = max(1, int(round(self.width() * dpr)))
        ph = max(1, int(round(self.height() * dpr)))
        self._cascade_trails = QPixmap(pw, ph)
        self._cascade_trails.setDevicePixelRatio(dpr)
        self._cascade_trails.fill(Qt.transparent)

        # Spawn shimmering gold/emerald confetti particles
        colors = [QColor("#F7D97E"), QColor("#E8B948"), QColor("#FFF4CC"),
                  QColor("#D8343A"), QColor("#3CD070")]
        for _ in range(70):
            self._confetti.append({
                "x": random.uniform(0, max(100, self.width())),
                "y": random.uniform(-self.height() * 0.6, 0),
                "vx": random.uniform(-1.4, 1.4),
                "vy": random.uniform(2.0, 5.2),
                "size": random.uniform(4.0, 9.0),
                "rot": random.uniform(0, 360),
                "vrot": random.uniform(-8, 8),
                "color": random.choice(colors),
            })

    def stop_victory_celebration(self):
        self._cascade.clear()
        self._confetti.clear()
        self._cascade_trails = None

    def _on_frame(self):
        now = time.perf_counter()
        needs_repaint = False

        # Advance flight animations
        if self._anims:
            alive = []
            for a in self._anims:
                if now - a["t0"] < a["dur"]:
                    alive.append(a)
            self._anims = alive
            needs_repaint = True

        # Pulse hint highlight
        if self.hint_data is not None:
            if now >= self.hint_data[2]:
                self.hint_data = None
            needs_repaint = True

        # Victory cascading bouncing cards + confetti
        if self.game.is_won():
            if self._cascade_trails is None:
                self._start_victory_celebration()
            if self._cascade_rank >= 1 and now >= self._cascade_next_t:
                suit = SUITS[self._cascade_suit_i]
                cards = self.game.foundations[suit].to_list()
                card = next((c for c in cards if c.rank == self._cascade_rank), None)
                if card is not None:
                    fx, fy = self.foundation_xy[suit]
                    vx = random.choice([-1, 1]) * random.uniform(3.2, 7.5)
                    vy = random.uniform(-7.0, -2.5)
                    self._cascade.append({
                        "card": card, "x": fx, "y": fy, "vx": vx, "vy": vy
                    })
                self._cascade_suit_i += 1
                if self._cascade_suit_i >= 4:
                    self._cascade_suit_i = 0
                    self._cascade_rank -= 1
                self._cascade_next_t = now + 0.24

            if self._cascade and self._cascade_trails is not None:
                dpr = self._cascade_trails_dpr
                p = QPainter(self._cascade_trails)
                p.setRenderHint(QPainter.SmoothPixmapTransform, True)
                alive_c = []
                floor_y = self.height() - self.card_h
                for item in self._cascade:
                    item["vy"] += 0.58
                    item["x"] += item["vx"]
                    item["y"] += item["vy"]
                    if item["y"] > floor_y:
                        item["y"] = floor_y
                        item["vy"] = -abs(item["vy"]) * 0.78
                    pm = self.renderer.card_pixmap(
                        item["card"], self.card_w, self.card_h, dpr=dpr,
                        back_style=self.theme["back_style"]
                    )
                    p.drawPixmap(QPointF(item["x"], item["y"]), pm)
                    if -self.card_w < item["x"] < self.width() + self.card_w:
                        alive_c.append(item)
                p.end()
                self._cascade = alive_c

            for cf in self._confetti:
                cf["x"] += cf["vx"]
                cf["y"] += cf["vy"]
                cf["rot"] = (cf["rot"] + cf["vrot"]) % 360
                if cf["y"] > self.height() + 20:
                    cf["y"] = -15
                    cf["x"] = random.uniform(0, max(100, self.width()))
            needs_repaint = True

        if needs_repaint:
            self.update()

    # ------------------------------------------------------------ Painting
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        w, h = self.width(), self.height()
        dpr = self.devicePixelRatioF()
        theme = self.theme
        cw, ch = self.card_w, self.card_h
        radius = max(5.0, cw * 0.085)

        # 1. Luxury felt table surface
        felt = self.renderer.felt_pixmap(w, h, theme, dpr=dpr)
        p.drawPixmap(0, 0, felt)

        # 2. Zone headers & recessed card slots
        self._draw_board_slots(p, theme, cw, ch, radius)

        # 3. Cards (excluding currently dragged or mid-flight cards)
        hidden = self._animated_card_set()
        if self.drag:
            hidden.update(self.drag["cards"])

        self._draw_stock(p, theme, cw, ch, dpr)
        self._draw_waste(p, theme, cw, ch, dpr, hidden)
        self._draw_foundations(p, theme, cw, ch, dpr, hidden)
        self._draw_tableau(p, theme, cw, ch, dpr, hidden)

        # 4. Drop-zone glow highlight while dragging
        if self.drop_highlight is not None:
            self._draw_glow_rect(p, self.drop_highlight, QColor(246, 212, 108, 225),
                                 fill=QColor(246, 212, 108, 36), radius=radius)

        # 5. Hint glow & curved golden arrow
        if self.hint_data is not None:
            self._draw_hint_overlay(p, radius)

        # 6. Mid-flight animated cards
        self._draw_animations(p, theme, cw, ch, dpr)

        # 7. Elevated floating dragged card stack
        if self.drag:
            self._draw_dragged_stack(p, theme, cw, ch, dpr, radius)

        # 8. Victory waterfall trails + confetti
        if self.game.is_won():
            if self._cascade_trails is not None:
                p.drawPixmap(0, 0, self._cascade_trails)
            for cf in self._confetti:
                p.save()
                p.translate(cf["x"], cf["y"])
                p.rotate(cf["rot"])
                p.setPen(Qt.NoPen)
                p.setBrush(cf["color"])
                s = cf["size"]
                p.drawRoundedRect(QRectF(-s * 0.5, -s * 0.3, s, s * 0.6), 1.5, 1.5)
                p.restore()

        p.end()

    def _draw_board_slots(self, p, theme, cw, ch, radius):
        # Micro zone labels
        label_font = QFont("Segoe UI")
        label_font.setBold(True)
        label_font.setPixelSize(max(9, int(cw * 0.092)))
        label_font.setLetterSpacing(QFont.AbsoluteSpacing, 1.6)
        p.setFont(label_font)
        p.setPen(theme["label_color"])

        sx, sy = self.stock_xy
        wx, wy = self.waste_xy
        f0x, f0y = self.foundation_xy[SUITS[0]]
        lbl_off = max(12.0, ch * 0.11)

        p.drawText(QPointF(sx + 2, sy - lbl_off * 0.45), "STOCK")
        p.drawText(QPointF(wx + 2, wy - lbl_off * 0.45), "WASTE")
        p.drawText(QPointF(f0x + 2, f0y - lbl_off * 0.45), "FOUNDATIONS")
        p.drawText(QPointF(self.tableau_x[0] + 2, self.tableau_y - lbl_off * 0.45), "TABLEAU")

        # Stock & Waste slots
        self._draw_recessed_slot(p, sx, sy, cw, ch, radius, theme)
        self._draw_recessed_slot(p, wx, wy, cw, ch, radius, theme)

        # Foundation slots with crisp vector suit watermarks
        for suit in SUITS:
            fx, fy = self.foundation_xy[suit]
            self._draw_recessed_slot(p, fx, fy, cw, ch, radius, theme)
            draw_suit(p, suit, fx + cw * 0.5, fy + ch * 0.5, cw * 0.34, theme["mark_color"])

        # Tableau guide tracks & top King-slot outlines
        for x in self.tableau_x:
            guide_rect = QRectF(x, self.tableau_y, cw, self.guide_h)
            p.setPen(Qt.NoPen)
            p.setBrush(theme["guide_fill"])
            p.drawRoundedRect(guide_rect, radius, radius)
            self._draw_recessed_slot(p, x, self.tableau_y, cw, ch, radius, theme)
            # Subtle "K" monogram inside empty tableau slot
            k_font = QFont("Georgia")
            k_font.setBold(True)
            k_font.setPixelSize(max(14, int(cw * 0.24)))
            p.setFont(k_font)
            p.setPen(QColor(theme["mark_color"].red(), theme["mark_color"].green(),
                            theme["mark_color"].blue(), 55))
            p.drawText(QRectF(x, self.tableau_y, cw, ch), Qt.AlignCenter, "K")

    def _draw_recessed_slot(self, p, x, y, cw, ch, radius, theme):
        rect = QRectF(x, y, cw, ch)
        p.setPen(Qt.NoPen)
        p.setBrush(theme["slot_fill"])
        p.drawRoundedRect(rect, radius, radius)
        # Subtle inner shadow at top rim
        p.setPen(QPen(QColor(0, 0, 0, 55), 1.2))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(rect.adjusted(0.8, 0.8, -0.8, -0.8),
                          max(2.0, radius - 0.8), max(2.0, radius - 0.8))
        p.setPen(QPen(theme["slot_border"], 1.15))
        p.drawRoundedRect(rect, radius, radius)

    def _draw_card_shadow(self, p, x, y, cw, ch, radius, elevated=False):
        p.save()
        p.setPen(Qt.NoPen)
        if elevated:
            # Multi-pass soft lifted shadow while dragging
            for spread, dy, alpha in ((6, 12, 34), (3, 7, 50), (1, 3, 45)):
                p.setBrush(QColor(0, 0, 0, alpha))
                p.drawRoundedRect(
                    QRectF(x - spread * 0.4, y + dy, cw + spread * 0.8, ch),
                    radius + 1, radius + 1,
                )
        else:
            p.setBrush(QColor(0, 0, 0, 48))
            p.drawRoundedRect(QRectF(x + 1.5, y + 3.0, cw, ch), radius, radius)
            p.setBrush(QColor(0, 0, 0, 24))
            p.drawRoundedRect(QRectF(x + 0.5, y + 1.5, cw + 1.0, ch + 1.5), radius, radius)
        p.restore()

    def _draw_card_at(self, p, card, x, y, cw, ch, dpr, theme, elevated=False, hover=False):
        radius = max(4.0, cw * 0.085)
        self._draw_card_shadow(p, x, y, cw, ch, radius, elevated=elevated)
        pm = self.renderer.card_pixmap(card, cw, ch, dpr=dpr, back_style=theme["back_style"])
        p.drawPixmap(QPointF(x, y), pm)
        if hover:
            p.save()
            p.setPen(QPen(QColor(246, 214, 118, 165), 2.0))
            p.setBrush(QColor(255, 248, 220, 16))
            p.drawRoundedRect(QRectF(x, y, cw, ch), radius, radius)
            p.restore()

    def _draw_stock(self, p, theme, cw, ch, dpr):
        sx, sy = self.stock_xy
        radius = max(4.0, cw * 0.085)
        stock_len = len(self.game.stock)
        if stock_len > 0:
            # Subtle 3D deck thickness layers underneath
            layers = min(3, max(1, stock_len // 7))
            for k in range(layers, 0, -1):
                p.setPen(QPen(QColor("#BDB5A5"), 0.8))
                p.setBrush(QColor("#EBE6D9"))
                p.drawRoundedRect(QRectF(sx + k * 1.1, sy + k * 1.4, cw, ch), radius, radius)
            self._draw_card_shadow(p, sx, sy, cw, ch, radius)
            pm = self.renderer.back_pixmap(cw, ch, dpr=dpr, back_style=theme["back_style"])
            p.drawPixmap(QPointF(sx, sy), pm)
            if self.hover_stock:
                p.setPen(QPen(QColor(246, 214, 118, 195), 2.2))
                p.setBrush(QColor(255, 255, 255, 16))
                p.drawRoundedRect(QRectF(sx, sy, cw, ch), radius, radius)
            # Sleek mini count pill in bottom-right corner of stock
            badge_w = max(22.0, cw * 0.25)
            badge_h = max(16.0, ch * 0.125)
            brect = QRectF(sx + cw - badge_w - 5, sy + ch - badge_h - 5, badge_w, badge_h)
            p.setPen(QPen(QColor(232, 200, 114, 150), 1.0))
            p.setBrush(QColor(10, 14, 18, 195))
            p.drawRoundedRect(brect, badge_h * 0.48, badge_h * 0.48)
            bf = QFont("Segoe UI")
            bf.setBold(True)
            bf.setPixelSize(max(9, int(badge_h * 0.62)))
            p.setFont(bf)
            p.setPen(QColor("#F4DE9A"))
            p.drawText(brect, Qt.AlignCenter, str(stock_len))
        elif len(self.game.waste) > 0:
            # Crisp vector circular recycle icon
            cx, cy = sx + cw * 0.5, sy + ch * 0.5
            r = cw * 0.22
            p.save()
            col = QColor(246, 218, 130, 225) if self.hover_stock else theme["mark_color"]
            pen = QPen(col, max(2.2, cw * 0.032), Qt.SolidLine, Qt.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), 40 * 16, 290 * 16)
            # Arrowhead on the top-right end of the arc
            ax = cx + r * math.cos(math.radians(40))
            ay = cy - r * math.sin(math.radians(40))
            ah = max(5.0, cw * 0.085)
            arrow = QPainterPath()
            arrow.moveTo(ax, ay)
            arrow.lineTo(ax - ah * 0.95, ay - ah * 0.18)
            arrow.lineTo(ax - ah * 0.22, ay - ah * 0.98)
            arrow.closeSubpath()
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawPath(arrow)
            p.restore()

    def _draw_waste(self, p, theme, cw, ch, dpr, hidden):
        wc = self.game.waste.to_list()
        if not wc:
            return
        fan_count = max(1, min(3, self.game.waste_batch)) if self.game.draw_count > 1 else 1
        visible = wc[-fan_count:]
        # If top waste card is hidden (being dragged), also show the card right beneath it
        if len(wc) > len(visible) and visible[-1] in hidden:
            under = wc[-(fan_count + 1)]
            if under not in hidden:
                ux, uy = self.waste_xy
                self._draw_card_at(p, under, ux, uy, cw, ch, dpr, theme)
        top_card = wc[-1]
        for card in visible:
            if card in hidden:
                continue
            cx, cy = self.card_pos[card]
            is_hover = (card is self.hover_card and card is top_card and not self.drag)
            self._draw_card_at(p, card, cx, cy, cw, ch, dpr, theme, hover=is_hover)

    def _draw_foundations(self, p, theme, cw, ch, dpr, hidden):
        for suit in SUITS:
            cards = self.game.foundations[suit].to_list()
            vis = [c for c in cards if c not in hidden]
            if not vis:
                continue
            fx, fy = self.foundation_xy[suit]
            if len(vis) >= 4:
                radius = max(4.0, cw * 0.085)
                p.setPen(QPen(QColor("#BDB5A5"), 0.8))
                p.setBrush(QColor("#EBE6D9"))
                p.drawRoundedRect(QRectF(fx + 1.2, fy + 1.5, cw, ch), radius, radius)
            top = vis[-1]
            is_hover = (top is self.hover_card and not self.drag)
            self._draw_card_at(p, top, fx, fy, cw, ch, dpr, theme, hover=is_hover)

    def _draw_tableau(self, p, theme, cw, ch, dpr, hidden):
        for pile in self.game.tableau:
            for card in pile.cards():
                if card in hidden:
                    continue
                x, y = self.card_pos[card]
                is_hover = (card is self.hover_card and card.face_up and not self.drag)
                self._draw_card_at(p, card, x, y, cw, ch, dpr, theme, hover=is_hover)

    def _draw_animations(self, p, theme, cw, ch, dpr):
        now = time.perf_counter()
        radius = max(4.0, cw * 0.085)
        for anim in self._anims:
            t = (now - anim["t0"]) / anim["dur"]
            if t < 0.0:
                continue
            t = min(1.0, t)
            # Smooth cubic ease-out
            e = 1.0 - (1.0 - t) ** 3
            arc = -math.sin(t * math.pi) * min(26.0, cw * 0.22)
            for card, (sx, sy), (ex, ey) in zip(anim["cards"], anim["starts"], anim["ends"]):
                x = sx + (ex - sx) * e
                y = sy + (ey - sy) * e + arc
                if anim["flip"]:
                    # Crisp 3D horizontal card-flip illusion
                    scale_x = abs(math.cos(t * math.pi))
                    show_face = t >= 0.5
                    p.save()
                    p.translate(x + cw * 0.5, y + ch * 0.5)
                    p.scale(max(0.04, scale_x), 1.0)
                    p.translate(-cw * 0.5, -ch * 0.5)
                    if show_face:
                        pm = self.renderer.card_pixmap(card, cw, ch, dpr=dpr,
                                                       back_style=theme["back_style"])
                    else:
                        pm = self.renderer.back_pixmap(cw, ch, dpr=dpr,
                                                       back_style=theme["back_style"])
                    self._draw_card_shadow(p, 0, 0, cw, ch, radius, elevated=True)
                    p.drawPixmap(QPointF(0, 0), pm)
                    p.restore()
                else:
                    self._draw_card_at(p, card, x, y, cw, ch, dpr, theme, elevated=True)

    def _draw_dragged_stack(self, p, theme, cw, ch, dpr, radius):
        d = self.drag
        dx = d["cur"][0] - d["start"][0]
        dy = d["cur"][1] - d["start"][1]
        p.save()
        # Subtle lift around the dragged stack top
        ox0, oy0 = d["origins"][0]
        cx = ox0 + dx + cw * 0.5
        cy = oy0 + dy + ch * 0.5
        p.translate(cx, cy)
        p.scale(1.03, 1.03)
        p.translate(-cx, -cy)
        for card, (ox, oy) in zip(d["cards"], d["origins"]):
            self._draw_card_at(p, card, ox + dx, oy + dy, cw, ch, dpr, theme, elevated=True)
        p.restore()

    def _draw_glow_rect(self, p, rect, color, fill=None, radius=8.0, width=3.0):
        p.save()
        if fill is not None:
            p.setBrush(fill)
        else:
            p.setBrush(Qt.NoBrush)
        # Outer soft halo
        halo = QColor(color)
        halo.setAlpha(min(110, color.alpha() // 2))
        p.setPen(QPen(halo, width + 4.0))
        p.drawRoundedRect(rect.adjusted(-2, -2, 2, 2), radius + 2, radius + 2)
        p.setPen(QPen(color, width))
        p.drawRoundedRect(rect.adjusted(-1, -1, 1, 1), radius + 1, radius + 1)
        p.restore()

    def _draw_hint_overlay(self, p, radius):
        src_rect, dst_rect, _ = self.hint_data
        pulse = 0.65 + 0.35 * math.sin(time.perf_counter() * 7.5)
        gold = QColor(255, 214, 78, int(235 * pulse))
        fill = QColor(255, 214, 78, int(44 * pulse))

        self._draw_glow_rect(p, src_rect, gold, fill=fill, radius=radius, width=3.2)
        if dst_rect is not None:
            self._draw_glow_rect(p, dst_rect, QColor(118, 245, 168, int(235 * pulse)),
                                 fill=QColor(118, 245, 168, int(36 * pulse)),
                                 radius=radius, width=3.2)
            # Elegant curved golden guide arrow from source center -> destination center
            p1 = src_rect.center()
            p2 = dst_rect.center()
            mid = QPointF((p1.x() + p2.x()) * 0.5,
                          min(p1.y(), p2.y()) - max(36.0, self.card_h * 0.32))
            path = QPainterPath(p1)
            path.quadTo(mid, p2)
            p.save()
            p.setPen(QPen(QColor(255, 214, 78, int(200 * pulse)), 3.2,
                          Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            # Arrowhead at p2 along tangent (p2 - mid)
            ang = math.atan2(p2.y() - mid.y(), p2.x() - mid.x())
            ah = 13.0
            a1 = QPointF(p2.x() - ah * math.cos(ang - 0.45),
                         p2.y() - ah * math.sin(ang - 0.45))
            a2 = QPointF(p2.x() - ah * math.cos(ang + 0.45),
                         p2.y() - ah * math.sin(ang + 0.45))
            head = QPainterPath(p2)
            head.lineTo(a1)
            head.lineTo(a2)
            head.closeSubpath()
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 214, 78, int(235 * pulse)))
            p.drawPath(head)
            p.restore()

    # ------------------------------------------------------------ Hit Testing & Mouse
    def _hit_test(self, px, py):
        pt = QPointF(px, py)
        for kind, card, rect in reversed(self.hits):
            if rect.contains(pt):
                return kind, card
        return None

    def _is_movable_card(self, card):
        if card is None or not card.face_up:
            return False
        loc = self.game.location.get(card)
        if loc is None:
            return False
        if loc[0] == "waste" and self.game.waste.peek() is not card:
            return False
        if loc[0] == "foundation" and self.game.foundations[loc[1]].peek() is not card:
            return False
        return loc[0] != "stock"

    def _drop_targets(self, rect):
        """Candidate destinations overlapped by `rect`, largest overlap first."""
        cw, ch = self.card_w, self.card_h
        zones = []
        for suit in SUITS:
            fx, fy = self.foundation_xy[suit]
            zones.append((("foundation", suit), QRectF(fx, fy, cw, ch)))
        for i, x in enumerate(self.tableau_x):
            zones.append((("tableau", i), QRectF(x, self.tableau_y, cw, self.height() - self.tableau_y)))
        scored = []
        for dest, zrect in zones:
            inter = rect.intersected(zrect)
            if not inter.isEmpty():
                scored.append((inter.width() * inter.height(), dest, zrect))
        scored.sort(key=lambda t: -t[0])
        return [(dest, zrect) for _, dest, zrect in scored]

    def _dest_rect(self, dest):
        cw, ch = self.card_w, self.card_h
        if dest[0] == "foundation":
            fx, fy = self.foundation_xy[dest[1]]
            return QRectF(fx, fy, cw, ch)
        pile = self.game.tableau[dest[1]]
        top = pile.top()
        if top is not None and top in self.card_pos:
            tx, ty = self.card_pos[top]
            return QRectF(tx, ty, cw, ch)
        return QRectF(self.tableau_x[dest[1]], self.tableau_y, cw, ch)

    def _start_timer(self):
        if self.started_at is None:
            self.started_at = time.time()

    def elapsed_seconds(self):
        if self.started_at is None:
            return 0
        return int((self.finished_at or time.time()) - self.started_at)

    def mousePressEvent(self, event):
        if self.game.is_won():
            return
        if self._auto_timer.isActive():
            return
        self.hint_data = None
        px, py = event.pos().x(), event.pos().y()

        # Right-click sends card straight to foundation if legal
        if event.button() == Qt.RightButton:
            hit = self._hit_test(px, py)
            if hit and hit[0] == "card" and hit[1] is not None:
                self._try_auto_foundation(hit[1])
            return

        if event.button() != Qt.LeftButton:
            return

        self.drag = None
        hit = self._hit_test(px, py)
        if hit is None:
            return
        kind, card = hit

        if kind == "stock":
            self._perform_draw()
            return

        if not self._is_movable_card(card):
            return

        cards = self.game.moving_cards(card)
        origins = [self.card_pos[c] for c in cards]
        self.drag = {
            "cards": cards,
            "origins": origins,
            "start": (px, py),
            "cur": (px, py),
            "moved": False,
        }
        self.setCursor(QCursor(Qt.ClosedHandCursor))
        self.update()

    def mouseMoveEvent(self, event):
        px, py = event.pos().x(), event.pos().y()
        if self.drag:
            d = self.drag
            d["cur"] = (px, py)
            if abs(px - d["start"][0]) + abs(py - d["start"][1]) > 5:
                d["moved"] = True
            # Highlight best legal drop zone dynamically
            ox, oy = d["origins"][0]
            cx = ox + px - d["start"][0]
            cy = oy + py - d["start"][1]
            rect = QRectF(cx, cy, self.card_w, self.card_h)
            first = d["cards"][0]
            self.drop_highlight = None
            for dest, _ in self._drop_targets(rect):
                if self.game.can_move(first, dest):
                    self.drop_highlight = self._dest_rect(dest)
                    break
            self.update()
            return

        # Hover cursor & soft card glow
        if self.game.is_won():
            self.setCursor(Qt.ArrowCursor)
            return
        hit = self._hit_test(px, py)
        new_hover_card = None
        new_hover_stock = False
        if hit:
            if hit[0] == "stock" and (len(self.game.stock) or len(self.game.waste)):
                new_hover_stock = True
            elif hit[0] == "card" and self._is_movable_card(hit[1]):
                new_hover_card = hit[1]
        if new_hover_card is not self.hover_card or new_hover_stock != self.hover_stock:
            self.hover_card = new_hover_card
            self.hover_stock = new_hover_stock
            if new_hover_stock:
                self.setCursor(QCursor(Qt.PointingHandCursor))
            elif new_hover_card is not None:
                self.setCursor(QCursor(Qt.OpenHandCursor))
            else:
                self.setCursor(Qt.ArrowCursor)
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or not self.drag:
            return
        d, self.drag = self.drag, None
        self.drop_highlight = None
        self.setCursor(Qt.ArrowCursor)

        px, py = event.pos().x(), event.pos().y()
        if not d["moved"]:
            self.update()
            return

        dx = px - d["start"][0]
        dy = py - d["start"][1]
        ox, oy = d["origins"][0]
        rect = QRectF(ox + dx, oy + dy, self.card_w, self.card_h)
        first = d["cards"][0]
        cur_positions = [(x + dx, y + dy) for x, y in d["origins"]]

        for dest, _ in self._drop_targets(rect):
            if self.game.can_move(first, dest):
                self._start_timer()
                self.game.move(first, dest)
                self.rebuild_positions()
                end_positions = [self.card_pos[c] for c in d["cards"]]
                self.add_flight(d["cards"], cur_positions, end_positions, dur=0.11)
                self._after_game_action()
                return

        # Illegal drop: smooth spring snap-back
        self.add_flight(d["cards"], cur_positions, d["origins"], dur=0.16)
        self.update()

    def mouseDoubleClickEvent(self, event):
        if self.game.is_won() or event.button() != Qt.LeftButton:
            return
        hit = self._hit_test(event.pos().x(), event.pos().y())
        if hit and hit[0] == "card" and hit[1] is not None:
            self._try_auto_foundation(hit[1])

    # ------------------------------------------------------------ Game Actions
    def _perform_draw(self):
        if self.game.stock.is_empty() and self.game.waste.is_empty():
            return
        was_empty = self.game.stock.is_empty()
        before_waste = self.game.waste.to_list()
        sx, sy = self.stock_xy

        self._start_timer()
        if not self.game.draw():
            return
        self.rebuild_positions()

        if not was_empty:
            drawn = self.game.waste.to_list()[len(before_waste):]
            for k, card in enumerate(drawn):
                ex, ey = self.card_pos[card]
                self.add_flight([card], [(sx, sy)], [(ex, ey)],
                                dur=0.22, flip=True, delay=k * 0.045)
        self._after_game_action()

    def _try_auto_foundation(self, card):
        if not card.face_up:
            return False
        if not self.game.can_move(card, ("foundation", card.suit)):
            return False
        start_xy = self.card_pos.get(card, self.stock_xy)
        self._start_timer()
        self.game.auto_foundation(card)
        self.rebuild_positions()
        end_xy = self.card_pos[card]
        self.add_flight([card], [start_xy], [end_xy], dur=0.19)
        self.drag = None
        self._after_game_action()
        return True

    def _after_game_action(self):
        if self.game.is_won():
            self.finished_at = time.time()
            self._auto_timer.stop()
            self._start_victory_celebration()
        self.state_changed.emit()
        self.update()

    def trigger_hint_visual(self, hint):
        """Display glowing gold frames + arrow for a hint or solver move."""
        if hint is None:
            self.hint_data = None
            self.update()
            return
        cw, ch = self.card_w, self.card_h
        if hint[0] == "draw":
            sx, sy = self.stock_xy
            src = QRectF(sx, sy, cw, ch)
            dst = None
        else:
            _, card, dest = hint
            cx, cy = self.card_pos.get(card, self.stock_xy)
            src = QRectF(cx, cy, cw, ch)
            dst = self._dest_rect(dest)
        self.hint_data = (src, dst, time.perf_counter() + 2.8)
        self.update()

    def start_auto_finish(self):
        if self.game.can_auto_complete() and not self._auto_timer.isActive():
            self._auto_timer.start()

    def _auto_finish_step(self):
        if self.game.is_won():
            self._auto_timer.stop()
            return
        nxt = self.game.next_auto_foundation_move()
        if nxt is None:
            self._auto_timer.stop()
            return
        card, _ = nxt
        self._try_auto_foundation(card)


# ------------------------------------------------------------------ Floating Victory Overlay
class VictoryOverlay(QFrame):
    """Frosted-glass celebration card centered over the winning waterfall."""

    play_again = pyqtSignal()
    undo_last = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("VictoryCard")
        self.setStyleSheet("""
            #VictoryCard {
                background-color: rgba(11, 22, 16, 232);
                border: 2px solid rgba(232, 200, 114, 185);
                border-radius: 20px;
            }
            QLabel#VTitle {
                color: #F6DC8C;
                font-family: "Georgia";
                font-size: 32px;
                font-weight: bold;
            }
            QLabel#VSub {
                color: #D7E8DC;
                font-family: "Segoe UI";
                font-size: 14px;
            }
            QLabel#VStats {
                color: #FFFFFF;
                font-family: "Segoe UI";
                font-size: 16px;
                font-weight: 600;
                background-color: rgba(255, 255, 255, 16);
                border: 1px solid rgba(232, 200, 114, 65);
                border-radius: 12px;
                padding: 12px 20px;
            }
            QPushButton#VPrimary {
                background-color: #E5BA4E;
                color: #16181A;
                border: none;
                border-radius: 10px;
                padding: 10px 22px;
                font-family: "Segoe UI";
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton#VPrimary:hover {
                background-color: #F2CE6B;
            }
            QPushButton#VSecondary {
                background-color: rgba(255, 255, 255, 20);
                color: #E2ECE5;
                border: 1px solid rgba(255, 255, 255, 45);
                border-radius: 10px;
                padding: 10px 18px;
                font-family: "Segoe UI";
                font-size: 13px;
            }
            QPushButton#VSecondary:hover {
                background-color: rgba(255, 255, 255, 36);
            }
        """)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 28, 32, 26)
        lay.setSpacing(14)

        crown = QLabel("★  VICTORY  ★")
        crown.setObjectName("VTitle")
        crown.setAlignment(Qt.AlignCenter)
        lay.addWidget(crown)

        sub = QLabel("All 52 cards gracefully placed on the foundations.")
        sub.setObjectName("VSub")
        sub.setAlignment(Qt.AlignCenter)
        lay.addWidget(sub)

        self.stats_lbl = QLabel("")
        self.stats_lbl.setObjectName("VStats")
        self.stats_lbl.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.stats_lbl)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(12)
        btn_new = QPushButton("Play Again")
        btn_new.setObjectName("VPrimary")
        btn_new.setCursor(Qt.PointingHandCursor)
        btn_new.clicked.connect(self.play_again.emit)

        btn_undo = QPushButton("Undo Last Move")
        btn_undo.setObjectName("VSecondary")
        btn_undo.setCursor(Qt.PointingHandCursor)
        btn_undo.clicked.connect(self.undo_last.emit)

        btn_row.addWidget(btn_undo)
        btn_row.addWidget(btn_new)
        lay.addLayout(btn_row)
        self.setFixedSize(410, 250)
        self.hide()

    def set_stats(self, score, moves, elapsed):
        self.stats_lbl.setText(
            f"Score  {score}    ·    Moves  {moves}    ·    Time  {elapsed // 60}:{elapsed % 60:02d}"
        )


# ------------------------------------------------------------------ Main Window
class SolitaireWindow(QMainWindow):
    def __init__(self, seed=None, draw_count=1):
        super().__init__()
        self.setWindowTitle("Klondike Solitaire — CSC200 Royal Edition")
        self.setMinimumSize(780, 560)

        self.renderer = CardRenderer()
        self._explicit_seed = seed is not None
        if seed is None:
            # Start immediately with a fast solver-verified winnable seed
            seed = solver.find_winnable_seed(Game, draw_count=draw_count,
                                             max_attempts=20, max_nodes=2500)
        self.game = Game(draw_count=draw_count, seed=seed)
        self._rewind_worker = None
        self._deal_worker = None
        self._req_id = 0
        self._stuck_notified = False
        self._pulse_phase = 0

        self._build_ui()
        self._bind_shortcuts()
        self._apply_theme_styles()
        self._sync_ui()

        # Fit comfortably to 84% of available desktop & center
        screen = QApplication.primaryScreen().availableGeometry()
        init_w = min(1320, int(screen.width() * 0.84))
        init_h = min(860, int(screen.height() * 0.84))
        self.resize(init_w, init_h)
        self.move(
            screen.x() + (screen.width() - init_w) // 2,
            screen.y() + (screen.height() - init_h) // 2,
        )

        # Live clock & stuck-button pulse timer
        self._hud_timer = QTimer(self)
        self._hud_timer.setInterval(450)
        self._hud_timer.timeout.connect(self._on_hud_tick)
        self._hud_timer.start()

        # Toast auto-hide timer
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._hide_toast)

        # Opening deal cascade once the layout has settled
        QTimer.singleShot(80, self.board.animate_deal)

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root_lay = QVBoxLayout(central)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        # ---- Top Luxury HUD Bar ----
        self.top_bar = QFrame()
        self.top_bar.setObjectName("TopHud")
        self.top_bar.setFixedHeight(56)
        top_lay = QHBoxLayout(self.top_bar)
        top_lay.setContentsMargins(20, 6, 20, 6)
        top_lay.setSpacing(14)

        # Left Brand + Draw badge
        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        self.title_lbl = QLabel("♠  SOLITAIRE")
        self.title_lbl.setObjectName("BrandTitle")
        self.mode_pill = QLabel("")
        self.mode_pill.setObjectName("ModePill")
        brand_row.addWidget(self.title_lbl)
        brand_row.addWidget(self.mode_pill)
        top_lay.addLayout(brand_row)

        top_lay.addStretch(1)

        # Center Stat Pills
        stats_row = QHBoxLayout()
        stats_row.setSpacing(10)
        self.score_val = self._make_stat_pill(stats_row, "SCORE")
        self.moves_val = self._make_stat_pill(stats_row, "MOVES")
        self.time_val = self._make_stat_pill(stats_row, "TIME")
        top_lay.addLayout(stats_row)

        top_lay.addStretch(1)

        # Right Utility Controls
        self.theme_btn = QPushButton("Theme: Royal Emerald")
        self.theme_btn.setObjectName("HudBtn")
        self.theme_btn.setCursor(Qt.PointingHandCursor)
        self.theme_btn.setToolTip("Switch casino felt & card back theme (T)")
        self.theme_btn.clicked.connect(self.cycle_theme)

        self.fs_btn = QPushButton("Fullscreen")
        self.fs_btn.setObjectName("HudBtn")
        self.fs_btn.setCursor(Qt.PointingHandCursor)
        self.fs_btn.setToolTip("Toggle Fullscreen (F11)")
        self.fs_btn.clicked.connect(self.toggle_fullscreen)

        self.help_btn = QPushButton("?")
        self.help_btn.setObjectName("HudIconBtn")
        self.help_btn.setFixedWidth(34)
        self.help_btn.setCursor(Qt.PointingHandCursor)
        self.help_btn.setToolTip("Controls & CSC200 Data Structures Info")
        self.help_btn.clicked.connect(self.show_help)

        top_lay.addWidget(self.theme_btn)
        top_lay.addWidget(self.fs_btn)
        top_lay.addWidget(self.help_btn)

        root_lay.addWidget(self.top_bar)

        # ---- Main Interactive Felt Board ----
        self.board = BoardWidget(self.game, self.renderer)
        self.board.state_changed.connect(self._on_board_changed)
        self.board.toast_requested.connect(self.show_toast)
        root_lay.addWidget(self.board, stretch=1)

        # Floating toast pill layered over the board
        self.toast_lbl = QLabel("", self.board)
        self.toast_lbl.setObjectName("ToastPill")
        self.toast_lbl.setAlignment(Qt.AlignCenter)
        self.toast_lbl.hide()

        # Floating Victory card layered over the board
        self.victory_card = VictoryOverlay(self.board)
        self.victory_card.play_again.connect(lambda: self.new_game(confirm=False))
        self.victory_card.undo_last.connect(self.undo)

        # ---- Bottom Action Dock ----
        self.bottom_bar = QFrame()
        self.bottom_bar.setObjectName("BottomDock")
        self.bottom_bar.setFixedHeight(64)
        bot_lay = QHBoxLayout(self.bottom_bar)
        bot_lay.setContentsMargins(18, 8, 18, 10)
        bot_lay.setSpacing(10)
        bot_lay.addStretch(1)

        self.btn_new = self._dock_btn("✦  New Game", "Deal a new winnable game (N)", self.new_game)
        self.btn_undo = self._dock_btn("↶  Undo", "Undo last move (Ctrl+Z)", self.undo)
        self.btn_redo = self._dock_btn("↷  Redo", "Redo undone move (Ctrl+Y)", self.redo)
        self.btn_hint = self._dock_btn("◈  Hint", "Show best available move (H)", self.show_hint)
        self.btn_rewind = self._dock_btn(
            "↺  Rewind to Winnable",
            "Backtrack through undo history to the last move from which you can still win (R)",
            self.rewind_to_winnable,
            obj_name="RewindBtn",
        )
        self.btn_draw = self._dock_btn(
            f"Draw: {self.game.draw_count}",
            "Switch between Draw 1 and Draw 3 mode",
            self.toggle_draw,
        )
        self.btn_auto = self._dock_btn(
            "»  Auto-Finish",
            "Automatically fly all remaining cards to the foundations!",
            self.board.start_auto_finish,
            obj_name="AutoFinishBtn",
        )
        self.btn_auto.hide()

        for b in (self.btn_new, self.btn_undo, self.btn_redo, self.btn_hint,
                  self.btn_rewind, self.btn_draw, self.btn_auto):
            bot_lay.addWidget(b)
        bot_lay.addStretch(1)

        root_lay.addWidget(self.bottom_bar)

    def _make_stat_pill(self, parent_layout, label_text):
        box = QFrame()
        box.setObjectName("StatPill")
        lay = QHBoxLayout(box)
        lay.setContentsMargins(14, 5, 14, 5)
        lay.setSpacing(8)
        lbl = QLabel(label_text)
        lbl.setObjectName("StatKey")
        val = QLabel("0")
        val.setObjectName("StatVal")
        val.setMinimumWidth(38 if label_text == "TIME" else 30)
        val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addWidget(lbl)
        lay.addWidget(val)
        parent_layout.addWidget(box)
        return val

    def _dock_btn(self, text, tooltip, slot, obj_name="DockBtn"):
        btn = QPushButton(text)
        btn.setObjectName(obj_name)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setToolTip(tooltip)
        btn.setMinimumHeight(40)
        btn.clicked.connect(slot)
        return btn

    def _bind_shortcuts(self):
        QShortcut(QKeySequence("Ctrl+Z"), self, self.undo)
        QShortcut(QKeySequence("Ctrl+Y"), self, self.redo)
        QShortcut(QKeySequence("Ctrl+Shift+Z"), self, self.redo)
        QShortcut(QKeySequence("H"), self, self.show_hint)
        QShortcut(QKeySequence("R"), self, self.rewind_to_winnable)
        QShortcut(QKeySequence("N"), self, self.new_game)
        QShortcut(QKeySequence("T"), self, self.cycle_theme)
        QShortcut(QKeySequence("Space"), self, self.board._perform_draw)
        QShortcut(QKeySequence("F11"), self, self.toggle_fullscreen)
        QShortcut(QKeySequence("Escape"), self, self._exit_fullscreen)

    def _apply_theme_styles(self):
        t = self.board.theme
        accent = t["accent"]
        self.setStyleSheet(f"""
            QMainWindow {{
                background-color: {t["felt_edge"]};
            }}
            #TopHud {{
                background-color: {t["hud_bg"]};
                border-bottom: 1px solid {t["hud_border"]};
            }}
            #BottomDock {{
                background-color: {t["hud_bg"]};
                border-top: 1px solid {t["hud_border"]};
            }}
            #BrandTitle {{
                color: {accent};
                font-family: "Georgia";
                font-size: 18px;
                font-weight: bold;
                letter-spacing: 2px;
            }}
            #ModePill {{
                color: #DDEEE2;
                background-color: rgba(255, 255, 255, 18);
                border: 1px solid rgba(255, 255, 255, 38);
                border-radius: 10px;
                padding: 2px 9px;
                font-family: "Segoe UI";
                font-size: 11px;
                font-weight: 600;
            }}
            #StatPill {{
                background-color: rgba(0, 0, 0, 68);
                border: 1px solid rgba(232, 200, 114, 52);
                border-radius: 11px;
            }}
            #StatKey {{
                color: rgba(226, 238, 229, 185);
                font-family: "Segoe UI";
                font-size: 10px;
                font-weight: 700;
            }}
            #StatVal {{
                color: #FFFFFF;
                font-family: "Consolas", "Segoe UI";
                font-size: 14px;
                font-weight: bold;
            }}
            #HudBtn, #HudIconBtn {{
                background-color: rgba(255, 255, 255, 16);
                color: #ECF4EE;
                border: 1px solid rgba(255, 255, 255, 36);
                border-radius: 9px;
                padding: 6px 12px;
                font-family: "Segoe UI";
                font-size: 12px;
                font-weight: 600;
            }}
            #HudBtn:hover, #HudIconBtn:hover {{
                background-color: rgba(255, 255, 255, 32);
                border-color: {accent};
            }}
            #DockBtn {{
                background-color: rgba(255, 255, 255, 18);
                color: #F4F7F5;
                border: 1px solid rgba(255, 255, 255, 40);
                border-radius: 11px;
                padding: 0px 16px;
                font-family: "Segoe UI";
                font-size: 13px;
                font-weight: 600;
            }}
            #DockBtn:hover {{
                background-color: rgba(255, 255, 255, 34);
                border-color: {accent};
            }}
            #DockBtn:pressed {{
                background-color: rgba(255, 255, 255, 48);
            }}
            #DockBtn:disabled {{
                color: rgba(220, 230, 224, 78);
                background-color: rgba(255, 255, 255, 8);
                border-color: rgba(255, 255, 255, 16);
            }}
            #RewindBtn {{
                background-color: rgba(232, 188, 72, 34);
                color: #FCE296;
                border: 1.5px solid rgba(238, 198, 86, 175);
                border-radius: 11px;
                padding: 0px 18px;
                font-family: "Segoe UI";
                font-size: 13px;
                font-weight: 700;
            }}
            #RewindBtn:hover {{
                background-color: rgba(238, 198, 86, 62);
                color: #FFFFFF;
                border-color: #FFE48A;
            }}
            #RewindBtn:disabled {{
                color: rgba(246, 220, 144, 95);
                background-color: rgba(232, 188, 72, 14);
                border-color: rgba(232, 188, 72, 55);
            }}
            #AutoFinishBtn {{
                background-color: #22A85A;
                color: #FFFFFF;
                border: 1.5px solid #8BF3B4;
                border-radius: 11px;
                padding: 0px 18px;
                font-family: "Segoe UI";
                font-size: 13px;
                font-weight: 700;
            }}
            #AutoFinishBtn:hover {{
                background-color: #2AC46A;
            }}
        """)
        self.theme_btn.setText(f"Theme: {t['name']}")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_overlays()

    def _position_overlays(self):
        bw, bh = self.board.width(), self.board.height()
        if self.toast_lbl.isVisible():
            self.toast_lbl.adjustSize()
            tw = min(bw - 40, self.toast_lbl.width() + 28)
            th = max(36, self.toast_lbl.height() + 10)
            self.toast_lbl.setGeometry((bw - tw) // 2, max(12, bh - th - 16), tw, th)
        if self.victory_card.isVisible():
            vw, vh = self.victory_card.width(), self.victory_card.height()
            self.victory_card.move((bw - vw) // 2, (bh - vh) // 2)

    # ------------------------------------------------------------ Toast Banner
    def show_toast(self, message, kind="info", duration_ms=3200):
        palettes = {
            "info":    ("rgba(10, 22, 16, 228)", "rgba(232, 200, 114, 140)", "#F2F7F4"),
            "gold":    ("rgba(42, 30, 6, 238)",  "rgba(248, 208, 88, 220)",  "#FFE69C"),
            "success": ("rgba(8, 42, 22, 236)",  "rgba(110, 236, 158, 200)", "#D4FFE5"),
            "warn":    ("rgba(56, 16, 16, 236)", "rgba(244, 128, 128, 200)", "#FFD8D8"),
        }
        bg, border, fg = palettes.get(kind, palettes["info"])
        self.toast_lbl.setStyleSheet(f"""
            QLabel {{
                background-color: {bg};
                color: {fg};
                border: 1.5px solid {border};
                border-radius: 18px;
                padding: 6px 18px;
                font-family: "Segoe UI";
                font-size: 13px;
                font-weight: 600;
            }}
        """)
        self.toast_lbl.setText(message)
        self.toast_lbl.show()
        self.toast_lbl.raise_()
        self._position_overlays()
        self._toast_timer.start(duration_ms)

    def _hide_toast(self):
        self.toast_lbl.hide()

    # ------------------------------------------------------------ Sync & HUD Tick
    def _on_board_changed(self):
        self._stuck_notified = False
        self._sync_ui()
        if not self.game.is_won() and self.game.hint() is None:
            self._stuck_notified = True
            self.show_toast(
                "No legal moves left — click 'Rewind to Winnable' (R) to return to your last winnable turn!",
                kind="gold",
                duration_ms=4800,
            )

    def _sync_ui(self):
        g = self.game
        elapsed = self.board.elapsed_seconds()
        self.score_val.setText(str(g.score))
        self.moves_val.setText(str(g.moves))
        self.time_val.setText(f"{elapsed // 60}:{elapsed % 60:02d}")
        self.mode_pill.setText(f"DRAW {g.draw_count}")
        self.btn_draw.setText(f"Draw: {g.draw_count}")

        busy = self._rewind_worker is not None and self._rewind_worker.isRunning()
        self.btn_undo.setEnabled(not g.undo_stack.is_empty() and not busy)
        self.btn_redo.setEnabled(not g.redo_stack.is_empty() and not busy)
        self.btn_hint.setEnabled(not g.is_won() and not busy)
        self.btn_rewind.setEnabled(not g.is_won() and not busy)

        if g.can_auto_complete():
            self.btn_auto.show()
        else:
            self.btn_auto.hide()

        if g.is_won():
            self.victory_card.set_stats(g.score, g.moves, elapsed)
            self.victory_card.show()
            self.victory_card.raise_()
            self._position_overlays()
        else:
            self.victory_card.hide()

    def _on_hud_tick(self):
        elapsed = self.board.elapsed_seconds()
        self.time_val.setText(f"{elapsed // 60}:{elapsed % 60:02d}")
        # Gentle gold pulse on Rewind button when out of moves
        if self._stuck_notified and not self.game.is_won() and self.btn_rewind.isEnabled():
            self._pulse_phase = (self._pulse_phase + 1) % 2
            glow = "rgba(248, 206, 84, 92)" if self._pulse_phase else "rgba(232, 188, 72, 36)"
            self.btn_rewind.setStyleSheet(f"""
                QPushButton {{
                    background-color: {glow};
                    color: #FFFFFF;
                    border: 2px solid #FFE27A;
                    border-radius: 11px;
                    padding: 0px 18px;
                    font-family: "Segoe UI";
                    font-size: 13px;
                    font-weight: 700;
                }}
            """)
        elif self.btn_rewind.styleSheet():
            self.btn_rewind.setStyleSheet("")

    # ------------------------------------------------------------ Commands
    def new_game(self, draw_count=None, confirm=True):
        if confirm and self.game.moves > 0 and not self.game.is_won():
            ans = QMessageBox.question(
                self,
                "Start New Game?",
                "Abandon the current game and deal a fresh winnable deck?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if ans != QMessageBox.Yes:
                return

        dc = draw_count if draw_count is not None else self.game.draw_count
        self._req_id += 1
        req_id = self._req_id
        self.board._auto_timer.stop()
        self.board.stop_victory_celebration()
        self.victory_card.hide()
        self.show_toast("Dealing a guaranteed winnable deck...", kind="info", duration_ms=1800)

        self._deal_worker = WinnableDealWorker(dc, req_id)
        self._deal_worker.ready.connect(lambda seed, rid: self._finish_new_game(dc, seed, rid))
        self._deal_worker.start()

    def _finish_new_game(self, draw_count, seed, req_id):
        if req_id != self._req_id:
            return
        self.game.new_game(draw_count=draw_count, seed=seed)
        self.board.started_at = None
        self.board.finished_at = None
        self.board.drag = None
        self.board.hint_data = None
        self._stuck_notified = False
        self.board.animate_deal()
        self._sync_ui()
        self.show_toast(f"New Draw-{draw_count} winnable deal ready!", kind="success", duration_ms=2000)

    def toggle_draw(self):
        n = 3 if self.game.draw_count == 1 else 1
        self.new_game(draw_count=n, confirm=self.game.moves > 0 and not self.game.is_won())

    def undo(self):
        if self._rewind_worker and self._rewind_worker.isRunning():
            return
        self.board._auto_timer.stop()
        if self.game.undo():
            self.board.stop_victory_celebration()
            self.board.finished_at = None
            self.board.hint_data = None
            self.board.rebuild_positions()
            self._stuck_notified = False
            self._sync_ui()
            self.board.update()

    def redo(self):
        if self._rewind_worker and self._rewind_worker.isRunning():
            return
        if self.game.redo():
            self.board.hint_data = None
            self.board.rebuild_positions()
            self.board._after_game_action()

    def show_hint(self):
        if self.game.is_won():
            return
        h = self.game.hint()
        if h is None:
            self._stuck_notified = True
            self.show_toast(
                "No moves available — click 'Rewind to Winnable' (R) to recover!",
                kind="gold",
                duration_ms=4200,
            )
            return
        self.board.trigger_hint_visual(h)
        if h[0] == "draw":
            msg = "Hint: Draw from the Stockpile" if len(self.game.stock) else "Hint: Recycle the Waste pile"
        else:
            _, card, dest = h
            target = f"{dest[1]} Foundation" if dest[0] == "foundation" else f"Column {dest[1] + 1}"
            msg = f"Hint: Move {card.name} → {target}"
        self.show_toast(msg, kind="info", duration_ms=2800)

    def rewind_to_winnable(self):
        """Backtrack through undo_stack using the DSA solver to the last winnable state."""
        if self.game.is_won():
            return
        if self._rewind_worker and self._rewind_worker.isRunning():
            return

        self._req_id += 1
        req_id = self._req_id
        self.board._auto_timer.stop()
        self.board.hint_data = None

        states, draw_count = solver.extract_history_states(self.game)
        self.btn_rewind.setText("…  Analyzing...")
        self.btn_rewind.setEnabled(False)
        self.btn_undo.setEnabled(False)
        self.btn_redo.setEnabled(False)
        self.btn_hint.setEnabled(False)
        self.show_toast("Searching undo history for your last winnable position...", kind="gold", duration_ms=5000)

        self._rewind_worker = RewindWorker(states, draw_count, req_id)
        self._rewind_worker.finished.connect(self._on_rewind_done)
        self._rewind_worker.start()

    def _on_rewind_done(self, result, req_id):
        self.btn_rewind.setText("↺  Rewind to Winnable")
        if req_id != self._req_id:
            self._sync_ui()
            return

        status = result["status"]
        steps = result["steps_back"]

        if status == "already_winnable":
            suggested = solver.resolve_action(self.game, result["raw_action"])
            self._stuck_notified = False
            self._sync_ui()
            if suggested is not None:
                self.board.trigger_hint_visual(suggested)
                desc = self._describe_move(suggested)
                self.show_toast(f"Still winnable! Winning move: {desc}", kind="success", duration_ms=4200)
            else:
                self.show_toast("Good news — this board is still winnable!", kind="success", duration_ms=3200)

        elif status == "rewound":
            for _ in range(steps):
                self.game.undo()
            self.board.stop_victory_celebration()
            self.board.finished_at = None
            self.board.rebuild_positions()
            self._stuck_notified = False
            self._sync_ui()
            suggested = solver.resolve_action(self.game, result["raw_action"])
            if suggested is not None:
                self.board.trigger_hint_visual(suggested)
                desc = self._describe_move(suggested)
                plural = "move" if steps == 1 else "moves"
                self.show_toast(
                    f"Rewound {steps} {plural} to the last winnable turn! Try: {desc}",
                    kind="success",
                    duration_ms=5200,
                )
            else:
                plural = "move" if steps == 1 else "moves"
                self.show_toast(
                    f"Rewound {steps} {plural} back to your last winnable position!",
                    kind="success",
                    duration_ms=4200,
                )
            self.board.update()
        else:
            self._sync_ui()
            self.show_toast(
                "No winnable path found for this deal — click New Game for a fresh winnable deck.",
                kind="warn",
                duration_ms=4500,
            )

    @staticmethod
    def _describe_move(action):
        if action[0] == "draw":
            return "Draw from Stock"
        _, card, dest = action
        target = f"{dest[1]} Foundation" if dest[0] == "foundation" else f"Column {dest[1] + 1}"
        return f"{card.name} → {target}"

    def cycle_theme(self):
        self.board.set_theme_index(self.board.theme_idx + 1)
        self._apply_theme_styles()
        self.show_toast(f"Table Theme: {self.board.theme['name']}", kind="info", duration_ms=1800)

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            self.fs_btn.setText("Fullscreen")
        else:
            self.showFullScreen()
            self.fs_btn.setText("Exit Fullscreen")

    def _exit_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            self.fs_btn.setText("Fullscreen")

    def show_help(self):
        QMessageBox.information(
            self,
            "Klondike Solitaire — Controls & DSA Architecture",
            "CONTROLS\n"
            "• Drag & drop single cards or full face-up runs\n"
            "• Double-click (or Right-click) a card to send it to its Foundation\n"
            "• Click Stock (or Space) to draw / recycle\n"
            "• Ctrl+Z: Undo   |   Ctrl+Y: Redo   |   H: Hint\n"
            "• R: Rewind to Winnable (jumps back to your last winnable turn!)\n"
            "• N: New Winnable Deal   |   T: Switch Theme   |   F11: Fullscreen\n\n"
            "CSC200 DATA STRUCTURES & ALGORITHMS\n"
            "• List / Array: 52-card Deck + in-place Fisher-Yates shuffle (card.py)\n"
            "• Stack (LIFO): Hidden tableau cards, Foundations, Waste, Undo/Redo (stack.py)\n"
            "• Queue (FIFO): Stockpile preserving draw/recycle order (queue_ds.py)\n"
            "• Singly Linked List: Face-up tableau runs with O(1) split_at & extend (linked_list.py)\n"
            "• HashMap / Dict: Card positions, face-up states, foundations & solver visited set\n"
            "• Priority Queue (Best-First Search) + Binary Search: 'Rewind to Winnable' (solver.py)",
        )


def run(seed=None, draw_count=1):
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication([])
    app.setStyle("Fusion")
    win = SolitaireWindow(seed=seed, draw_count=draw_count)
    win.show()
    app.exec_()
