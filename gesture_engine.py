"""
GestureOS — gesture_engine.py  v4.0
======================================
Motor de reconocimiento de gestos bimanual con vocabulario extendido.
Usa MediaPipe Tasks API (0.10+) con fallback a API clásica.

Compatible con cualquier cámara estándar:
  - Webcam USB integrada o externa
  - iPhone como cámara Wi-Fi (EpocCam, Camo, NDI, Enlace con el teléfono Win11)
  - Cámara USB externa de alta resolución
  - Cámaras virtuales del sistema (OBS Virtual Camera, etc.)

NUEVOS GESTOS v3.0:
  - POINTING     : Solo índice extendido (modo spotlight/cursor)
  - PEACE        : Índice + medio extendidos (V de victoria)
  - THUMBS_UP    : Pulgar hacia arriba
  - THUMBS_DOWN  : Pulgar hacia abajo
  - ANCHOR       : Mano izquierda en postura bloqueante (OPEN_PALM o GRAB)

SISTEMA DE GESTOS COMPUESTOS (Clutch Anchor):
  La mano izquierda "ancla" el contexto; la mano derecha ejecuta.
  Se envía por OSC en /gesture/composite, ej: "L_OPEN_R_SWIPE_R"

Gestos soportados completos:
  HOVER, PINCH, SPREAD, GRAB, SWIPE_R, SWIPE_L, SWIPE_U, SWIPE_D,
  OPEN_PALM, POINTING, PEACE, THUMBS_UP, THUMBS_DOWN, SWIPE_READY

Uso:
  python gesture_engine.py
  python gesture_engine.py --camera 0           (webcam integrada)
  python gesture_engine.py --camera 1           (cámara externa o iPhone)
  python gesture_engine.py --osc-port 7000
  python gesture_engine.py --no-osc
  python gesture_engine.py --width 640 --height 360   (cámaras Wi-Fi)
  python gesture_engine.py --skip-frames               (ahorro CPU)

  # Detectar cámaras disponibles:
  python check_cameras.py
  python check_cameras.py --recommend
"""

import cv2
import numpy as np
import time
import argparse
import math
import collections
import os
import urllib.request

# ── OSC (opcional) ──────────────────────────────────────────────────────────
try:
    from pythonosc import udp_client
    OSC_AVAILABLE = True
except ImportError:
    OSC_AVAILABLE = False
    print("[WARN] python-osc no instalado. Ejecuta: pip install python-osc")

# ── MediaPipe APIs ──────────────────────────────────────────────────────────
MEDIAPIPE_TASKS   = False
MEDIAPIPE_CLASSIC = False

try:
    import mediapipe as mp
    mp_hands   = mp.solutions.hands
    mp_drawing = mp.solutions.drawing_utils
    MEDIAPIPE_CLASSIC = True
except Exception:
    pass

try:
    import mediapipe as mp
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision as mp_vision
    MEDIAPIPE_TASKS = True
except Exception:
    pass

if not MEDIAPIPE_TASKS and not MEDIAPIPE_CLASSIC:
    print("[ERROR] No se pudo cargar MediaPipe. Ejecuta: pip install mediapipe")
    exit(1)

# ── Modelo para Tasks API ────────────────────────────────────────────────────
MODEL_URL  = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
MODEL_PATH = os.path.join(os.path.dirname(__file__), "hand_landmarker.task")

def download_model():
    if os.path.exists(MODEL_PATH):
        return True
    print("[INFO] Descargando modelo de MediaPipe (~8MB)...")
    try:
        urllib.request.urlretrieve(MODEL_URL, MODEL_PATH)
        print("[INFO] Modelo descargado correctamente.")
        return True
    except Exception as e:
        print(f"[ERROR] No se pudo descargar el modelo: {e}")
        return False

# ── Configuración ────────────────────────────────────────────────────────────
DEFAULT_CAMERA_INDEX = 2
DEFAULT_OSC_HOST     = "127.0.0.1"
DEFAULT_OSC_PORT     = 7000
SWIPE_WINDOW_SEC     = 0.5
SWIPE_THRESHOLD      = 0.12
PINCH_CLOSE_REL      = 0.30
PINCH_OPEN_REL       = 0.80
GRAB_FINGER_THRESH   = 0.28
OPEN_PALM_THRESH     = 0.88

# Índices de landmarks
WRIST      = 0
THUMB_TIP  = 4
INDEX_TIP  = 8
MIDDLE_TIP = 12
RING_TIP   = 16
PINKY_TIP  = 20
THUMB_MCP  = 2
INDEX_MCP  = 5
MIDDLE_MCP = 9
RING_MCP   = 13
PINKY_MCP  = 17
INDEX_PIP  = 6
MIDDLE_PIP = 10
RING_PIP   = 14
PINKY_PIP  = 18
THUMB_IP   = 3

