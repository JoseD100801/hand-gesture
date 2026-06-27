"""
GestureOS — media_hub_qt.py  v4.0
===================================
Hub de presentación reescrito con PyQt6 para rendimiento 60 FPS real.

MEJORAS v4.0 sobre v2.0 (OpenCV):
  - OSCListenerThread: OSC en hilo separado con señales Qt (sin locks manuales)
  - MediaLoader: carga de imágenes y PDFs en background (sin bloquear UI)
  - VideoThread: frames de video en hilo propio (sin bloquear renderizado)
  - QGraphicsScene con capas independientes (Background, Annotation, Spotlight)
  - Canvas de anotaciones gestuales (POINTING=dibujar, PEACE=borrar)
  - Zoom MONOBRAQUIAL por altura de muñeca (más robusto que bimanual)
  - Zoom BIMANUAL preservado como alternativa (Clutch Anchor doble Pinch)
  - Dead zone de 10px: micro-temblores ignorados en cursor
  - Grace period 150ms: objeto no se suelta si tracking se pierde brevemente
  - DwellRingItem animado con QPainter nativo

Uso:
  python media_hub_qt.py
  python media_hub_qt.py --dual-monitor
  python media_hub_qt.py --profile default
  (gesture_engine.py debe correr en paralelo en otra terminal)

Fallback automático a media_hub.py si PyQt6 no está instalado.
"""

import sys
import os
import time
import math
import threading
import argparse
import collections
from pathlib import Path

# ── Verificar PyQt6 ──────────────────────────────────────────────────────────
try:
    from PyQt6.QtWidgets import (
        QApplication, QMainWindow, QGraphicsView, QGraphicsScene,
        QGraphicsItem, QGraphicsPixmapItem, QGraphicsEllipseItem,
        QGraphicsRectItem, QSplashScreen, QLabel
    )
    from PyQt6.QtCore import (
        Qt, QThread, pyqtSignal, QPointF, QRectF, QTimer,
        QPropertyAnimation, QEasingCurve, QSize, QObject
    )
    from PyQt6.QtGui import (
        QPixmap, QImage, QPainter, QPen, QBrush, QColor,
        QPainterPath, QFont, QLinearGradient, QRadialGradient,
        QFontDatabase, QKeyEvent
    )
    PYQT6_OK = True
except ImportError:
    PYQT6_OK = False
    print("[WARN] PyQt6 no instalado. Instalando: pip install PyQt6")
    print("[INFO] Ejecuta de nuevo tras la instalación.")

# ── OpenCV y NumPy ───────────────────────────────────────────────────────────
import cv2
import numpy as np

# ── OSC ─────────────────────────────────────────────────────────────────────
try:
    from pythonosc.dispatcher import Dispatcher
    from pythonosc import osc_server
    OSC_OK = True
except ImportError:
    OSC_OK = False
    print("[WARN] python-osc no instalado: pip install python-osc")

# ── Módulos internos ─────────────────────────────────────────────────────────
try:
    from document_converter import convert_document, get_file_hash_path
    DOC_CONV_OK = True
except ImportError:
    DOC_CONV_OK = False

try:
    from dual_monitor import DualMonitorManager
    DUAL_OK = True
except ImportError:
    DUAL_OK = False

try:
    from gesture_profile import GestureProfile
    PROFILE_OK = True
except ImportError:
    PROFILE_OK = False

# ── Configuración global ─────────────────────────────────────────────────────
OSC_HOST        = "127.0.0.1"
OSC_PORT        = 7000
WIN_W           = 1280
WIN_H           = 720
LERP_T          = 0.14
DWELL_TIME      = 1.5       # segundos para dwell selection
CARD_W_HOME     = 230
CARD_H_HOME     = 210
CARD_SPACING_H  = 270
CARD_SPACING_C  = 360
SWIPE_CD        = 0.40
DEAD_ZONE_PX    = 10        # píxeles: movimientos menores se ignoran
GRACE_MS        = 150       # ms de gracia al perder tracking

MEDIA_ROOT = "media"
MEDIA_DIRS = {
    "images": os.path.join(MEDIA_ROOT, "images"),
    "slides": os.path.join(MEDIA_ROOT, "slides"),
    "docs":   os.path.join(MEDIA_ROOT, "docs"),
    "videos": os.path.join(MEDIA_ROOT, "videos"),
}
IMG_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
VID_EXTS = {".mp4", ".avi", ".mov", ".mkv"}
DOC_EXTS = {".pdf", ".pptx", ".ppt", ".docx", ".doc"}

SCREEN_HOME    = "HOME"
SCREEN_GALLERY = "GALLERY"
SCREEN_SLIDES  = "SLIDES"
SCREEN_DOCS    = "DOCS"
SCREEN_VIDEOS  = "VIDEOS"
SCREEN_FOCUS   = "FOCUS"

HOME_TILES = [
    {"key": "images", "label": "GALERÍA",       "icon": "🖼", "color": QColor(40, 120, 200)},
    {"key": "slides", "label": "DIAPOSITIVAS",  "icon": "📊", "color": QColor(140, 50,  180)},
    {"key": "docs",   "label": "DOCUMENTOS",    "icon": "📄", "color": QColor(30,  160, 80)},
    {"key": "videos", "label": "VIDEOS",        "icon": "🎬", "color": QColor(200, 80,  30)},
]


# ═══════════════════════════════════════════════════════════════════════════════
# HILO OSC — recibe paquetes de gesture_engine.py
# ═══════════════════════════════════════════════════════════════════════════════

class OSCListenerThread(QThread):
    """
    Escucha el servidor OSC en su propio QThread.
    Emite señales Qt thread-safe al hilo principal.
    Elimina el threading.Lock() manual del hub anterior.
    """
    gesture_received = pyqtSignal(
        int,    # hands_count
        str,    # left_gesture
        float,  # lx
        float,  # ly
        str,    # right_gesture
        float,  # rx
        float,  # ry
        float,  # bimanual_dist
        float,  # bimanual_angle
        str,    # composite
        int,    # left_anchor
    )

    def __init__(self, host=OSC_HOST, port=OSC_PORT):
        super().__init__()
        self.host = host
        self.port = port
        self._server = None
        self._data = {
            "hands": 0, "lx": 0.5, "ly": 0.5, "lg": "NONE",
            "rx": 0.5, "ry": 0.5, "rg": "NONE",
            "bd": 0.0, "ba": 0.0, "composite": "L_NONE_R_NONE", "anchor": 0,
        }
        self._lock = threading.Lock()
        self._emit_timer = None

    def _make_handler(self, key):
        def handler(addr, *args):
            with self._lock:
                self._data[key] = args[0] if args else 0
        return handler

    def run(self):
        if not OSC_OK:
            print("[OSC] python-osc no disponible — sin señal gestual.")
            return
        d = Dispatcher()
        d.map("/gesture/hands_count",    self._make_handler("hands"))
        d.map("/gesture/left/state",     self._make_handler("lg"))
        d.map("/gesture/left/cx",        self._make_handler("lx"))
        d.map("/gesture/left/cy",        self._make_handler("ly"))
        d.map("/gesture/left/anchor",    self._make_handler("anchor"))
        d.map("/gesture/right/state",    self._make_handler("rg"))
        d.map("/gesture/right/cx",       self._make_handler("rx"))
        d.map("/gesture/right/cy",       self._make_handler("ry"))
        d.map("/gesture/bimanual/dist",  self._make_handler("bd"))
        d.map("/gesture/bimanual/angle", self._make_handler("ba"))
        d.map("/gesture/composite",      self._make_handler("composite"))

        # Emitir señal cada vez que llega un paquete completo
        def emit_on_rg(addr, *args):
            with self._lock:
                self._data["rg"] = args[0] if args else "NONE"
                d_copy = dict(self._data)
            self.gesture_received.emit(
                int(d_copy["hands"]),
                str(d_copy["lg"]),  float(d_copy["lx"]), float(d_copy["ly"]),
                str(d_copy["rg"]),  float(d_copy["rx"]), float(d_copy["ry"]),
                float(d_copy["bd"]), float(d_copy["ba"]),
                str(d_copy["composite"]), int(d_copy["anchor"]),
            )
        d.map("/gesture/right/state", emit_on_rg)

        self._server = osc_server.ThreadingOSCUDPServer((self.host, self.port), d)
        print(f"[OSC] Escuchando en {self.host}:{self.port}")
        self._server.serve_forever()

    def stop(self):
        if self._server:
            self._server.shutdown()


# ═══════════════════════════════════════════════════════════════════════════════
# HILO VIDEO — decodifica frames sin bloquear UI
# ═══════════════════════════════════════════════════════════════════════════════

