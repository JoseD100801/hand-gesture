"""
GestureOS — gesture_gallery.py  v1.0
======================================
Galería interactiva de gestos para aprendizaje, práctica y personalización.

Características:
  - Vista en tiempo real del gesto detectado con score de confianza
  - Categorías: Navegación / Zoom & Pan / Video / Bimanual / Spotlight
  - Modo Práctica: guía paso a paso para aprender cada gesto
  - Creador de gestos: asignar nombre + acción a gestos nuevos
  - Integración con gesture_profile.py para guardar configuración

Uso:
  python gesture_gallery.py
  python gesture_gallery.py --camera 1 --width 640 --height 360
"""

import cv2
import numpy as np
import time
import argparse
import threading
import math
import os
import urllib.request

# ── Importar módulos del proyecto ─────────────────────────────────────────────
try:
    from gesture_engine import (
        GestureProcessor, classify_gesture, finger_extended_flags,
        dist_lm, draw_hand_landmarks, COLOR_MAP, ICON_MAP,
        MEDIAPIPE_CLASSIC, MEDIAPIPE_TASKS, download_model, MODEL_PATH
    )
    ENGINE_OK = True
except ImportError as e:
    print(f"[ERROR] No se pudo importar gesture_engine: {e}")
    ENGINE_OK = False

try:
    from gesture_profile import GestureProfile, AVAILABLE_ACTIONS, DEFAULT_COMPOSITE_MAP
    PROFILE_OK = True
except ImportError:
    PROFILE_OK = False
    print("[WARN] gesture_profile no disponible.")

try:
    import mediapipe as mp
    mp_hands = mp.solutions.hands
    MEDIAPIPE_CLASSIC = True
except Exception:
    MEDIAPIPE_CLASSIC = False

