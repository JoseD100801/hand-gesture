"""
GestureOS — dual_monitor.py  v1.0
===================================
Sistema de pantalla dual para presentaciones.
Detecta monitores disponibles y gestiona dos ventanas:

  VENTANA 1 (Laptop/Control):
    - Vista del presentador con overlays, estado de gestos, miniatura.
    
  VENTANA 2 (Proyector/Pantalla externa — fullscreen, sin bordes):
    - Contenido limpio de la presentación sin ningún overlay de debug.

Gesto THROW:
  L_GRAB_R_SWIPE_R → El contenido "vuela" al Monitor 2.
  L_GRAB_R_SWIPE_L → El contenido regresa al Monitor 1.

Uso:
  from dual_monitor import DualMonitorManager
  dm = DualMonitorManager()
  dm.start()
  dm.show_content(frame)      # Actualizar contenido en la ventana activa
  dm.throw_to_secondary()     # Lanzar al Monitor 2
  dm.bring_back()             # Recuperar al Monitor 1
  dm.stop()
"""

import cv2
import numpy as np
import threading
import time
import math

# ── Intentar importar screeninfo ──────────────────────────────────────────────
try:
    from screeninfo import get_monitors
    SCREENINFO_AVAILABLE = True
except ImportError:
    SCREENINFO_AVAILABLE = False
    print("[WARN] screeninfo no instalado. Ejecuta: pip install screeninfo")
    print("       DualMonitor usará modo ventana estándar.")


WIN_TITLE_MAIN      = "GestureOS — Control del Presentador"
WIN_TITLE_PROJECTOR = "GestureOS — Proyección"


def get_all_monitors():
    """
    Retorna lista de dicts con info de cada monitor.
    Fallback a un monitor virtual si screeninfo no está disponible.
    """
    if not SCREENINFO_AVAILABLE:
        return [{"x": 0, "y": 0, "width": 1280, "height": 720, "is_primary": True, "name": "Monitor 1 (virtual)"}]

    monitors = []
    for m in get_monitors():
        monitors.append({
            "x":         m.x,
            "y":         m.y,
            "width":     m.width,
            "height":    m.height,
            "is_primary": getattr(m, "is_primary", False),
            "name":      getattr(m, "name", "Monitor"),
        })
    return monitors


def find_secondary_monitor(monitors):
    """
    Encuentra el primer monitor no primario (proyector o pantalla externa).
    Retorna None si solo hay un monitor.
    """
    primary = next((m for m in monitors if m["is_primary"]), monitors[0] if monitors else None)
    for m in monitors:
        if m != primary:
            return m
    return None


# ── Animación de transición "THROW" ──────────────────────────────────────────
class ThrowAnimation:
    """
    Anima el contenido "volando" desde la pantalla del laptop hacia el proyector.
    Dura ~0.6 segundos con easing cúbico.
    """
    DURATION = 0.6

    def __init__(self, direction="right"):
        self.active    = False
        self.start_t   = 0.0
        self.direction = direction  # "right" = a monitor 2, "left" = de vuelta
        self.progress  = 0.0

    def start(self, direction="right"):
        self.active    = True
        self.start_t   = time.time()
        self.direction = direction
        self.progress  = 0.0

    def update(self):
        if not self.active:
            return 1.0
        elapsed = time.time() - self.start_t
        t = min(1.0, elapsed / self.DURATION)
        # Easing cúbico out
        self.progress = 1.0 - (1.0 - t) ** 3
        if self.progress >= 1.0:
            self.active = False
        return self.progress

    def get_offset_x(self, canvas_w):
        """Offset X del frame durante la animación."""
        if not self.active:
            return 0
        p = self.progress
        if self.direction == "right":
            return int(-canvas_w * p)          # Se va hacia la derecha
        else:
            return int(canvas_w * (1.0 - p))   # Viene desde la izquierda


