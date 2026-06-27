"""
GestureOS — media_hub.py  v2.0
================================
Hub central del sistema de presentacion gestual bimanual v3.0.
Integra: presentation_engine, dual_monitor y gesture_profile.

COMPATIBILIDAD TOUCHDESIGNER:
  Este archivo recibe datos OSC del gesture_engine.py v3.0.
  Schema OSC extendido: /gesture/composite, /gesture/left/anchor.
  Compatible directamente con los nodos OSC In CHOP de TouchDesigner.
  Al migrar a TD + Kinect Azure, solo cambia el emisor OSC.

NUEVO en v2.0:
  - Gestos compuestos via /gesture/composite (Clutch Anchor system)
  - Integración con presentation_engine.py (motor de presentación)
  - Integración con dual_monitor.py (pantalla dual / proyector)
  - Integración con gesture_profile.py (perfiles de usuario)
  - Nuevos gestos: POINTING (spotlight), PEACE, THUMBS_UP/DOWN
  - Gesto THROW: L_GRAB + R_SWIPE_R → lanzar al proyector

Pantallas:
  HOME       -> Carousel de secciones (Galeria, Diapositivas, Docs, Videos)
  GALLERY    -> Carousel de imagenes
  SLIDES     -> Carousel de carpetas de diapositivas
  DOCS       -> Carousel de documentos PDF
  VIDEOS     -> Carousel de videos
  FOCUS      -> Item abierto a pantalla completa con presentation_engine

Uso:
  python media_hub.py
  python media_hub.py --dual-monitor     (activar pantalla dual)
  python media_hub.py --profile mi_perfil
  (gesture_engine.py debe estar corriendo en paralelo)
"""

import cv2
import numpy as np
import os
import time
import threading
import math
import argparse
from pathlib import Path
from pythonosc.dispatcher import Dispatcher
from pythonosc import osc_server

# ── Importar módulos v3.0 ─────────────────────────────────────────────────────
try:
    from presentation_engine import PresentationEngine
    PRESENTATION_ENGINE_OK = True
except ImportError:
    PRESENTATION_ENGINE_OK = False
    print("[WARN] presentation_engine.py no encontrado — usando lógica interna.")

try:
    from dual_monitor import DualMonitorManager
    DUAL_MONITOR_OK = True
except ImportError:
    DUAL_MONITOR_OK = False
    print("[WARN] dual_monitor.py no encontrado — modo single-monitor.")

try:
    from gesture_profile import GestureProfile
    PROFILE_OK = True
except ImportError:
    PROFILE_OK = False
    print("[WARN] gesture_profile.py no encontrado — usando gestos por defecto.")

# ── Configuracion ─────────────────────────────────────────────────────────────
OSC_HOST   = "127.0.0.1"
OSC_PORT   = 7000
WIN_W      = 1280
WIN_H      = 720
LERP        = 0.14      # Suavizado de transformaciones
SCROLL_LERP = 0.10      # Suavizado de scroll
DWELL_TIME  = 1.5       # Segundos de hover para seleccion automatica
CARD_SPACING_HOME     = 270   # Separacion entre tiles del HOME
CARD_SPACING_CAROUSEL = 360   # Separacion entre tarjetas del carousel

# Estructura de carpetas de medios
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

# Modos de pantalla
SCREEN_HOME   = "HOME"
SCREEN_GALLERY = "GALLERY"
SCREEN_SLIDES  = "SLIDES"
SCREEN_DOCS    = "DOCS"
SCREEN_VIDEOS  = "VIDEOS"
SCREEN_FOCUS   = "FOCUS"

# ── Estado OSC compartido (hilo servidor OSC -> hilo principal) ───────────────
_lock = threading.Lock()
_osc  = {
    "hands": 0,
    "lx": 0.5, "ly": 0.5, "lg": "NONE",
    "rx": 0.5, "ry": 0.5, "rg": "NONE",
    "bd": 0.0, "ba": 0.0,
    "ts": 0.0,        # timestamp del ultimo paquete
    "composite": "L_NONE_R_NONE",   # Gesto compuesto v3.0
    "anchor": 0,                     # Mano izquierda actuando como ancla
}

def _make_handler(key):
    """Genera un handler OSC que escribe en _osc[key] de forma thread-safe."""
    def handler(addr, *args):
        with _lock:
            _osc[key] = args[0]
            if key in ("lg", "rg", "hands", "composite"):
                _osc["ts"] = time.time()
    return handler

def start_osc_server():
    d = Dispatcher()
    d.map("/gesture/hands_count",    _make_handler("hands"))
    d.map("/gesture/left/state",     _make_handler("lg"))
    d.map("/gesture/left/cx",        _make_handler("lx"))
    d.map("/gesture/left/cy",        _make_handler("ly"))
    d.map("/gesture/left/anchor",    _make_handler("anchor"))
    d.map("/gesture/right/state",    _make_handler("rg"))
    d.map("/gesture/right/cx",       _make_handler("rx"))
    d.map("/gesture/right/cy",       _make_handler("ry"))
    d.map("/gesture/bimanual/dist",  _make_handler("bd"))
    d.map("/gesture/bimanual/angle", _make_handler("ba"))
    d.map("/gesture/composite",      _make_handler("composite"))
    srv = osc_server.ThreadingOSCUDPServer((OSC_HOST, OSC_PORT), d)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"[OSC] Servidor escuchando en {OSC_HOST}:{OSC_PORT} (v3.0 schema)")
    return srv