# ── Catálogo de gestos para la galería ───────────────────────────────────────
GESTURE_CATALOG = [
    # ── Navegación ─────────────────────────────────────────────────────────
    {
        "id":        "NEXT_SLIDE",
        "category":  "Navegación",
        "composite": "L_OPEN_PALM_R_SWIPE_R",
        "name":      "Siguiente diapositiva",
        "desc":      "Mano izquierda abierta (ancla) + desliza la derecha hacia la derecha",
        "tips":      ["Mantén la mano izquierda quieta y abierta",
                      "Con 4 dedos derechos extendidos, desliza rápido hacia la derecha",
                      "El movimiento debe ser horizontal y de al menos 12cm"],
        "color":     (60, 180, 255),
    },
    {
        "id":        "PREV_SLIDE",
        "category":  "Navegación",
        "composite": "L_OPEN_PALM_R_SWIPE_L",
        "name":      "Diapositiva anterior",
        "desc":      "Mano izquierda abierta (ancla) + desliza la derecha hacia la izquierda",
        "tips":      ["Igual que SIGUIENTE pero en sentido contrario",
                      "Mantén el antebrazo izquierdo quieto mientras deslizas"],
        "color":     (60, 180, 255),
    },
    {
        "id":        "GO_BACK",
        "category":  "Navegación",
        "composite": "L_NONE_R_OPEN_PALM",
        "name":      "Volver atrás",
        "desc":      "Sostén la palma derecha abierta por 0.4 segundos",
        "tips":      ["Extiende todos los dedos de la mano derecha",
                      "Mantén la postura por casi medio segundo",
                      "No muevas la mano mientras la sostienes"],
        "color":     (200, 100, 60),
    },
    # ── Zoom & Pan ─────────────────────────────────────────────────────────
    {
        "id":        "ZOOM_IN",
        "category":  "Zoom & Pan",
        "composite": "L_GRAB_R_SPREAD",
        "name":      "Zoom In",
        "desc":      "Puño izquierdo cerrado (ancla) + separa pulgar e índice derechos",
        "tips":      ["Cierra el puño izquierdo completamente",
                      "Con la mano derecha, separa el pulgar del índice",
                      "Mayor separación = mayor zoom"],
        "color":     (100, 220, 100),
    },
    {
        "id":        "ZOOM_OUT",
        "category":  "Zoom & Pan",
        "composite": "L_GRAB_R_PINCH",
        "name":      "Zoom Out",
        "desc":      "Puño izquierdo cerrado + junta pulgar e índice derechos",
        "tips":      ["Cierra el puño izquierdo completamente",
                      "Con la mano derecha, junta el pulgar y el índice"],
        "color":     (100, 220, 100),
    },
    {
        "id":        "PINCH_ZOOM",
        "category":  "Zoom & Pan",
        "composite": "L_PINCH_R_PINCH",
        "name":      "Zoom Bimanual",
        "desc":      "Ambas manos en PINCH: aleja/acerca para zoom proporcional",
        "tips":      ["Junta pulgar e índice en AMBAS manos",
                      "Separa las manos para hacer zoom in",
                      "Acérca las manos para zoom out",
                      "También puedes rotar las manos para girar la imagen"],
        "color":     (180, 100, 255),
    },
    {
        "id":        "PAN",
        "category":  "Zoom & Pan",
        "composite": "L_GRAB_R_GRAB",
        "name":      "Pan / Desplazamiento",
        "desc":      "Puño izquierdo + arrastra con puño derecho",
        "tips":      ["Cierra ambos puños",
                      "Mueve la mano izquierda para desplazar la imagen",
                      "Ideal para explorar imágenes con mucho zoom"],
        "color":     (180, 100, 255),
    },
    {
        "id":        "RESET_VIEW",
        "category":  "Zoom & Pan",
        "composite": "L_NONE_R_OPEN_PALM",
        "name":      "Reset de vista",
        "desc":      "Palma derecha abierta → reset de zoom/pan/rotación",
        "tips":      ["Abre completamente la mano derecha",
                      "Mantén todos los dedos extendidos",
                      "El sistema volverá al zoom 1x y posición central"],
        "color":     (220, 220, 80),
    },
    # ── Spotlight ──────────────────────────────────────────────────────────
    {
        "id":        "SPOTLIGHT",
        "category":  "Spotlight",
        "composite": "L_NONE_R_POINTING",
        "name":      "Modo Spotlight / Puntero",
        "desc":      "Extiende solo el índice derecho para apuntar en la proyección",
        "tips":      ["Extiende solo el dedo índice derecho",
                      "Dobla todos los demás dedos, incluyendo el pulgar",
                      "Mueve la mano para mover el puntero en la pantalla",
                      "El efecto de luz sigue tu dedo en tiempo real"],
        "color":     (255, 200, 0),
    },
    # ── Video ──────────────────────────────────────────────────────────────
    {
        "id":        "VIDEO_PLAY_PAUSE",
        "category":  "Video",
        "composite": "L_NONE_R_PINCH",
        "name":      "Play / Pausa",
        "desc":      "Junta pulgar e índice derechos (sin ancla izquierda)",
        "tips":      ["La mano izquierda debe estar bajada o quieta",
                      "Junta rápidamente el pulgar con el índice",
                      "El gesto actúa como un click de play/pause"],
        "color":     (0, 200, 120),
    },
    {
        "id":        "VIDEO_SEEK",
        "category":  "Video",
        "composite": "L_OPEN_PALM_R_GRAB",
        "name":      "Seek de video",
        "desc":      "Mano izquierda abierta (ancla) + arrastra derecha para rebobinar/avanzar",
        "tips":      ["Palma izquierda abierta y quieta como ancla",
                      "Cierra el puño derecho (GRAB)",
                      "Arrastra la mano derecha horizontalmente",
                      "← izquierda = retroceder, → derecha = avanzar"],
        "color":     (0, 200, 120),
    },
    {
        "id":        "VOLUME_UP",
        "category":  "Video",
        "composite": "L_NONE_R_THUMBS_UP",
        "name":      "Subir volumen",
        "desc":      "Solo el pulgar derecho hacia arriba (puño cerrado)",
        "tips":      ["Cierra el puño derecho completamente",
                      "Levanta solo el pulgar hacia arriba",
                      "Mantén la postura para incrementar el volumen"],
        "color":     (0, 200, 120),
    },
    # ── Monitor Dual ───────────────────────────────────────────────────────
    {
        "id":        "THROW",
        "category":  "Monitor Dual",
        "composite": "L_GRAB_R_SWIPE_R",
        "name":      "Lanzar al proyector",
        "desc":      "Puño izquierdo + desliza derecha al borde derecho de la pantalla",
        "tips":      ["Cierra el puño izquierdo",
                      "Con 4 dedos derechos extendidos, desliza rápido a la derecha",
                      "El contenido 'vuela' al monitor secundario",
                      "Necesitas tener un monitor/proyector conectado"],
        "color":     (255, 120, 0),
    },
    {
        "id":        "BRING_BACK",
        "category":  "Monitor Dual",
        "composite": "L_GRAB_R_SWIPE_L",
        "name":      "Recuperar del proyector",
        "desc":      "Puño izquierdo + desliza derecha hacia la izquierda",
        "tips":      ["El mismo gesto que THROW pero al revés",
                      "El contenido regresa a tu pantalla de control"],
        "color":     (255, 120, 0),
    },
]