class DualMonitorManager:
    """
    Gestiona las dos ventanas de presentación:
    - ventana_control:   Vista del presentador (Monitor 1).
    - ventana_proyector: Presentación fullscreen (Monitor 2).
    """

    def __init__(self, content_w=1280, content_h=720):
        self.content_w      = content_w
        self.content_h      = content_h
        self.monitors       = get_all_monitors()
        self.secondary      = find_secondary_monitor(self.monitors)
        self.has_secondary  = self.secondary is not None

        self._lock          = threading.Lock()
        self._frame         = np.zeros((content_h, content_w, 3), dtype=np.uint8)
        self._overlay_frame = None   # Frame del presentador con overlays
        self._running       = False

        self.projected      = False   # True si el contenido está en el proyector
        self.throw_anim     = ThrowAnimation()
        self.spotlight_pos  = None    # (x_norm, y_norm) o None

        # Miniatura para la ventana de control cuando está proyectando
        self._thumbnail_size = (320, 180)

        print(f"[DualMonitor] Monitores detectados: {len(self.monitors)}")
        for i, m in enumerate(self.monitors):
            prim = "(PRIMARIO)" if m["is_primary"] else "(EXTERNO)"
            print(f"  Monitor {i+1}: {m['width']}x{m['height']} @ ({m['x']},{m['y']}) {prim}")
        if self.has_secondary:
            s = self.secondary
            print(f"  → Proyector: {s['width']}x{s['height']} @ ({s['x']},{s['y']})")
        else:
            print("  → Solo un monitor detectado. Modo ventana activado.")

    def start(self):
        """Inicializa las ventanas."""
        self._running = True

        # Ventana de control (siempre visible)
        cv2.namedWindow(WIN_TITLE_MAIN, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(WIN_TITLE_MAIN, 1280, 720)

        # Ventana del proyector
        cv2.namedWindow(WIN_TITLE_PROJECTOR, cv2.WINDOW_NORMAL)

        if self.has_secondary and SCREENINFO_AVAILABLE:
            s = self.secondary
            # Mover la ventana al monitor secundario
            cv2.moveWindow(WIN_TITLE_PROJECTOR, s["x"], s["y"])
            cv2.setWindowProperty(WIN_TITLE_PROJECTOR,
                                  cv2.WND_PROP_FULLSCREEN,
                                  cv2.WINDOW_FULLSCREEN)
        else:
            # Sin monitor secundario: abrir como ventana normal
            cv2.resizeWindow(WIN_TITLE_PROJECTOR, 960, 540)
            cv2.moveWindow(WIN_TITLE_PROJECTOR, 50, 50)

        print(f"[DualMonitor] Ventanas iniciadas. Proyectando: {self.projected}")

    def stop(self):
        """Cierra las ventanas."""
        self._running = False
        try:
            cv2.destroyWindow(WIN_TITLE_PROJECTOR)
        except Exception:
            pass

    def update_content(self, frame):
        """
        Actualiza el frame de contenido (la presentación).
        Se llama desde el loop principal en cada frame.
        """
        with self._lock:
            if frame is not None:
                self._frame = cv2.resize(frame, (self.content_w, self.content_h))

    def update_overlay(self, frame_with_overlay):
        """
        Actualiza el frame con overlays para la ventana de control del presentador.
        """
        with self._lock:
            if frame_with_overlay is not None:
                self._overlay_frame = frame_with_overlay.copy()

    def throw_to_secondary(self):
        """Inicia la animación THROW: el contenido vuela al Monitor 2."""
        if not self.projected:
            self.projected = True
            self.throw_anim.start(direction="right")
            print("[DualMonitor] ▶ THROW → Proyector")

    def bring_back(self):
        """Recupera el contenido del Monitor 2 al Monitor 1."""
        if self.projected:
            self.projected = False
            self.throw_anim.start(direction="left")
            print("[DualMonitor] ◀ BRING BACK → Laptop")

    def set_spotlight(self, x_norm, y_norm):
        """Actualiza la posición del puntero spotlight en coordenadas normalizadas (0-1)."""
        self.spotlight_pos = (x_norm, y_norm)

    def clear_spotlight(self):
        self.spotlight_pos = None

    def _render_spotlight(self, canvas):
        """Dibuja el efecto de spotlight sobre el frame de proyección."""
        if self.spotlight_pos is None:
            return canvas
        h, w = canvas.shape[:2]
        sx = int(self.spotlight_pos[0] * w)
        sy = int(self.spotlight_pos[1] * h)

        # Oscurecer el fondo sutilmente
        dark = (canvas * 0.55).astype(np.uint8)
        mask = np.zeros((h, w), dtype=np.float32)

        # Círculo de luz centrado en el puntero
        radius = int(min(w, h) * 0.12)
        cv2.circle(mask, (sx, sy), radius, 1.0, -1)

        # Suavizar el borde del círculo
        mask = cv2.GaussianBlur(mask, (radius | 1, radius | 1), radius // 3)
        mask = np.clip(mask, 0, 1)
        mask3 = np.stack([mask, mask, mask], axis=-1)

        result = (dark * (1 - mask3) + canvas * mask3).astype(np.uint8)

        # Círculo visible como puntero
        cv2.circle(result, (sx, sy), 12, (255, 80, 80), 3, cv2.LINE_AA)
        cv2.circle(result, (sx, sy), 4,  (255, 200, 200), -1)
        return result

    def _render_projector_frame(self):
        """Construye el frame para la ventana del proyector."""
        with self._lock:
            base = self._frame.copy()

        # Escalar al tamaño del monitor secundario si existe
        if self.has_secondary:
            pw = self.secondary["width"]
            ph = self.secondary["height"]
        else:
            pw, ph = self.content_w, self.content_h

        canvas = cv2.resize(base, (pw, ph))

        # Aplicar animación THROW (offset horizontal)
        anim_progress = self.throw_anim.update()
        if self.throw_anim.active:
            offset_x = self.throw_anim.get_offset_x(pw)
            if offset_x != 0:
                M = np.float32([[1, 0, offset_x], [0, 1, 0]])
                canvas = cv2.warpAffine(canvas, M, (pw, ph), borderValue=(8, 8, 16))

        # Spotlight
        canvas = self._render_spotlight(canvas)

        return canvas

    def _render_control_frame(self):
        """Construye el frame para la ventana del presentador (Monitor 1)."""
        with self._lock:
            overlay = self._overlay_frame.copy() if self._overlay_frame is not None else self._frame.copy()

        canvas = cv2.resize(overlay, (1280, 720))

        # Si estamos proyectando, añadir badge y miniatura en la esquina
        if self.projected:
            # Badge de estado "PROYECTANDO"
            cv2.rectangle(canvas, (0, 0), (340, 36), (0, 140, 40), -1)
            cv2.putText(canvas, "▶ PROYECTANDO EN MONITOR 2",
                        (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.60,
                        (255, 255, 255), 2, cv2.LINE_AA)

            # Miniatura del contenido en la esquina inferior derecha
            with self._lock:
                thumb_src = self._frame.copy()
            tw, th = self._thumbnail_size
            thumb = cv2.resize(thumb_src, (tw, th))
            # Borde naranja
            cv2.rectangle(thumb, (0, 0), (tw-1, th-1), (0, 200, 80), 3)
            # Insertar en el canvas
            y1, y2 = 720 - th - 10, 720 - 10
            x1, x2 = 1280 - tw - 10, 1280 - 10
            canvas[y1:y2, x1:x2] = thumb

            # Hint de recuperación
            cv2.putText(canvas, "L_GRAB + SWIPE_L para recuperar",
                        (1280 - tw - 10, 720 - th - 15),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.32, (100, 220, 100), 1, cv2.LINE_AA)
        else:
            # Badge de estado "CONTROL"
            cv2.rectangle(canvas, (0, 0), (280, 36), (10, 10, 80), -1)
            cv2.putText(canvas, "🖥  MODO CONTROL",
                        (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.60,
                        (160, 160, 255), 1, cv2.LINE_AA)

        return canvas

    def render(self):
        """
        Renderiza ambas ventanas.
        Debe llamarse una vez por frame desde el loop principal.
        Retorna True si el sistema sigue activo, False si se debe cerrar.
        """
        if not self._running:
            return False

        projector_frame = self._render_projector_frame()
        control_frame   = self._render_control_frame()

        cv2.imshow(WIN_TITLE_PROJECTOR, projector_frame)
        cv2.imshow(WIN_TITLE_MAIN,      control_frame)

        return True

    def process_key(self, key):
        """
        Procesa teclas de la ventana de control.
        Retorna False si se debe cerrar el sistema.
        """
        if key in (ord("q"), ord("Q")):
            return False
        elif key == ord("t"):
            # T = toggle throw manualmente (para pruebas sin gestos)
            if self.projected:
                self.bring_back()
            else:
                self.throw_to_secondary()
        elif key == ord("s"):
            # S = toggle spotlight (posición central)
            if self.spotlight_pos:
                self.clear_spotlight()
            else:
                self.set_spotlight(0.5, 0.5)
        return True

    @property
    def monitor_summary(self):
        n = len(self.monitors)
        if n == 1:
            return "1 monitor (sin proyector)"
        return f"{n} monitores — Proyector: {self.secondary['width']}x{self.secondary['height']}"


# ── Demo standalone ───────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("\n[DualMonitor] Demo de prueba")
    print("  T = Throw/Bring back  |  S = Toggle Spotlight  |  Q = Salir\n")

    dm = DualMonitorManager()
    dm.start()

    # Frame de prueba animado
    t0 = time.time()
    while True:
        t = time.time() - t0
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        # Fondo degradado animado
        for y in range(720):
            hue = int((t * 20 + y * 0.3)) % 180
            col = cv2.cvtColor(np.uint8([[[hue, 200, 180]]]), cv2.COLOR_HSV2BGR)[0][0]
            frame[y, :] = col

        cv2.putText(frame, f"GestureOS — Demo Dual Monitor",
                    (340, 300), cv2.FONT_HERSHEY_SIMPLEX, 1.8, (255, 255, 255), 3, cv2.LINE_AA)
        cv2.putText(frame, f"Proyectando: {dm.projected} | Monitor: {dm.monitor_summary}",
                    (200, 380), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (200, 200, 200), 1, cv2.LINE_AA)

        dm.update_content(frame)
        dm.update_overlay(frame)

        # Spotlight sigue el tiempo (demo)
        if dm.spotlight_pos:
            sx = 0.5 + 0.3 * math.sin(t)
            sy = 0.5 + 0.2 * math.cos(t * 1.5)
            dm.set_spotlight(sx, sy)

        if not dm.render():
            break

        key = cv2.waitKey(16) & 0xFF
        if not dm.process_key(key):
            break

    dm.stop()
    cv2.destroyAllWindows()
    print("[DualMonitor] Demo finalizado.")