# ── Carga de biblioteca de medios ─────────────────────────────────────────────
def scan_media():
    """
    Escanea las carpetas de medios y retorna un dict con las secciones.
    Retrocompatible: tambien lee archivos directamente en media/ raiz.
    """
    # Crear estructura de carpetas si no existe
    for path in MEDIA_DIRS.values():
        os.makedirs(path, exist_ok=True)

    sections = {}

    # --- IMAGENES ---
    image_items = []
    # Subcarpeta media/images/
    for f in sorted(os.listdir(MEDIA_DIRS["images"])):
        fp = os.path.join(MEDIA_DIRS["images"], f)
        if os.path.isfile(fp) and Path(f).suffix.lower() in IMG_EXTS:
            img = cv2.imread(fp)
            if img is not None:
                image_items.append({"name": f, "path": fp, "image": img, "type": "IMAGE"})
    # Retrocompatibilidad: imagenes en media/ raiz
    for f in sorted(os.listdir(MEDIA_ROOT)):
        fp = os.path.join(MEDIA_ROOT, f)
        if os.path.isfile(fp) and Path(f).suffix.lower() in IMG_EXTS:
            img = cv2.imread(fp)
            if img is not None:
                image_items.append({"name": f, "path": fp, "image": img, "type": "IMAGE"})
    if image_items:
        sections["images"] = image_items
        print(f"[Media] Imagenes: {len(image_items)} archivos")

    # --- DIAPOSITIVAS (carpetas dentro de media/slides/) ---
    slide_items = []
    for name in sorted(os.listdir(MEDIA_DIRS["slides"])):
        fp = os.path.join(MEDIA_DIRS["slides"], name)
        if os.path.isdir(fp):
            files = sorted([
                os.path.join(fp, f) for f in os.listdir(fp)
                if Path(f).suffix.lower() in IMG_EXTS
            ])
            if files:
                slide_items.append({
                    "name": name, "path": fp, "files": files,
                    "current_page": 0, "type": "SLIDESHOW"
                })
    # Retrocompatibilidad: carpetas directamente en media/ raiz
    for name in sorted(os.listdir(MEDIA_ROOT)):
        fp = os.path.join(MEDIA_ROOT, name)
        if os.path.isdir(fp) and name not in ("images", "slides", "docs", "videos", ".cache"):
            files = sorted([
                os.path.join(fp, f) for f in os.listdir(fp)
                if Path(f).suffix.lower() in IMG_EXTS
            ])
            if files:
                slide_items.append({
                    "name": name, "path": fp, "files": files,
                    "current_page": 0, "type": "SLIDESHOW"
                })
    if slide_items:
        sections["slides"] = slide_items
        print(f"[Media] Diapositivas: {len(slide_items)} carpeta(s)")

    # --- DOCUMENTOS (PDF por ahora, Sprint 2: PPTX/DOCX) ---
    doc_items = []
    for f in sorted(os.listdir(MEDIA_DIRS["docs"])):
        fp = os.path.join(MEDIA_DIRS["docs"], f)
        if os.path.isfile(fp) and Path(f).suffix.lower() in DOC_EXTS:
            doc_items.append({"name": f, "path": fp, "type": "PDF", "pages": None, "current_page": 0})
    if doc_items:
        sections["docs"] = doc_items
        print(f"[Media] Documentos: {len(doc_items)} archivos")

    # --- VIDEOS ---
    video_items = []
    for f in sorted(os.listdir(MEDIA_DIRS["videos"])):
        fp = os.path.join(MEDIA_DIRS["videos"], f)
        if os.path.isfile(fp) and Path(f).suffix.lower() in VID_EXTS:
            cap = cv2.VideoCapture(fp)
            thumb = None
            if cap.isOpened():
                ret, frame = cap.read()
                if ret:
                    thumb = frame
                cap.release()
            if thumb is not None:
                video_items.append({"name": f, "path": fp, "thumbnail": thumb, "type": "VIDEO"})
    # Retrocompatibilidad: videos en media/ raiz
    for f in sorted(os.listdir(MEDIA_ROOT)):
        fp = os.path.join(MEDIA_ROOT, f)
        if os.path.isfile(fp) and Path(f).suffix.lower() in VID_EXTS:
            cap = cv2.VideoCapture(fp)
            thumb = None
            if cap.isOpened():
                ret, frame = cap.read()
                if ret:
                    thumb = frame
                cap.release()
            if thumb is not None:
                video_items.append({"name": f, "path": fp, "thumbnail": thumb, "type": "VIDEO"})
    if video_items:
        sections["videos"] = video_items
        print(f"[Media] Videos: {len(video_items)} archivos")

    return sections

# ── Renderizado ───────────────────────────────────────────────────────────────

def draw_gradient_bg():
    """Fondo degradado oscuro azul-gris."""
    bg = np.zeros((WIN_H, WIN_W, 3), dtype=np.uint8)
    for y in range(WIN_H):
        t = y / WIN_H
        bg[y, :] = (
            int((1-t)*14 + t*6),
            int((1-t)*10 + t*5),
            int((1-t)*24 + t*10)
        )
    return bg

# Config de tiles del HOME
HOME_TILES = [
    {"key": "images", "label": "GALERIA",      "icon": "IMG", "color": (40, 120, 200)},
    {"key": "slides", "label": "DIAPOSITIVAS", "icon": "PPT", "color": (140, 50, 180)},
    {"key": "docs",   "label": "DOCUMENTOS",   "icon": "PDF", "color": (30, 160, 80)},
    {"key": "videos", "label": "VIDEOS",       "icon": "VID", "color": (200, 80, 30)},
]

def tile_at_cursor(rx, n_tiles, scroll_x, spacing, base_x):
    """
    Retorna el indice del tile mas cercano a la posicion del cursor (rx en 0..1).
    Devuelve -1 si el cursor no esta sobre ningun tile.
    """
    cursor_px = rx * WIN_W
    best_i, best_d = -1, 999999
    for i in range(n_tiles):
        tx = base_x + i * spacing + int(scroll_x)
        d  = abs(cursor_px - tx)
        if d < best_d:
            best_d = d
            best_i = i
    # Solo selecciona si el cursor esta dentro del ancho de una tarjeta
    if best_d < spacing * 0.55:
        return best_i
    return -1


def draw_dwell_ring(canvas, rx, ry, progress):
    """Dibuja un anillo de progreso alrededor del cursor durante el dwell."""
    if rx < 0.02 or progress <= 0:
        return
    px, py = int(rx * WIN_W), int(ry * WIN_H)
    radius = 28
    # Fondo del anillo
    cv2.circle(canvas, (px, py), radius, (40, 40, 60), 3)
    # Arco de progreso (0..1 -> 0..360 grados)
    angle = int(360 * progress)
    axes  = (radius, radius)
    # Dibujamos el arco simulado con puntos
    for deg in range(0, angle, 4):
        rad = math.radians(deg - 90)
        ex  = int(px + radius * math.cos(rad))
        ey  = int(py + radius * math.sin(rad))
        col_t = progress  # verde a medida que avanza
        col = (int(50*(1-col_t)), int(200*col_t + 100*(1-col_t)), int(255*(1-col_t)))
        cv2.circle(canvas, (ex, ey), 3, col, -1)
    # Texto de porcentaje
    pct = int(progress * 100)
    cv2.putText(canvas, f"{pct}%", (px - 14, py + 5),
                cv2.FONT_HERSHEY_SIMPLEX, 0.38, (200, 220, 255), 1, cv2.LINE_AA)