# Agrupar por categoría
CATEGORIES = {}
for g in GESTURE_CATALOG:
    cat = g["category"]
    if cat not in CATEGORIES:
        CATEGORIES[cat] = []
    CATEGORIES[cat].append(g)

CATEGORY_LIST = list(CATEGORIES.keys())

# ── Galería Principal ─────────────────────────────────────────────────────────
WIN_W = 1280
WIN_H = 720


def draw_gradient_bg(w=WIN_W, h=WIN_H):
    bg = np.zeros((h, w, 3), dtype=np.uint8)
    for y in range(h):
        t = y / h
        r = int(14 * (1 - t) + 6 * t)
        g = int(10 * (1 - t) + 5 * t)
        b = int(24 * (1 - t) + 10 * t)
        bg[y, :] = (r, g, b)
    return bg


def draw_confidence_meter(canvas, x, y, w, value, label, color=(80, 200, 80)):
    """Dibuja una barra de confianza horizontal."""
    # Fondo
    cv2.rectangle(canvas, (x, y), (x + w, y + 20), (20, 22, 35), -1)
    # Barra de valor
    bar_w = int(w * max(0, min(1, value)))
    if bar_w > 0:
        cv2.rectangle(canvas, (x, y), (x + bar_w, y + 20), color, -1)
    # Borde
    cv2.rectangle(canvas, (x, y), (x + w, y + 20), (50, 55, 80), 1)
    # Texto
    pct = int(value * 100)
    cv2.putText(canvas, f"{label}: {pct}%",
                (x + 5, y + 15), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (200, 200, 220), 1, cv2.LINE_AA)