FINGER_TIPS = [THUMB_TIP, INDEX_TIP, MIDDLE_TIP, RING_TIP, PINKY_TIP]
FINGER_MCPS = [THUMB_MCP, INDEX_MCP, MIDDLE_MCP, RING_MCP, PINKY_MCP]

# ── Filtro de Suavizado (EMA) ────────────────────────────────────────────────
class EMASmoother:
    def __init__(self, alpha=0.12):
        self.alpha = alpha
        self.value = None

    def update(self, val):
        if self.value is None:
            self.value = val
        else:
            self.value = self.alpha * val + (1 - self.alpha) * self.value
        return self.value

    def reset(self):
        self.value = None


# ── Adaptación de iluminación ────────────────────────────────────────────────
class IlluminationAdapter:
    """
    Ajusta dinámicamente los umbrales de detección según la iluminación
    del frame capturado. Se calibra en los primeros 3 segundos.
    """
    def __init__(self, warmup_sec=3.0):
        self.warmup_sec   = warmup_sec
        self.start_time   = time.time()
        self.baseline_lum = None
        self.lum_smoother = EMASmoother(alpha=0.05)
        self.calibrated   = False
        self._lum_buffer  = []

    def update(self, frame_gray):
        lum = float(np.mean(frame_gray))
        self.lum_smoother.update(lum)
        elapsed = time.time() - self.start_time

        if not self.calibrated:
            self._lum_buffer.append(lum)
            if elapsed >= self.warmup_sec:
                self.baseline_lum = float(np.mean(self._lum_buffer))
                self.calibrated = True
                print(f"[IllumAdapt] Calibración completada. Luminancia base: {self.baseline_lum:.1f}")
        return self.lum_smoother.value or lum

    def get_adjustment_factor(self):
        """Factor 0.7..1.3 para multiplicar umbrales según la iluminación."""
        if not self.calibrated or self.baseline_lum is None:
            return 1.0
        current = self.lum_smoother.value or self.baseline_lum
        ratio = current / max(self.baseline_lum, 1.0)
        # Ajuste suave: más luz → umbrales más relajados, menos luz → más estrictos
        return max(0.75, min(1.25, ratio))


# ── Funciones de análisis de landmarks ──────────────────────────────────────

def dist_lm(lm, a, b):
    dx = lm[a].x - lm[b].x
    dy = lm[a].y - lm[b].y
    return math.sqrt(dx*dx + dy*dy)


def finger_extended_ratio(lm):
    """
    Compara el TIP de cada dedo con su PIP.
    Retorna fracción de dedos extendidos (0.0 - 1.0) para 5 dedos.
    """
    tip_pip = [
        (INDEX_TIP, INDEX_PIP),
        (MIDDLE_TIP, MIDDLE_PIP),
        (RING_TIP, RING_PIP),
        (PINKY_TIP, PINKY_PIP),
    ]
    extended = 0
    for tip, pip in tip_pip:
        if dist_lm(lm, WRIST, tip) > dist_lm(lm, WRIST, pip) * 1.05:
            extended += 1
    # Pulgar: compara TIP con IP (landmark 3)
    if dist_lm(lm, WRIST, THUMB_TIP) > dist_lm(lm, WRIST, THUMB_IP) * 1.05:
        extended += 1
    return extended / 5


def finger_extended_flags(lm):
    """
    Retorna un dict de booleanos: qué dedos están extendidos.
    Keys: thumb, index, middle, ring, pinky
    """
    palm_len = dist_lm(lm, WRIST, MIDDLE_MCP)
    if palm_len < 1e-4:
        palm_len = 0.15

    def ext(tip, pip):
        return dist_lm(lm, WRIST, tip) > dist_lm(lm, WRIST, pip) * 1.05

    return {
        "thumb":  dist_lm(lm, WRIST, THUMB_TIP) > dist_lm(lm, WRIST, THUMB_IP) * 1.05,
        "index":  ext(INDEX_TIP, INDEX_PIP),
        "middle": ext(MIDDLE_TIP, MIDDLE_PIP),
        "ring":   ext(RING_TIP, RING_PIP),
        "pinky":  ext(PINKY_TIP, PINKY_PIP),
    }


def hand_center(lm):
    x = sum(l.x for l in lm) / len(lm)
    y = sum(l.y for l in lm) / len(lm)
    return x, y


