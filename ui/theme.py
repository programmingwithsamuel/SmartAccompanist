"""Glassmorphic studio theme palette, reusable widgets, and Qt stylesheet."""
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QStyle,
    QStyleOptionButton,
    QStyleOptionComboBox,
    QVBoxLayout,
    QWidget,
)

# Color tokens for a mature, dark frosted-glass audio workstation UI
PALETTE = {
    "bg_deep": "#090f1d",
    "bg_mid": "#0f172a",
    "bg_elevated": "#131d33",
    "glass_fill_top": "rgba(255, 255, 255, 0.08)",
    "glass_fill_bottom": "rgba(255, 255, 255, 0.03)",
    "glass_border": "rgba(255, 255, 255, 0.12)",
    "glass_highlight": "rgba(255, 255, 255, 0.20)",
    "text_primary": "#f1f5f9",
    "text_secondary": "#cbd5e1",
    "text_muted": "#94a3b8",
    "text_subtle": "#64748b",
    "accent": "#38bdf8",
    "accent_indigo": "#6366f1",
    "accent_soft": "rgba(56, 189, 248, 0.14)",
    "emerald": "#10b981",
    "emerald_hover": "#059669",
    "emerald_pressed": "#047857",
    "emerald_text": "#6ee7b7",
    "emerald_soft": "rgba(16, 185, 129, 0.12)",
    "rose": "#ef4444",
    "rose_hover": "#dc2626",
    "rose_pressed": "#b91c1c",
    "violet": "#a78bfa",
    "amber": "#fbbf24",
    "danger": "#f87171",
}