class VideoThread(QThread):
    """Decodifica frames de video en hilo separado. Emite QPixmap listo."""
    frame_ready   = pyqtSignal(QPixmap)
    progress_tick = pyqtSignal(float, float)   # posicion_seg, duracion_seg

    def __init__(self):
        super().__init__()
        self._path    = None
        self._playing = False
        self._seek_to = None   # segundos objetivo de seek
        self._cap     = None
        self._stop    = False
        self._lock    = threading.Lock()

    def open(self, path: str):
        with self._lock:
            self._path    = path
            self._playing = True
            self._seek_to = None
            self._stop    = False
        if not self.isRunning():
            self.start()

    def toggle_play_pause(self):
        with self._lock:
            self._playing = not self._playing

    def seek(self, seconds: float):
        with self._lock:
            self._seek_to = seconds

    def close_video(self):
        with self._lock:
            self._stop = True

    def run(self):
        while True:
            with self._lock:
                path  = self._path
                stop  = self._stop
            if stop or path is None:
                break

            self._cap = cv2.VideoCapture(path)
            fps   = self._cap.get(cv2.CAP_PROP_FPS) or 30
            total = self._cap.get(cv2.CAP_PROP_FRAME_COUNT)
            dur   = total / fps

            while self._cap.isOpened():
                with self._lock:
                    playing  = self._playing
                    seek_to  = self._seek_to
                    stop     = self._stop
                    self._seek_to = None

                if stop:
                    break

                if seek_to is not None:
                    frame_target = int(seek_to * fps)
                    self._cap.set(cv2.CAP_PROP_POS_FRAMES, frame_target)

                if not playing:
                    time.sleep(0.033)
                    continue

                ret, frame = self._cap.read()
                if not ret:
                    self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue

                # Convertir BGR → RGB → QPixmap
                rgb   = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                h, w  = rgb.shape[:2]
                qimg  = QImage(rgb.data, w, h, w * 3, QImage.Format.Format_RGB888)
                px    = QPixmap.fromImage(qimg)
                self.frame_ready.emit(px)

                pos_s = self._cap.get(cv2.CAP_PROP_POS_FRAMES) / fps
                self.progress_tick.emit(pos_s, dur)

                time.sleep(1.0 / fps)

            if self._cap:
                self._cap.release()
                self._cap = None

            with self._lock:
                if not self._stop:
                    time.sleep(0.1)  # espera hasta que se cargue otro video
                else:
                    break


# ═══════════════════════════════════════════════════════════════════════════════
# HILO MEDIA LOADER — carga imágenes y PDFs en background
# ═══════════════════════════════════════════════════════════════════════════════

class MediaLoader(QThread):
    """Carga o convierte documentos en background. Emite cuando termina."""
    document_ready = pyqtSignal(str, list)    # path, lista de rutas de páginas
    image_ready    = pyqtSignal(str, QPixmap) # path, pixmap

    def __init__(self):
        super().__init__()
        self._queue = collections.deque()
        self._lock  = threading.Lock()
        self._stop  = False

    def load_document(self, path: str):
        with self._lock:
            self._queue.append(("doc", path))
        if not self.isRunning():
            self.start()

    def load_image(self, path: str):
        with self._lock:
            self._queue.append(("img", path))
        if not self.isRunning():
            self.start()

    def run(self):
        while not self._stop:
            with self._lock:
                task = self._queue.popleft() if self._queue else None

            if task is None:
                time.sleep(0.05)
                continue

            kind, path = task
            if kind == "doc":
                try:
                    pages = convert_document(path) if DOC_CONV_OK else []
                    self.document_ready.emit(path, pages)
                except Exception as e:
                    print(f"[MediaLoader][ERROR] {e}")
                    self.document_ready.emit(path, [])
            elif kind == "img":
                img = cv2.imread(path)
                if img is not None:
                    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                    h, w = rgb.shape[:2]
                    qi  = QImage(rgb.data, w, h, w * 3, QImage.Format.Format_RGB888)
                    px  = QPixmap.fromImage(qi)
                    self.image_ready.emit(path, px)

    def stop_loader(self):
        self._stop = True


# ═══════════════════════════════════════════════════════════════════════════════
# FILTRO DEBOUNCER — reutilizado del hub anterior
# ═══════════════════════════════════════════════════════════════════════════════

class GestureDebouncer:
    def __init__(self, threshold=4):
        self.threshold  = threshold
        self.active     = "NONE"
        self.candidate  = "NONE"
        self.counter    = 0

    def update(self, new_g: str) -> str:
        if new_g == self.active:
            self.candidate = new_g
            self.counter   = 0
            return self.active
        if new_g == self.candidate:
            self.counter += 1
            if self.counter >= self.threshold:
                self.active  = new_g
                self.counter = 0
        else:
            self.candidate = new_g
            self.counter   = 1
        return self.active


# ═══════════════════════════════════════════════════════════════════════════════
# ITEMS GRÁFICOS PERSONALIZADOS
# ═══════════════════════════════════════════════════════════════════════════════