def classify_gesture(lm, illum_factor=1.0):
    """
    Clasifica el gesto de una mano dado su array de landmarks.
    illum_factor: escala los umbrales según la iluminación (0.75..1.25).
    Retorna (gesture_str, gdata_dict).
    """
    pinch_dist = dist_lm(lm, THUMB_TIP, INDEX_TIP)
    palm_len   = dist_lm(lm, WRIST, MIDDLE_MCP)
    if palm_len < 1e-4:
        palm_len = 0.15
    rel_pinch = pinch_dist / palm_len

    # Aplicar factor de iluminación a los umbrales
    p_close = PINCH_CLOSE_REL * illum_factor
    p_open  = PINCH_OPEN_REL  * illum_factor
    g_thresh = GRAB_FINGER_THRESH
    op_thresh = OPEN_PALM_THRESH

    finger_ratio = finger_extended_ratio(lm)
    flags        = finger_extended_flags(lm)
    cx, cy       = hand_center(lm)

    gdata = {
        "cx": cx,
        "cy": cy,
        "pinch_dist": pinch_dist,
        "rel_pinch": rel_pinch,
        "finger_ratio": finger_ratio,
        "flags": flags,
    }

    # ── 1. PINCH: Pulgar e índice tocándose ───────────────────────────────
    if rel_pinch < p_close:
        return "PINCH", gdata

    # ── 2. POINTING: Solo índice extendido ───────────────────────────────
    if (flags["index"] and not flags["middle"] and not flags["ring"]
            and not flags["pinky"] and not flags["thumb"]):
        return "POINTING", gdata

    # ── 3. PEACE (V): Índice + medio extendidos, resto doblados ──────────
    if (flags["index"] and flags["middle"]
            and not flags["ring"] and not flags["pinky"]
            and rel_pinch > 0.35):
        return "PEACE", gdata

    # ── 4. THUMBS_UP: Solo pulgar extendido hacia arriba, puño cerrado ───
    if (flags["thumb"] and not flags["index"]
            and not flags["middle"] and not flags["ring"] and not flags["pinky"]):
        # Verificar que el pulgar apunta más hacia arriba (y menor = arriba en imagen)
        thumb_up = lm[THUMB_TIP].y < lm[THUMB_MCP].y - 0.04
        thumb_down = lm[THUMB_TIP].y > lm[THUMB_MCP].y + 0.04
        if thumb_up:
            return "THUMBS_UP", gdata
        elif thumb_down:
            return "THUMBS_DOWN", gdata

    # ── 5. SWIPE_READY: 4 dedos ext., pulgar doblado hacia el centro ─────
    thumb_tucked = dist_lm(lm, THUMB_TIP, MIDDLE_MCP) < palm_len * 0.52
    tip_pip_list = [
        (INDEX_TIP, INDEX_PIP),
        (MIDDLE_TIP, MIDDLE_PIP),
        (RING_TIP, RING_PIP),
        (PINKY_TIP, PINKY_PIP),
    ]
    other_extended = sum(
        1 for tip, pip in tip_pip_list
        if dist_lm(lm, WRIST, tip) > dist_lm(lm, WRIST, pip) * 1.05
    )
    if other_extended >= 4 and thumb_tucked:
        return "SWIPE_READY", gdata

    # ── 6. OPEN_PALM: Mano completamente abierta ─────────────────────────
    if finger_ratio >= op_thresh:
        return "OPEN_PALM", gdata

    # ── 7. SPREAD: Pulgar e índice muy separados ──────────────────────────
    if rel_pinch > p_open and 0.2 < finger_ratio < 0.75:
        return "SPREAD", gdata

    # ── 8. GRAB: Mano mayormente cerrada ─────────────────────────────────
    if finger_ratio <= g_thresh:
        return "GRAB", gdata

    return "HOVER", gdata


def detect_swipe(center_history):
    if len(center_history) < 3:
        return None
    now = center_history[-1][0]
    newest_x, newest_y = center_history[-1][1]

    for t, (old_x, old_y) in reversed(list(center_history)[:-2]):
        dt = now - t
        if dt < 0.08:
            continue
        if dt > SWIPE_WINDOW_SEC:
            break
        dx = newest_x - old_x
        dy = newest_y - old_y
        if abs(dx) > SWIPE_THRESHOLD and abs(dx) > abs(dy) * 1.5:
            return "SWIPE_R" if dx > 0 else "SWIPE_L"
        if abs(dy) > SWIPE_THRESHOLD and abs(dy) > abs(dx) * 1.5:
            return "SWIPE_U" if dy < 0 else "SWIPE_D"
    return None


def build_composite_gesture(left_g, right_g):
    """
    Construye el string de gesto compuesto para el sistema Clutch Anchor.
    Ejemplos: "L_OPEN_R_SWIPE_R", "L_GRAB_R_SPREAD", "L_NONE_R_POINTING"
    """
    l = left_g  if left_g  else "NONE"
    r = right_g if right_g else "NONE"
    return f"L_{l}_R_{r}"


# ── UI Overlay ───────────────────────────────────────────────────────────────

