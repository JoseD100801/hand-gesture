"""
GestureOS — presentation_engine.py  v1.0
=========================================
Motor dedicado de presentaciones con soporte completo para:
  - Carousel de slides con transiciones fluidas LERP
  - Galería multimedia (imágenes, videos, documentos)
  - Video con seek gestual en línea de tiempo
  - Modo Spotlight (puntero índice → cursor en proyección)
  - Gesto THROW (lanzar contenido al monitor secundario)
  - Timer de avance automático opcional
  - Freeze Frame

Este módulo es el "cerebro" de la presentación.
Se integra con media_hub.py y dual_monitor.py.

Uso:
  from presentation_engine import PresentationEngine
  engine = PresentationEngine(dual_monitor_manager)
  engine.load_media(sections)
  engine.process_gesture(composite_gesture, gdata)
  frame = engine.render()
"""

import cv2
import numpy as np
import time
import math
import os
from pathlib import Path

# ── Constantes ────────────────────────────────────────────────────────────────
WIN_W   = 1280
WIN_H   = 720

LERP_TRANSFORM = 0.14   # Suavizado de zoom/pan/rotación
LERP_SCROLL    = 0.10   # Suavizado de scroll del carousel
LERP_SLIDE     = 0.16   # Suavizado de transición entre slides

BG_COLOR_TOP = (14, 10, 24)
BG_COLOR_BTM = (6,   5, 10)


def lerp(a, b, t):
    return a + (b - a) * t


def ease_out_cubic(t):
    return 1.0 - (1.0 - t) ** 3


def draw_gradient_bg(w=WIN_W, h=WIN_H):
    bg = np.zeros((h, w, 3), dtype=np.uint8)
    for y in range(h):
        t  = y / h
        r  = int(lerp(BG_COLOR_TOP[0], BG_COLOR_BTM[0], t))
        g  = int(lerp(BG_COLOR_TOP[1], BG_COLOR_BTM[1], t))
        b  = int(lerp(BG_COLOR_TOP[2], BG_COLOR_BTM[2], t))
        bg[y, :] = (r, g, b)
    return bg


# ── Transición de Slide ───────────────────────────────────────────────────────
class SlideTransition:
    """
    Anima la transición entre dos slides con efecto slide-in/out.
    Dirección: "right" (avance) o "left" (retroceso).
    """
    DURATION = 0.35

    def __init__(self):
        self.active       = False
        self.start_t      = 0.0
        self.direction    = "right"
        self.progress     = 0.0
        self.outgoing     = None   # Frame anterior (numpy array)
        self.incoming     = None   # Frame nuevo (numpy array)

    def trigger(self, outgoing_frame, incoming_frame, direction="right"):
        """Iniciar transición entre dos slides."""
        self.active    = True
        self.start_t   = time.time()
        self.direction = direction
        self.progress  = 0.0
        self.outgoing  = outgoing_frame.copy() if outgoing_frame is not None else None
        self.incoming  = incoming_frame.copy() if incoming_frame is not None else None

    def render(self, w=WIN_W, h=WIN_H):
        """
        Renderiza el frame de transición.
        Retorna (composited_frame, is_done).
        """
        if not self.active:
            return self.incoming if self.incoming is not None else draw_gradient_bg(w, h), True

        elapsed    = time.time() - self.start_t
        t          = min(1.0, elapsed / self.DURATION)
        self.progress = ease_out_cubic(t)

        if t >= 1.0:
            self.active = False
            return self.incoming if self.incoming is not None else draw_gradient_bg(w, h), True

        canvas = draw_gradient_bg(w, h)

        # Offset: outgoing sale por un lado, incoming entra por el otro
        if self.direction == "right":
            out_offset = int(-w * self.progress)
            in_offset  = int(w * (1.0 - self.progress))
        else:
            out_offset = int(w * self.progress)
            in_offset  = int(-w * (1.0 - self.progress))

        def blit_with_offset(src_frame, offset_x):
            if src_frame is None:
                return
            resized = cv2.resize(src_frame, (w, h))
            if offset_x == 0:
                canvas[:] = resized
                return
            M = np.float32([[1, 0, offset_x], [0, 1, 0]])
            warped = cv2.warpAffine(resized, M, (w, h), borderValue=(8, 8, 16))
            # Blend sobre el canvas
            alpha = 0.85
            cv2.addWeighted(warped, alpha, canvas, 1 - alpha, 0, canvas)

        blit_with_offset(self.outgoing, out_offset)
        blit_with_offset(self.incoming, in_offset)

        return canvas, False