def draw_home_screen(canvas, sections, focused_idx, scroll_x, dwell_progress=0.0):
    """Renderiza la pantalla HOME con tiles de seccion."""
    # Titulo
    cv2.putText(canvas, "GestureOS", (WIN_W//2 - 130, 65),
                cv2.FONT_HERSHEY_SIMPLEX, 2.0, (210, 215, 240), 3, cv2.LINE_AA)
    cv2.putText(canvas, "Sistema de Presentacion Gestual  |  v1.0",
                (WIN_W//2 - 215, 100),
                cv2.FONT_HERSHEY_SIMPLEX, 0.52, (90, 95, 120), 1, cv2.LINE_AA)

    # Linea separadora
    cv2.line(canvas, (80, 115), (WIN_W-80, 115), (40, 45, 70), 1)

    tile_w, tile_h = 230, 210
    spacing = 270
    center_y = WIN_H // 2 + 20
    total_w   = len(HOME_TILES) * spacing - (spacing - tile_w)
    base_x    = WIN_W//2 - total_w//2 + tile_w//2

    for i, tile in enumerate(HOME_TILES):
        tx = base_x + i * spacing + int(scroll_x)
        has = tile["key"] in sections
        is_focused = (i == focused_idx)

        w = int(tile_w * 1.14) if is_focused else tile_w
        h = int(tile_h * 1.14) if is_focused else tile_h
        x1, y1 = tx - w//2, center_y - h//2
        x2, y2 = tx + w//2, center_y + h//2

        col = tile["color"]

        # Fondo del tile — brilla mas cuando esta enfocado
        alpha = 0.82 if is_focused else (0.40 if has else 0.12)
        overlay = canvas.copy()
        cv2.rectangle(overlay, (x1, y1), (x2, y2), col, -1)
        cv2.addWeighted(overlay, alpha, canvas, 1-alpha, 0, canvas)

        # Borde — blanco brillante si enfocado, tenue si no
        border_col = (255, 255, 255) if is_focused else (col[0]//2+30, col[1]//2+30, col[2]//2+30)
        border_t   = 4 if is_focused else 1
        cv2.rectangle(canvas, (x1, y1), (x2, y2), border_col, border_t)

        # Esquinas brillantes adicionales cuando esta enfocado
        if is_focused:
            corner = 18
            bright = (255, 255, 255)
            for cx2, cy2 in [(x1,y1),(x2,y1),(x1,y2),(x2,y2)]:
                dx = 1 if cx2 == x1 else -1
                dy = 1 if cy2 == y1 else -1
                cv2.line(canvas,(cx2,cy2),(cx2+dx*corner,cy2),bright,2)
                cv2.line(canvas,(cx2,cy2),(cx2,cy2+dy*corner),bright,2)

        # Icono grande
        icon_col = (255, 255, 255) if has else (60, 60, 70)
        cv2.putText(canvas, f"[{tile['icon']}]",
                    (tx - 40, center_y - 15),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.1, icon_col, 2, cv2.LINE_AA)

        # Label
        label_col = (240, 240, 255) if has else (70, 70, 80)
        lw = len(tile["label"]) * 8
        cv2.putText(canvas, tile["label"],
                    (tx - lw//2, center_y + 32),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.58, label_col, 1, cv2.LINE_AA)

        # Conteo de items
        if has:
            count = len(sections[tile["key"]])
            ct = f"{count} elemento{'s' if count != 1 else ''}"
            cv2.putText(canvas, ct, (tx - 50, center_y + 60),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.40, (160, 160, 180), 1, cv2.LINE_AA)
        else:
            cv2.putText(canvas, "carpeta vacia",
                        (tx - 50, center_y + 60),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.38, (50, 50, 60), 1, cv2.LINE_AA)

    # Hints de gestos
    hint = "Mantener cursor sobre tile = seleccionar   |   Pinch R = seleccionar rapido   |   Pinch L + mover = scroll"
    cv2.putText(canvas, hint, (WIN_W//2 - 390, WIN_H - 28),
                cv2.FONT_HERSHEY_SIMPLEX, 0.40, (70, 75, 100), 1, cv2.LINE_AA)


def draw_carousel_screen(canvas, items, focused_idx, scroll_x, title, dwell_progress=0.0):
    """Renderiza un carousel de items (imagenes, slides, docs, videos)."""
    # Header
    cv2.rectangle(canvas, (0, 0), (WIN_W, 52), (8, 9, 16), -1)
    cv2.putText(canvas, f"<  {title}", (18, 36),
                cv2.FONT_HERSHEY_SIMPLEX, 0.75, (180, 185, 220), 2, cv2.LINE_AA)
    cv2.putText(canvas, "Swipe arriba/abajo = volver  |  Pinch R = abrir",
                (WIN_W - 380, 36),
                cv2.FONT_HERSHEY_SIMPLEX, 0.40, (70, 75, 95), 1, cv2.LINE_AA)

    card_y  = WIN_H // 2 + 40
    card_w, card_h = 300, 215

    for i, item in enumerate(items):
        cx = WIN_W//2 + i * 360 + int(scroll_x)
        if cx < -280 or cx > WIN_W + 280:
            continue

        is_sel = (i == focused_idx)
        w = int(card_w * 1.16) if is_sel else card_w
        h = int(card_h * 1.16) if is_sel else card_h
        x1, y1 = cx - w//2, card_y - h//2

        # Miniatura
        thumb = None
        if item["type"] == "IMAGE":
            thumb = item["image"]
        elif item["type"] == "VIDEO":
            thumb = item["thumbnail"]
        elif item["type"] == "SLIDESHOW":
            thumb = cv2.imread(item["files"][0]) if item.get("files") else None
        elif item["type"] == "PDF":
            # Intentar buscar la primera pagina en cache para usar de miniatura
            from document_converter import get_file_hash_path
            cache_dir = get_file_hash_path(item["path"])
            first_page_path = os.path.join(cache_dir, "page_001.png") if cache_dir else None
            
            if first_page_path and os.path.exists(first_page_path):
                thumb = cv2.imread(first_page_path)
            else:
                ext = Path(item["path"]).suffix.lower()
                thumb = np.full((card_h, card_w, 3), (12, 12, 18), dtype=np.uint8)
                if ext in (".pptx", ".ppt"):
                    theme_color = (30, 80, 220)
                    ext_lbl = "PPTX"
                elif ext in (".docx", ".doc"):
                    theme_color = (220, 100, 30)
                    ext_lbl = "DOCX"
                else:
                    theme_color = (30, 30, 200)
                    ext_lbl = "PDF"
                cv2.rectangle(thumb, (10, 10), (card_w-10, card_h-10), theme_color, 2)
                cv2.putText(thumb, ext_lbl, (card_w//2 - 50, card_h//2 - 10),
                            cv2.FONT_HERSHEY_SIMPLEX, 1.2, theme_color, 3, cv2.LINE_AA)
                cv2.putText(thumb, "Abrir para cargar", (card_w//2 - 68, card_h//2 + 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, (130, 135, 150), 1, cv2.LINE_AA)

        if thumb is not None:
            try:
                resized = cv2.resize(thumb, (w, h))
                x1c = max(0, x1); y1c = max(0, y1)
                x2c = min(WIN_W, x1+w); y2c = min(WIN_H, y1+h)
                if x2c > x1c and y2c > y1c:
                    sx, sy = x1c-x1, y1c-y1
                    canvas[y1c:y2c, x1c:x2c] = resized[sy:sy+(y2c-y1c), sx:sx+(x2c-x1c)]
            except Exception:
                pass

        # Borde de seleccion
        border = (0, 230, 255) if is_sel else (40, 45, 60)
        cv2.rectangle(canvas, (x1, y1), (x1+w, y1+h), border, 3 if is_sel else 1)

        # Badge de tipo
        ext_lower = Path(item["path"]).suffix.lower()
        if ext_lower in (".pptx", ".ppt"):
            badge_col = (30, 80, 220)
            badge_txt = "PPTX"
        elif ext_lower in (".docx", ".doc"):
            badge_col = (220, 100, 30)
            badge_txt = "DOCX"
        elif ext_lower == ".pdf":
            badge_col = (30, 30, 200)
            badge_txt = "PDF"
        else:
            type_colors = {"IMAGE": (200, 150, 30), "VIDEO": (30, 200, 60), "SLIDESHOW": (160, 80, 220)}
            badge_col = type_colors.get(item["type"], (100, 100, 100))
            badge_txt = item["type"]
            
        cv2.rectangle(canvas, (x1+6, y1+6), (x1+90, y1+26), (10, 10, 15), -1)
        cv2.putText(canvas, badge_txt, (x1+10, y1+21),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, badge_col, 1, cv2.LINE_AA)

        # Nombre del archivo
        name_s = item["name"][:24]
        cv2.putText(canvas, name_s, (x1+8, y1+h-10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.40, (220, 222, 235), 1, cv2.LINE_AA)

        # Info extra para slideshow y documentos
        if item["type"] == "SLIDESHOW":
            pages = len(item.get("files", []))
            cv2.putText(canvas, f"{pages} pags", (x1+w-70, y1+h-10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.38, (160, 100, 220), 1, cv2.LINE_AA)
        elif item["type"] == "PDF":
            pages = 0
            if item.get("pages"):
                pages = len(item["pages"])
            else:
                from document_converter import get_file_hash_path
                cache_dir = get_file_hash_path(item["path"])
                if cache_dir and os.path.exists(cache_dir):
                    pages = len([f for f in os.listdir(cache_dir) if f.startswith("page_") and f.endswith(".png")])
            if pages > 0:
                cv2.putText(canvas, f"{pages} pags", (x1+w-70, y1+h-10),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.38, (100, 200, 100), 1, cv2.LINE_AA)

    # Hint
    cv2.putText(canvas,
                "Mantener cursor sobre item = abrir   |   Pinch R = abrir rapido   |   Pinch L + mover = scroll   |   Swipe U/D = volver",
                (WIN_W//2 - 400, WIN_H - 18),
                cv2.FONT_HERSHEY_SIMPLEX, 0.37, (65, 70, 95), 1, cv2.LINE_AA)


def get_transformed_frame(img, ox, oy, scale, rot, opacity=1.0):
    """Aplica zoom, pan y rotacion a una imagen y la centra en el canvas."""
    canvas = np.zeros((WIN_H, WIN_W, 3), dtype=np.uint8)
    h0, w0 = img.shape[:2]
    M = cv2.getRotationMatrix2D((w0/2.0, h0/2.0), rot, scale)
    M[0, 2] += WIN_W/2.0 + ox - w0/2.0
    M[1, 2] += WIN_H/2.0 + oy - h0/2.0
    warped = cv2.warpAffine(img, M, (WIN_W, WIN_H), borderValue=(8, 8, 18))
    if opacity < 1.0:
        warped = (warped * opacity).astype(np.uint8)
    return warped


def draw_focus_ui(canvas, item, cur_scale, cur_rot):
    """Dibuja la barra de info y hints cuando un item esta en FOCUS."""
    # Header semi-transparente
    overlay = canvas.copy()
    cv2.rectangle(overlay, (0, 0), (WIN_W, 46), (8, 9, 16), -1)
    cv2.addWeighted(overlay, 0.80, canvas, 0.20, 0, canvas)

    cv2.putText(canvas, item["name"], (12, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.60, (210, 215, 240), 1, cv2.LINE_AA)

    # Info de escala y rotacion
    info = f"Zoom: {cur_scale:.1f}x  Rot: {cur_rot:.0f}deg"
    cv2.putText(canvas, info, (WIN_W - 260, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (120, 125, 150), 1, cv2.LINE_AA)

    # Indicador de pagina para slideshow y documentos
    if item["type"] in ("SLIDESHOW", "PDF"):
        page = item["current_page"] + 1
        total = len(item["files"]) if item["type"] == "SLIDESHOW" else (len(item["pages"]) if item.get("pages") else 0)
        if total > 0:
            page_txt = f"{page} / {total}"
            cv2.rectangle(canvas, (WIN_W//2 - 50, 50), (WIN_W//2 + 50, 74), (12, 12, 20), -1)
            cv2.putText(canvas, page_txt, (WIN_W//2 - 35, 68),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (200, 200, 220), 1, cv2.LINE_AA)

    # Hints en la parte inferior
    hints = "Swipe L/R: pagina  |  Swipe U/D: volver  |  Palm R: reset  |  Grab L: pan  |  2x Pinch: zoom+giro"
    cv2.putText(canvas, hints, (WIN_W//2 - 380, WIN_H - 12),
                cv2.FONT_HERSHEY_SIMPLEX, 0.36, (60, 65, 90), 1, cv2.LINE_AA)


def draw_status_bar(canvas, screen, osc_ok, lg, rg, hands, clutch):
    """Barra de estado siempre visible (superpuesta sobre el contenido)."""
    # Solo cuando hay senial OSC activa
    if not osc_ok and screen != SCREEN_HOME:
        return

    # Fondo semi-transparente
    bar_h = 40
    overlay = canvas.copy()
    cv2.rectangle(overlay, (0, WIN_H - bar_h), (WIN_W, WIN_H), (6, 7, 14), -1)
    cv2.addWeighted(overlay, 0.75, canvas, 0.25, 0, canvas)

    # Gesto mano izquierda
    lg_active = lg not in ("NONE", "HOVER", "OPEN_PALM")
    lg_col = (255, 140, 0) if lg_active else (70, 75, 100)
    cv2.putText(canvas, f"L:{lg}", (10, WIN_H - 12),
                cv2.FONT_HERSHEY_SIMPLEX, 0.48, lg_col, 1 if not lg_active else 2, cv2.LINE_AA)

    # Gesto mano derecha
    rg_active = rg not in ("NONE", "HOVER", "OPEN_PALM")
    rg_col = (0, 160, 255) if rg_active else (70, 75, 100)
    cv2.putText(canvas, f"R:{rg}", (220, WIN_H - 12),
                cv2.FONT_HERSHEY_SIMPLEX, 0.48, rg_col, 1 if not rg_active else 2, cv2.LINE_AA)

    # Modo clutch activo
    if clutch != "NONE":
        c_colors = {"SCROLL": (0, 220, 200), "PAN": (220, 180, 0), "ZOOM": (100, 255, 100)}
        cv2.putText(canvas, f"[{clutch}]",
                    (430, WIN_H - 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.48, c_colors.get(clutch, (200, 200, 200)),
                    2, cv2.LINE_AA)

    # Modo de pantalla
    cv2.putText(canvas, screen, (WIN_W//2 - 40, WIN_H - 12),
                cv2.FONT_HERSHEY_SIMPLEX, 0.48, (130, 135, 160), 1, cv2.LINE_AA)

    # OSC indicator
    osc_col = (50, 220, 80) if osc_ok else (60, 60, 200)
    osc_lbl = "OSC" if osc_ok else "WAIT"
    cv2.circle(canvas, (WIN_W - 55, WIN_H - 18), 7, osc_col, -1)
    cv2.putText(canvas, osc_lbl, (WIN_W - 42, WIN_H - 12),
                cv2.FONT_HERSHEY_SIMPLEX, 0.40, osc_col, 1, cv2.LINE_AA)

    # Manos detectadas
    h_col = (80, 220, 80) if hands > 0 else (60, 60, 80)
    cv2.putText(canvas, f"Manos:{hands}", (WIN_W - 130, WIN_H - 12),
                cv2.FONT_HERSHEY_SIMPLEX, 0.40, h_col, 1, cv2.LINE_AA)


def draw_cursor(canvas, rx, ry, rg):
    """Dibuja el cursor de la mano derecha en la pantalla."""
    if rx < 0.02:
        return
    px, py = int(rx * WIN_W), int(ry * WIN_H)
    if rg == "PINCH":
        col = (60, 255, 100)
        cv2.circle(canvas, (px, py), 7, col, -1)
        cv2.circle(canvas, (px, py), 16, col, 2)
        cv2.circle(canvas, (px, py), 24, col, 1)
    elif rg in ("SWIPE_L", "SWIPE_R", "SWIPE_U", "SWIPE_D"):
        col = (220, 60, 220)
        cv2.circle(canvas, (px, py), 16, col, 3)
        cv2.circle(canvas, (px, py), 6, col, -1)
    elif rg == "GRAB":
        col = (220, 160, 30)
        cv2.circle(canvas, (px, py), 14, col, 3)
        cv2.circle(canvas, (px, py), 5, col, -1)
    else:
        col = (0, 150, 255)
        cv2.circle(canvas, (px, py), 13, col, 2)
        cv2.circle(canvas, (px, py), 2, col, -1)


# ── Filtro Debouncer para evitar cambios bruscos de gestos ───────────────────
class GestureDebouncer:
    def __init__(self, threshold=4):
        self.threshold = threshold
        self.active_gesture = "NONE"
        self.candidate_gesture = "NONE"
        self.counter = 0

    def update(self, new_gesture):
        if new_gesture == self.active_gesture:
            self.candidate_gesture = new_gesture
            self.counter = 0
            return self.active_gesture

        if new_gesture == self.candidate_gesture:
            self.counter += 1
            if self.counter >= self.threshold:
                self.active_gesture = new_gesture
                self.counter = 0
        else:
            self.candidate_gesture = new_gesture
            self.counter = 1

        return self.active_gesture


# ── Loop principal ─────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="GestureOS v2.0 — Hub de Presentación")
    parser.add_argument("--dual-monitor", action="store_true", help="Activar pantalla dual")
    parser.add_argument("--profile",      type=str, default="default", help="Perfil de gestos")
    parser.add_argument("--auto-advance", type=float, default=0, metavar="SEGUNDOS",
                        help="Avance automático de slides (0 = desactivado)")
    args = parser.parse_args()

    print("\n[GestureOS v2.0] Iniciando...")
    print("  Motor: gesture_engine.py debe estar corriendo en otra terminal.")
    print("  Q = salir  |  R = reset transformaciones  |  ESC = volver atras")
    if args.dual_monitor:
        print("  Modo dual-monitor ACTIVADO")
    print()

    # ── Inicializar Dual Monitor (opcional) ───────────────────────────────────
    dual_monitor = None
    if args.dual_monitor and DUAL_MONITOR_OK:
        dual_monitor = DualMonitorManager()
        dual_monitor.start()
        print(f"[DualMonitor] {dual_monitor.monitor_summary}")

    # ── Cargar perfil de gestos ────────────────────────────────────────────────
    profile = None
    if PROFILE_OK:
        profile = GestureProfile(args.profile)
        profile.load()
        print(f"[Profile] Perfil cargado: {args.profile}")

    # Escanear medios
    sections = scan_media()
    if not sections:
        print("[WARN] No se encontraron medios. Coloca archivos en las carpetas media/.")
        print("       Ejecuta 'python generate_test_media.py' para crear archivos de prueba.")

    # Iniciar servidor OSC
    start_osc_server()

    # ── Estado de navegacion ──────────────────────────────────────────────────
    screen      = SCREEN_HOME
    section_key = None
    section_items = []
    focus_item  = None

    # Scroll del HOME
    home_scroll_t = 0.0
    home_scroll_c = 0.0
    home_focused  = 0

    # Scroll del carousel activo
    car_scroll_t  = 0.0
    car_scroll_c  = 0.0
    car_focused   = 0

    # Dwell selection (hover para seleccionar)
    dwell_tile       = -1    # tile/item que se esta sobrevolando
    dwell_start_t    = 0.0   # momento en que empezo el hover
    dwell_progress   = 0.0   # 0.0 .. 1.0
    dwell_triggered  = False # evitar re-disparo

    # Debounce de enfoque de cursor
    cursor_hover_tile    = -1
    cursor_hover_start_t = 0.0

    # Retencion de gesto de retroceso (OPEN_PALM)
    back_gesture_start_t = 0.0
    back_gesture_triggered = False

    # Transformaciones en FOCUS
    tgt_ox, tgt_oy         = 0.0, 0.0
    cur_ox, cur_oy         = 0.0, 0.0
    tgt_scale, cur_scale   = 1.0, 1.0
    tgt_rot,   cur_rot     = 0.0, 0.0

    # Estado bimanual de zoom
    bm_zooming      = False
    bm_start_dist   = 0.2
    bm_start_scale  = 1.0
    bm_start_angle  = 0.0
    bm_start_rot    = 0.0

    # Clutch (modo de arrastre)
    clutch_mode     = "NONE"   # "SCROLL" | "PAN" | "NONE"
    clutch_lx       = 0.5
    clutch_ly       = 0.5
    clutch_scroll_b = 0.0
    clutch_ox_b     = 0.0
    clutch_oy_b     = 0.0

    # Cooldown de swipes (reducido para navegacion mas rapida)
    swipe_cd   = 0.40
    last_swipe = 0.0

    # Video
    vid_cap        = None
    vid_playing    = True
    vid_last_frame = None

    # Transicion de entrada
    transition = 1.0

    # Historial de gestos
    prev_lg = "NONE"
    prev_rg = "NONE"
    lg_debouncer = GestureDebouncer(threshold=4)
    rg_debouncer = GestureDebouncer(threshold=4)

    # Ventana principal
    cv2.namedWindow("GestureOS", cv2.WINDOW_NORMAL)
    cv2.resizeWindow("GestureOS", WIN_W, WIN_H)

    # ── Inicializar Presentation Engine ──────────────────────────────────────
    pres_engine = None
    if PRESENTATION_ENGINE_OK:
        pres_engine = PresentationEngine(dual_monitor=dual_monitor)
        if args.auto_advance > 0:
            pres_engine.set_auto_advance(True, args.auto_advance)

    print("[GestureOS v2.0] Listo.\n")

    while True:
        t0 = time.time()

        # ── Leer estado OSC ───────────────────────────────────────────────────
        with _lock:
            hands     = _osc["hands"]
            lg        = _osc["lg"]
            lx, ly    = _osc["lx"], _osc["ly"]
            rg        = _osc["rg"]
            rx, ry    = _osc["rx"], _osc["ry"]
            bd, ba    = _osc["bd"], _osc["ba"]
            composite = _osc["composite"]
            last_t    = _osc["ts"]

        # Debounce de gestos recibidos por OSC
        lg = lg_debouncer.update(lg)
        rg = rg_debouncer.update(rg)

        osc_ok     = (time.time() - last_t) < 1.2
        lg_changed = (lg != prev_lg)
        rg_changed = (rg != prev_rg)
        now        = time.time()

        # ── Teclado (fallback de control) ─────────────────────────────────────
        key = cv2.waitKey(1) & 0xFF
        if key in (ord("q"), ord("Q")):
            break
        elif key in (ord("r"), ord("R")):
            tgt_ox, tgt_oy     = 0.0, 0.0
            tgt_scale, tgt_rot = 1.0, 0.0
        elif key == 27:  # ESC → volver
            if screen == SCREEN_FOCUS:
                screen = {
                    "images": SCREEN_GALLERY, "slides": SCREEN_SLIDES,
                    "docs":   SCREEN_DOCS,    "videos": SCREEN_VIDEOS,
                }.get(section_key, SCREEN_HOME)
            elif screen != SCREEN_HOME:
                screen = SCREEN_HOME

        # ── Logica de gestos (solo cuando OSC esta activo) ────────────────────
        if osc_ok:

            # Detectores de swipe (cualquiera de las dos manos)
            swipe_l = (lg == "SWIPE_L" and lg_changed) or (rg == "SWIPE_L" and rg_changed)
            swipe_r = (lg == "SWIPE_R" and lg_changed) or (rg == "SWIPE_R" and rg_changed)
            swipe_u = (lg == "SWIPE_U" and lg_changed) or (rg == "SWIPE_U" and rg_changed)
            swipe_d = (lg == "SWIPE_D" and lg_changed) or (rg == "SWIPE_D" and rg_changed)
            h_swipe = swipe_l or swipe_r
            v_swipe = swipe_u or swipe_d

            # ── Calcular tile/item bajo el cursor ────────────────────────────
            n_home = len(HOME_TILES)
            home_base_x = WIN_W//2 - (n_home * CARD_SPACING_HOME - (CARD_SPACING_HOME - 230))//2 + 115

            if screen == SCREEN_HOME:
                hovered = tile_at_cursor(rx, n_home, home_scroll_c, CARD_SPACING_HOME, home_base_x)
                if hovered >= 0:
                    if hovered != home_focused:
                        if cursor_hover_tile != hovered:
                            cursor_hover_tile = hovered
                            cursor_hover_start_t = now
                        elif now - cursor_hover_start_t >= 0.25:
                            home_focused = hovered
                    else:
                        cursor_hover_tile = hovered
                else:
                    cursor_hover_tile = -1
            elif screen in (SCREEN_GALLERY, SCREEN_SLIDES, SCREEN_DOCS, SCREEN_VIDEOS):
                n_items = len(section_items)
                car_base_x = WIN_W // 2
                hovered = tile_at_cursor(rx, n_items, car_scroll_c, CARD_SPACING_CAROUSEL, car_base_x)
                if hovered >= 0:
                    if hovered != car_focused:
                        if cursor_hover_tile != hovered:
                            cursor_hover_tile = hovered
                            cursor_hover_start_t = now
                        elif now - cursor_hover_start_t >= 0.25:
                            car_focused = hovered
                    else:
                        cursor_hover_tile = hovered
                else:
                    cursor_hover_tile = -1
            else:
                hovered = -1
                cursor_hover_tile = -1

            # ── Dwell selection (hover sostenido = seleccion automatica) ──────
            if screen in (SCREEN_HOME, SCREEN_GALLERY, SCREEN_SLIDES, SCREEN_DOCS, SCREEN_VIDEOS):
                current_hover = home_focused if screen == SCREEN_HOME else car_focused

                if hovered == current_hover and hovered >= 0 and clutch_mode != "SCROLL":
                    if dwell_tile != current_hover:
                        # Nuevo tile bajo el cursor
                        dwell_tile      = current_hover
                        dwell_start_t   = now
                        dwell_triggered = False
                        dwell_progress  = 0.0
                    else:
                        elapsed_dwell = now - dwell_start_t
                        dwell_progress = min(1.0, elapsed_dwell / DWELL_TIME)

                        if dwell_progress >= 1.0 and not dwell_triggered:
                            dwell_triggered = True
                            # Disparar seleccion
                            if screen == SCREEN_HOME:
                                tile = HOME_TILES[home_focused]
                                if tile["key"] in sections:
                                    section_key   = tile["key"]
                                    section_items = sections[section_key]
                                    car_scroll_t = car_scroll_c = 0.0
                                    car_focused  = 0
                                    screen = {"images": SCREEN_GALLERY, "slides": SCREEN_SLIDES,
                                              "docs": SCREEN_DOCS, "videos": SCREEN_VIDEOS}[section_key]
                                    dwell_progress = 0.0
                                    print(f"[Dwell] --> {screen}")
                            else:
                                focus_item = section_items[car_focused]
                                screen     = SCREEN_FOCUS
                                transition = 0.0
                                tgt_ox, tgt_oy     = 0.0, 0.0
                                tgt_scale, tgt_rot = 1.0, 0.0
                                cur_scale  = 0.75
                                bm_zooming = False
                                dwell_progress = 0.0
                                print(f"[Dwell] --> Focus {focus_item['name']}")
                                if focus_item["type"] == "VIDEO":
                                    if vid_cap: vid_cap.release()
                                    vid_cap = cv2.VideoCapture(focus_item["path"])
                                    vid_playing = True
                                    vid_last_frame = None
                else:
                    # Cursor salio del tile
                    dwell_tile      = -1
                    dwell_start_t   = now
                    dwell_progress  = 0.0
                    dwell_triggered = False
            else:
                dwell_progress = 0.0

            # ════════════════════════════════════════════════════════
            # HOME SCREEN
            # ════════════════════════════════════════════════════════
            if screen == SCREEN_HOME:
                n = len(HOME_TILES)

                # L PINCH → activar scroll de tiles
                if lg == "PINCH":
                    if clutch_mode != "SCROLL" or lg_changed:
                        clutch_mode     = "SCROLL"
                        clutch_lx       = lx
                        clutch_scroll_b = home_scroll_t
                        dwell_progress  = 0.0  # cancelar dwell al scrollear
                    else:
                        dlx = lx - clutch_lx
                        home_scroll_t = clutch_scroll_b + dlx * WIN_W * 1.5
                else:
                    if clutch_mode == "SCROLL":
                        clutch_mode = "NONE"

                # Limitar scroll del home
                home_scroll_t = max(-(n-1) * float(CARD_SPACING_HOME), min(0.0, home_scroll_t))

                # R PINCH → seleccion rapida (no necesita rg_changed, solo cooldown)
                if rg == "PINCH" and rg_changed and clutch_mode != "SCROLL":
                    tile = HOME_TILES[home_focused]
                    if tile["key"] in sections:
                        section_key   = tile["key"]
                        section_items = sections[section_key]
                        car_scroll_t  = 0.0
                        car_scroll_c  = 0.0
                        car_focused   = 0
                        screen = {
                            "images": SCREEN_GALLERY, "slides": SCREEN_SLIDES,
                            "docs":   SCREEN_DOCS,    "videos": SCREEN_VIDEOS,
                        }[section_key]
                        dwell_progress = 0.0
                        print(f"[Pinch] --> {screen}  ({len(section_items)} items)")
                    else:
                        print(f"[Nav] Seccion '{tile['key']}' sin contenido.")

            # ══════════════════════════════════════════════════════════════
            # CAROUSEL (GALLERY / SLIDES / DOCS / VIDEOS)
            # ══════════════════════════════════════════════════════════════
            elif screen in (SCREEN_GALLERY, SCREEN_SLIDES, SCREEN_DOCS, SCREEN_VIDEOS):

                # Control de OPEN_PALM sostenido de la mano derecha para retroceder
                back_triggered = False
                if rg == "OPEN_PALM":
                    if not back_gesture_triggered:
                        if back_gesture_start_t == 0.0:
                            back_gesture_start_t = now
                        elif now - back_gesture_start_t >= 0.40:
                            back_triggered = True
                            back_gesture_triggered = True
                else:
                    if v_swipe and (now - last_swipe > swipe_cd):
                        back_triggered = True
                    if rg != "OPEN_PALM":
                        back_gesture_start_t = 0.0
                        back_gesture_triggered = False

                if back_triggered:
                    screen      = SCREEN_HOME
                    last_swipe  = now
                    clutch_mode = "NONE"
                    dwell_progress = 0.0
                    back_gesture_start_t = 0.0
                    back_gesture_triggered = False
                    print("[Nav] --> HOME")

                # L PINCH → activar scroll del carousel
                elif lg == "PINCH":
                    if clutch_mode != "SCROLL" or lg_changed:
                        clutch_mode     = "SCROLL"
                        clutch_lx       = lx
                        clutch_scroll_b = car_scroll_t
                        dwell_progress  = 0.0
                    else:
                        dlx = lx - clutch_lx
                        car_scroll_t = clutch_scroll_b + dlx * WIN_W * 1.6
                else:
                    if clutch_mode == "SCROLL":
                        clutch_mode = "NONE"

                # Limitar carousel
                max_s = max(0.0, (len(section_items) - 1) * float(CARD_SPACING_CAROUSEL))
                car_scroll_t = max(-max_s, min(0.0, car_scroll_t))

                # R PINCH → abrir item en FOCUS (seleccion rapida)
                if rg == "PINCH" and rg_changed and clutch_mode != "SCROLL":
                    focus_item = section_items[car_focused]
                    screen     = SCREEN_FOCUS
                    transition = 0.0
                    tgt_ox, tgt_oy     = 0.0, 0.0
                    tgt_scale, tgt_rot = 1.0, 0.0
                    cur_scale  = 0.75
                    bm_zooming = False
                    dwell_progress = 0.0
                    print(f"[Pinch] --> Focus {focus_item['name']}")

                    if focus_item["type"] == "VIDEO":
                        if vid_cap:
                            vid_cap.release()
                        vid_cap        = cv2.VideoCapture(focus_item["path"])
                        vid_playing    = True
                        vid_last_frame = None

            # ══════════════════════════════════════════════════════════════
            # FOCUS  (item a pantalla completa)
            # ══════════════════════════════════════════════════════════════
            elif screen == SCREEN_FOCUS:

                # Control de OPEN_PALM sostenido de la mano izquierda para retroceder
                back_focus = False
                if lg == "OPEN_PALM":
                    if not back_gesture_triggered:
                        if back_gesture_start_t == 0.0:
                            back_gesture_start_t = now
                        elif now - back_gesture_start_t >= 0.40:
                            back_focus = True
                            back_gesture_triggered = True
                else:
                    if v_swipe and (now - last_swipe > swipe_cd):
                        back_focus = True
                    if lg != "OPEN_PALM":
                        back_gesture_start_t = 0.0
                        back_gesture_triggered = False

                if back_focus:
                    screen = {
                        "images": SCREEN_GALLERY, "slides": SCREEN_SLIDES,
                        "docs":   SCREEN_DOCS,    "videos": SCREEN_VIDEOS,
                    }.get(section_key, SCREEN_HOME)
                    last_swipe  = now
                    clutch_mode = "NONE"
                    bm_zooming  = False
                    back_gesture_start_t = 0.0
                    back_gesture_triggered = False
                    if vid_cap:
                        vid_cap.release()
                        vid_cap = None
                        vid_last_frame = None
                    print(f"[Nav] --> {screen}")

                # Swipe horizontal → cambiar pagina (slideshow / PDF)
                elif h_swipe and (now - last_swipe > swipe_cd):
                    if focus_item and focus_item["type"] in ("SLIDESHOW", "PDF"):
                        files = focus_item.get("files") or focus_item.get("pages") or []
                        if files:
                            if swipe_l:
                                focus_item["current_page"] = (focus_item["current_page"] + 1) % len(files)
                                tgt_ox, cur_ox = 40.0, -40.0
                            elif swipe_r:
                                focus_item["current_page"] = (focus_item["current_page"] - 1) % len(files)
                                tgt_ox, cur_ox = -40.0, 40.0
                            last_swipe = now
                            print(f"[Slide] Pagina {focus_item['current_page']+1}/{len(files)}")

                # Bimanual PINCH en ambas manos → ZOOM + ROTACION
                elif hands == 2 and lg == "PINCH" and rg == "PINCH":
                    if not bm_zooming:
                        bm_zooming     = True
                        bm_start_dist  = max(bd, 0.02)
                        bm_start_scale = tgt_scale
                        bm_start_angle = ba
                        bm_start_rot   = tgt_rot
                        clutch_mode    = "ZOOM"
                    else:
                        if bm_start_dist > 0.02:
                            tgt_scale = max(0.15, min(6.0, bm_start_scale * (bd / bm_start_dist)))
                        tgt_rot = bm_start_rot - (ba - bm_start_angle)

                else:
                    bm_zooming  = False
                    if clutch_mode == "ZOOM":
                        clutch_mode = "NONE"

                    # L GRAB → activar PAN
                    if lg == "GRAB":
                        if clutch_mode != "PAN" or lg_changed:
                            clutch_mode = "PAN"
                            clutch_lx, clutch_ly = lx, ly
                            clutch_ox_b, clutch_oy_b = tgt_ox, tgt_oy
                        else:
                            tgt_ox = clutch_ox_b + (lx - clutch_lx) * WIN_W * 1.3
                            tgt_oy = clutch_oy_b + (ly - clutch_ly) * WIN_H * 1.3
                    else:
                        if clutch_mode == "PAN":
                            clutch_mode = "NONE"

                    # R SPREAD → Zoom In continuo
                    if rg == "SPREAD":
                        tgt_scale = min(6.0, tgt_scale + 0.028)

                    # R PINCH sostenido → Zoom Out continuo
                    elif rg == "PINCH" and not rg_changed:
                        tgt_scale = max(0.15, tgt_scale - 0.028)

                    # R OPEN_PALM → Reset transformaciones
                    if rg == "OPEN_PALM" and rg_changed:
                        tgt_ox, tgt_oy     = 0.0, 0.0
                        tgt_scale, tgt_rot = 1.0, 0.0
                        # Pausa/reanuda video
                        if focus_item and focus_item["type"] == "VIDEO" and vid_cap:
                            vid_playing = not vid_playing
                            print(f"[Video] {'Reproduciendo' if vid_playing else 'Pausado'}")

        prev_lg = lg
        prev_rg = rg

        # ── Interpolacion suave (Lerp) ─────────────────────────────────────────
        cur_ox    += (tgt_ox    - cur_ox)    * LERP
        cur_oy    += (tgt_oy    - cur_oy)    * LERP
        cur_scale += (tgt_scale - cur_scale) * LERP
        cur_rot   += (tgt_rot   - cur_rot)   * LERP

        home_scroll_c += (home_scroll_t - home_scroll_c) * SCROLL_LERP
        car_scroll_c  += (car_scroll_t  - car_scroll_c)  * SCROLL_LERP

        if transition < 1.0:
            transition = min(1.0, transition + 0.055)

        # ── Renderizado ────────────────────────────────────────────────────────
        canvas = draw_gradient_bg()

        if screen == SCREEN_HOME:
            draw_home_screen(canvas, sections, home_focused, home_scroll_c, dwell_progress)

        elif screen in (SCREEN_GALLERY, SCREEN_SLIDES, SCREEN_DOCS, SCREEN_VIDEOS):
            labels = {
                SCREEN_GALLERY: "GALERIA DE IMAGENES",
                SCREEN_SLIDES:  "DIAPOSITIVAS",
                SCREEN_DOCS:    "DOCUMENTOS",
                SCREEN_VIDEOS:  "VIDEOS",
            }
            draw_carousel_screen(canvas, section_items, car_focused,
                                 car_scroll_c, labels[screen], dwell_progress)

        elif screen == SCREEN_FOCUS and focus_item:
            # Obtener imagen del frame actual
            img = None

            if focus_item["type"] == "IMAGE":
                img = focus_item["image"]

            elif focus_item["type"] == "SLIDESHOW":
                page_path = focus_item["files"][focus_item["current_page"]]
                img = cv2.imread(page_path)

            elif focus_item["type"] == "VIDEO":
                if vid_cap and vid_playing:
                    ret, frame = vid_cap.read()
                    if not ret:
                        vid_cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        ret, frame = vid_cap.read()
                    if ret:
                        vid_last_frame = frame
                img = vid_last_frame if vid_last_frame is not None else focus_item.get("thumbnail")

                # Barra de progreso de video
                if vid_cap:
                    total_f = vid_cap.get(cv2.CAP_PROP_FRAME_COUNT)
                    curr_f  = vid_cap.get(cv2.CAP_PROP_POS_FRAMES)
                    if total_f > 0:
                        prog_w = int(WIN_W * curr_f / total_f)
                        cv2.rectangle(canvas, (0, WIN_H-8), (WIN_W, WIN_H), (20, 22, 35), -1)
                        cv2.rectangle(canvas, (0, WIN_H-8), (prog_w, WIN_H), (0, 210, 80), -1)

            elif focus_item["type"] == "PDF":
                if focus_item.get("pages") is None:
                    loading_canvas = draw_gradient_bg()
                    cv2.putText(loading_canvas, "Cargando y procesando documento...", (WIN_W//2 - 250, WIN_H//2),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.75, (200, 200, 220), 2, cv2.LINE_AA)
                    cv2.putText(loading_canvas, "Esto puede tomar unos segundos...", (WIN_W//2 - 190, WIN_H//2 + 35),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.50, (130, 135, 150), 1, cv2.LINE_AA)
                    cv2.imshow("GestureOS", loading_canvas)
                    cv2.waitKey(1)
                    
                    from document_converter import convert_document
                    try:
                        pages = convert_document(focus_item["path"])
                        focus_item["pages"] = pages
                        focus_item["current_page"] = 0
                    except Exception as e:
                        print(f"[ERROR Loading Document] {e}")
                        focus_item["pages"] = []
                
                if focus_item.get("pages"):
                    page_path = focus_item["pages"][focus_item["current_page"]]
                    img = cv2.imread(page_path)
                else:
                    img = np.full((WIN_H, WIN_W, 3), (12, 12, 30), dtype=np.uint8)
                    cv2.putText(img, "Error al cargar el documento", (WIN_W//2 - 180, WIN_H//2),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.75, (60, 60, 220), 2, cv2.LINE_AA)

            # Renderizar con transformaciones
            if img is not None:
                if transition < 1.0:
                    detail = get_transformed_frame(img, cur_ox, cur_oy,
                                                   cur_scale * 0.88, cur_rot, transition)
                    canvas = cv2.addWeighted(canvas, 1 - transition, detail, transition, 0)
                else:
                    canvas = get_transformed_frame(img, cur_ox, cur_oy, cur_scale, cur_rot)

            # UI de FOCUS
            draw_focus_ui(canvas, focus_item, cur_scale, cur_rot)

            # Indicador de PAUSE en video
            if focus_item["type"] == "VIDEO" and vid_cap and not vid_playing:
                cv2.rectangle(canvas, (WIN_W-130, 52), (WIN_W-12, 86), (10, 10, 18), -1)
                cv2.putText(canvas, "II PAUSE", (WIN_W-118, 76),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 60, 220), 2, cv2.LINE_AA)

        # ── Overlays comunes ──────────────────────────────────────────────────
        draw_status_bar(canvas, screen, osc_ok, lg, rg, hands, clutch_mode)

        if osc_ok:
            draw_cursor(canvas, rx, ry, rg)
            # Anillo de progreso dwell sobre el cursor
            if dwell_progress > 0.05 and screen != SCREEN_FOCUS:
                draw_dwell_ring(canvas, rx, ry, dwell_progress)

        # Sin senial OSC: mostrar aviso
        if not osc_ok:
            cv2.rectangle(canvas, (WIN_W//2 - 220, WIN_H//2 - 30),
                          (WIN_W//2 + 220, WIN_H//2 + 30), (12, 12, 25), -1)
            cv2.putText(canvas, "Esperando gesture_engine.py...",
                        (WIN_W//2 - 190, WIN_H//2 + 8),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.60, (80, 80, 200), 1, cv2.LINE_AA)

        cv2.imshow("GestureOS", canvas)

        # Cap a 60 FPS
        elapsed = time.time() - t0
        wait = max(1, int((1.0/60.0 - elapsed) * 1000))
        time.sleep(wait / 1000.0)

    # Limpieza
    if vid_cap:
        vid_cap.release()
    cv2.destroyAllWindows()
    print("\n[GestureOS] Cerrado correctamente.")


if __name__ == "__main__":
    main()