COLOR_MAP = {
    "HOVER":       (200, 200, 200),
    "PINCH":       (80,  220, 80),
    "SPREAD":      (80,  80,  220),
    "GRAB":        (220, 160, 40),
    "OPEN_PALM":   (220, 220, 80),
    "SWIPE_READY": (80,  180, 255),
    "SWIPE_R":     (80,  220, 220),
    "SWIPE_L":     (220, 80,  220),
    "SWIPE_U":     (220, 100, 80),
    "SWIPE_D":     (100, 220, 80),
    "POINTING":    (255, 200, 0),
    "PEACE":       (0,   255, 180),
    "THUMBS_UP":   (60,  255, 60),
    "THUMBS_DOWN": (60,  60,  255),
    "NONE":        (100, 100, 100),
}

ICON_MAP = {
    "HOVER":       "o  HOVER",
    "PINCH":       "*  PINCH  /  CLICK",
    "SPREAD":      ">> SPREAD  /  ZOOM+",
    "GRAB":        "[x] GRAB  /  MOVER",
    "OPEN_PALM":   "|| OPEN PALM  /  ANCLA",
    "SWIPE_READY": "[!] SWIPE LISTO",
    "SWIPE_R":     "->  SWIPE  >  SIGUIENTE",
    "SWIPE_L":     "<-  SWIPE  <  ANTERIOR",
    "SWIPE_U":     "^  SWIPE  ^  ARRIBA",
    "SWIPE_D":     "v  SWIPE  v  ABAJO",
    "POINTING":    "☞  PUNTERO / SPOTLIGHT",
    "PEACE":       "✌  PEACE  /  GALERIA",
    "THUMBS_UP":   "👍 VOLUMEN +",
    "THUMBS_DOWN": "👎 VOLUMEN -",
    "NONE":        "-- sin mano --",
}

CONNECTIONS = [
    (0,1),(1,2),(2,3),(3,4),
    (0,5),(5,6),(6,7),(7,8),
    (0,9),(9,10),(10,11),(11,12),
    (0,13),(13,14),(14,15),(15,16),
    (0,17),(17,18),(18,19),(19,20),
    (5,9),(9,13),(13,17),
]

def draw_hand_landmarks(frame, lm_list, color=(0, 200, 255), gesture="HOVER"):
    h, w = frame.shape[:2]
    pts  = [(int(l.x * w), int(l.y * h)) for l in lm_list]

    for a, b in CONNECTIONS:
        cv2.line(frame, pts[a], pts[b], (60, 60, 80), 2)

    for i, (px, py) in enumerate(pts):
        r = 5 if i not in FINGER_TIPS else 8
        cv2.circle(frame, (px, py), r, color, -1)

    # Línea activadora neón entre pulgar (4) e índice (8)
    p_thumb = pts[THUMB_TIP]
    p_index = pts[INDEX_TIP]
    line_col = COLOR_MAP.get(gesture, color)
    cv2.line(frame, p_thumb, p_index, line_col, 8, cv2.LINE_AA)
    cv2.line(frame, p_thumb, p_index, (255, 255, 255), 3, cv2.LINE_AA)

    # Para POINTING: resaltar el dedo índice completo
    if gesture == "POINTING":
        for a, b in [(5,6),(6,7),(7,8)]:
            cv2.line(frame, pts[a], pts[b], (255, 200, 0), 4, cv2.LINE_AA)
        cv2.circle(frame, pts[8], 12, (255, 200, 0), -1)
        cv2.circle(frame, pts[8], 16, (255, 255, 255), 2)


