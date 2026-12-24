"""Real-time audio and musical visualizations styled for a glass studio UI."""
import logging

import numpy as np
from PySide6.QtCore import Qt, QRectF, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

logger = logging.getLogger(__name__)


def _rounded_panel(painter: QPainter, rect: QRectF, radius: float = 10.0, fill: QColor = None, border: QColor = None):
    """Draw a clean rounded translucent panel and return its clip path."""
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    if fill is not None:
        painter.fillPath(path, fill)
    if border is not None:
        painter.setPen(QPen(border, 1.0))
        painter.drawPath(path)
    return path


def _fit_font(base_px: int, min_px: int, bold: bool, text: str, max_width: float) -> QFont:
    """Shrink font size gracefully so text never clips or overlaps siblings."""
    font = QFont("Segoe UI Variable Text")
    font.setBold(bold)
    for size in range(base_px, min_px - 1, -1):
        font.setPixelSize(size)
        if QFontMetrics(font).horizontalAdvance(text) <= max_width:
            return font
    font.setPixelSize(min_px)
    return font


class WaveformWidget(QWidget):
    """Real-time waveform display with clamped amplitude and rounded clipping."""

    def __init__(self, buffer_size=100, parent=None):
        """Initialize waveform widget.

        Args:
            buffer_size: Number of samples to display
            parent: Parent widget
        """
        super().__init__(parent)
        self.setMinimumHeight(88)
        self.setMaximumHeight(130)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        self._buffer_size = buffer_size
        self._data = np.zeros(buffer_size, dtype=np.float32)
        self._write_pos = 0

    def update_data(self, samples: np.ndarray):
        """Update waveform with new samples.

        Args:
            samples: Audio samples (normalized to [-1, 1])
        """
        if samples is None or len(samples) == 0:
            return

        arr = np.asarray(samples, dtype=np.float32).ravel()
        if arr.size == 0:
            return

        if len(arr) > self._buffer_size:
            step = max(1, len(arr) // self._buffer_size)
            arr = arr[::step][:self._buffer_size]

        arr = np.clip(np.nan_to_num(arr, nan=0.0, posinf=1.0, neginf=-1.0), -1.0, 1.0)

        n = min(len(arr), self._buffer_size)
        end = self._write_pos + n
        if end <= self._buffer_size:
            self._data[self._write_pos:end] = arr[:n]
        else:
            first = self._buffer_size - self._write_pos
            self._data[self._write_pos:] = arr[:first]
            self._data[:end - self._buffer_size] = arr[first:n]

        self._write_pos = end % self._buffer_size
        self.update()

    def paintEvent(self, event):
        """Paint the waveform inside a safely padded rounded viewport."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        outer = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = _rounded_panel(
            painter,
            outer,
            radius=10.0,
            fill=QColor(7, 13, 26, 155),
            border=QColor(255, 255, 255, 22),
        )
        painter.setClipPath(clip)

        plot = outer.adjusted(10.0, 10.0, -10.0, -10.0)
        if plot.width() <= 4 or plot.height() <= 4:
            return

        center_y = plot.center().y()
        half_h = plot.height() * 0.46

        # Subtle horizontal guide lines
        painter.setPen(QPen(QColor(148, 163, 184, 30), 1.0, Qt.DotLine))
        painter.drawLine(int(plot.left()), int(center_y - half_h * 0.6), int(plot.right()), int(center_y - half_h * 0.6))
        painter.drawLine(int(plot.left()), int(center_y + half_h * 0.6), int(plot.right()), int(center_y + half_h * 0.6))

        # Center baseline
        painter.setPen(QPen(QColor(148, 163, 184, 58), 1.0, Qt.DashLine))
        painter.drawLine(int(plot.left()), int(center_y), int(plot.right()), int(center_y))

        ordered = np.concatenate([
            self._data[self._write_pos:],
            self._data[:self._write_pos],
        ])
        ordered = np.clip(ordered, -1.0, 1.0)
        if len(ordered) < 2:
            return

        if float(np.max(np.abs(ordered))) < 1e-4:
            painter.setPen(QColor(100, 116, 139))
            font = QFont("Segoe UI Variable Text")
            font.setPixelSize(11)
            painter.setFont(font)
            painter.drawText(plot, Qt.AlignCenter, "Awaiting audio signal")
            return

        # Build smooth waveform line + translucent glow fill
        line_path = QPainterPath()
        fill_path = QPainterPath()
        denom = max(1, len(ordered) - 1)
        for i, val in enumerate(ordered):
            x = plot.left() + (i / denom) * plot.width()
            y = center_y - float(val) * half_h
            if i == 0:
                line_path.moveTo(x, y)
                fill_path.moveTo(x, center_y)
                fill_path.lineTo(x, y)
            else:
                line_path.lineTo(x, y)
                fill_path.lineTo(x, y)
        fill_path.lineTo(plot.right(), center_y)
        fill_path.closeSubpath()

        fill_grad = QLinearGradient(0, plot.top(), 0, plot.bottom())
        fill_grad.setColorAt(0.0, QColor(56, 189, 248, 70))
        fill_grad.setColorAt(0.5, QColor(56, 189, 248, 14))
        fill_grad.setColorAt(1.0, QColor(56, 189, 248, 70))
        painter.fillPath(fill_path, QBrush(fill_grad))

        painter.setPen(QPen(QColor(56, 189, 248, 230), 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPath(line_path)


class PitchGraphWidget(QWidget):
    """Real-time pitch tracking graph with dedicated non-overlapping axis gutter."""

    def __init__(self, history_size=50, parent=None):
        """Initialize pitch graph widget.

        Args:
            history_size: Number of pitch points to display
            parent: Parent widget
        """
        super().__init__(parent)
        self.setMinimumHeight(136)
        self.setMaximumHeight(190)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        self._history_size = history_size
        self._frequencies = []
        self._confidences = []
        self._notes = []

    def add_pitch(self, frequency: float, confidence: float, note: str):
        """Add a pitch point to the graph.

        Args:
            frequency: Frequency in Hz
            confidence: Confidence value (0-1)
            note: Note name
        """
        self._frequencies.append(float(frequency))
        self._confidences.append(float(np.clip(confidence, 0.0, 1.0)))
        self._notes.append(note)

        if len(self._frequencies) > self._history_size:
            self._frequencies = self._frequencies[-self._history_size:]
            self._confidences = self._confidences[-self._history_size:]
            self._notes = self._notes[-self._history_size:]

        self.update()

    def clear(self):
        """Clear the graph."""
        self._frequencies.clear()
        self._confidences.clear()
        self._notes.clear()
        self.update()

    def paintEvent(self, event):
        """Paint the pitch graph with dedicated left axis column so text never overlaps curve."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        outer = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = _rounded_panel(
            painter,
            outer,
            radius=10.0,
            fill=QColor(7, 13, 26, 155),
            border=QColor(255, 255, 255, 22),
        )
        painter.setClipPath(clip)

        if not self._frequencies:
            painter.setPen(QColor(100, 116, 139))
            font = QFont("Segoe UI Variable Text")
            font.setPixelSize(11)
            painter.setFont(font)
            painter.drawText(outer.adjusted(10, 6, -10, -6), Qt.AlignCenter, "Pitch contour will appear here")
            return

        # Dedicated left axis gutter prevents Hz labels from ever overlapping the pitch curve
        gutter_w = 52.0
        axis_rect = QRectF(outer.left() + 6.0, outer.top() + 8.0, gutter_w - 8.0, outer.height() - 16.0)
        plot = QRectF(outer.left() + gutter_w, outer.top() + 12.0, max(10.0, outer.width() - gutter_w - 12.0), max(10.0, outer.height() - 24.0))

        min_freq = min(self._frequencies)
        max_freq = max(self._frequencies)
        freq_range = max_freq - min_freq
        if freq_range < 10.0:
            freq_range = 80.0
            center_freq = (min_freq + max_freq) / 2.0
            min_freq = max(0.0, center_freq - 40.0)
            max_freq = min_freq + 80.0

        # Horizontal grid lines
        painter.setPen(QPen(QColor(148, 163, 184, 34), 1.0, Qt.DotLine))
        for i in range(4):
            y = plot.top() + (i / 3.0) * plot.height()
            painter.drawLine(int(plot.left()), int(y), int(plot.right()), int(y))

        # Divider between axis gutter and plot area
        painter.setPen(QPen(QColor(255, 255, 255, 16), 1.0))
        painter.drawLine(int(plot.left()), int(plot.top() - 2), int(plot.left()), int(plot.bottom() + 2))

        # Axis labels safely contained in gutter
        painter.setPen(QColor(148, 163, 184))
        axis_font = QFont("Segoe UI Variable Text")
        axis_font.setPixelSize(10)
        painter.setFont(axis_font)
        painter.drawText(QRectF(axis_rect.left(), plot.top() - 6.0, axis_rect.width(), 14.0), Qt.AlignRight | Qt.AlignVCenter, f"{int(max_freq)} Hz")
        mid_freq = (max_freq + min_freq) / 2.0
        painter.drawText(QRectF(axis_rect.left(), plot.center().y() - 7.0, axis_rect.width(), 14.0), Qt.AlignRight | Qt.AlignVCenter, f"{int(mid_freq)}")
        painter.drawText(QRectF(axis_rect.left(), plot.bottom() - 8.0, axis_rect.width(), 14.0), Qt.AlignRight | Qt.AlignVCenter, f"{int(min_freq)} Hz")

        # Plot points
        denom = max(1, len(self._frequencies) - 1)
        points = []
        for i, (freq, conf) in enumerate(zip(self._frequencies, self._confidences)):
            if len(self._frequencies) == 1:
                x = plot.center().x()
            else:
                x = plot.left() + (i / denom) * plot.width()
            ratio = (freq - min_freq) / freq_range
            ratio = max(0.0, min(1.0, ratio))
            y = plot.bottom() - ratio * plot.height()
            points.append((x, y, conf))

        # Area fill
        if len(points) > 1:
            area = QPainterPath()
            area.moveTo(points[0][0], plot.bottom())
            for x, y, _ in points:
                area.lineTo(x, y)
            area.lineTo(points[-1][0], plot.bottom())
            area.closeSubpath()

            gradient = QLinearGradient(0, plot.top(), 0, plot.bottom())
            gradient.setColorAt(0.0, QColor(56, 189, 248, 72))
            gradient.setColorAt(1.0, QColor(99, 102, 241, 6))
            painter.fillPath(area, QBrush(gradient))

        # Pitch curve segments colored by confidence
        for i in range(len(points) - 1):
            x1, y1, conf1 = points[i]
            x2, y2, _ = points[i + 1]
            alpha = int(90 + conf1 * 165)
            painter.setPen(QPen(QColor(125, 211, 252, alpha), 2.4, Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(int(x1), int(y1), int(x2), int(y2))

        # Latest point dot
        lx, ly, _ = points[-1]
        painter.setBrush(QColor(56, 189, 248, 85))
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(QRectF(lx - 6.0, ly - 6.0, 12.0, 12.0))
        painter.setBrush(QColor(224, 242, 254))
        painter.drawEllipse(QRectF(lx - 3.0, ly - 3.0, 6.0, 6.0))

        # Latest note pill safely anchored inside top-right corner of plot
        latest_note = self._notes[-1] if self._notes else ""
        if latest_note and plot.width() > 90:
            badge_font = QFont("Segoe UI Variable Text")
            badge_font.setPixelSize(10)
            badge_font.setBold(True)
            fm = QFontMetrics(badge_font)
            bw = max(28.0, fm.horizontalAdvance(latest_note) + 14.0)
            badge_rect = QRectF(plot.right() - bw - 2.0, plot.top() - 4.0, bw, 18.0)
            _rounded_panel(
                painter,
                badge_rect,
                radius=6.0,
                fill=QColor(15, 23, 42, 210),
                border=QColor(56, 189, 248, 120),
            )
            painter.setPen(QColor(224, 242, 254))
            painter.setFont(badge_font)
            painter.drawText(badge_rect, Qt.AlignCenter, latest_note)


class LevelMeterWidget(QWidget):
    """Sleek horizontal studio input level meter with smooth peak hold."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(10)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._level = 0.0
        self._peak = 0.0

    def set_level(self, rms: float):
        """Update meter from RMS input amplitude (typically 0.0 to ~0.35+)."""
        try:
            val = float(rms)
        except (TypeError, ValueError):
            val = 0.0
        if not np.isfinite(val) or val <= 0.0:
            normalized = 0.0
        else:
            # Perceptual compression so quiet vocal signals remain clearly visible
            normalized = float(np.clip(np.sqrt(min(val, 0.5) / 0.5), 0.0, 1.0))

        self._level = 0.55 * normalized + 0.45 * self._level
        if normalized >= self._peak:
            self._peak = normalized
        else:
            self._peak = max(self._level, self._peak * 0.92)
        self.update()

    def clear(self):
        """Reset meter to zero."""
        self._level = 0.0
        self._peak = 0.0
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        outer = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = _rounded_panel(
            painter,
            outer,
            radius=5.0,
            fill=QColor(7, 13, 26, 175),
            border=QColor(255, 255, 255, 20),
        )
        painter.setClipPath(clip)

        inner = outer.adjusted(1.5, 1.5, -1.5, -1.5)
        if self._level > 0.005 and inner.width() > 2:
            fill_w = inner.width() * self._level
            bar_rect = QRectF(inner.left(), inner.top(), fill_w, inner.height())
            grad = QLinearGradient(inner.left(), 0, inner.right(), 0)
            grad.setColorAt(0.0, QColor(16, 185, 129))
            grad.setColorAt(0.68, QColor(56, 189, 248))
            grad.setColorAt(0.86, QColor(251, 191, 36))
            grad.setColorAt(1.0, QColor(239, 68, 68))
            bar_path = QPainterPath()
            bar_path.addRoundedRect(bar_rect, 3.5, 3.5)
            painter.fillPath(bar_path, QBrush(grad))

        if self._peak > 0.02 and inner.width() > 4:
            px = inner.left() + inner.width() * self._peak
            painter.setPen(QPen(QColor(248, 250, 252, 210), 1.5))
            painter.drawLine(int(px), int(inner.top()), int(px), int(inner.bottom()))


class KeyIndicatorWidget(QWidget):
    """Musical key indicator with non-overlapping stacked bands and auto-fit text."""

    def __init__(self, parent=None):
        """Initialize key indicator widget.

        Args:
            parent: Parent widget
        """
        super().__init__(parent)
        self.setMinimumHeight(74)
        self.setMaximumHeight(96)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        self._key = None
        self._mode = None
        self._confidence = 0.0
        self._uncertain = True

    def update_key(self, key: str, mode: str, confidence: float, uncertain: bool):
        """Update the key display."""
        self._key = key
        self._mode = mode
        self._confidence = float(np.clip(confidence, 0.0, 1.0)) if confidence is not None else 0.0
        self._uncertain = uncertain
        self.update()

    def clear(self):
        """Clear the display."""
        self._key = None
        self._mode = None
        self._confidence = 0.0
        self._uncertain = True
        self.update()

    def paintEvent(self, event):
        """Paint the key indicator with guaranteed vertical separation."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        outer = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self._uncertain or self._key is None:
            fill = QColor(7, 13, 26, 145)
            border = QColor(255, 255, 255, 22)
            accent = QColor(148, 163, 184)
        elif self._confidence > 0.7:
            fill = QColor(6, 78, 59, 88)
            border = QColor(52, 211, 153, 95)
            accent = QColor(110, 231, 183)
        elif self._confidence > 0.5:
            fill = QColor(120, 53, 15, 76)
            border = QColor(251, 191, 36, 95)
            accent = QColor(253, 230, 138)
        else:
            fill = QColor(127, 29, 29, 76)
            border = QColor(248, 113, 113, 95)
            accent = QColor(254, 202, 202)

        _rounded_panel(painter, outer, radius=10.0, fill=fill, border=border)

        content = outer.adjusted(10.0, 8.0, -10.0, -8.0)
        if self._key is None or self._uncertain:
            painter.setPen(QColor(148, 163, 184))
            font = QFont("Segoe UI Variable Text")
            font.setPixelSize(12)
            painter.setFont(font)
            painter.drawText(content, Qt.AlignCenter, "Detecting...")
            return

        # Strict non-overlapping vertical bands (top 60% value, bottom 40% confidence)
        top_band = QRectF(content.left(), content.top(), content.width(), content.height() * 0.58)
        bottom_band = QRectF(content.left(), content.top() + content.height() * 0.60, content.width(), content.height() * 0.40)

        key_text = f"{self._key} {self._mode}" if self._mode else str(self._key)
        painter.setPen(accent)
        painter.setFont(_fit_font(20, 12, True, key_text, top_band.width()))
        painter.drawText(top_band, Qt.AlignCenter, key_text)

        painter.setPen(QColor(203, 213, 225, 205))
        conf_text = f"{self._confidence:.0%} conf."
        painter.setFont(_fit_font(11, 9, False, conf_text, bottom_band.width()))
        painter.drawText(bottom_band, Qt.AlignCenter, conf_text)


class TempoIndicatorWidget(QWidget):
    """Tempo indicator with non-overlapping beat pulse badge and auto-fit BPM text."""

    def __init__(self, parent=None):
        """Initialize tempo indicator widget."""
        super().__init__(parent)
        self.setMinimumHeight(74)
        self.setMaximumHeight(96)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        self._bpm = None
        self._confidence = 0.0
        self._beat_phase = 0

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._update_beat)

    def update_tempo(self, bpm: float, confidence: float):
        """Update the tempo display."""
        self._bpm = bpm
        self._confidence = float(np.clip(confidence, 0.0, 1.0)) if confidence is not None else 0.0

        if bpm and bpm > 20 and self._confidence > 0.5:
            interval = max(180, int(60000 / bpm))
            if not self._timer.isActive() or self._timer.interval() != interval:
                self._timer.start(interval)
        else:
            self._timer.stop()

        self.update()

    def clear(self):
        """Clear the display."""
        self._bpm = None
        self._confidence = 0.0
        self._beat_phase = 0
        self._timer.stop()
        self.update()

    def _update_beat(self):
        """Update beat animation phase."""
        self._beat_phase = (self._beat_phase + 1) % 2
        self.update()

    def paintEvent(self, event):
        """Paint the tempo indicator with clear space for BPM, confidence, and beat dot."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        outer = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self._bpm is None or self._confidence < 0.3:
            fill = QColor(7, 13, 26, 145)
            border = QColor(255, 255, 255, 22)
        else:
            fill = QColor(49, 46, 129, 86)
            border = QColor(167, 139, 250, 96)

        _rounded_panel(painter, outer, radius=10.0, fill=fill, border=border)

        content = outer.adjusted(10.0, 8.0, -10.0, -8.0)
        if self._bpm is None:
            painter.setPen(QColor(148, 163, 184))
            font = QFont("Segoe UI Variable Text")
            font.setPixelSize(12)
            painter.setFont(font)
            painter.drawText(content, Qt.AlignCenter, "Detecting...")
            return

        # Reserve compact right column for beat indicator only when active
        show_beat = self._confidence > 0.5
        beat_col = 22.0 if show_beat else 0.0
        text_area = QRectF(content.left(), content.top(), max(40.0, content.width() - beat_col), content.height())

        top_band = QRectF(text_area.left(), text_area.top(), text_area.width(), text_area.height() * 0.58)
        bottom_band = QRectF(text_area.left(), text_area.top() + text_area.height() * 0.60, text_area.width(), text_area.height() * 0.40)

        bpm_text = f"{int(round(self._bpm))} BPM"
        painter.setPen(QColor(221, 214, 254))
        painter.setFont(_fit_font(20, 12, True, bpm_text, top_band.width()))
        painter.drawText(top_band, Qt.AlignCenter, bpm_text)

        painter.setPen(QColor(203, 213, 225, 205))
        conf_text = f"{self._confidence:.0%} conf."
        painter.setFont(_fit_font(11, 9, False, conf_text, bottom_band.width()))
        painter.drawText(bottom_band, Qt.AlignCenter, conf_text)

        if show_beat:
            cx = content.right() - beat_col * 0.42
            cy = content.center().y()
            r = 6.5 if self._beat_phase == 0 else 4.5
            painter.setBrush(QBrush(QColor(167, 139, 250, 175 if self._beat_phase == 0 else 95)))
            painter.setPen(QPen(QColor(221, 214, 254, 200), 1.4))
            painter.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))


class PerformanceMonitor(QWidget):
    """Compact grid of aligned audio performance telemetry tiles."""

    def __init__(self, parent=None):
        """Initialize performance monitor."""
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(8)

        self._latency_label = self._add_tile(grid, 0, "LATENCY", "—")
        self._cpu_label = self._add_tile(grid, 1, "LOAD", "—")
        self._drops_label = self._add_tile(grid, 2, "DROPS", "0")

        for col in range(3):
            grid.setColumnStretch(col, 1)

    @staticmethod
    def _add_tile(grid: QGridLayout, column: int, caption: str, initial: str) -> QLabel:
        tile = QFrame()
        tile.setObjectName("metricTile")
        tile.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        layout = QVBoxLayout(tile)
        layout.setContentsMargins(8, 7, 8, 7)
        layout.setSpacing(2)

        cap = QLabel(caption)
        cap.setObjectName("metricCaption")
        cap.setAlignment(Qt.AlignCenter)

        val = QLabel(initial)
        val.setObjectName("metricValue")
        val.setAlignment(Qt.AlignCenter)
        val.setStyleSheet("font-size: 13px; font-weight: 600; color: #e2e8f0;")

        layout.addWidget(cap)
        layout.addWidget(val)
        grid.addWidget(tile, 0, column)
        return val

    def update_metrics(self, latency_ms: float, cpu_percent: float, drops: int):
        """Update performance metrics."""
        self._latency_label.setText(f"{latency_ms:.1f} ms")
        self._latency_label.setStyleSheet("font-size: 13px; font-weight: 600; color: #7dd3fc;")

        if cpu_percent > 80:
            cpu_color = "#f87171"
        elif cpu_percent > 60:
            cpu_color = "#fbbf24"
        else:
            cpu_color = "#6ee7b7"

        self._cpu_label.setText(f"{cpu_percent:.0f}%")
        self._cpu_label.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {cpu_color};")

        if drops > 0:
            self._drops_label.setText(str(drops))
            self._drops_label.setStyleSheet("font-size: 13px; font-weight: 600; color: #f87171;")
        else:
            self._drops_label.setText("0")
            self._drops_label.setStyleSheet("font-size: 13px; font-weight: 600; color: #cbd5e1;")