class AnnotationLayer(QGraphicsItem):
    """
    Capa de anotaciones vectoriales superpuesta sobre el contenido.
    POINTING = dibujar, PEACE = borrar último trazo, OPEN_PALM sostenido = limpiar.
    """
    def __init__(self, w=WIN_W, h=WIN_H):
        super().__init__()
        self.W = w
        self.H = h
        self.setZValue(10)
        self.setAcceptHoverEvents(False)

        self.strokes: list[tuple[QPainterPath, QColor, float]] = []
        self.current_path: QPainterPath | None = None
        self.current_color = QColor(255, 80, 0)   # naranja por defecto
        self.stroke_width  = 3.0
        self._colors = [
            QColor(255, 80, 0),
            QColor(0, 200, 255),
            QColor(80, 255, 0),
            QColor(255, 220, 0),
            QColor(220, 0, 255),
        ]
        self._color_idx = 0

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0, self.W, self.H)

    def paint(self, painter: QPainter, option, widget=None):
        for path, color, width in self.strokes:
            pen = QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)

        if self.current_path:
            pen = QPen(self.current_color, self.stroke_width,
                       Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.drawPath(self.current_path)

    def start_stroke(self, x: float, y: float):
        self.current_path = QPainterPath(QPointF(x, y))
        self.update()

    def continue_stroke(self, x: float, y: float):
        if self.current_path:
            self.current_path.lineTo(QPointF(x, y))
            self.update()

    def end_stroke(self):
        if self.current_path and not self.current_path.isEmpty():
            self.strokes.append((self.current_path, self.current_color, self.stroke_width))
        self.current_path = None
        self.update()

    def undo_last(self):
        if self.strokes:
            self.strokes.pop()
            self.update()

    def clear_all(self):
        self.strokes.clear()
        self.current_path = None
        self.update()

    def next_color(self):
        self._color_idx = (self._color_idx + 1) % len(self._colors)
        self.current_color = self._colors[self._color_idx]

    def is_empty(self) -> bool:
        return len(self.strokes) == 0 and self.current_path is None


class SpotlightItem(QGraphicsItem):
    """
    Cursor gestual: punto de color + anillo de dwell animado.
    Se posiciona en coordenadas de escena (píxeles).
    """
    def __init__(self):
        super().__init__()
        self.setZValue(20)
        self.px       = 0.0
        self.py       = 0.0
        self.gesture  = "NONE"
        self.dwell_p  = 0.0      # 0.0 → 1.0
        self.visible_cursor = False

        # Colores por gesto
        self._colors = {
            "PINCH":    QColor(60,  255, 100),
            "SWIPE_L":  QColor(220, 60,  220),
            "SWIPE_R":  QColor(220, 60,  220),
            "SWIPE_U":  QColor(220, 60,  220),
            "SWIPE_D":  QColor(220, 60,  220),
            "GRAB":     QColor(220, 160, 30),
            "POINTING": QColor(255, 200, 0),
            "PEACE":    QColor(0,   255, 180),
            "SPREAD":   QColor(80,  80,  220),
            "NONE":     QColor(0,   150, 255),
        }

    def boundingRect(self) -> QRectF:
        return QRectF(-40, -40, 80, 80)

    def update_position(self, x: float, y: float, gesture: str, dwell_p: float):
        self.prepareGeometryChange()
        self.px      = x
        self.py      = y
        self.gesture = gesture
        self.dwell_p = dwell_p
        self.visible_cursor = True
        self.setPos(x, y)
        self.update()

    def paint(self, painter: QPainter, option, widget=None):
        if not self.visible_cursor:
            return

        col = self._colors.get(self.gesture, self._colors["NONE"])

        if self.gesture == "PINCH":
            painter.setPen(QPen(col, 2))
            painter.setBrush(col)
            painter.drawEllipse(-7, -7, 14, 14)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(-16, -16, 32, 32)
            painter.setPen(QPen(col, 1))
            painter.drawEllipse(-24, -24, 48, 48)

        elif self.gesture == "POINTING":
            # Cruz estilo spotlight láser
            painter.setPen(QPen(col, 2, Qt.PenStyle.SolidLine))
            painter.setBrush(col)
            painter.drawEllipse(-10, -10, 20, 20)
            painter.setPen(QPen(col, 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(-20, -20, 40, 40)
            painter.drawLine(-25, 0, 25, 0)
            painter.drawLine(0, -25, 0, 25)

        elif self.gesture in ("GRAB",):
            painter.setPen(QPen(col, 3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(-14, -14, 28, 28)
            painter.setBrush(col)
            painter.drawEllipse(-5, -5, 10, 10)

        else:
            painter.setPen(QPen(col, 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(-13, -13, 26, 26)
            painter.setBrush(col)
            painter.drawEllipse(-2, -2, 4, 4)

        # Anillo de dwell
        if self.dwell_p > 0.04:
            r = 28
            angle_span = int(360 * 16 * self.dwell_p)  # Qt usa 1/16 de grado
            t = self.dwell_p
            dwell_col = QColor(
                int(50 * (1 - t)),
                int(200 * t + 100 * (1 - t)),
                int(255 * (1 - t))
            )
            pen = QPen(dwell_col, 3)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawArc(-r, -r, r * 2, r * 2, 90 * 16, -angle_span)


# ═══════════════════════════════════════════════════════════════════════════════
# ESCENA PRINCIPAL
# ═══════════════════════════════════════════════════════════════════════════════

class GestureOSScene(QGraphicsScene):
    """
    Escena de QGraphicsScene con 3 capas:
      - BackgroundLayer: slides, imágenes, videos (QGraphicsPixmapItem)
      - AnnotationLayer: dibujo libre vectorial
      - SpotlightLayer: cursor gestual + dwell ring

    Gestiona también toda la lógica de estado de navegación.
    """

    # Señal para que la ventana muestre mensajes de estado
    status_message = pyqtSignal(str)

    def __init__(self, dual_monitor=None):
        super().__init__(0, 0, WIN_W, WIN_H)
        self.dual_monitor = dual_monitor

        # ── Estado de navegación ─────────────────────────────────────────────
        self.screen       = SCREEN_HOME
        self.section_key  = None
        self.sections     = {}
        self.section_items= []
        self.focus_item   = None

        # Scroll
        self.home_scroll_t = 0.0
        self.home_scroll_c = 0.0
        self.home_focused  = 0
        self.car_scroll_t  = 0.0
        self.car_scroll_c  = 0.0
        self.car_focused   = 0

        # Dwell
        self.dwell_tile    = -1
        self.dwell_start_t = 0.0
        self.dwell_progress= 0.0
        self.dwell_triggered = False

        # Hover debounce de cursor
        self.cursor_hover_tile    = -1
        self.cursor_hover_start_t = 0.0

        # Back gesture
        self.back_start_t    = 0.0
        self.back_triggered  = False

        # Transformaciones FOCUS
        self.tgt_ox = 0.0;  self.cur_ox = 0.0
        self.tgt_oy = 0.0;  self.cur_oy = 0.0
        self.tgt_scale = 1.0; self.cur_scale = 1.0
        self.tgt_rot = 0.0;   self.cur_rot   = 0.0

        # Zoom bimanual
        self.bm_zooming    = False
        self.bm_start_dist = 0.2
        self.bm_start_scale= 1.0
        self.bm_start_angle= 0.0
        self.bm_start_rot  = 0.0

        # Zoom monobraquial (por altura de muñeca)
        self.wrist_zoom_active = False
        self.wrist_zoom_y0     = 0.5   # y normalizada de muñeca al inicio
        self.wrist_zoom_scale0 = 1.0   # escala al inicio del wrist-zoom
        WRIST_ZOOM_SENS        = 2.5
        self.WRIST_ZOOM_SENS   = WRIST_ZOOM_SENS

        # Clutch
        self.clutch_mode  = "NONE"
        self.clutch_lx    = 0.5
        self.clutch_ly    = 0.5
        self.clutch_sx    = 0.0   # scroll base
        self.clutch_ox    = 0.0   # ox base
        self.clutch_oy    = 0.0   # oy base

        # Cooldowns
        self.last_swipe    = 0.0
        self.last_action   = 0.0

        # Anotaciones
        self.annotating       = False
        self.annotation_clear_t = 0.0

        # Video
        self.video_progress    = 0.0
        self.video_duration    = 1.0
        self.video_playing     = False
        self.video_seek_lx     = 0.5
        self.video_seeking     = False

        # Debounce de gestos
        self.lg_db = GestureDebouncer(4)
        self.rg_db = GestureDebouncer(4)
        self.prev_lg = "NONE"
        self.prev_rg = "NONE"

        # Grace period para tracking
        self.last_hand_t  = 0.0
        self.last_rx      = 0.5
        self.last_ry      = 0.5

        # Estado OSC activo
        self.osc_ok       = False
        self.last_osc_t   = 0.0

        # Freeze
        self.frozen        = False
        self.frozen_pixmap: QPixmap | None = None

        # Carga de docs pendientes
        self._pending_docs: dict[str, bool] = {}   # path → loading

        # ── Capas gráficas ───────────────────────────────────────────────────
        self.bg_item   = QGraphicsPixmapItem()
        self.bg_item.setZValue(0)
        self.addItem(self.bg_item)

        self.annotation_layer = AnnotationLayer(WIN_W, WIN_H)
        self.addItem(self.annotation_layer)

        self.spotlight = SpotlightItem()
        self.addItem(self.spotlight)

        # ── Imagen de fondo de HOME (degradado) ──────────────────────────────
        self._home_bg_px = self._make_gradient_pixmap()

        # ── Timer de renderizado (60 Hz) ─────────────────────────────────────
        self._render_timer = QTimer()
        self._render_timer.timeout.connect(self._render_frame)
        self._render_timer.start(16)   # ~60 FPS

        self._last_render_t = time.time()

    # ── Utilidades ───────────────────────────────────────────────────────────

    def _make_gradient_pixmap(self) -> QPixmap:
        px = QPixmap(WIN_W, WIN_H)
        p  = QPainter(px)
        grad = QLinearGradient(0, 0, 0, WIN_H)
        grad.setColorAt(0.0, QColor(14, 10, 24))
        grad.setColorAt(1.0, QColor(6,  5,  10))
        p.fillRect(0, 0, WIN_W, WIN_H, QBrush(grad))
        p.end()
        return px

    def _numpy_to_pixmap(self, img_bgr: np.ndarray) -> QPixmap:
        if img_bgr is None:
            return self._home_bg_px
        rgb  = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]
        qi   = QImage(rgb.data.tobytes(), w, h, w * 3, QImage.Format.Format_RGB888)
        return QPixmap.fromImage(qi)

    def _path_to_pixmap(self, path: str) -> QPixmap | None:
        if not path or not os.path.exists(path):
            return None
        img = cv2.imread(path)
        return self._numpy_to_pixmap(img) if img is not None else None

    def load_media(self, sections: dict):
        self.sections = sections

    def on_video_frame(self, px: QPixmap):
        """Slot: recibe frames de VideoThread."""
        if self.screen == SCREEN_FOCUS and self.focus_item and \
                self.focus_item.get("type") == "VIDEO":
            if not self.frozen:
                self.bg_item.setPixmap(px)

    def on_video_progress(self, pos: float, dur: float):
        self.video_progress = pos
        self.video_duration = max(dur, 0.001)

    def on_doc_ready(self, path: str, pages: list):
        """Slot: documento convertido por MediaLoader."""
        self._pending_docs.pop(path, None)
        for item in self.section_items:
            if item.get("path") == path:
                item["pages"] = pages
                item["current_page"] = 0
                break
        if self.focus_item and self.focus_item.get("path") == path:
            self.focus_item["pages"] = pages
            self.focus_item["current_page"] = 0

    # ── Recepción de gestos OSC ──────────────────────────────────────────────

    def on_gesture(self, hands, lg_raw, lx, ly, rg_raw, rx, ry, bd, ba, composite, anchor):
        """Slot conectado a OSCListenerThread.gesture_received"""
        now = time.time()
        self.last_osc_t = now
        self.osc_ok     = True

        lg = self.lg_db.update(lg_raw)
        rg = self.rg_db.update(rg_raw)

        # Grace period: si hay tracking, actualizar posición conocida
        if hands > 0:
            self.last_hand_t = now
            if rx > 0.02:
                self.last_rx, self.last_ry = rx, ry

        lg_changed = (lg != self.prev_lg)
        rg_changed = (rg != self.prev_rg)

        # ── Spotlight / Anotación con POINTING ──────────────────────────────
        if rg == "POINTING":
            px, py = rx * WIN_W, ry * WIN_H
            if not self.annotating:
                self.annotating = True
                self.annotation_layer.start_stroke(px, py)
            else:
                self.annotation_layer.continue_stroke(px, py)
        else:
            if self.annotating:
                self.annotation_layer.end_stroke()
                self.annotating = False

        # Borrar con PEACE
        if rg == "PEACE" and rg_changed:
            self.annotation_layer.undo_last()

        # Limpiar todo con OPEN_PALM derecha sostenido
        if rg == "OPEN_PALM":
            if self.annotation_clear_t == 0.0:
                self.annotation_clear_t = now
            elif now - self.annotation_clear_t > 1.0 and not self.annotation_layer.is_empty():
                self.annotation_layer.clear_all()
                self.annotation_clear_t = 0.0
        else:
            self.annotation_clear_t = 0.0

        # ── THROW / BRING BACK ───────────────────────────────────────────────
        if composite == "L_GRAB_R_SWIPE_R" and self.dual_monitor:
            self.dual_monitor.throw_to_secondary()
        if composite == "L_GRAB_R_SWIPE_L" and self.dual_monitor:
            self.dual_monitor.bring_back()
        if composite == "L_GRAB_R_OPEN_PALM":
            self._toggle_freeze()

        # ── Lógica de pantalla ───────────────────────────────────────────────
        swipe_l = (lg == "SWIPE_L" and lg_changed) or (rg == "SWIPE_L" and rg_changed)
        swipe_r = (lg == "SWIPE_R" and lg_changed) or (rg == "SWIPE_R" and rg_changed)
        swipe_u = (lg == "SWIPE_U" and lg_changed) or (rg == "SWIPE_U" and rg_changed)
        swipe_d = (lg == "SWIPE_D" and lg_changed) or (rg == "SWIPE_D" and rg_changed)

        if self.screen == SCREEN_HOME:
            self._handle_home(lg, rg, lx, rx, rg_changed, swipe_u, swipe_d)
        elif self.screen in (SCREEN_GALLERY, SCREEN_SLIDES, SCREEN_DOCS, SCREEN_VIDEOS):
            self._handle_carousel(lg, rg, lx, ly, rx, ry, lg_changed, rg_changed,
                                  swipe_l, swipe_r, swipe_u, swipe_d, now)
        elif self.screen == SCREEN_FOCUS:
            self._handle_focus(lg, rg, lx, ly, rx, ry, bd, ba, hands,
                               lg_changed, rg_changed,
                               swipe_l, swipe_r, swipe_u, swipe_d, now)

        # ── Dwell selection ──────────────────────────────────────────────────
        self._update_dwell(rx, ry, now)

        # ── Cursor ──────────────────────────────────────────────────────────
        self.spotlight.update_position(rx * WIN_W, ry * WIN_H, rg, self.dwell_progress)

        self.prev_lg = lg
        self.prev_rg = rg

    # ── Manejadores por pantalla ─────────────────────────────────────────────

    def _handle_home(self, lg, rg, lx, rx, rg_changed, swipe_u, swipe_d):
        n = len(HOME_TILES)
        # Scroll con L PINCH
        if lg == "PINCH":
            if self.clutch_mode != "SCROLL":
                self.clutch_mode = "SCROLL"
                self.clutch_lx   = lx
                self.clutch_sx   = self.home_scroll_t
            else:
                self.home_scroll_t = self.clutch_sx + (lx - self.clutch_lx) * WIN_W * 1.5
        else:
            if self.clutch_mode == "SCROLL":
                self.clutch_mode = "NONE"

        max_scroll = -(n - 1) * float(CARD_SPACING_H)
        self.home_scroll_t = max(max_scroll, min(0.0, self.home_scroll_t))

        # R PINCH → abrir sección
        if rg == "PINCH" and rg_changed and self.clutch_mode != "SCROLL":
            tile = HOME_TILES[self.home_focused]
            if tile["key"] in self.sections:
                self._go_to_carousel(tile["key"])

    def _handle_carousel(self, lg, rg, lx, ly, rx, ry,
                          lg_changed, rg_changed, swipe_l, swipe_r, swipe_u, swipe_d, now):
        # Volver: OPEN_PALM derecha sostenido o swipe vertical
        if rg == "OPEN_PALM":
            if self.back_start_t == 0.0:
                self.back_start_t = now
            elif not self.back_triggered and now - self.back_start_t >= 0.40:
                self._go_home()
                self.back_triggered = True
                return
        else:
            self.back_start_t   = 0.0
            self.back_triggered = False

        if (swipe_u or swipe_d) and now - self.last_swipe > SWIPE_CD:
            self._go_home()
            self.last_swipe = now
            return

        # Scroll con L PINCH
        if lg == "PINCH":
            if self.clutch_mode != "SCROLL":
                self.clutch_mode = "SCROLL"
                self.clutch_lx   = lx
                self.clutch_sx   = self.car_scroll_t
                self.dwell_progress = 0.0
            else:
                self.car_scroll_t = self.clutch_sx + (lx - self.clutch_lx) * WIN_W * 1.6
        else:
            if self.clutch_mode == "SCROLL":
                self.clutch_mode = "NONE"

        max_s = max(0.0, (len(self.section_items) - 1) * float(CARD_SPACING_C))
        self.car_scroll_t = max(-max_s, min(0.0, self.car_scroll_t))

        # R PINCH → abrir en focus
        if rg == "PINCH" and rg_changed and self.clutch_mode != "SCROLL" and self.section_items:
            self._open_focus(self.section_items[self.car_focused])

    def _handle_focus(self, lg, rg, lx, ly, rx, ry, bd, ba, hands,
                       lg_changed, rg_changed, swipe_l, swipe_r, swipe_u, swipe_d, now):
        # Volver: L OPEN_PALM sostenido o swipe vertical
        if lg == "OPEN_PALM":
            if self.back_start_t == 0.0:
                self.back_start_t = now
            elif not self.back_triggered and now - self.back_start_t >= 0.40:
                self._close_focus()
                self.back_triggered = True
                return
        else:
            self.back_start_t   = 0.0
            self.back_triggered = False

        if (swipe_u or swipe_d) and now - self.last_swipe > SWIPE_CD:
            self._close_focus()
            self.last_swipe = now
            return

        ft = self.focus_item.get("type") if self.focus_item else None

        # Navegación de páginas
        if (swipe_l or swipe_r) and now - self.last_swipe > SWIPE_CD and ft in ("SLIDESHOW", "PDF"):
            files = self.focus_item.get("files") or self.focus_item.get("pages") or []
            if files:
                cp = self.focus_item["current_page"]
                if swipe_l:
                    np_idx = (cp + 1) % len(files)
                else:
                    np_idx = (cp - 1) % len(files)
                self.focus_item["current_page"] = np_idx
                self.last_swipe = now
                # Actualizar pixmap de fondo
                self._load_focus_page()

        # Video seek gestual: L_OPEN_PALM + R_GRAB + arrastre horizontal
        if ft == "VIDEO" and lg == "OPEN_PALM" and rg == "GRAB":
            if not self.video_seeking:
                self.video_seeking  = True
                self.video_seek_lx  = rx
                self.clutch_mode    = "SEEK"
            else:
                delta = rx - self.video_seek_lx
                pos   = max(0.0, min(1.0, self.video_progress / max(self.video_duration, 1) + delta * 0.8))
                # Señal de seek: la ventana conecta VideoThread.seek()
                self._video_seek_target = pos * self.video_duration
                self.video_seek_lx = rx
            return
        else:
            if self.video_seeking:
                self.video_seeking = False
            if self.clutch_mode == "SEEK":
                self.clutch_mode = "NONE"

        # Video play/pause: R PINCH sin ancla
        if ft == "VIDEO" and rg == "PINCH" and lg in ("NONE", "HOVER") and now - self.last_action > 0.5:
            self.video_playing = not self.video_playing
            self.last_action = now
            self._video_toggle_signal = self.video_playing

        # ZOOM BIMANUAL: doble PINCH
        if hands == 2 and lg == "PINCH" and rg == "PINCH":
            if not self.bm_zooming:
                self.bm_zooming     = True
                self.bm_start_dist  = max(bd, 0.02)
                self.bm_start_scale = self.tgt_scale
                self.bm_start_angle = ba
                self.bm_start_rot   = self.tgt_rot
                self.clutch_mode    = "ZOOM"
                # Desactivar wrist zoom al entrar en bimanual
                self.wrist_zoom_active = False
            else:
                if self.bm_start_dist > 0.02:
                    self.tgt_scale = max(0.15, min(6.0, self.bm_start_scale * (bd / self.bm_start_dist)))
                self.tgt_rot = self.bm_start_rot - (ba - self.bm_start_angle)
            return
        else:
            self.bm_zooming = False
            if self.clutch_mode == "ZOOM":
                self.clutch_mode = "NONE"

        # ZOOM MONOBRAQUIAL: R PINCH + movimiento vertical de muñeca
        # rx,ry son coordenadas del centro de la mano derecha — el wrist y
        # está disponible en ry (aproximación suficiente; el engine envía cy del centro)
        if rg == "PINCH" and lg not in ("PINCH", "GRAB"):
            if not self.wrist_zoom_active:
                self.wrist_zoom_active = True
                self.wrist_zoom_y0     = ry
                self.wrist_zoom_scale0 = self.tgt_scale
            else:
                # ry sube (valor menor) → zoom in; ry baja → zoom out
                delta_y = self.wrist_zoom_y0 - ry   # positivo cuando sube la mano
                self.tgt_scale = max(0.15, min(6.0, self.wrist_zoom_scale0 + delta_y * self.WRIST_ZOOM_SENS))
        else:
            self.wrist_zoom_active = False

        # L GRAB → PAN
        if lg == "GRAB" and rg not in ("OPEN_PALM",):
            if self.clutch_mode != "PAN":
                self.clutch_mode = "PAN"
                self.clutch_lx   = lx
                self.clutch_ly   = ly
                self.clutch_ox   = self.tgt_ox
                self.clutch_oy   = self.tgt_oy
            else:
                self.tgt_ox = self.clutch_ox + (lx - self.clutch_lx) * WIN_W * 1.3
                self.tgt_oy = self.clutch_oy + (ly - self.clutch_ly) * WIN_H * 1.3
        else:
            if self.clutch_mode == "PAN":
                self.clutch_mode = "NONE"

        # R SPREAD → Zoom In continuo
        if rg == "SPREAD" and lg in ("NONE", "HOVER", "GRAB"):
            self.tgt_scale = min(6.0, self.tgt_scale + 0.028)
            self.wrist_zoom_active = False

        # Reset: R OPEN_PALM
        if rg == "OPEN_PALM" and rg_changed and lg in ("NONE", "HOVER"):
            self.tgt_ox = self.tgt_oy = 0.0
            self.tgt_scale = 1.0
            self.tgt_rot   = 0.0

    # ── Dwell selection ──────────────────────────────────────────────────────

    def _update_dwell(self, rx: float, ry: float, now: float):
        if self.screen not in (SCREEN_HOME, SCREEN_GALLERY, SCREEN_SLIDES, SCREEN_DOCS, SCREEN_VIDEOS):
            self.dwell_progress = 0.0
            return
        if self.clutch_mode == "SCROLL":
            self.dwell_progress = 0.0
            return

        hovered = self._tile_at_cursor(rx)
        current  = self.home_focused if self.screen == SCREEN_HOME else self.car_focused

        if hovered >= 0:
            # Debounce de enfoque (0.25s para cambiar el tile seleccionado)
            if hovered != current:
                if self.cursor_hover_tile != hovered:
                    self.cursor_hover_tile    = hovered
                    self.cursor_hover_start_t = now
                elif now - self.cursor_hover_start_t >= 0.25:
                    if self.screen == SCREEN_HOME:
                        self.home_focused = hovered
                    else:
                        self.car_focused = hovered
            else:
                self.cursor_hover_tile = hovered

            # Dwell propio (1.5s para activar)
            if hovered == current:
                if self.dwell_tile != current:
                    self.dwell_tile      = current
                    self.dwell_start_t   = now
                    self.dwell_triggered = False
                    self.dwell_progress  = 0.0
                else:
                    elapsed = now - self.dwell_start_t
                    self.dwell_progress = min(1.0, elapsed / DWELL_TIME)
                    if self.dwell_progress >= 1.0 and not self.dwell_triggered:
                        self.dwell_triggered = True
                        self._dwell_activate(current)
        else:
            self.dwell_tile      = -1
            self.dwell_start_t   = now
            self.dwell_progress  = 0.0
            self.dwell_triggered = False
            self.cursor_hover_tile = -1

    def _tile_at_cursor(self, rx: float) -> int:
        cursor_px = rx * WIN_W
        if self.screen == SCREEN_HOME:
            n = len(HOME_TILES)
            total_w = n * CARD_SPACING_H - (CARD_SPACING_H - CARD_W_HOME)
            base_x  = WIN_W // 2 - total_w // 2 + CARD_W_HOME // 2
            spacing  = CARD_SPACING_H
            scroll   = self.home_scroll_c
            items    = HOME_TILES
        else:
            items   = self.section_items
            n       = len(items)
            base_x  = WIN_W // 2
            spacing  = CARD_SPACING_C
            scroll   = self.car_scroll_c
        if n == 0:
            return -1
        best_i, best_d = -1, 999999
        for i in range(n):
            tx = base_x + i * spacing + int(scroll)
            d  = abs(cursor_px - tx)
            if d < best_d:
                best_d = d
                best_i = i
        if best_d < spacing * 0.55:
            return best_i
        return -1

    def _dwell_activate(self, idx: int):
        self.dwell_progress = 0.0
        if self.screen == SCREEN_HOME:
            tile = HOME_TILES[idx]
            if tile["key"] in self.sections:
                self._go_to_carousel(tile["key"])
        else:
            if idx < len(self.section_items):
                self._open_focus(self.section_items[idx])

    # ── Navegación ────────────────────────────────────────────────────────────

    def _go_home(self):
        self.screen      = SCREEN_HOME
        self.clutch_mode = "NONE"
        self.dwell_progress = 0.0
        self.back_start_t   = 0.0
        self.back_triggered = False
        self.annotation_layer.clear_all()
        self.bg_item.setPixmap(self._home_bg_px)
        print("[Nav] → HOME")

    def _go_to_carousel(self, key: str):
        screen_map = {
            "images": SCREEN_GALLERY, "slides": SCREEN_SLIDES,
            "docs": SCREEN_DOCS,      "videos": SCREEN_VIDEOS,
        }
        self.screen       = screen_map[key]
        self.section_key  = key
        self.section_items = self.sections.get(key, [])
        self.car_scroll_t  = self.car_scroll_c = 0.0
        self.car_focused   = 0
        self.dwell_progress= 0.0
        self.clutch_mode   = "NONE"
        print(f"[Nav] → {self.screen}  ({len(self.section_items)} items)")

    def _open_focus(self, item: dict):
        self.focus_item = item
        self.screen     = SCREEN_FOCUS
        self.clutch_mode= "NONE"
        self.bm_zooming = False
        self.wrist_zoom_active = False
        self.frozen     = False
        self.tgt_ox = self.cur_ox = 0.0
        self.tgt_oy = self.cur_oy = 0.0
        self.tgt_scale = 1.0; self.cur_scale = 0.80
        self.tgt_rot   = 0.0; self.cur_rot   = 0.0
        self.dwell_progress = 0.0
        self.annotation_layer.clear_all()
        self.back_start_t   = 0.0
        self.back_triggered = False

        ft = item.get("type")
        if ft == "VIDEO":
            # Señal a la ventana para abrir VideoThread
            self._video_open_path = item["path"]
        elif ft in ("SLIDESHOW", "PDF"):
            self._load_focus_page()

        print(f"[Focus] Abriendo: {item.get('name', '?')}")

    def _close_focus(self):
        screen_map = {
            "images": SCREEN_GALLERY, "slides": SCREEN_SLIDES,
            "docs": SCREEN_DOCS,      "videos": SCREEN_VIDEOS,
        }
        self.screen = screen_map.get(self.section_key, SCREEN_HOME)
        self.clutch_mode = "NONE"
        self.bm_zooming  = False
        self.wrist_zoom_active = False
        self.frozen      = False
        self.annotation_layer.clear_all()
        # Señal a la ventana para cerrar VideoThread
        self._video_close = True
        print(f"[Nav] ← {self.screen}")

    def _toggle_freeze(self):
        if not self.frozen:
            self.frozen = True
            # Capturar el pixmap actual como freeze
            print("[Focus] ❄ FREEZE activado")
        else:
            self.frozen = False
            print("[Focus] ▶ FREEZE desactivado")

    def _load_focus_page(self):
        if not self.focus_item:
            return
        ft = self.focus_item.get("type")
        if ft == "SLIDESHOW":
            files = self.focus_item.get("files", [])
            if files:
                path = files[self.focus_item.get("current_page", 0)]
                px = self._path_to_pixmap(path)
                if px:
                    self.bg_item.setPixmap(px)
        elif ft == "PDF":
            pages = self.focus_item.get("pages")
            if pages:
                path = pages[self.focus_item.get("current_page", 0)]
                px = self._path_to_pixmap(path)
                if px:
                    self.bg_item.setPixmap(px)

    # ── Renderizado de la escena con QPainter ────────────────────────────────

    def drawBackground(self, painter: QPainter, rect: QRectF):
        """Pinta el fondo según la pantalla activa."""
        # Fondo degradado siempre
        grad = QLinearGradient(0, 0, 0, WIN_H)
        grad.setColorAt(0.0, QColor(14, 10, 24))
        grad.setColorAt(1.0, QColor(6,  5,  10))
        painter.fillRect(rect, QBrush(grad))

        if self.screen == SCREEN_HOME:
            self._draw_home(painter)
        elif self.screen in (SCREEN_GALLERY, SCREEN_SLIDES, SCREEN_DOCS, SCREEN_VIDEOS):
            self._draw_carousel(painter)

    def drawForeground(self, painter: QPainter, rect: QRectF):
        """HUD superpuesto: barra de estado, info de FOCUS, espera OSC."""
        if self.screen == SCREEN_FOCUS and self.focus_item:
            self._draw_focus_hud(painter)
        self._draw_status_bar(painter)
        if not self.osc_ok:
            self._draw_waiting_osc(painter)

    def _draw_home(self, p: QPainter):
        # Título
        title_font = QFont("Arial", 36, QFont.Weight.Bold)
        p.setFont(title_font)
        p.setPen(QColor(210, 215, 240))
        p.drawText(QRectF(0, 30, WIN_W, 80), Qt.AlignmentFlag.AlignHCenter, "GestureOS")

        sub_font = QFont("Arial", 12)
        p.setFont(sub_font)
        p.setPen(QColor(90, 95, 120))
        p.drawText(QRectF(0, 88, WIN_W, 30), Qt.AlignmentFlag.AlignHCenter,
                   "Sistema de Presentación Gestual  |  v4.0")

        # Línea separadora
        p.setPen(QPen(QColor(40, 45, 70), 1))
        p.drawLine(80, 115, WIN_W - 80, 115)

        # Tiles
        n       = len(HOME_TILES)
        total_w = n * CARD_SPACING_H - (CARD_SPACING_H - CARD_W_HOME)
        base_x  = WIN_W // 2 - total_w // 2 + CARD_W_HOME // 2
        center_y= WIN_H // 2 + 20

        for i, tile in enumerate(HOME_TILES):
            tx  = base_x + i * CARD_SPACING_H + int(self.home_scroll_c)
            has = tile["key"] in self.sections
            sel = (i == self.home_focused)

            tw = int(CARD_W_HOME * 1.14) if sel else CARD_W_HOME
            th = int(CARD_H_HOME * 1.14) if sel else CARD_H_HOME
            x1 = tx - tw // 2;  y1 = center_y - th // 2

            col = tile["color"]

            # Fondo con alpha
            bg_col = QColor(col)
            bg_col.setAlpha(int(255 * (0.82 if sel else (0.40 if has else 0.12))))
            p.fillRect(QRectF(x1, y1, tw, th), bg_col)

            # Borde
            border_col = QColor(255, 255, 255) if sel else QColor(
                col.red() // 2 + 30, col.green() // 2 + 30, col.blue() // 2 + 30)
            p.setPen(QPen(border_col, 4 if sel else 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(x1, y1, tw, th))

            # Icono y label
            icon_col = QColor(255, 255, 255) if has else QColor(60, 60, 70)
            icon_font = QFont("Segoe UI Emoji", 28)
            p.setFont(icon_font)
            p.setPen(icon_col)
            p.drawText(QRectF(tx - 30, center_y - 45, 60, 50),
                       Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                       tile["icon"])

            lbl_col = QColor(240, 240, 255) if has else QColor(70, 70, 80)
            lbl_font = QFont("Arial", 11, QFont.Weight.Bold)
            p.setFont(lbl_font)
            p.setPen(lbl_col)
            p.drawText(QRectF(tx - 100, center_y + 20, 200, 25),
                       Qt.AlignmentFlag.AlignHCenter, tile["label"])

            # Conteo
            if has:
                count = len(self.sections[tile["key"]])
                ct_font = QFont("Arial", 9)
                p.setFont(ct_font)
                p.setPen(QColor(160, 160, 180))
                p.drawText(QRectF(tx - 80, center_y + 48, 160, 20),
                           Qt.AlignmentFlag.AlignHCenter,
                           f"{count} elemento{'s' if count != 1 else ''}")
            else:
                p.setFont(QFont("Arial", 9))
                p.setPen(QColor(50, 50, 60))
                p.drawText(QRectF(tx - 80, center_y + 48, 160, 20),
                           Qt.AlignmentFlag.AlignHCenter, "carpeta vacía")

        # Hint
        p.setFont(QFont("Arial", 9))
        p.setPen(QColor(70, 75, 100))
        p.drawText(QRectF(0, WIN_H - 38, WIN_W, 20),
                   Qt.AlignmentFlag.AlignHCenter,
                   "Mantener cursor sobre tile = seleccionar  |  Pinch R = abrir  |  Pinch L + mover = scroll")

    def _draw_carousel(self, p: QPainter):
        labels = {
            SCREEN_GALLERY: "GALERÍA DE IMÁGENES",
            SCREEN_SLIDES:  "DIAPOSITIVAS",
            SCREEN_DOCS:    "DOCUMENTOS",
            SCREEN_VIDEOS:  "VIDEOS",
        }
        title = labels.get(self.screen, self.screen)

        # Header
        p.fillRect(QRectF(0, 0, WIN_W, 52), QColor(8, 9, 16, 220))
        p.setFont(QFont("Arial", 14, QFont.Weight.Bold))
        p.setPen(QColor(180, 185, 220))
        p.drawText(18, 36, f"◀  {title}")

        p.setFont(QFont("Arial", 9))
        p.setPen(QColor(70, 75, 95))
        p.drawText(WIN_W - 380, 36, "Swipe U/D = volver  |  Pinch R = abrir  |  Pinch L + mover = scroll")

        items   = self.section_items
        card_y  = WIN_H // 2 + 40
        card_w, card_h = 300, 215

        for i, item in enumerate(items):
            cx = WIN_W // 2 + i * CARD_SPACING_C + int(self.car_scroll_c)
            if cx < -card_w or cx > WIN_W + card_w:
                continue

            sel = (i == self.car_focused)
            w = int(card_w * 1.16) if sel else card_w
            h = int(card_h * 1.16) if sel else card_h
            x1 = cx - w // 2
            y1 = card_y - h // 2

            # Miniatura (si hay imagen cargada en bgr)
            thumb_img = None
            if item.get("type") == "IMAGE":
                thumb_img = item.get("image")
            elif item.get("type") == "VIDEO":
                thumb_img = item.get("thumbnail")
            elif item.get("type") == "SLIDESHOW":
                files = item.get("files", [])
                if files:
                    thumb_img = cv2.imread(files[0])

            if thumb_img is not None:
                try:
                    rgb = cv2.cvtColor(cv2.resize(thumb_img, (w, h)), cv2.COLOR_BGR2RGB)
                    qi  = QImage(rgb.data.tobytes(), w, h, w * 3, QImage.Format.Format_RGB888)
                    px  = QPixmap.fromImage(qi)
                    p.drawPixmap(x1, y1, px)
                except Exception:
                    p.fillRect(QRectF(x1, y1, w, h), QColor(20, 20, 30))
            else:
                # Placeholder para PDF/DOCX sin miniatura
                ext = Path(item.get("path", "")).suffix.lower()
                if ext in (".pptx", ".ppt"):
                    bg_col = QColor(30, 80, 220, 180)
                    lbl = "PPTX"
                elif ext in (".docx", ".doc"):
                    bg_col = QColor(220, 100, 30, 180)
                    lbl = "DOCX"
                elif ext == ".pdf":
                    bg_col = QColor(30, 30, 200, 180)
                    lbl = "PDF"
                else:
                    bg_col = QColor(40, 40, 60, 180)
                    lbl = item.get("type", "")
                p.fillRect(QRectF(x1, y1, w, h), bg_col)
                p.setFont(QFont("Arial", 18, QFont.Weight.Bold))
                p.setPen(QColor(255, 255, 255))
                p.drawText(QRectF(x1, y1, w, h),
                           Qt.AlignmentFlag.AlignCenter, lbl)

            # Borde
            border = QColor(0, 230, 255) if sel else QColor(40, 45, 60)
            p.setPen(QPen(border, 3 if sel else 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(x1, y1, w, h))

            # Badge de tipo
            p.fillRect(QRectF(x1 + 6, y1 + 6, 70, 20), QColor(10, 10, 15, 200))
            ext_lower = Path(item.get("path", "")).suffix.lower()
            type_colors = {
                ".pptx": QColor(30, 80, 220), ".ppt": QColor(30, 80, 220),
                ".docx": QColor(220, 100, 30), ".doc": QColor(220, 100, 30),
                ".pdf":  QColor(80, 80, 220),
            }
            badge_col = type_colors.get(ext_lower, QColor(200, 150, 30))
            p.setFont(QFont("Arial", 8, QFont.Weight.Bold))
            p.setPen(badge_col)
            p.drawText(x1 + 10, y1 + 19, ext_lower.upper().lstrip(".") or item.get("type", ""))

            # Nombre
            p.setFont(QFont("Arial", 9))
            p.setPen(QColor(220, 222, 235))
            name = item.get("name", "")[:24]
            p.drawText(x1 + 8, y1 + h - 8, name)

        p.setFont(QFont("Arial", 9))
        p.setPen(QColor(65, 70, 95))
        p.drawText(QRectF(0, WIN_H - 24, WIN_W, 20), Qt.AlignmentFlag.AlignHCenter,
                   "Mantener cursor = abrir  |  Pinch R = abrir rápido  |  Pinch L + mover = scroll  |  Swipe U/D = volver")

    def _draw_focus_hud(self, p: QPainter):
        item = self.focus_item
        # Header semi-transparente
        p.fillRect(QRectF(0, 0, WIN_W, 46), QColor(8, 9, 16, 200))
        p.setFont(QFont("Arial", 11))
        p.setPen(QColor(210, 215, 240))
        p.drawText(12, 30, item.get("name", ""))

        # Zoom/rot info
        p.setFont(QFont("Arial", 9))
        p.setPen(QColor(120, 125, 150))
        p.drawText(WIN_W - 260, 30,
                   f"Zoom: {self.cur_scale:.1f}x  Rot: {self.cur_rot:.0f}°")

        # Páginas
        ft = item.get("type")
        if ft in ("SLIDESHOW", "PDF"):
            files = item.get("files") or item.get("pages") or []
            if files:
                pg_txt = f"{item.get('current_page', 0) + 1} / {len(files)}"
                p.fillRect(QRectF(WIN_W // 2 - 50, 50, 100, 24), QColor(12, 12, 20, 220))
                p.setFont(QFont("Arial", 12))
                p.setPen(QColor(200, 200, 220))
                p.drawText(QRectF(WIN_W // 2 - 50, 50, 100, 24),
                           Qt.AlignmentFlag.AlignCenter, pg_txt)

        elif ft == "VIDEO":
            # Barra de progreso
            total = max(self.video_duration, 1)
            prog  = self.video_progress / total
            bar_h = 6
            p.fillRect(QRectF(0, WIN_H - bar_h, WIN_W, bar_h), QColor(20, 22, 35))
            bar_col = QColor(0, 200, 80) if self.video_playing else QColor(200, 80, 40)
            p.fillRect(QRectF(0, WIN_H - bar_h, int(WIN_W * prog), bar_h), bar_col)
            p.setBrush(bar_col)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(int(WIN_W * prog), WIN_H - bar_h // 2), 8, 8)

            curr_s = int(self.video_progress)
            total_s = int(total)
            ts = f"{curr_s // 60:02d}:{curr_s % 60:02d} / {total_s // 60:02d}:{total_s % 60:02d}"
            p.setFont(QFont("Arial", 9))
            p.setPen(QColor(200, 200, 200))
            p.drawText(QRectF(WIN_W // 2 - 60, WIN_H - 22, 120, 18),
                       Qt.AlignmentFlag.AlignCenter, ts)

            if not self.video_playing:
                p.fillRect(QRectF(WIN_W - 130, 52, 120, 34), QColor(10, 10, 25, 200))
                p.setFont(QFont("Arial", 11, QFont.Weight.Bold))
                p.setPen(QColor(80, 80, 220))
                p.drawText(QRectF(WIN_W - 130, 52, 120, 34),
                           Qt.AlignmentFlag.AlignCenter, "⏸ PAUSA")

        # Freeze
        if self.frozen:
            p.fillRect(QRectF(WIN_W - 180, 10, 170, 34), QColor(0, 30, 120, 200))
            p.setFont(QFont("Arial", 11))
            p.setPen(QColor(100, 200, 255))
            p.drawText(QRectF(WIN_W - 180, 10, 170, 34),
                       Qt.AlignmentFlag.AlignCenter, "❄ CONGELADO")

        # Clutch indicator
        if self.clutch_mode != "NONE":
            c_cols = {"SCROLL": QColor(0, 220, 200), "PAN": QColor(220, 180, 0),
                      "ZOOM": QColor(100, 255, 100), "SEEK": QColor(255, 120, 0)}
            p.setFont(QFont("Arial", 11, QFont.Weight.Bold))
            p.setPen(c_cols.get(self.clutch_mode, QColor(200, 200, 200)))
            p.drawText(QRectF(WIN_W // 2 - 60, WIN_H - 42, 120, 20),
                       Qt.AlignmentFlag.AlignCenter, f"[{self.clutch_mode}]")

        # Wrist zoom indicator
        if self.wrist_zoom_active:
            p.setFont(QFont("Arial", 9))
            p.setPen(QColor(100, 255, 100))
            p.drawText(QRectF(WIN_W - 200, WIN_H - 60, 190, 20),
                       Qt.AlignmentFlag.AlignRight, "🖐 Zoom muñeca activo")

        # Hints
        p.setFont(QFont("Arial", 8))
        p.setPen(QColor(55, 60, 85))
        p.drawText(QRectF(0, WIN_H - 14, WIN_W, 14),
                   Qt.AlignmentFlag.AlignHCenter,
                   "Swipe L/R: página  |  L_OPEN+R_GRAB: seek video  |  Bimanual Pinch: zoom  |  L_OPEN sostenido: volver")

    def _draw_status_bar(self, p: QPainter):
        bar_h = 32
        p.fillRect(QRectF(0, WIN_H - bar_h, WIN_W, bar_h), QColor(6, 7, 14, 180))

        # Gestos activos
        lg = self.prev_lg
        rg = self.prev_rg

        lg_active = lg not in ("NONE", "HOVER", "OPEN_PALM")
        lg_col    = QColor(255, 140, 0) if lg_active else QColor(70, 75, 100)
        p.setFont(QFont("Arial", 10, QFont.Weight.Bold if lg_active else QFont.Weight.Normal))
        p.setPen(lg_col)
        p.drawText(10, WIN_H - 10, f"L:{lg}")

        rg_active = rg not in ("NONE", "HOVER", "OPEN_PALM")
        rg_col    = QColor(0, 160, 255) if rg_active else QColor(70, 75, 100)
        p.setPen(rg_col)
        p.setFont(QFont("Arial", 10, QFont.Weight.Bold if rg_active else QFont.Weight.Normal))
        p.drawText(220, WIN_H - 10, f"R:{rg}")

        # Modo clutch
        if self.clutch_mode != "NONE":
            c_cols = {"SCROLL": QColor(0, 220, 200), "PAN": QColor(220, 180, 0),
                      "ZOOM": QColor(100, 255, 100), "SEEK": QColor(255, 120, 0)}
            p.setPen(c_cols.get(self.clutch_mode, QColor(200, 200, 200)))
            p.setFont(QFont("Arial", 10, QFont.Weight.Bold))
            p.drawText(430, WIN_H - 10, f"[{self.clutch_mode}]")

        # Pantalla actual
        p.setPen(QColor(130, 135, 160))
        p.setFont(QFont("Arial", 10))
        p.drawText(QRectF(WIN_W // 2 - 60, WIN_H - bar_h, 120, bar_h),
                   Qt.AlignmentFlag.AlignCenter, self.screen)

        # OSC indicator
        osc_col = QColor(50, 220, 80) if self.osc_ok else QColor(60, 60, 200)
        p.setBrush(osc_col)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(WIN_W - 55, WIN_H - 16), 7, 7)
        p.setPen(osc_col)
        p.setFont(QFont("Arial", 9))
        p.drawText(WIN_W - 42, WIN_H - 10, "OSC" if self.osc_ok else "WAIT")

    def _draw_waiting_osc(self, p: QPainter):
        p.fillRect(QRectF(WIN_W // 2 - 220, WIN_H // 2 - 30, 440, 60),
                   QColor(12, 12, 25, 220))
        p.setFont(QFont("Arial", 13))
        p.setPen(QColor(80, 80, 200))
        p.drawText(QRectF(WIN_W // 2 - 220, WIN_H // 2 - 30, 440, 60),
                   Qt.AlignmentFlag.AlignCenter, "Esperando gesture_engine.py...")

    # ── Renderizado 60 Hz ────────────────────────────────────────────────────

    def _render_frame(self):
        now = time.time()
        dt  = now - self._last_render_t
        self._last_render_t = now

        # OSC timeout
        if self.osc_ok and (now - self.last_osc_t) > 1.2:
            self.osc_ok = False

        # Lerp scroll
        lf = min(1.0, LERP_T * 60 * dt)   # frame-rate independent lerp
        self.home_scroll_c += (self.home_scroll_t - self.home_scroll_c) * lf
        self.car_scroll_c  += (self.car_scroll_t  - self.car_scroll_c)  * lf

        # Lerp transformaciones FOCUS
        self.cur_ox    += (self.tgt_ox    - self.cur_ox)    * lf
        self.cur_oy    += (self.tgt_oy    - self.cur_oy)    * lf
        self.cur_scale += (self.tgt_scale - self.cur_scale) * lf
        self.cur_rot   += (self.tgt_rot   - self.cur_rot)   * lf

        # Redibujar toda la escena
        self.update()


# ═══════════════════════════════════════════════════════════════════════════════
# VENTANA PRINCIPAL
# ═══════════════════════════════════════════════════════════════════════════════

class GestureOSWindow(QMainWindow):
    """Ventana principal de GestureOS v4.0 con QGraphicsView."""

    def __init__(self, args):
        super().__init__()
        self.setWindowTitle("GestureOS v4.0")
        self.resize(WIN_W, WIN_H)
        self.setStyleSheet("background-color: #080614;")

        # ── Dual Monitor ─────────────────────────────────────────────────────
        self.dual_monitor = None
        if args.dual_monitor and DUAL_OK:
            self.dual_monitor = DualMonitorManager()
            self.dual_monitor.start()

        # ── Escena ───────────────────────────────────────────────────────────
        self.scene = GestureOSScene(dual_monitor=self.dual_monitor)

        self.view = QGraphicsView(self.scene, self)
        self.view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.view.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.view.setBackgroundBrush(QBrush(QColor(8, 6, 20)))
        self.setCentralWidget(self.view)

        # ── Hilos ────────────────────────────────────────────────────────────
        self.osc_thread   = OSCListenerThread()
        self.video_thread = VideoThread()
        self.media_loader = MediaLoader()

        self.osc_thread.gesture_received.connect(self.scene.on_gesture)
        self.video_thread.frame_ready.connect(self.scene.on_video_frame)
        self.video_thread.progress_tick.connect(self.scene.on_video_progress)
        self.media_loader.document_ready.connect(self.scene.on_doc_ready)

        self.osc_thread.start()
        self.media_loader.start()

        # ── Timer de control de video / señales internas ──────────────────
        self._ctrl_timer = QTimer()
        self._ctrl_timer.timeout.connect(self._process_scene_signals)
        self._ctrl_timer.start(33)   # 30 Hz es suficiente para control

        # ── Timer de renderizado HUD ──────────────────────────────────────
        self._hud_timer = QTimer()
        self._hud_timer.timeout.connect(self._paint_hud)
        self._hud_timer.start(16)    # 60 Hz

        # ── Escanear medios ───────────────────────────────────────────────
        self._scan_and_load()

        # ── Mostrar ───────────────────────────────────────────────────────
        self.show()
        print("\n[GestureOS v4.0] Listo. Q = salir | ESC = volver | R = reset\n")

    def _scan_and_load(self):
        """Escanea la biblioteca de medios."""
        for path in MEDIA_DIRS.values():
            os.makedirs(path, exist_ok=True)

        sections = {}

        # Imágenes
        images = self._scan_images()
        if images:
            sections["images"] = images

        # Slides
        slides = self._scan_slides()
        if slides:
            sections["slides"] = slides

        # Docs
        docs = self._scan_docs()
        if docs:
            sections["docs"] = docs

        # Videos
        videos = self._scan_videos()
        if videos:
            sections["videos"] = videos

        self.scene.load_media(sections)
        print(f"[Media] Secciones: {list(sections.keys())}")

    def _scan_images(self) -> list:
        items = []
        for root in (MEDIA_DIRS["images"], MEDIA_ROOT):
            if not os.path.exists(root):
                continue
            for f in sorted(os.listdir(root)):
                fp = os.path.join(root, f)
                if os.path.isfile(fp) and Path(f).suffix.lower() in IMG_EXTS:
                    img = cv2.imread(fp)
                    if img is not None:
                        items.append({"name": f, "path": fp, "image": img, "type": "IMAGE"})
        return items

    def _scan_slides(self) -> list:
        items = []
        for root in (MEDIA_DIRS["slides"], MEDIA_ROOT):
            if not os.path.exists(root):
                continue
            for name in sorted(os.listdir(root)):
                fp = os.path.join(root, name)
                if name in ("images", "slides", "docs", "videos", ".cache"):
                    continue
                if os.path.isdir(fp):
                    files = sorted([
                        os.path.join(fp, f) for f in os.listdir(fp)
                        if Path(f).suffix.lower() in IMG_EXTS
                    ])
                    if files:
                        items.append({"name": name, "path": fp, "files": files, "current_page": 0, "type": "SLIDESHOW"})
        return items

    def _scan_docs(self) -> list:
        items = []
        if not os.path.exists(MEDIA_DIRS["docs"]):
            return items
        for f in sorted(os.listdir(MEDIA_DIRS["docs"])):
            fp = os.path.join(MEDIA_DIRS["docs"], f)
            if os.path.isfile(fp) and Path(f).suffix.lower() in DOC_EXTS:
                items.append({"name": f, "path": fp, "type": "PDF", "pages": None, "current_page": 0})
        return items

    def _scan_videos(self) -> list:
        items = []
        for root in (MEDIA_DIRS["videos"], MEDIA_ROOT):
            if not os.path.exists(root):
                continue
            for f in sorted(os.listdir(root)):
                fp = os.path.join(root, f)
                if os.path.isfile(fp) and Path(f).suffix.lower() in VID_EXTS:
                    cap = cv2.VideoCapture(fp)
                    thumb = None
                    if cap.isOpened():
                        ret, frame = cap.read()
                        if ret:
                            thumb = frame
                        cap.release()
                    if thumb is not None:
                        items.append({"name": f, "path": fp, "thumbnail": thumb, "type": "VIDEO"})
        return items

    def _process_scene_signals(self):
        """Procesa señales internas de la escena (video open/close, seek, toggle)."""
        scene = self.scene

        # Video: abrir
        if hasattr(scene, "_video_open_path"):
            path = scene._video_open_path
            del scene._video_open_path
            self.video_thread.open(path)
            self.scene.video_playing = True

        # Video: cerrar
        if getattr(scene, "_video_close", False):
            scene._video_close = False
            self.video_thread.close_video()

        # Video: seek
        if hasattr(scene, "_video_seek_target"):
            target = scene._video_seek_target
            del scene._video_seek_target
            self.video_thread.seek(target)

        # Video: toggle play/pause
        if hasattr(scene, "_video_toggle_signal"):
            playing = scene._video_toggle_signal
            del scene._video_toggle_signal
            self.video_thread.toggle_play_pause()

        # Docs: cargar si están en focus y no se han cargado
        if scene.screen == SCREEN_FOCUS and scene.focus_item:
            item = scene.focus_item
            if item.get("type") == "PDF" and item.get("pages") is None:
                path = item["path"]
                if path not in scene._pending_docs:
                    scene._pending_docs[path] = True
                    self.media_loader.load_document(path)

    def _paint_hud(self):
        """Renderiza el HUD sobre la vista con QPainter directo."""
        # El HUD se renderiza como items de la escena en drawForeground
        self.scene.update(0, 0, WIN_W, WIN_H)

    # ── Renderizado del HUD ──────────────────────────────────────────────────

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.view.fitInView(self.scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def keyPressEvent(self, event: QKeyEvent):
        key = event.key()
        if key in (Qt.Key.Key_Q, Qt.Key.Key_Escape):
            if self.scene.screen == SCREEN_FOCUS:
                self.scene._close_focus()
            elif self.scene.screen != SCREEN_HOME:
                self.scene._go_home()
            else:
                self.close()
        elif key == Qt.Key.Key_R:
            self.scene.tgt_ox = self.scene.tgt_oy = 0.0
            self.scene.tgt_scale = 1.0
            self.scene.tgt_rot   = 0.0
        elif key == Qt.Key.Key_A:
            self.scene.annotation_layer.next_color()
        elif key == Qt.Key.Key_C:
            self.scene.annotation_layer.clear_all()

    def closeEvent(self, event):
        print("[GestureOS] Cerrando...")
        self.osc_thread.stop()
        self.video_thread.close_video()
        self.media_loader.stop_loader()
        self.osc_thread.wait(1000)
        super().closeEvent(event)


# ═══════════════════════════════════════════════════════════════════════════════
# FALLBACK — si PyQt6 no está disponible, lanza el hub OpenCV
# ═══════════════════════════════════════════════════════════════════════════════

def launch_fallback(args):
    print("[GestureOS] Fallback → media_hub.py (OpenCV)")
    import subprocess, sys
    cmd = [sys.executable, "media_hub.py"]
    if getattr(args, "dual_monitor", False):
        cmd.append("--dual-monitor")
    subprocess.run(cmd)


# ═══════════════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description="GestureOS v4.0 — Hub Qt")
    parser.add_argument("--dual-monitor", action="store_true")
    parser.add_argument("--profile", type=str, default="default")
    parser.add_argument("--force-opencv", action="store_true",
                        help="Forzar el uso de media_hub.py (OpenCV) aunque PyQt6 esté instalado")
    args = parser.parse_args()

    if args.force_opencv or not PYQT6_OK:
        launch_fallback(args)
        return

    app = QApplication(sys.argv)
    app.setApplicationName("GestureOS")
    app.setApplicationVersion("4.0")

    # Fuente moderna
    QFontDatabase.addApplicationFont(":/fonts/Inter.ttf")
    app.setFont(QFont("Inter", 10))

    win = GestureOSWindow(args)
    win.showMaximized()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
"""
"""