def draw_ui_overlay(frame, left_gesture, left_gdata, right_gesture, right_gdata,
                    hands_count, bimanual_dist, bimanual_angle, fps, composite, illum_ok):
    h, w = frame.shape[:2]
    overlay = frame.copy()

    # Panel superior
    cv2.rectangle(overlay, (0, 0), (560, 175), (10, 12, 20), -1)
    cv2.addWeighted(overlay, 0.72, frame, 0.28, 0, frame)

    cv2.putText(frame, "GestureOS v3.0  |  Bimanual Anchor System",
                (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (100, 120, 160), 1, cv2.LINE_AA)

    # Mano Izquierda
    left_color = (255, 120, 0)
    lc = COLOR_MAP.get(left_gesture, left_color)
    cv2.putText(frame, f"L: {ICON_MAP.get(left_gesture, left_gesture)}",
                (10, 52), cv2.FONT_HERSHEY_SIMPLEX, 0.62, lc, 2, cv2.LINE_AA)
    if left_gdata:
        cv2.putText(frame,
                    f"Pos:({left_gdata['cx']:.2f},{left_gdata['cy']:.2f}) Pinch:{left_gdata['rel_pinch']:.2f}",
                    (10, 68), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (140, 140, 140), 1, cv2.LINE_AA)

    # Mano Derecha
    right_color = (0, 120, 255)
    rc = COLOR_MAP.get(right_gesture, right_color)
    cv2.putText(frame, f"R: {ICON_MAP.get(right_gesture, right_gesture)}",
                (10, 95), cv2.FONT_HERSHEY_SIMPLEX, 0.62, rc, 2, cv2.LINE_AA)
    if right_gdata:
        cv2.putText(frame,
                    f"Pos:({right_gdata['cx']:.2f},{right_gdata['cy']:.2f}) Pinch:{right_gdata['rel_pinch']:.2f}",
                    (10, 111), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (140, 140, 140), 1, cv2.LINE_AA)

    # Gesto compuesto
    if composite and composite not in ("L_NONE_R_NONE", "L_HOVER_R_HOVER"):
        cv2.putText(frame, f"COMPOSITE: {composite}",
                    (10, 134), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (100, 255, 180), 1, cv2.LINE_AA)

    # Bi-manual
    if hands_count == 2:
        cv2.putText(frame, f"BIMANUAL -> Dist:{bimanual_dist:.2f} | Ang:{bimanual_angle:.1f}°",
                    (10, 155), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (100, 220, 100), 1, cv2.LINE_AA)
    else:
        cv2.putText(frame, f"Manos detectadas: {hands_count}",
                    (10, 155), cv2.FONT_HERSHEY_SIMPLEX, 0.40, (100, 100, 100), 1, cv2.LINE_AA)

    # FPS
    cv2.putText(frame, f"FPS: {fps:.0f}  |  Q=salir  R=reset",
                (w - 220, h - 15), cv2.FONT_HERSHEY_SIMPLEX, 0.40, (120, 120, 120), 1, cv2.LINE_AA)

    # Indicador iluminación
    illum_col = (80, 220, 80) if illum_ok else (220, 180, 40)
    illum_lbl = "LUZ OK" if illum_ok else "CALIBRANDO"
    cv2.putText(frame, illum_lbl, (w - 110, 40),
                cv2.FONT_HERSHEY_SIMPLEX, 0.36, illum_col, 1, cv2.LINE_AA)
    cv2.circle(frame, (w - 120, 36), 5, illum_col, -1)

    # Indicador OSC
    osc_col = (80, 220, 80) if hands_count > 0 else (60, 60, 60)
    cv2.circle(frame, (w - 20, 20), 7, osc_col, -1)
    cv2.putText(frame, "OSC", (w - 55, 24),
                cv2.FONT_HERSHEY_SIMPLEX, 0.40, osc_col, 1, cv2.LINE_AA)

    # Puntos de posición de manos
    if left_gdata:
        lcx_px = int(left_gdata["cx"] * w)
        lcy_px = int(left_gdata["cy"] * h)
        cv2.circle(frame, (lcx_px, lcy_px), 10, (255, 120, 0), -1)
        cv2.circle(frame, (lcx_px, lcy_px), 16, (255, 120, 0), 2)
        cv2.putText(frame, "L", (lcx_px - 4, lcy_px + 4),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)

    if right_gdata:
        rcx_px = int(right_gdata["cx"] * w)
        rcy_px = int(right_gdata["cy"] * h)
        cv2.circle(frame, (rcx_px, rcy_px), 10, (0, 120, 255), -1)
        cv2.circle(frame, (rcx_px, rcy_px), 16, (0, 120, 255), 2)
        cv2.putText(frame, "R", (rcx_px - 4, rcy_px + 4),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)

    if left_gdata and right_gdata:
        lcx_px = int(left_gdata["cx"] * w)
        lcy_px = int(left_gdata["cy"] * h)
        rcx_px = int(right_gdata["cx"] * w)
        rcy_px = int(right_gdata["cy"] * h)
        cv2.line(frame, (lcx_px, lcy_px), (rcx_px, rcy_px), (80, 220, 100), 2)


# ── GestureProcessor — clase centralizada (elimina duplicación) ──────────────

class GestureProcessor:
    """
    Procesa los landmarks de ambas manos en cada frame.
    Compatible con la API clásica (NormalizedLandmarkList) y la Tasks API (list de landmarks).
    """
    def __init__(self):
        # Historial de centros para swipe
        self.left_history   = collections.deque(maxlen=30)
        self.right_history  = collections.deque(maxlen=30)

        self.left_swipe_cd        = 0.0
        self.left_swipe_engaged   = 0.0
        self.right_swipe_cd       = 0.0
        self.right_swipe_engaged  = 0.0

        # Suavizadores EMA
        self.l_cx  = EMASmoother(0.18)
        self.l_cy  = EMASmoother(0.18)
        self.l_p   = EMASmoother(0.18)
        self.r_cx  = EMASmoother(0.18)
        self.r_cy  = EMASmoother(0.18)
        self.r_p   = EMASmoother(0.18)
        self.bd_s  = EMASmoother(0.15)
        self.ba_s  = EMASmoother(0.15)

        self.illum  = IlluminationAdapter(warmup_sec=3.0)
        self.last_hand_t = 0.0

    def reset_left(self):
        self.left_history.clear()
        self.left_swipe_engaged = 0.0
        self.l_cx.reset(); self.l_cy.reset(); self.l_p.reset()

    def reset_right(self):
        self.right_history.clear()
        self.right_swipe_engaged = 0.0
        self.r_cx.reset(); self.r_cy.reset(); self.r_p.reset()

    def process(self, frame_gray, left_lm, right_lm):
        """
        Procesa un frame dado los landmarks de manos (pueden ser None).
        Retorna un dict con todos los datos de gestos del frame.
        """
        now = time.time()
        illum_val = self.illum.update(frame_gray)
        illum_factor = self.illum.get_adjustment_factor()
        illum_calibrated = self.illum.calibrated

        left_gesture  = "NONE"
        left_gdata    = {}
        right_gesture = "NONE"
        right_gdata   = {}

        # ── Mano Izquierda ────────────────────────────────────────────────
        if left_lm:
            self.last_hand_t = now
            left_gesture, left_gdata = classify_gesture(left_lm, illum_factor)

            lcx = self.l_cx.update(left_gdata["cx"])
            lcy = self.l_cy.update(left_gdata["cy"])
            lp  = self.l_p.update(left_gdata["pinch_dist"])
            left_gdata["cx"], left_gdata["cy"], left_gdata["pinch_dist"] = lcx, lcy, lp

            if left_gesture == "SWIPE_READY":
                self.left_swipe_engaged = now + 0.45
            if now < self.left_swipe_engaged:
                self.left_history.append((now, (lcx, lcy)))
            else:
                self.left_history.clear()

            if now > self.left_swipe_cd:
                swipe = detect_swipe(self.left_history)
                if swipe:
                    left_gesture = swipe
                    self.left_swipe_cd = now + 0.8
                    self.left_swipe_engaged = 0.0
                    self.left_history.clear()
        else:
            self.reset_left()

        # ── Mano Derecha ──────────────────────────────────────────────────
        if right_lm:
            self.last_hand_t = now
            right_gesture, right_gdata = classify_gesture(right_lm, illum_factor)

            rcx = self.r_cx.update(right_gdata["cx"])
            rcy = self.r_cy.update(right_gdata["cy"])
            rp  = self.r_p.update(right_gdata["pinch_dist"])
            right_gdata["cx"], right_gdata["cy"], right_gdata["pinch_dist"] = rcx, rcy, rp

            if right_gesture == "SWIPE_READY":
                self.right_swipe_engaged = now + 0.45
            if now < self.right_swipe_engaged:
                self.right_history.append((now, (rcx, rcy)))
            else:
                self.right_history.clear()

            if now > self.right_swipe_cd:
                swipe = detect_swipe(self.right_history)
                if swipe:
                    right_gesture = swipe
                    self.right_swipe_cd = now + 0.8
                    self.right_swipe_engaged = 0.0
                    self.right_history.clear()
        else:
            self.reset_right()

        # ── Limpieza si no hay manos por un tiempo ────────────────────────
        if not left_lm and not right_lm:
            if now - self.last_hand_t > 0.40:
                self.left_history.clear()
                self.right_history.clear()

        # ── Métricas bi-manuales ──────────────────────────────────────────
        hands_count = (1 if left_lm else 0) + (1 if right_lm else 0)
        bimanual_dist  = 0.0
        bimanual_angle = 0.0

        if left_lm and right_lm:
            dx = left_gdata["cx"] - right_gdata["cx"]
            dy = left_gdata["cy"] - right_gdata["cy"]
            raw_dist  = math.sqrt(dx*dx + dy*dy)
            raw_angle = math.atan2(right_gdata["cy"] - left_gdata["cy"],
                                   right_gdata["cx"] - left_gdata["cx"]) * 180.0 / math.pi
            bimanual_dist  = self.bd_s.update(raw_dist)
            bimanual_angle = self.ba_s.update(raw_angle)
        else:
            self.bd_s.reset()
            self.ba_s.reset()

        # ── Gesto compuesto (Clutch Anchor) ───────────────────────────────
        composite = build_composite_gesture(left_gesture, right_gesture)

        # ── Detectar si la mano izquierda actúa como ancla ───────────────
        left_anchor = left_gesture in ("OPEN_PALM", "GRAB", "PINCH")

        return {
            "left_gesture":  left_gesture,
            "left_gdata":    left_gdata if left_lm else None,
            "right_gesture": right_gesture,
            "right_gdata":   right_gdata if right_lm else None,
            "hands_count":   hands_count,
            "bimanual_dist": bimanual_dist,
            "bimanual_angle": bimanual_angle,
            "composite":     composite,
            "left_anchor":   left_anchor,
            "illum_ok":      illum_calibrated,
        }


# ── Envío OSC ────────────────────────────────────────────────────────────────

def send_osc(client, result):
    """Envía todos los datos del frame actual via OSC."""
    if not client:
        return
    try:
        ld = result["left_gdata"]  or {}
        rd = result["right_gdata"] or {}

        client.send_message("/gesture/hands_count",    result["hands_count"])
        client.send_message("/gesture/left/state",     result["left_gesture"])
        client.send_message("/gesture/left/cx",        float(ld.get("cx", 0.5)))
        client.send_message("/gesture/left/cy",        float(ld.get("cy", 0.5)))
        client.send_message("/gesture/left/pinch",     float(ld.get("pinch_dist", 0.0)))
        client.send_message("/gesture/left/anchor",    int(result["left_anchor"]))
        client.send_message("/gesture/right/state",    result["right_gesture"])
        client.send_message("/gesture/right/cx",       float(rd.get("cx", 0.5)))
        client.send_message("/gesture/right/cy",       float(rd.get("cy", 0.5)))
        client.send_message("/gesture/right/pinch",    float(rd.get("pinch_dist", 0.0)))
        client.send_message("/gesture/bimanual/dist",  float(result["bimanual_dist"]))
        client.send_message("/gesture/bimanual/angle", float(result["bimanual_angle"]))
        client.send_message("/gesture/composite",      result["composite"])
    except Exception:
        pass


# ── Loops de captura ─────────────────────────────────────────────────────────

def _open_camera(camera_index, cap_width, cap_height):
    # Intentar primero con DirectShow (CAP_DSHOW) que es más robusto en Windows para webcams virtuales y Wi-Fi
    cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
    if not cap.isOpened():
        # Fallback al backend por defecto (MSMF)
        cap = cv2.VideoCapture(camera_index)

    if not cap.isOpened():
        print(f"[ERROR] No se pudo abrir cámara {camera_index} con ningún backend.")
        return None

    if cap_width == 1280 and cap_height == 720:
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH,  cap_width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cap_height)
    return cap