class GestureGallery:
    """Interfaz principal de la galería de gestos."""

    # Modos de pantalla
    MODE_BROWSE   = "BROWSE"    # Vista de catálogo
    MODE_PRACTICE = "PRACTICE"  # Modo práctica guiada
    MODE_DETAIL   = "DETAIL"    # Detalle de un gesto
    MODE_CALIBRATE = "CALIBRATE" # Calibración de umbrales

    def __init__(self, profile_name="default"):
        self.mode            = self.MODE_BROWSE
        self.selected_cat    = 0
        self.selected_gesture = 0
        self.detail_gesture  = None

        # Estado de práctica
        self.practice_step        = 0
        self.practice_confidence  = 0.0
        self.practice_hold_start  = 0.0
        self.practice_completed   = []
        self.PRACTICE_HOLD_SEC    = 0.5
        self.PRACTICE_MIN_CONF    = 0.80

        # Calibración
        self.calib_gesture     = None
        self.calib_samples     = 0
        self.CALIB_NEEDED      = 10

        # Estado de gestos en tiempo real
        self.live_gesture      = "NONE"
        self.live_gdata        = {}
        self.live_confidence   = {}   # {gesture_name: score 0-1}
        self.hands_visible     = 0

        # Perfil
        if PROFILE_OK:
            self.profile = GestureProfile(profile_name)
            self.profile.load()
        else:
            self.profile = None

        # Scroll de la lista
        self.cat_scroll     = 0
        self.gesture_scroll = 0

        print("[GestureGallery] Iniciada.")

    # ── Actualizar con datos de gestos ────────────────────────────────────
    def update(self, gesture, gdata, hands_count):
        """Llamar cada frame con el gesto actual detectado."""
        self.live_gesture  = gesture
        self.live_gdata    = gdata or {}
        self.hands_visible = hands_count
        self._compute_confidence(gesture, gdata)

        if self.mode == self.MODE_PRACTICE and self.detail_gesture:
            self._update_practice()

        if self.mode == self.MODE_CALIBRATE and self.calib_gesture:
            self._update_calibration(gesture, gdata)

    def _compute_confidence(self, gesture, gdata):
        """
        Calcula scores de confianza para los gestos principales.
        """
        if not gdata:
            self.live_confidence = {g["id"]: 0.0 for g in GESTURE_CATALOG}
            return

        rel_pinch    = gdata.get("rel_pinch", 1.0)
        finger_ratio = gdata.get("finger_ratio", 0.0)

        scores = {}
        for cat_gestures in CATEGORIES.values():
            for g in cat_gestures:
                # Score simplificado basado en el gesto detectado
                gid = g["id"]
                # Si el gesto detectado coincide con parte del composite
                composite_parts = g["composite"].split("_")
                right_gesture_part = ""
                for i, part in enumerate(composite_parts):
                    if part == "R" and i + 1 < len(composite_parts):
                        right_gesture_part = composite_parts[i + 1]
                        break

                if gesture.replace("_", "") in g["composite"].replace("_", ""):
                    scores[gid] = 0.85 + 0.15 * min(1.0, finger_ratio)
                else:
                    scores[gid] = max(0.0, 0.2 - abs(rel_pinch - 0.5) * 0.3)

        self.live_confidence = scores

    def _update_practice(self):
        """Actualiza el estado del modo práctica."""
        target = self.detail_gesture
        if not target:
            return
        gid = target["id"]
        conf = self.live_confidence.get(gid, 0.0)
        self.practice_confidence = conf

        if conf >= self.PRACTICE_MIN_CONF:
            if self.practice_hold_start == 0.0:
                self.practice_hold_start = time.time()
            elif time.time() - self.practice_hold_start >= self.PRACTICE_HOLD_SEC:
                # ¡Éxito!
                if gid not in self.practice_completed:
                    self.practice_completed.append(gid)
                    print(f"[Practice] ✓ {target['name']} completado!")
                self.practice_hold_start = 0.0
        else:
            self.practice_hold_start = 0.0

    def _update_calibration(self, gesture, gdata):
        """Guarda samples de calibración."""
        if gesture == self.calib_gesture and gdata and self.profile:
            n = self.profile.record_calibration_sample(self.calib_gesture, gdata)
            self.calib_samples = n
            if n >= self.CALIB_NEEDED:
                self.profile.compute_calibrated_thresholds()
                self.profile.save()
                print(f"[Calibrate] ✓ {self.calib_gesture} calibrado con {n} samples")
                self.calib_gesture = None
                self.calib_samples = 0
                self.mode = self.MODE_BROWSE

    # ── Navegación con teclado ────────────────────────────────────────────
    def process_key(self, key):
        if key == ord("q") or key == 27:
            return False

        if self.mode == self.MODE_BROWSE:
            if key == ord("a") or key == 81:   # ← categoría anterior
                self.selected_cat = (self.selected_cat - 1) % len(CATEGORY_LIST)
                self.selected_gesture = 0
            elif key == ord("d") or key == 83:  # → categoría siguiente
                self.selected_cat = (self.selected_cat + 1) % len(CATEGORY_LIST)
                self.selected_gesture = 0
            elif key == ord("w") or key == 82:  # ↑ gesto anterior
                cat = CATEGORY_LIST[self.selected_cat]
                n   = len(CATEGORIES[cat])
                self.selected_gesture = (self.selected_gesture - 1) % n
            elif key == ord("s") or key == 84:  # ↓ gesto siguiente
                cat = CATEGORY_LIST[self.selected_cat]
                n   = len(CATEGORIES[cat])
                self.selected_gesture = (self.selected_gesture + 1) % n
            elif key == 13 or key == ord(" "):  # ENTER/ESPACIO → detalle
                cat = CATEGORY_LIST[self.selected_cat]
                gestures = CATEGORIES[cat]
                self.detail_gesture = gestures[self.selected_gesture]
                self.mode = self.MODE_DETAIL
                self.practice_confidence  = 0.0
                self.practice_hold_start  = 0.0
                print(f"[Gallery] Detalle: {self.detail_gesture['name']}")
            elif key == ord("c"):
                # Ir a calibración
                cat = CATEGORY_LIST[self.selected_cat]
                gestures = CATEGORIES[cat]
                g = gestures[self.selected_gesture]
                # Solo calibrar gestos simples
                simple_map = {
                    "NEXT_SLIDE": "SWIPE_READY", "PREV_SLIDE": "SWIPE_READY",
                    "ZOOM_IN": "SPREAD", "ZOOM_OUT": "PINCH",
                    "RESET_VIEW": "OPEN_PALM", "PAN": "GRAB",
                }
                raw = simple_map.get(g["id"])
                if raw:
                    self.calib_gesture = raw
                    self.calib_samples = 0
                    self.mode = self.MODE_CALIBRATE
                    print(f"[Calibrate] Iniciando calibración de: {raw}")

        elif self.mode == self.MODE_DETAIL:
            if key == 27 or key == ord("b"):
                self.mode = self.MODE_BROWSE
                self.practice_confidence = 0.0
                self.practice_hold_start = 0.0
            elif key == ord("p"):
                self.mode = self.MODE_PRACTICE
                self.practice_confidence = 0.0
                self.practice_hold_start = 0.0
                print(f"[Practice] Iniciando práctica: {self.detail_gesture['name']}")

        elif self.mode == self.MODE_PRACTICE:
            if key == 27 or key == ord("b"):
                self.mode = self.MODE_DETAIL

        elif self.mode == self.MODE_CALIBRATE:
            if key == 27:
                self.calib_gesture = None
                self.mode = self.MODE_BROWSE

        return True

    # ── Renderizado ───────────────────────────────────────────────────────
    def render(self, camera_frame=None):
        """Renderiza el frame de la galería."""
        canvas = draw_gradient_bg()

        if self.mode == self.MODE_BROWSE:
            self._render_browse(canvas, camera_frame)
        elif self.mode == self.MODE_DETAIL:
            self._render_detail(canvas, camera_frame)
        elif self.mode == self.MODE_PRACTICE:
            self._render_practice(canvas, camera_frame)
        elif self.mode == self.MODE_CALIBRATE:
            self._render_calibrate(canvas, camera_frame)

        return canvas

    def _render_browse(self, canvas, camera_frame):
        """Vista de catálogo de gestos."""
        # Header
        cv2.putText(canvas, "BIBLIOTECA DE GESTOS  —  GestureOS v3.0",
                    (WIN_W // 2 - 300, 42),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.85, (200, 210, 255), 2, cv2.LINE_AA)
        cv2.line(canvas, (60, 58), (WIN_W - 60, 58), (40, 45, 70), 1)

        # Tabs de categorías
        tab_x = 60
        for i, cat in enumerate(CATEGORY_LIST):
            is_sel = (i == self.selected_cat)
            col    = (180, 210, 255) if is_sel else (80, 90, 120)
            bg_col = (30, 40, 100) if is_sel else (15, 18, 30)
            tw     = len(cat) * 10 + 24
            cv2.rectangle(canvas, (tab_x, 65), (tab_x + tw, 90), bg_col, -1)
            if is_sel:
                cv2.rectangle(canvas, (tab_x, 65), (tab_x + tw, 90), (60, 100, 220), 1)
            cv2.putText(canvas, cat, (tab_x + 8, 84),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, col, 1, cv2.LINE_AA)
            tab_x += tw + 8

        # Lista de gestos de la categoría seleccionada
        cat      = CATEGORY_LIST[self.selected_cat]
        gestures = CATEGORIES[cat]
        list_x   = 60
        list_y   = 110
        row_h    = 72

        for i, g in enumerate(gestures):
            is_sel = (i == self.selected_gesture)
            gy     = list_y + i * row_h

            # Fondo del item
            bg = (30, 40, 80) if is_sel else (18, 20, 35)
            cv2.rectangle(canvas, (list_x, gy), (list_x + 600, gy + row_h - 6), bg, -1)
            if is_sel:
                cv2.rectangle(canvas, (list_x, gy), (list_x + 600, gy + row_h - 6),
                              tuple(g["color"]), 2)

            # Indicador de completado
            completed = g["id"] in self.practice_completed
            badge_col = (60, 200, 60) if completed else (50, 55, 80)
            cv2.circle(canvas, (list_x + 18, gy + row_h // 2), 8, badge_col, -1)

            # Nombre y composite
            cv2.putText(canvas, g["name"],
                        (list_x + 36, gy + 26),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.60, (220, 225, 255), 1, cv2.LINE_AA)
            cv2.putText(canvas, g["composite"],
                        (list_x + 36, gy + 48),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.38, (100, 110, 160), 1, cv2.LINE_AA)

            # Score de confianza en tiempo real (barra)
            conf = self.live_confidence.get(g["id"], 0.0)
            bar_x = list_x + 420
            draw_confidence_meter(canvas, bar_x, gy + 20, 160, conf,
                                  "Confianza", g["color"])

        # Hints de navegación
        cv2.putText(canvas, "A/D: Categoría  |  W/S: Gesto  |  ENTER: Detalle  |  C: Calibrar  |  Q: Salir",
                    (60, WIN_H - 18), cv2.FONT_HERSHEY_SIMPLEX, 0.38,
                    (70, 75, 100), 1, cv2.LINE_AA)

        # Vista de cámara (esquina derecha)
        if camera_frame is not None:
            cam_h, cam_w = 180, 240
            thumb = cv2.resize(camera_frame, (cam_w, cam_h))
            x1, y1 = WIN_W - cam_w - 20, WIN_H - cam_h - 40
            canvas[y1:y1+cam_h, x1:x1+cam_w] = thumb
            cv2.rectangle(canvas, (x1, y1), (x1+cam_w, y1+cam_h), (60, 80, 160), 2)
            cv2.putText(canvas, f"Gesto: {self.live_gesture}",
                        (x1, y1 - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.40, (160, 180, 255), 1)

        # Gesto activo
        gc = COLOR_MAP.get(self.live_gesture, (200, 200, 200))
        cv2.putText(canvas, f"DETECTADO: {ICON_MAP.get(self.live_gesture, self.live_gesture)}",
                    (WIN_W - 400, 80),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, gc, 2, cv2.LINE_AA)

    def _render_detail(self, canvas, camera_frame):
        """Vista detallada de un gesto."""
        g = self.detail_gesture
        if not g:
            return

        col = tuple(g["color"])

        # Header con nombre del gesto
        cv2.rectangle(canvas, (0, 0), (WIN_W, 80), (10, 12, 30), -1)
        cv2.putText(canvas, g["name"].upper(),
                    (40, 52), cv2.FONT_HERSHEY_SIMPLEX, 1.2, col, 3, cv2.LINE_AA)
        cv2.putText(canvas, g["category"],
                    (40, 76), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (100, 110, 160), 1, cv2.LINE_AA)

        # Composite gesture
        cv2.rectangle(canvas, (40, 100), (WIN_W - 40, 140), (18, 20, 40), -1)
        cv2.putText(canvas, f"Gesto compuesto:  {g['composite']}",
                    (52, 128), cv2.FONT_HERSHEY_SIMPLEX, 0.68, (160, 180, 255), 1, cv2.LINE_AA)

        # Descripción
        cv2.putText(canvas, g["desc"],
                    (40, 170), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (200, 205, 230), 1, cv2.LINE_AA)

        # Tips
        cv2.putText(canvas, "Consejos para ejecutarlo bien:",
                    (40, 210), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (130, 140, 200), 1, cv2.LINE_AA)
        for i, tip in enumerate(g.get("tips", [])):
            cv2.putText(canvas, f"  {i+1}. {tip}",
                        (40, 234 + i * 26),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.44, (170, 175, 210), 1, cv2.LINE_AA)

        # Confianza actual
        conf = self.live_confidence.get(g["id"], 0.0)
        draw_confidence_meter(canvas, 40, 400, 400, conf, "Confianza actual", col)

        # Completado
        completed = g["id"] in self.practice_completed
        status_col = (60, 220, 60) if completed else (120, 80, 40)
        status_txt = "✓ COMPLETADO" if completed else "Sin completar"
        cv2.putText(canvas, status_txt, (460, 418),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, status_col, 2, cv2.LINE_AA)

        # Vista de cámara
        if camera_frame is not None:
            cam_h, cam_w = 280, 360
            thumb = cv2.resize(camera_frame, (cam_w, cam_h))
            x1 = WIN_W - cam_w - 30
            y1 = 100
            canvas[y1:y1+cam_h, x1:x1+cam_w] = thumb
            cv2.rectangle(canvas, (x1, y1), (x1+cam_w, y1+cam_h), col, 2)
            cv2.putText(canvas, f"Gesto: {self.live_gesture}",
                        (x1, y1 + cam_h + 22),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.48, (160, 170, 220), 1, cv2.LINE_AA)

        # Controles
        cv2.putText(canvas, "P: Modo práctica  |  B/ESC: Volver  |  Q: Salir",
                    (40, WIN_H - 18), cv2.FONT_HERSHEY_SIMPLEX, 0.40,
                    (70, 75, 100), 1, cv2.LINE_AA)

    def _render_practice(self, canvas, camera_frame):
        """Modo práctica guiada."""
        g = self.detail_gesture
        if not g:
            return

        col  = tuple(g["color"])
        conf = self.practice_confidence

        # Header
        cv2.rectangle(canvas, (0, 0), (WIN_W, 60), (10, 14, 30), -1)
        cv2.putText(canvas, f"MODO PRÁCTICA — {g['name'].upper()}",
                    (30, 42), cv2.FONT_HERSHEY_SIMPLEX, 0.85, col, 2, cv2.LINE_AA)

        # Instrucción principal
        instruction = g["desc"]
        cv2.putText(canvas, instruction,
                    (WIN_W // 2 - len(instruction) * 5, 100),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.65, (220, 225, 255), 1, cv2.LINE_AA)

        # Barra grande de confianza
        bar_y = 140
        bar_w = WIN_W - 160
        draw_confidence_meter(canvas, 80, bar_y, bar_w, conf, "Confianza del gesto", col)

        # Feedback visual grande
        feedback_y = 220
        if conf >= self.PRACTICE_MIN_CONF:
            elapsed_hold = time.time() - self.practice_hold_start if self.practice_hold_start > 0 else 0
            hold_prog    = min(1.0, elapsed_hold / self.PRACTICE_HOLD_SEC)

            # Círculo de hold
            cx, cy = WIN_W // 2, feedback_y + 80
            radius = 70
            cv2.circle(canvas, (cx, cy), radius, (20, 40, 20), -1)
            cv2.circle(canvas, (cx, cy), radius, (60, 200, 60), 3)
            for deg in range(0, int(360 * hold_prog), 4):
                rad = math.radians(deg - 90)
                ex  = int(cx + radius * math.cos(rad))
                ey  = int(cy + radius * math.sin(rad))
                cv2.circle(canvas, (ex, ey), 4, (100, 255, 100), -1)
            cv2.putText(canvas, "✓", (cx - 22, cy + 16),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.8, (100, 255, 100), 4, cv2.LINE_AA)

            # Mensaje de éxito
            if g["id"] in self.practice_completed:
                cv2.putText(canvas, "¡EXCELENTE! Gesto dominado.", (WIN_W // 2 - 180, feedback_y + 190),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.80, (80, 255, 80), 2, cv2.LINE_AA)
        else:
            # Ánimo si la confianza es baja
            feedback_txt = "Ejecuta el gesto..." if conf < 0.3 else "¡Casi! Mantén la postura"
            fc = (150, 80, 50) if conf < 0.3 else (200, 180, 60)
            cv2.putText(canvas, feedback_txt, (WIN_W // 2 - 150, feedback_y + 50),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.80, fc, 2, cv2.LINE_AA)

        # Vista de cámara
        if camera_frame is not None:
            cam_h, cam_w = 240, 320
            thumb = cv2.resize(camera_frame, (cam_w, cam_h))
            x1 = WIN_W - cam_w - 20
            y1 = WIN_H - cam_h - 50
            canvas[y1:y1+cam_h, x1:x1+cam_w] = thumb
            cv2.rectangle(canvas, (x1, y1), (x1+cam_w, y1+cam_h),
                          (60, 200, 60) if conf >= self.PRACTICE_MIN_CONF else col, 2)

        # Progreso total
        total = len(GESTURE_CATALOG)
        done  = len(self.practice_completed)
        cv2.putText(canvas, f"Progreso: {done}/{total} gestos dominados",
                    (40, WIN_H - 40), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (120, 130, 180), 1)

        cv2.putText(canvas, "B/ESC: Volver al detalle  |  Q: Salir",
                    (40, WIN_H - 18), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (70, 75, 100), 1)

    def _render_calibrate(self, canvas, camera_frame):
        """Pantalla de calibración de gestos."""
        col = (255, 180, 40)
        cv2.rectangle(canvas, (0, 0), (WIN_W, 60), (20, 15, 5), -1)
        cv2.putText(canvas, f"CALIBRACIÓN — {self.calib_gesture or ''}",
                    (30, 42), cv2.FONT_HERSHEY_SIMPLEX, 0.85, col, 2, cv2.LINE_AA)

        cv2.putText(canvas,
                    f"Ejecuta el gesto '{self.calib_gesture}' y mantén la postura.",
                    (60, 100), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (220, 220, 255), 1)

        progress = self.calib_samples / self.CALIB_NEEDED
        draw_confidence_meter(canvas, 60, 140, WIN_W - 120, progress,
                              f"Muestras: {self.calib_samples}/{self.CALIB_NEEDED}", col)

        if camera_frame is not None:
            cam_h, cam_w = 300, 400
            thumb = cv2.resize(camera_frame, (cam_w, cam_h))
            x1 = WIN_W // 2 - cam_w // 2
            y1 = 200
            canvas[y1:y1+cam_h, x1:x1+cam_w] = thumb
            cv2.rectangle(canvas, (x1, y1), (x1+cam_w, y1+cam_h), col, 2)

        cv2.putText(canvas, "ESC: Cancelar calibración  |  Q: Salir",
                    (40, WIN_H - 18), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (70, 75, 100), 1)


# ── Main ─────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="GestureOS — Galería de Gestos")
    parser.add_argument("--camera",  type=int, default=2)
    parser.add_argument("--width",   type=int, default=1280)
    parser.add_argument("--height",  type=int, default=720)
    parser.add_argument("--profile", type=str, default="default")
    parser.add_argument("--classic", action="store_true")
    args = parser.parse_args()

    if not ENGINE_OK:
        print("[ERROR] gesture_engine.py no encontrado en el mismo directorio.")
        return

    gallery   = GestureGallery(profile_name=args.profile)
    processor = GestureProcessor()

    cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        print(f"[ERROR] No se pudo abrir cámara {args.camera}")
        return
    if args.width == 1280 and args.height == 720:
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH,  args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)

    PW = min(args.width, 640)
    PH = min(args.height, 360)

    cv2.namedWindow("GestureOS — Galería de Gestos", cv2.WINDOW_NORMAL)
    cv2.resizeWindow("GestureOS — Galería de Gestos", WIN_W, WIN_H)

    if MEDIAPIPE_CLASSIC:
        print("[Gallery] Iniciando con API clásica de MediaPipe...")

        def run_gallery():
            with mp_hands.Hands(
                model_complexity=0,
                max_num_hands=2,
                min_detection_confidence=0.45,
                min_tracking_confidence=0.42,
            ) as hands:
                mp_results = None
                while True:
                    ret, frame = cap.read()
                    if not ret:
                        break
                    frame = cv2.flip(frame, 1)
                    small = cv2.resize(frame, (PW, PH))
                    rgb   = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
                    rgb.flags.writeable = False
                    mp_results = hands.process(rgb)
                    rgb.flags.writeable = True

                    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    left_lm = right_lm = None

                    if mp_results and mp_results.multi_hand_landmarks:
                        for i, hand_lm in enumerate(mp_results.multi_hand_landmarks):
                            label = mp_results.multi_handedness[i].classification[0].label
                            if label == "Left":
                                right_lm = hand_lm.landmark
                            else:
                                left_lm  = hand_lm.landmark
                            draw_hand_landmarks(frame, hand_lm.landmark,
                                                color=(255,120,0) if label != "Left" else (0,120,255))

                    result = processor.process(gray, left_lm, right_lm)
                    gallery.update(
                        result["right_gesture"],
                        result["right_gdata"],
                        result["hands_count"]
                    )

                    canvas = gallery.render(camera_frame=frame)
                    cv2.imshow("GestureOS — Galería de Gestos", canvas)

                    key = cv2.waitKey(1) & 0xFF
                    if not gallery.process_key(key):
                        break

        run_gallery()
    else:
        print("[ERROR] MediaPipe no disponible. Instala con: pip install mediapipe")

    cap.release()
    cv2.destroyAllWindows()
    print("[GestureGallery] Cerrada.")


if __name__ == "__main__":
    main()