# ── Video Player ──────────────────────────────────────────────────────────────
class VideoPlayer:
    def __init__(self):
        self.cap        = None
        self.playing    = False
        self.last_frame = None
        self.path       = None
        self.total_frames = 0

    def open(self, path):
        if self.cap:
            self.cap.release()
        self.cap          = cv2.VideoCapture(path)
        self.path         = path
        self.playing      = True
        self.last_frame   = None
        self.total_frames = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT)) if self.cap.isOpened() else 0

    def close(self):
        if self.cap:
            self.cap.release()
            self.cap = None
        self.last_frame = None
        self.playing    = False
        self.path       = None

    def toggle_play_pause(self):
        self.playing = not self.playing

    def seek_normalized(self, position):
        """Seek a una posición normalizada (0.0 = inicio, 1.0 = fin)."""
        if self.cap and self.total_frames > 0:
            target = int(position * self.total_frames)
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, target)

    def seek_delta(self, delta_seconds):
        """Avanzar/retroceder en segundos."""
        if self.cap:
            fps = self.cap.get(cv2.CAP_PROP_FPS) or 30
            curr = self.cap.get(cv2.CAP_PROP_POS_FRAMES)
            target = max(0, min(self.total_frames - 1, curr + delta_seconds * fps))
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, target)

    def get_frame(self):
        """Lee el siguiente frame si está reproduciendo. Retorna frame numpy o None."""
        if self.cap and self.playing:
            ret, frame = self.cap.read()
            if not ret:
                # Loop automático
                self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ret, frame = self.cap.read()
            if ret:
                self.last_frame = frame
        return self.last_frame

    @property
    def progress(self):
        """Progreso normalizado del video (0.0 - 1.0)."""
        if self.cap and self.total_frames > 0:
            return self.cap.get(cv2.CAP_PROP_POS_FRAMES) / self.total_frames
        return 0.0

    def draw_progress_bar(self, canvas, w=WIN_W, h=WIN_H):
        """Dibuja la barra de progreso del video en el canvas."""
        if not self.cap or self.total_frames == 0:
            return
        bar_h = 6
        prog_w = int(w * self.progress)
        # Fondo
        cv2.rectangle(canvas, (0, h - bar_h), (w, h), (20, 22, 35), -1)
        # Progreso
        col = (0, 200, 80) if self.playing else (200, 80, 40)
        cv2.rectangle(canvas, (0, h - bar_h), (prog_w, h), col, -1)
        # Indicador de posición
        cv2.circle(canvas, (prog_w, h - bar_h // 2), 8, col, -1)
        # Tiempo
        fps   = self.cap.get(cv2.CAP_PROP_FPS) or 30
        curr_s = int(self.cap.get(cv2.CAP_PROP_POS_FRAMES) / fps)
        total_s = int(self.total_frames / fps)
        time_str = f"{curr_s//60:02d}:{curr_s%60:02d} / {total_s//60:02d}:{total_s%60:02d}"
        cv2.putText(canvas, time_str, (w // 2 - 50, h - 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, (200, 200, 200), 1, cv2.LINE_AA)


# ── Transformaciones de imagen ────────────────────────────────────────────────
class ImageTransform:
    """Estado de zoom, pan y rotación de una imagen."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.tgt_ox    = 0.0;  self.cur_ox    = 0.0
        self.tgt_oy    = 0.0;  self.cur_oy    = 0.0
        self.tgt_scale = 1.0;  self.cur_scale = 1.0
        self.tgt_rot   = 0.0;  self.cur_rot   = 0.0

    def lerp_step(self):
        """Interpolar suavemente hacia los targets."""
        self.cur_ox    = lerp(self.cur_ox,    self.tgt_ox,    LERP_TRANSFORM)
        self.cur_oy    = lerp(self.cur_oy,    self.tgt_oy,    LERP_TRANSFORM)
        self.cur_scale = lerp(self.cur_scale, self.tgt_scale, LERP_TRANSFORM)
        self.cur_rot   = lerp(self.cur_rot,   self.tgt_rot,   LERP_TRANSFORM)

    def apply(self, img, w=WIN_W, h=WIN_H):
        """Aplica las transformaciones y retorna el frame resultante."""
        if img is None:
            return draw_gradient_bg(w, h)
        h0, w0 = img.shape[:2]
        M  = cv2.getRotationMatrix2D((w0 / 2.0, h0 / 2.0), self.cur_rot, self.cur_scale)
        M[0, 2] += w / 2.0 + self.cur_ox - w0 / 2.0
        M[1, 2] += h / 2.0 + self.cur_oy - h0 / 2.0
        return cv2.warpAffine(img, M, (w, h), borderValue=(8, 8, 18))

    @property
    def info_str(self):
        return f"Zoom:{self.cur_scale:.1f}x  Rot:{self.cur_rot:.0f}°"


# ── Presentación Engine ───────────────────────────────────────────────────────
class PresentationEngine:
    """
    Motor de presentación principal.
    Gestiona el estado de navegación y renderiza el frame de cada instante.
    """

    # Pantallas
    SCREEN_HOME    = "HOME"
    SCREEN_GALLERY = "GALLERY"
    SCREEN_SLIDES  = "SLIDES"
    SCREEN_DOCS    = "DOCS"
    SCREEN_VIDEOS  = "VIDEOS"
    SCREEN_FOCUS   = "FOCUS"

    def __init__(self, dual_monitor=None):
        self.dual_monitor = dual_monitor

        # Estado de pantalla
        self.screen       = self.SCREEN_HOME
        self.section_key  = None
        self.section_items = []
        self.focus_item   = None

        # Carousel
        self.car_scroll_t = 0.0
        self.car_scroll_c = 0.0
        self.car_focused  = 0
        CARD_W            = 360
        self._card_spacing = CARD_W

        # Transformaciones
        self.transform = ImageTransform()

        # Video
        self.video = VideoPlayer()

        # Transición de slide
        self.slide_transition = SlideTransition()

        # Bimanual zoom state
        self.bm_zooming     = False
        self.bm_start_dist  = 0.2
        self.bm_start_scale = 1.0
        self.bm_start_angle = 0.0
        self.bm_start_rot   = 0.0

        # Clutch
        self.clutch_mode   = "NONE"   # "SCROLL" | "PAN" | "ZOOM" | "SEEK"
        self.clutch_lx     = 0.5
        self.clutch_ly     = 0.5
        self.clutch_base_scroll = 0.0
        self.clutch_base_ox = 0.0
        self.clutch_base_oy = 0.0

        # Spotlight
        self.spotlight_active = False

        # Freeze
        self.frozen         = False
        self.frozen_frame   = None

        # Timer de avance automático
        self.auto_advance   = False
        self.auto_interval  = 5.0   # segundos por slide
        self.last_auto_t    = time.time()

        # Cooldowns
        self.swipe_cd    = 0.40
        self.last_swipe  = 0.0
        self.now         = time.time()

        # Back gesture
        self.back_hold_start   = 0.0
        self.back_hold_triggered = False

        # Secciones de medios
        self.sections = {}

        print("[PresentationEngine] Motor de presentación inicializado.")

    # ── Carga de medios ──────────────────────────────────────────────────────
    def load_media(self, sections):
        """Carga el diccionario de secciones de medios escaneados."""
        self.sections = sections
        print(f"[PresentationEngine] Medios cargados: {list(sections.keys())}")

    # ── Procesamiento de gestos ──────────────────────────────────────────────
    def process_gesture(self, left_g, right_g, composite, lx, ly, rx, ry, bd, ba, hands):
        """
        Procesa el estado gestual del frame actual.
        Actualiza el estado interno de navegación.
        """
        self.now = time.time()

        swipe_l = right_g == "SWIPE_L" or left_g == "SWIPE_L"
        swipe_r = right_g == "SWIPE_R" or left_g == "SWIPE_R"
        swipe_u = right_g == "SWIPE_U" or left_g == "SWIPE_U"
        swipe_d = right_g == "SWIPE_D" or left_g == "SWIPE_D"

        # Spotlight: POINTING con mano derecha
        if right_g == "POINTING" and rx > 0.02:
            self.spotlight_active = True
            if self.dual_monitor:
                self.dual_monitor.set_spotlight(rx, ry)
        else:
            if self.spotlight_active:
                self.spotlight_active = False
                if self.dual_monitor:
                    self.dual_monitor.clear_spotlight()

        # THROW to monitor 2
        if composite == "L_GRAB_R_SWIPE_R" and self.dual_monitor:
            self.dual_monitor.throw_to_secondary()

        if composite == "L_GRAB_R_SWIPE_L" and self.dual_monitor:
            self.dual_monitor.bring_back()

        if self.screen == self.SCREEN_FOCUS:
            self._handle_focus_gestures(
                left_g, right_g, composite,
                lx, ly, rx, ry, bd, ba, hands,
                swipe_l, swipe_r, swipe_u, swipe_d
            )
        elif self.screen in (self.SCREEN_GALLERY, self.SCREEN_SLIDES,
                             self.SCREEN_DOCS, self.SCREEN_VIDEOS):
            self._handle_carousel_gestures(
                left_g, right_g, lx, ly, rx, ry,
                swipe_l, swipe_r, swipe_u, swipe_d
            )
        elif self.screen == self.SCREEN_HOME:
            self._handle_home_gestures(left_g, right_g, lx, rx, swipe_u, swipe_d)

    def _handle_home_gestures(self, left_g, right_g, lx, rx, swipe_u, swipe_d):
        pass   # Manejado por media_hub.py

    def _handle_carousel_gestures(self, left_g, right_g, lx, ly, rx, ry,
                                   swipe_l, swipe_r, swipe_u, swipe_d):
        now = self.now

        # Volver atrás: OPEN_PALM derecha sostenido
        if right_g == "OPEN_PALM":
            if self.back_hold_start == 0.0:
                self.back_hold_start = now
            elif not self.back_hold_triggered and (now - self.back_hold_start) >= 0.4:
                self.screen = self.SCREEN_HOME
                self.back_hold_triggered = True
                self.back_hold_start = 0.0
                print("[Nav] → HOME")
                return
        else:
            if right_g != "OPEN_PALM":
                self.back_hold_start = 0.0
                self.back_hold_triggered = False

        if swipe_u or swipe_d:
            if now - self.last_swipe > self.swipe_cd:
                self.screen = self.SCREEN_HOME
                self.last_swipe = now
                self.clutch_mode = "NONE"
                print("[Nav] → HOME")
                return

        # L PINCH → scroll del carousel
        if left_g == "PINCH":
            if self.clutch_mode != "SCROLL":
                self.clutch_mode = "SCROLL"
                self.clutch_lx = lx
                self.clutch_base_scroll = self.car_scroll_t
            else:
                dlx = lx - self.clutch_lx
                self.car_scroll_t = self.clutch_base_scroll + dlx * WIN_W * 1.6
        else:
            if self.clutch_mode == "SCROLL":
                self.clutch_mode = "NONE"

        # Limitar scroll
        if self.section_items:
            max_s = max(0.0, (len(self.section_items) - 1) * float(self._card_spacing))
            self.car_scroll_t = max(-max_s, min(0.0, self.car_scroll_t))

        # R PINCH → abrir item en FOCUS
        if right_g == "PINCH" and self.clutch_mode != "SCROLL" and self.section_items:
            self._open_focus(self.section_items[self.car_focused])

    def _handle_focus_gestures(self, left_g, right_g, composite,
                                lx, ly, rx, ry, bd, ba, hands,
                                swipe_l, swipe_r, swipe_u, swipe_d):
        now = self.now

        # Volver atrás: L OPEN_PALM sostenido
        if left_g == "OPEN_PALM":
            if self.back_hold_start == 0.0:
                self.back_hold_start = now
            elif not self.back_hold_triggered and (now - self.back_hold_start) >= 0.4:
                self._close_focus()
                self.back_hold_triggered = True
                self.back_hold_start = 0.0
                return
        else:
            if left_g != "OPEN_PALM":
                self.back_hold_start = 0.0
                self.back_hold_triggered = False

        # Swipe vertical → volver
        if (swipe_u or swipe_d) and now - self.last_swipe > self.swipe_cd:
            self._close_focus()
            self.last_swipe = now
            return

        # Freeze: L_GRAB + R_OPEN_PALM
        if composite == "L_GRAB_R_OPEN_PALM":
            if not self.frozen:
                self.frozen = True
                print("[Focus] ❄ FREEZE activado")
            else:
                self.frozen = False
                print("[Focus] ▶ FREEZE desactivado")
            return

        # Navegación de páginas: swipe horizontal
        if swipe_l or swipe_r:
            if now - self.last_swipe > self.swipe_cd and self.focus_item:
                ft = self.focus_item.get("type")
                if ft in ("SLIDESHOW", "PDF"):
                    files = (self.focus_item.get("files")
                             or self.focus_item.get("pages") or [])
                    if files:
                        curr = self.focus_item["current_page"]
                        if swipe_l:
                            next_page = (curr + 1) % len(files)
                        else:
                            next_page = (curr - 1) % len(files)
                        self._transition_to_page(curr, next_page, "right" if swipe_l else "left")
                        self.focus_item["current_page"] = next_page
                        self.last_swipe = now
                        print(f"[Slide] {next_page+1}/{len(files)}")
                elif ft == "VIDEO":
                    # Swipe en video: seek ±10s
                    if swipe_l:
                        self.video.seek_delta(10)
                    else:
                        self.video.seek_delta(-10)
                    self.last_swipe = now

        # Video play/pause: R PINCH simple sin ancla
        if right_g == "PINCH" and left_g in ("NONE", "HOVER"):
            if now - self.last_swipe > 0.5:
                if self.focus_item and self.focus_item.get("type") == "VIDEO":
                    self.video.toggle_play_pause()
                    self.last_swipe = now
                    print(f"[Video] {'▶' if self.video.playing else '⏸'}")

        # Video seek gestual: L_OPEN_PALM_ANCHOR + R_GRAB + arrastre
        if left_g == "OPEN_PALM" and right_g == "GRAB":
            if self.focus_item and self.focus_item.get("type") == "VIDEO":
                if self.clutch_mode != "SEEK":
                    self.clutch_mode = "SEEK"
                    self.clutch_lx = rx
                else:
                    delta_x = rx - self.clutch_lx
                    # Mapear desplazamiento horizontal al 100% del video
                    self.video.seek_normalized(
                        max(0.0, min(1.0, self.video.progress + delta_x * 0.8))
                    )
                    self.clutch_lx = rx
            return
        else:
            if self.clutch_mode == "SEEK":
                self.clutch_mode = "NONE"

        # Bimanual PINCH → zoom + rotación
        if hands == 2 and left_g == "PINCH" and right_g == "PINCH":
            if not self.bm_zooming:
                self.bm_zooming     = True
                self.bm_start_dist  = max(bd, 0.02)
                self.bm_start_scale = self.transform.tgt_scale
                self.bm_start_angle = ba
                self.bm_start_rot   = self.transform.tgt_rot
                self.clutch_mode    = "ZOOM"
            else:
                if self.bm_start_dist > 0.02:
                    self.transform.tgt_scale = max(
                        0.15, min(6.0, self.bm_start_scale * (bd / self.bm_start_dist))
                    )
                self.transform.tgt_rot = self.bm_start_rot - (ba - self.bm_start_angle)
            return
        else:
            self.bm_zooming = False
            if self.clutch_mode == "ZOOM":
                self.clutch_mode = "NONE"

        # L GRAB → PAN
        if left_g == "GRAB" and right_g not in ("OPEN_PALM",):
            if self.clutch_mode != "PAN":
                self.clutch_mode   = "PAN"
                self.clutch_lx     = lx
                self.clutch_ly     = ly
                self.clutch_base_ox = self.transform.tgt_ox
                self.clutch_base_oy = self.transform.tgt_oy
            else:
                self.transform.tgt_ox = self.clutch_base_ox + (lx - self.clutch_lx) * WIN_W * 1.3
                self.transform.tgt_oy = self.clutch_base_oy + (ly - self.clutch_ly) * WIN_H * 1.3
        else:
            if self.clutch_mode == "PAN":
                self.clutch_mode = "NONE"

        # R SPREAD → Zoom In continuo
        if right_g == "SPREAD" and left_g in ("GRAB", "NONE", "HOVER"):
            self.transform.tgt_scale = min(6.0, self.transform.tgt_scale + 0.028)

        # R PINCH sostenido con L en reposo → Zoom Out
        elif right_g == "PINCH" and left_g in ("NONE", "HOVER"):
            self.transform.tgt_scale = max(0.15, self.transform.tgt_scale - 0.028)

        # THUMBS_UP / THUMBS_DOWN → volumen
        if right_g == "THUMBS_UP":
            pass   # TODO: integrar control de volumen del sistema

        # Reset: ambas palmas abiertas O R OPEN_PALM
        if right_g == "OPEN_PALM" and left_g in ("NONE", "HOVER", "OPEN_PALM"):
            if now - self.last_swipe > 0.5:
                self.transform.reset()
                self.last_swipe = now
                print("[Focus] Reset de transformaciones")

    # ── Navegación ────────────────────────────────────────────────────────────
    def navigate_to(self, screen, section_key=None):
        self.screen = screen
        if section_key:
            self.section_key  = section_key
            self.section_items = self.sections.get(section_key, [])
            self.car_scroll_t = self.car_scroll_c = 0.0
            self.car_focused  = 0
        print(f"[Nav] → {screen}")

    def _open_focus(self, item):
        self.focus_item = item
        self.screen     = self.SCREEN_FOCUS
        self.transform.reset()
        self.transform.cur_scale = 0.80   # Animación de zoom-in al abrir
        self.bm_zooming = False
        self.clutch_mode = "NONE"
        self.frozen = False
        if item.get("type") == "VIDEO":
            self.video.open(item["path"])
        print(f"[Focus] Abriendo: {item.get('name', '?')}")

    def _close_focus(self):
        screen_map = {
            "images": self.SCREEN_GALLERY,
            "slides": self.SCREEN_SLIDES,
            "docs":   self.SCREEN_DOCS,
            "videos": self.SCREEN_VIDEOS,
        }
        self.screen = screen_map.get(self.section_key, self.SCREEN_HOME)
        self.video.close()
        self.transform.reset()
        self.clutch_mode = "NONE"
        print(f"[Nav] ← {self.screen}")

    def _transition_to_page(self, from_idx, to_idx, direction):
        """Prepara la transición animada entre páginas de un slideshow/PDF."""
        if self.focus_item is None:
            return
        ft    = self.focus_item.get("type")
        files = self.focus_item.get("files") or self.focus_item.get("pages") or []
        if not files:
            return

        out_path = files[from_idx] if from_idx < len(files) else None
        in_path  = files[to_idx]   if to_idx  < len(files) else None

        out_img = cv2.imread(out_path) if out_path else None
        in_img  = cv2.imread(in_path)  if in_path  else None

        self.slide_transition.trigger(out_img, in_img, direction)

    # ── Renderizado ───────────────────────────────────────────────────────────
    def render(self, rx=0.5, ry=0.5, rg="NONE"):
        """
        Renderiza el frame actual de la presentación.
        rx, ry: posición del cursor de la mano derecha (0-1).
        rg: gesto de la mano derecha (para dibujar cursor).
        """
        self.transform.lerp_step()
        self.car_scroll_c = lerp(self.car_scroll_c, self.car_scroll_t, LERP_SCROLL)

        if self.screen == self.SCREEN_FOCUS:
            canvas = self._render_focus()
        else:
            canvas = draw_gradient_bg()

        # Cursor de la mano derecha
        if rx > 0.02:
            self._draw_cursor(canvas, rx, ry, rg)

        return canvas

    def _render_focus(self):
        """Renderiza la vista FOCUS (item a pantalla completa)."""
        if self.focus_item is None:
            return draw_gradient_bg()

        ft = self.focus_item.get("type")

        # Si está congelado, mostrar el frame congelado
        if self.frozen and self.frozen_frame is not None:
            canvas = self.frozen_frame.copy()
            cv2.rectangle(canvas, (WIN_W - 180, 10), (WIN_W - 10, 44), (0, 30, 120), -1)
            cv2.putText(canvas, "❄ CONGELADO", (WIN_W - 165, 34),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (100, 200, 255), 2, cv2.LINE_AA)
            return canvas

        img = None

        if ft == "IMAGE":
            img = self.focus_item.get("image")

        elif ft == "SLIDESHOW":
            files = self.focus_item.get("files", [])
            if files:
                # Verificar si hay transición activa
                if self.slide_transition.active:
                    canvas, done = self.slide_transition.render()
                    if not done:
                        self._draw_focus_ui(canvas)
                        if self.frozen:
                            self.frozen_frame = canvas.copy()
                        return canvas
                page_path = files[self.focus_item.get("current_page", 0)]
                img = cv2.imread(page_path)

        elif ft == "VIDEO":
            img = self.video.get_frame()

        elif ft == "PDF":
            pages = self.focus_item.get("pages")
            if pages:
                if self.slide_transition.active:
                    canvas, done = self.slide_transition.render()
                    if not done:
                        self._draw_focus_ui(canvas)
                        if self.frozen:
                            self.frozen_frame = canvas.copy()
                        return canvas
                page_path = pages[self.focus_item.get("current_page", 0)]
                img = cv2.imread(page_path)

        # Aplicar transformaciones
        canvas = self.transform.apply(img)

        # HUD de la vista FOCUS
        self._draw_focus_ui(canvas)

        # Barra de progreso de video
        if ft == "VIDEO":
            self.video.draw_progress_bar(canvas)
            if not self.video.playing:
                cv2.rectangle(canvas, (WIN_W - 150, 52), (WIN_W - 10, 86), (10, 10, 25), -1)
                cv2.putText(canvas, "⏸ PAUSA", (WIN_W - 135, 76),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.55, (80, 80, 220), 2, cv2.LINE_AA)

        if self.frozen:
            self.frozen_frame = canvas.copy()

        return canvas

    def _draw_focus_ui(self, canvas):
        """Dibuja la barra de información HUD en FOCUS."""
        overlay = canvas.copy()
        cv2.rectangle(overlay, (0, 0), (WIN_W, 46), (8, 9, 16), -1)
        cv2.addWeighted(overlay, 0.80, canvas, 0.20, 0, canvas)

        name = self.focus_item.get("name", "") if self.focus_item else ""
        cv2.putText(canvas, name, (12, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.58, (210, 215, 240), 1, cv2.LINE_AA)
        cv2.putText(canvas, self.transform.info_str, (WIN_W - 260, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, (120, 125, 150), 1, cv2.LINE_AA)

        # Contador de páginas
        ft = self.focus_item.get("type") if self.focus_item else None
        if ft in ("SLIDESHOW", "PDF") and self.focus_item:
            files = self.focus_item.get("files") or self.focus_item.get("pages") or []
            if files:
                p = self.focus_item.get("current_page", 0) + 1
                t = len(files)
                cv2.rectangle(canvas, (WIN_W // 2 - 50, 50), (WIN_W // 2 + 50, 74),
                              (12, 12, 20), -1)
                cv2.putText(canvas, f"{p} / {t}", (WIN_W // 2 - 35, 68),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.55, (200, 200, 220), 1, cv2.LINE_AA)

        # Clutch mode indicator
        if self.clutch_mode != "NONE":
            c_map = {"SCROLL": (0, 220, 200), "PAN": (220, 180, 0),
                     "ZOOM": (100, 255, 100), "SEEK": (255, 120, 0)}
            cv2.putText(canvas, f"[{self.clutch_mode}]",
                        (WIN_W // 2 - 35, WIN_H - 28),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.50,
                        c_map.get(self.clutch_mode, (200, 200, 200)), 2, cv2.LINE_AA)

        # Hints
        hints = "Swipe L/R:pág  |  L_OPEN+R_GRAB:seek  |  Bimanual Pinch:zoom  |  L_OPEN sostenido:volver"
        cv2.putText(canvas, hints, (WIN_W // 2 - 380, WIN_H - 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.33, (55, 60, 85), 1, cv2.LINE_AA)

    def _draw_cursor(self, canvas, rx, ry, rg):
        px, py = int(rx * WIN_W), int(ry * WIN_H)
        gesture_colors = {
            "PINCH":    (60,  255, 100),
            "SWIPE_L":  (220, 60,  220),
            "SWIPE_R":  (220, 60,  220),
            "GRAB":     (220, 160, 30),
            "POINTING": (255, 200, 0),
            "PEACE":    (0,   255, 180),
        }
        col = gesture_colors.get(rg, (0, 150, 255))

        if rg == "PINCH":
            cv2.circle(canvas, (px, py), 7,  col, -1)
            cv2.circle(canvas, (px, py), 16, col, 2)
            cv2.circle(canvas, (px, py), 24, col, 1)
        elif rg == "POINTING":
            cv2.circle(canvas, (px, py), 10, col, -1)
            cv2.circle(canvas, (px, py), 20, col, 2)
            # Cruz de spotlight
            cv2.line(canvas, (px - 20, py), (px + 20, py), col, 2, cv2.LINE_AA)
            cv2.line(canvas, (px, py - 20), (px, py + 20), col, 2, cv2.LINE_AA)
        elif rg in ("SWIPE_L", "SWIPE_R", "SWIPE_U", "SWIPE_D"):
            cv2.circle(canvas, (px, py), 16, col, 3)
            cv2.circle(canvas, (px, py), 6,  col, -1)
        elif rg == "GRAB":
            cv2.circle(canvas, (px, py), 14, col, 3)
            cv2.circle(canvas, (px, py), 5,  col, -1)
        else:
            cv2.circle(canvas, (px, py), 13, col, 2)
            cv2.circle(canvas, (px, py), 2,  col, -1)

    # ── Auto-advance ─────────────────────────────────────────────────────────
    def set_auto_advance(self, enabled, interval_sec=5.0):
        self.auto_advance  = enabled
        self.auto_interval = interval_sec
        self.last_auto_t   = time.time()
        print(f"[AutoAdvance] {'ON' if enabled else 'OFF'} — {interval_sec}s por slide")

    def tick_auto_advance(self):
        """Llamar una vez por frame para el avance automático."""
        if not self.auto_advance:
            return
        if self.screen != self.SCREEN_FOCUS or self.focus_item is None:
            return
        if self.focus_item.get("type") not in ("SLIDESHOW", "PDF"):
            return
        if time.time() - self.last_auto_t >= self.auto_interval:
            self.last_auto_t = time.time()
            files = (self.focus_item.get("files")
                     or self.focus_item.get("pages") or [])
            if files:
                curr = self.focus_item.get("current_page", 0)
                next_p = (curr + 1) % len(files)
                self._transition_to_page(curr, next_p, "right")
                self.focus_item["current_page"] = next_p