def run_classic(camera_index, osc_client, cap_width=1280, cap_height=720, skip_frames=False):
    """Loop usando la API clásica mp.solutions.hands"""
    cap = _open_camera(camera_index, cap_width, cap_height)
    if cap is None:
        return

    PROCESS_W = min(cap_width, 640)
    PROCESS_H = min(cap_height, 360)
    processor = GestureProcessor()
    prev_time = time.time()
    frame_count = 0

    cv2.namedWindow("GestureOS v3.0  —  Q para salir", cv2.WINDOW_NORMAL)
    cv2.resizeWindow("GestureOS v3.0  —  Q para salir", 1280, 720)

    results = None
    with mp_hands.Hands(
        model_complexity=0,
        max_num_hands=2,
        min_detection_confidence=0.45,
        min_tracking_confidence=0.42
    ) as hands:
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            frame_count += 1
            frame = cv2.flip(frame, 1)

            if not skip_frames or frame_count % 2 == 0:
                small = cv2.resize(frame, (PROCESS_W, PROCESS_H))
                rgb   = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
                rgb.flags.writeable = False
                results = hands.process(rgb)
                rgb.flags.writeable = True

            now = time.time()
            fps = 1.0 / max(now - prev_time, 1e-6)
            prev_time = now

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

            left_lm = right_lm = None
            if results is not None and results.multi_hand_landmarks and results.multi_handedness:
                for i, hand_lm in enumerate(results.multi_hand_landmarks):
                    label = results.multi_handedness[i].classification[0].label
                    # Espejado: MediaPipe "Left" es mano derecha en vista reflejada
                    if label == "Left":
                        right_lm = hand_lm.landmark
                    else:
                        left_lm  = hand_lm.landmark
                    draw_hand_landmarks(frame, hand_lm.landmark,
                                        color=(255, 120, 0) if label != "Left" else (0, 120, 255))

            result = processor.process(gray, left_lm, right_lm)
            send_osc(osc_client, result)

            draw_ui_overlay(
                frame,
                result["left_gesture"],  result["left_gdata"],
                result["right_gesture"], result["right_gdata"],
                result["hands_count"], result["bimanual_dist"], result["bimanual_angle"],
                fps, result["composite"], result["illum_ok"]
            )
            cv2.imshow("GestureOS v3.0  —  Q para salir", frame)

            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            elif key == ord("r"):
                processor.left_history.clear()
                processor.right_history.clear()

    cap.release()
    cv2.destroyAllWindows()