class GlassBackdropWidget(QWidget):
    """Root canvas with subtle atmospheric radial light behind frosted cards."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("glassBackdrop")
        self.setAttribute(Qt.WA_StyledBackground, False)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, False)

        rect = self.rect()
        w, h = rect.width(), rect.height()

        # Rich deep-slate base gradient
        base = QLinearGradient(0, 0, w, h)
        base.setColorAt(0.0, QColor(9, 14, 28))
        base.setColorAt(0.5, QColor(14, 22, 41))
        base.setColorAt(1.0, QColor(10, 17, 33))
        painter.fillRect(rect, base)

        # Ambient diffused glows for frosted glass depth (restrained, mature)
        radius_a = max(w, h) * 0.58
        glow_a = QRadialGradient(w * 0.16, h * 0.12, radius_a)
        glow_a.setColorAt(0.0, QColor(56, 189, 248, 28))
        glow_a.setColorAt(0.55, QColor(56, 189, 248, 8))
        glow_a.setColorAt(1.0, QColor(56, 189, 248, 0))
        painter.fillRect(rect, glow_a)

        radius_b = max(w, h) * 0.62
        glow_b = QRadialGradient(w * 0.86, h * 0.24, radius_b)
        glow_b.setColorAt(0.0, QColor(99, 102, 241, 30))
        glow_b.setColorAt(0.55, QColor(99, 102, 241, 9))
        glow_b.setColorAt(1.0, QColor(99, 102, 241, 0))
        painter.fillRect(rect, glow_b)

        radius_c = max(w, h) * 0.52
        glow_c = QRadialGradient(w * 0.38, h * 0.90, radius_c)
        glow_c.setColorAt(0.0, QColor(16, 185, 129, 20))
        glow_c.setColorAt(0.6, QColor(16, 185, 129, 5))
        glow_c.setColorAt(1.0, QColor(16, 185, 129, 0))
        painter.fillRect(rect, glow_c)


class GlassCard(QFrame):
    """Frosted translucent panel with clean internal header and zero title overlap."""

    def __init__(
        self,
        title: str = "",
        badge_text: str = "",
        radius: int = 14,
        margins=(16, 14, 16, 16),
        spacing: int = 12,
        tint: QColor | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self._radius = radius
        self._tint = tint
        self.setObjectName("glassCard")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(*margins)
        self._root_layout.setSpacing(spacing)

        self.badge_label: QLabel | None = None
        if title:
            header_row = QHBoxLayout()
            header_row.setContentsMargins(0, 0, 0, 0)
            header_row.setSpacing(8)

            self.title_label = QLabel(title.upper())
            self.title_label.setObjectName("cardTitle")
            self.title_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            self.title_label.setMinimumWidth(0)
            header_row.addWidget(self.title_label, 1)

            if badge_text:
                self.badge_label = QLabel(badge_text)
                self.badge_label.setObjectName("cardBadge")
                self.badge_label.setAlignment(Qt.AlignCenter)
                header_row.addWidget(self.badge_label, 0, Qt.AlignRight | Qt.AlignVCenter)

            self._root_layout.addLayout(header_row)

            divider = QFrame()
            divider.setObjectName("cardDivider")
            divider.setFixedHeight(1)
            self._root_layout.addWidget(divider)

        self.body_layout = QVBoxLayout()
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(10)
        self._root_layout.addLayout(self.body_layout, 1)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        rect = QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75)
        path = QPainterPath()
        path.addRoundedRect(rect, self._radius, self._radius)

        # Frosted vertical glass gradient
        fill = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.bottom())
        if self._tint is not None:
            top = QColor(self._tint)
            top.setAlpha(min(255, top.alpha() + 14))
            bot = QColor(self._tint)
            bot.setAlpha(max(0, bot.alpha() - 12))
            fill.setColorAt(0.0, top)
            fill.setColorAt(1.0, bot)
        else:
            fill.setColorAt(0.0, QColor(28, 39, 64, 146))
            fill.setColorAt(0.45, QColor(18, 27, 48, 134))
            fill.setColorAt(1.0, QColor(13, 20, 38, 154))
        painter.fillPath(path, fill)

        # Silky seamless frosted glass sheen spanning the upper half
        sheen = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.top() + rect.height() * 0.55)
        sheen.setColorAt(0.0, QColor(255, 255, 255, 16))
        sheen.setColorAt(0.4, QColor(255, 255, 255, 5))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillPath(path, sheen)

        # Crisp hairline glass border
        border_pen = QPen(QColor(255, 255, 255, 28), 1.0)
        painter.setPen(border_pen)
        painter.drawPath(path)

        # Top edge specular highlight reflection
        highlight_pen = QPen(QColor(255, 255, 255, 48), 1.0)
        painter.setPen(highlight_pen)
        inset = self._radius * 0.9
        if rect.width() > inset * 2 + 4:
            painter.drawLine(
                int(rect.left() + inset),
                int(rect.top()),
                int(rect.right() - inset),
                int(rect.top()),
            )


class GlassComboBox(QComboBox):
    """QComboBox subclass that paints a crisp anti-aliased vector chevron."""

    def paintEvent(self, event):
        super().paintEvent(event)
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        arrow_rect = self.style().subControlRect(
            QStyle.CC_ComboBox, option, QStyle.SC_ComboBoxArrow, self
        )
        if not arrow_rect.isValid():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        cx = arrow_rect.center().x()
        cy = arrow_rect.center().y() + 0.5
        color = QColor("#e2e8f0") if (option.state & QStyle.State_MouseOver) else QColor("#94a3b8")
        if not self.isEnabled():
            color = QColor("#475569")
        pen = QPen(color, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(pen)
        painter.drawLine(QPointF(cx - 4.0, cy - 2.0), QPointF(cx, cy + 2.0))
        painter.drawLine(QPointF(cx, cy + 2.0), QPointF(cx + 4.0, cy - 2.0))


class GlassCheckBox(QCheckBox):
    """QCheckBox subclass that draws a crisp anti-aliased checkmark when checked."""

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.isChecked():
            return
        option = QStyleOptionButton()
        self.initStyleOption(option)
        ind_rect = self.style().subElementRect(
            QStyle.SE_CheckBoxIndicator, option, self
        )
        if not ind_rect.isValid():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(ind_rect)
        pen = QPen(QColor("#052e1e"), 2.1, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(pen)
        p1 = QPointF(r.left() + r.width() * 0.24, r.top() + r.height() * 0.52)
        p2 = QPointF(r.left() + r.width() * 0.43, r.top() + r.height() * 0.72)
        p3 = QPointF(r.left() + r.width() * 0.78, r.top() + r.height() * 0.30)
        painter.drawLine(p1, p2)
        painter.drawLine(p2, p3)


class GlassPill(QLabel):
    """Compact translucent status pill with crisp rounded capsule corners."""

    def __init__(self, text: str = "", variant: str = "neutral", parent=None):
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignCenter)
        self.setFixedHeight(26)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.set_variant(variant)

    def set_variant(self, variant: str):
        self.setProperty("pillVariant", variant)
        self.setObjectName("statusPill")
        style = self.style()
        if style is not None:
            style.unpolish(self)
            style.polish(self)
        self.update()


def build_app_stylesheet() -> str:
    """Return the unified glassmorphic Qt stylesheet for the application."""
    return """
    * {
        font-family: "Segoe UI Variable Text", "Segoe UI", "Inter", sans-serif;
    }

    QMainWindow {
        background-color: #090f1d;
        color: #f1f5f9;
    }

    QWidget {
        color: #e2e8f0;
        background: transparent;
    }

    /* Menu Bar */
    QMenuBar {
        background-color: rgba(11, 17, 32, 0.96);
        color: #cbd5e1;
        border-bottom: 1px solid rgba(255, 255, 255, 0.08);
        padding: 3px 10px;
        font-size: 12px;
        font-weight: 500;
    }
    QMenuBar::item {
        background: transparent;
        padding: 5px 11px;
        border-radius: 6px;
        margin: 1px 2px;
    }
    QMenuBar::item:selected {
        background-color: rgba(255, 255, 255, 0.10);
        color: #f8fafc;
    }
    QMenuBar::item:pressed {
        background-color: rgba(56, 189, 248, 0.22);
        color: #f8fafc;
    }

    QMenu {
        background-color: #131d33;
        color: #e2e8f0;
        border: 1px solid rgba(255, 255, 255, 0.14);
        border-radius: 8px;
        padding: 5px;
    }
    QMenu::item {
        padding: 7px 22px 7px 14px;
        border-radius: 5px;
        font-size: 12px;
    }
    QMenu::item:selected {
        background-color: rgba(56, 189, 248, 0.20);
        color: #f8fafc;
    }
    QMenu::item:disabled {
        color: #475569;
    }
    QMenu::separator {
        height: 1px;
        background-color: rgba(255, 255, 255, 0.09);
        margin: 4px 8px;
    }

    /* Header Bar */
    QFrame#appHeader {
        background-color: rgba(13, 21, 38, 0.72);
        border-bottom: 1px solid rgba(255, 255, 255, 0.10);
    }
    QLabel#brandMark {
        background-color: rgba(56, 189, 248, 0.15);
        border: 1px solid rgba(56, 189, 248, 0.35);
        border-radius: 10px;
        color: #7dd3fc;
        font-size: 15px;
        font-weight: 700;
    }
    QLabel#appTitle {
        color: #f8fafc;
        font-size: 19px;
        font-weight: 700;
        letter-spacing: -0.2px;
    }
    QLabel#appSubtitle {
        color: #94a3b8;
        font-size: 11px;
        font-weight: 500;
    }

    /* Card typography */
    QLabel#cardTitle {
        color: #94a3b8;
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 0.9px;
    }
    QLabel#cardBadge {
        color: #cbd5e1;
        font-size: 10px;
        font-weight: 600;
        background-color: rgba(255, 255, 255, 0.07);
        border: 1px solid rgba(255, 255, 255, 0.12);
        border-radius: 6px;
        padding: 2px 7px;
    }
    QFrame#cardDivider {
        background-color: rgba(255, 255, 255, 0.08);
        border: none;
    }

    /* Section labels */
    QLabel#fieldLabel {
        color: #94a3b8;
        font-size: 12px;
        font-weight: 500;
    }
    QLabel#metaLabel {
        color: #cbd5e1;
        font-size: 12px;
        font-weight: 500;
    }
    QLabel#subtleLabel {
        color: #94a3b8;
        font-size: 11px;
        font-weight: 400;
    }
    QLabel#footerMeta {
        color: #64748b;
        font-size: 11px;
        font-weight: 500;
    }

    /* Hero Readouts */
    QLabel#noteReadout {
        font-size: 46px;
        font-weight: 700;
        color: #e0f2fe;
        background-color: rgba(8, 15, 30, 0.56);
        border: 1px solid rgba(56, 189, 248, 0.24);
        border-radius: 11px;
        padding: 8px 14px;
    }
    QLabel#chordReadout {
        font-size: 21px;
        font-weight: 700;
        color: #6ee7b7;
        background-color: rgba(16, 185, 129, 0.09);
        border: 1px solid rgba(52, 211, 153, 0.25);
        border-radius: 11px;
        padding: 9px 12px;
    }
    QFrame#metricTile {
        background-color: rgba(255, 255, 255, 0.04);
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 9px;
    }
    QLabel#metricCaption {
        color: #64748b;
        font-size: 10px;
        font-weight: 700;
        letter-spacing: 0.6px;
    }
    QLabel#metricValue {
        color: #e2e8f0;
        font-size: 13px;
        font-weight: 600;
    }

    /* Status Pills */
    QLabel#statusPill {
        font-size: 11px;
        font-weight: 600;
        border-radius: 10px;
        padding: 3px 12px;
        border: 1px solid rgba(255, 255, 255, 0.14);
        background-color: rgba(255, 255, 255, 0.06);
        color: #cbd5e1;
    }
    QLabel#statusPill[pillVariant="live"] {
        background-color: rgba(16, 185, 129, 0.16);
        border: 1px solid rgba(52, 211, 153, 0.45);
        border-radius: 10px;
        color: #6ee7b7;
    }
    QLabel#statusPill[pillVariant="accent"] {
        background-color: rgba(56, 189, 248, 0.14);
        border: 1px solid rgba(56, 189, 248, 0.38);
        border-radius: 10px;
        color: #7dd3fc;
    }
    QLabel#statusPill[pillVariant="warning"] {
        background-color: rgba(251, 191, 36, 0.14);
        border: 1px solid rgba(251, 191, 36, 0.40);
        border-radius: 10px;
        color: #fde68a;
    }

    /* Buttons */
    QPushButton {
        background-color: rgba(255, 255, 255, 0.07);
        color: #f1f5f9;
        border: 1px solid rgba(255, 255, 255, 0.14);
        border-radius: 9px;
        padding: 8px 16px;
        font-size: 12px;
        font-weight: 600;
        min-height: 20px;
    }
    QPushButton:hover {
        background-color: rgba(255, 255, 255, 0.12);
        border-color: rgba(255, 255, 255, 0.24);
    }
    QPushButton:pressed {
        background-color: rgba(255, 255, 255, 0.05);
    }
    QPushButton:disabled {
        background-color: rgba(255, 255, 255, 0.03);
        border-color: rgba(255, 255, 255, 0.07);
        color: #475569;
    }

    QPushButton#primaryStartBtn {
        background-color: rgba(16, 185, 129, 0.85);
        border: 1px solid rgba(110, 231, 183, 0.45);
        color: #052e1e;
        font-size: 13px;
        font-weight: 700;
        border-radius: 9px;
        padding: 9px 18px;
    }
    QPushButton#primaryStartBtn:hover {
        background-color: rgba(16, 185, 129, 0.96);
        border-color: rgba(167, 243, 208, 0.65);
    }
    QPushButton#primaryStartBtn:pressed {
        background-color: #059669;
    }
    QPushButton#primaryStartBtn:disabled {
        background-color: rgba(255, 255, 255, 0.05);
        border-color: rgba(255, 255, 255, 0.08);
        color: #475569;
    }

    QPushButton#dangerStopBtn {
        background-color: rgba(239, 68, 68, 0.82);
        border: 1px solid rgba(252, 165, 165, 0.40);
        color: #ffffff;
        font-size: 13px;
        font-weight: 700;
        border-radius: 9px;
        padding: 9px 18px;
    }
    QPushButton#dangerStopBtn:hover {
        background-color: rgba(239, 68, 68, 0.95);
        border-color: rgba(254, 202, 202, 0.60);
    }
    QPushButton#dangerStopBtn:pressed {
        background-color: #dc2626;
    }
    QPushButton#dangerStopBtn:disabled {
        background-color: rgba(255, 255, 255, 0.05);
        border-color: rgba(255, 255, 255, 0.08);
        color: #475569;
    }

    QPushButton#accentActionBtn {
        background-color: rgba(56, 189, 248, 0.16);
        border: 1px solid rgba(56, 189, 248, 0.42);
        color: #e0f2fe;
        font-size: 12px;
        font-weight: 600;
        border-radius: 9px;
        padding: 8px 16px;
    }
    QPushButton#accentActionBtn:hover {
        background-color: rgba(56, 189, 248, 0.25);
        border-color: rgba(125, 211, 252, 0.62);
    }
    QPushButton#accentActionBtn:pressed {
        background-color: rgba(56, 189, 248, 0.12);
    }
    QPushButton#accentActionBtn:disabled {
        background-color: rgba(255, 255, 255, 0.03);
        border-color: rgba(255, 255, 255, 0.07);
        color: #475569;
    }

    /* ComboBox */
    QComboBox {
        background-color: rgba(9, 15, 29, 0.66);
        color: #f1f5f9;
        border: 1px solid rgba(255, 255, 255, 0.14);
        border-radius: 8px;
        padding: 6px 30px 6px 11px;
        font-size: 12px;
        font-weight: 500;
    }
    QComboBox:hover {
        background-color: rgba(15, 23, 42, 0.85);
        border-color: rgba(56, 189, 248, 0.50);
    }
    QComboBox:focus {
        border-color: rgba(56, 189, 248, 0.78);
    }
    QComboBox::drop-down {
        subcontrol-origin: padding;
        subcontrol-position: top right;
        width: 26px;
        border-left: 1px solid rgba(255, 255, 255, 0.08);
        border-top-right-radius: 8px;
        border-bottom-right-radius: 8px;
    }
    QComboBox::down-arrow {
        image: none;
        width: 0px;
        height: 0px;
        border: none;
        background: transparent;
    }
    QComboBox QAbstractItemView {
        background-color: #111b30;
        color: #f1f5f9;
        border: 1px solid rgba(255, 255, 255, 0.16);
        border-radius: 8px;
        selection-background-color: rgba(56, 189, 248, 0.24);
        selection-color: #f8fafc;
        outline: 0;
        padding: 3px;
    }

    /* CheckBox */
    QCheckBox {
        color: #e2e8f0;
        font-size: 12px;
        font-weight: 500;
        spacing: 9px;
        padding: 4px 2px;
    }
    QCheckBox::indicator {
        width: 18px;
        height: 18px;
        border-radius: 5px;
        border: 1px solid rgba(255, 255, 255, 0.24);
        background-color: rgba(9, 15, 29, 0.65);
    }
    QCheckBox::indicator:hover {
        border-color: rgba(56, 189, 248, 0.65);
    }
    QCheckBox::indicator:checked {
        background-color: #10b981;
        border-color: #6ee7b7;
    }

    /* Scroll Areas & ScrollBars */
    QScrollArea {
        background: transparent;
        border: none;
    }
    QScrollArea > QWidget > QWidget {
        background: transparent;
    }
    QScrollBar:vertical {
        background: transparent;
        width: 8px;
        margin: 4px 2px 4px 0;
    }
    QScrollBar::handle:vertical {
        background: rgba(255, 255, 255, 0.16);
        border-radius: 3px;
        min-height: 28px;
    }
    QScrollBar::handle:vertical:hover {
        background: rgba(255, 255, 255, 0.28);
    }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
        background: transparent;
        height: 0px;
    }
    QScrollBar:horizontal {
        background: transparent;
        height: 8px;
        margin: 0 4px 2px 4px;
    }
    QScrollBar::handle:horizontal {
        background: rgba(255, 255, 255, 0.16);
        border-radius: 3px;
        min-width: 28px;
    }
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
        background: transparent;
        width: 0px;
    }

    /* Splitter Handle */
    QSplitter::handle {
        background-color: rgba(255, 255, 255, 0.06);
        width: 1px;
        margin: 14px 0;
    }
    QSplitter::handle:hover {
        background-color: rgba(56, 189, 248, 0.45);
    }

    /* Status Bar */
    QStatusBar {
        background-color: rgba(9, 14, 26, 0.94);
        color: #94a3b8;
        border-top: 1px solid rgba(255, 255, 255, 0.08);
        font-size: 11px;
        padding: 3px 12px;
    }
    QStatusBar::item {
        border: none;
    }

    /* Tooltips & Dialogs */
    QToolTip {
        background-color: #131d33;
        color: #f1f5f9;
        border: 1px solid rgba(255, 255, 255, 0.18);
        border-radius: 6px;
        padding: 5px 8px;
        font-size: 11px;
    }
    QMessageBox, QInputDialog {
        background-color: #111b30;
        color: #f1f5f9;
    }
    QLineEdit {
        background-color: rgba(9, 15, 29, 0.78);
        color: #f1f5f9;
        border: 1px solid rgba(255, 255, 255, 0.18);
        border-radius: 7px;
        padding: 6px 10px;
        font-size: 12px;
    }
    QLineEdit:focus {
        border-color: rgba(56, 189, 248, 0.75);
    }
    """