def run_tasks(camera_index, osc_client, cap_width=1280, cap_height=720, skip_frames=False):
    """Loop usando la Tasks API moderna de MediaPipe"""
    if not download_model():
        print("[ERROR] No se pudo descargar el modelo.")
        return

    cap = _open_camera(camera_index, cap_width, cap_height)
    if cap is None:
        return

    PROCESS_W = min(cap_width, 640)
    PROCESS_H = min(cap_height, 360)
    processor = GestureProcessor()

    BaseOptions        = mp.tasks.BaseOptions
    HandLandmarker     = mp.tasks.vision.HandLandmarker
    HandLandmarkerOpts = mp.tasks.vision.HandLandmarkerOptions
    VisionRunningMode  = mp.tasks.vision.RunningMode

    options = HandLandmarkerOpts(
        base_options=BaseOptions(model_asset_path=MODEL_PATH),
        running_mode=VisionRunningMode.IMAGE,
        num_hands=2,
        min_hand_detection_confidence=0.42,
        min_hand_presence_confidence=0.42,
        min_tracking_confidence=0.38,
    )

    prev_time   = time.time()
    frame_count = 0

    cv2.namedWindow("GestureOS v3.0  —  Q para salir", cv2.WINDOW_NORMAL)
    cv2.resizeWindow("GestureOS v3.0  —  Q para salir", 1280, 720)

    detection_result = None
    with HandLandmarker.create_from_options(options) as landmarker:
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            frame_count += 1
            frame = cv2.flip(frame, 1)

            if not skip_frames or frame_count % 2 == 0:
                small    = cv2.resize(frame, (PROCESS_W, PROCESS_H))
                rgb      = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
                mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                detection_result = landmarker.detect(mp_image)

            now = time.time()
            fps = 1.0 / max(now - prev_time, 1e-6)
            prev_time = now

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

            left_lm = right_lm = None
            if detection_result is not None and detection_result.hand_landmarks:
                for i, hand_lm in enumerate(detection_result.hand_landmarks):
                    label = detection_result.handedness[i][0].category_name
                    if label == "Left":
                        right_lm = hand_lm
                    else:
                        left_lm  = hand_lm
                    draw_hand_landmarks(frame, hand_lm,
                                        color=(255, 120, 0) if label != "Left" else (0, 120, 255))

            result = processor.process(gray, left_lm, right_lm)
            send_osc(osc_client, result)

            draw_ui_overlay(
                frame,
                result["left_gesture"],  result["left_gdata"],
                result["right_gesture"], result["right_gdata"],
                result["hands_count"], result["bimanual_dist"], result["bimanual_angle"],
                fps, result["composite"], result["illum_ok"]
            )
            cv2.imshow("GestureOS v4.0  —  Q para salir", frame)

            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            elif key == ord("r"):
                processor.left_history.clear()
                processor.right_history.clear()

    cap.release()
    cv2.destroyAllWindows()


# ── Entry point ──────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="GestureOS v4.0 — Gesture Engine")
    parser.add_argument("--camera",      type=int,  default=DEFAULT_CAMERA_INDEX)
    parser.add_argument("--osc-host",    type=str,  default=DEFAULT_OSC_HOST)
    parser.add_argument("--osc-port",    type=int,  default=DEFAULT_OSC_PORT)
    parser.add_argument("--no-osc",      action="store_true")
    parser.add_argument("--classic",     action="store_true", help="Forzar API clásica de MediaPipe")
    parser.add_argument("--width",       type=int,  default=1280)
    parser.add_argument("--height",      type=int,  default=720)
    parser.add_argument("--skip-frames", action="store_true", help="Procesar 1 de cada 2 frames (ahorro CPU)")
    args = parser.parse_args()

    osc_client = None
    if not args.no_osc and OSC_AVAILABLE:
        osc_client = udp_client.SimpleUDPClient(args.osc_host, args.osc_port)
        print(f"[OSC] Enviando a {args.osc_host}:{args.osc_port}")
    else:
        print("[INFO] Modo preview — sin OSC")

    print("\n[GestureOS v4.0] Motor iniciado")
    print("  Compatible: webcam USB, iPhone Wi-Fi (EpocCam/Camo/Win11 Enlace)")
    print("  Vocabulario: PINCH, SPREAD, GRAB, OPEN_PALM,")
    print("  SWIPE_R/L/U/D, POINTING, PEACE, THUMBS_UP/DOWN")
    print("  Sistema Clutch Anchor activado — gestos compuestos en /gesture/composite")
    print("  Q = salir  |  R = reiniciar historial")
    print("  (si no ves la cámara, ejecuta: python check_cameras.py)\n")

    if MEDIAPIPE_TASKS and not args.classic:
        print("[INFO] Usando MediaPipe Tasks API (moderna)...")
        try:
            run_tasks(args.camera, osc_client, args.width, args.height, args.skip_frames)
        except Exception as e:
            print(f"\n[WARN] Error en Tasks API: {e}")
            if MEDIAPIPE_CLASSIC:
                print("[INFO] Fallback automático a API clásica...")
                run_classic(args.camera, osc_client, args.width, args.height, args.skip_frames)
            else:
                raise e
    elif MEDIAPIPE_CLASSIC:
        print("[INFO] Usando MediaPipe API clásica...")
        run_classic(args.camera, osc_client, args.width, args.height, args.skip_frames)
    else:
        print("[ERROR] No hay API de MediaPipe disponible.")

    print("\n[GestureOS] Motor detenido.")


if __name__ == "__main__":
    main()
