"""
GestureOS — gesture_profile.py  v1.0
======================================
Sistema de perfiles de usuario con calibración personal de gestos.
Permite remapear gestos a acciones y ajustar umbrales por usuario.

Uso:
  from gesture_profile import GestureProfile
  profile = GestureProfile()
  profile.load()                          # Cargar perfil guardado
  action = profile.resolve("PINCH")      # "NEXT_SLIDE" (o lo que el user mapeo)
  profile.save()
"""

import json
import os
import time
import collections
from pathlib import Path

# ── Directorio de perfiles ────────────────────────────────────────────────────
PROFILES_DIR = os.path.join(os.path.dirname(__file__), "profiles")

# ── Mapa de acciones disponibles (lo que el sistema puede hacer) ──────────────
AVAILABLE_ACTIONS = {
    # Navegación de slides
    "NEXT_SLIDE":       "Siguiente diapositiva",
    "PREV_SLIDE":       "Diapositiva anterior",
    "FIRST_SLIDE":      "Ir a la primera diapositiva",
    "LAST_SLIDE":       "Ir a la última diapositiva",

    # Multimedia
    "VIDEO_PLAY_PAUSE": "Reproducir / Pausar video",
    "VIDEO_SEEK_FWD":   "Avanzar video 10 segundos",
    "VIDEO_SEEK_BWK":   "Retroceder video 10 segundos",
    "VOLUME_UP":        "Subir volumen",
    "VOLUME_DOWN":      "Bajar volumen",

    # Vista
    "ZOOM_IN":          "Zoom In",
    "ZOOM_OUT":         "Zoom Out",
    "RESET_VIEW":       "Reset zoom/pan/rotación",
    "SPOTLIGHT_ON":     "Activar modo spotlight/puntero",
    "FULLSCREEN":       "Pantalla completa",

    # Navegación de galería
    "OPEN_GALLERY":     "Abrir galería de imágenes",
    "OPEN_SLIDES":      "Abrir diapositivas",
    "OPEN_VIDEOS":      "Abrir videos",
    "GO_BACK":          "Volver a la pantalla anterior",
    "GO_HOME":          "Ir al menú principal",

    # Monitor dual
    "THROW_TO_MONITOR": "Enviar al monitor secundario",
    "BRING_BACK":       "Recuperar del monitor secundario",

    # Congelar
    "FREEZE_FRAME":     "Congelar/Pausar la presentación",

    # Sistema
    "NONE":             "(Sin acción asignada)",
}

# ── Mapa de gestos compuestos predeterminados (Clutch Anchor) ─────────────────
DEFAULT_COMPOSITE_MAP = {
    # L=OPEN_PALM (ancla) + R=SWIPE → navegación de slides (más segura)
    "L_OPEN_PALM_R_SWIPE_R": "NEXT_SLIDE",
    "L_OPEN_PALM_R_SWIPE_L": "PREV_SLIDE",
    "L_OPEN_PALM_R_SWIPE_U": "GO_BACK",
    "L_OPEN_PALM_R_SWIPE_D": "GO_HOME",

    # L=GRAB (ancla) + R → zoom/pan
    "L_GRAB_R_SPREAD":        "ZOOM_IN",
    "L_GRAB_R_PINCH":         "ZOOM_OUT",
    "L_GRAB_R_OPEN_PALM":     "RESET_VIEW",

    # Solo mano derecha
    "L_NONE_R_POINTING":      "SPOTLIGHT_ON",
    "L_HOVER_R_POINTING":     "SPOTLIGHT_ON",
    "L_NONE_R_PEACE":         "OPEN_GALLERY",
    "L_HOVER_R_PEACE":        "OPEN_GALLERY",
    "L_NONE_R_THUMBS_UP":     "VOLUME_UP",
    "L_NONE_R_THUMBS_DOWN":   "VOLUME_DOWN",
    "L_HOVER_R_THUMBS_UP":    "VOLUME_UP",
    "L_HOVER_R_THUMBS_DOWN":  "VOLUME_DOWN",

    # Bimanual pinch → zoom proporcional a distancia entre manos
    "L_PINCH_R_PINCH":        "ZOOM_IN",   # el motor lo interpreta como zoom continuo

    # Video
    "L_NONE_R_PINCH":         "VIDEO_PLAY_PAUSE",
    "L_HOVER_R_PINCH":        "VIDEO_PLAY_PAUSE",

    # Lanzar al monitor 2
    "L_GRAB_R_SWIPE_R":       "THROW_TO_MONITOR",
    "L_GRAB_R_SWIPE_L":       "BRING_BACK",

    # Congelar presentación
    "L_GRAB_R_OPEN_PALM":     "FREEZE_FRAME",
}

# ── Umbrales predeterminados (ajustables por calibración personal) ────────────
DEFAULT_THRESHOLDS = {
    "pinch_close_rel":   0.30,   # Cuán juntos deben estar pulgar e índice para PINCH
    "pinch_open_rel":    0.80,   # Cuán separados para SPREAD
    "grab_finger_thresh": 0.28,  # Qué tan cerrado el puño para GRAB
    "open_palm_thresh":  0.88,   # Cuántos dedos extendidos para OPEN_PALM
    "swipe_threshold":   0.12,   # Distancia mínima de movimiento para SWIPE
    "swipe_window_sec":  0.50,   # Ventana de tiempo para SWIPE
    "dwell_time":        1.5,    # Segundos de hover para selección automática
    "debounce_frames":   4,      # Frames de confirmación para activar un gesto
}


class GestureProfile:
    """
    Perfil de usuario con mapeado de gestos y umbrales calibrados.
    Se guarda como JSON en la carpeta 'profiles/'.
    """

    def __init__(self, name="default"):
        self.name        = name
        self.created_at  = time.time()
        self.updated_at  = time.time()

        # Mapeo de gestos compuestos → acciones
        self.composite_map = dict(DEFAULT_COMPOSITE_MAP)

        # Umbrales de detección ajustados por calibración
        self.thresholds = dict(DEFAULT_THRESHOLDS)

        # Datos de calibración personal (samples de landmarks)
        self.calibration = {}  # {"PINCH": [rel_pinch_samples...], ...}

        os.makedirs(PROFILES_DIR, exist_ok=True)

    # ── Persistencia ────────────────────────────────────────────────────────
    @property
    def path(self):
        safe = "".join(c for c in self.name if c.isalnum() or c in ("-", "_"))
        return os.path.join(PROFILES_DIR, f"{safe}.json")

    def save(self):
        data = {
            "name":          self.name,
            "created_at":    self.created_at,
            "updated_at":    time.time(),
            "composite_map": self.composite_map,
            "thresholds":    self.thresholds,
            "calibration":   self.calibration,
        }
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        print(f"[Profile] Guardado: {self.path}")

    def load(self):
        if not os.path.exists(self.path):
            print(f"[Profile] No existe '{self.name}', usando defaults.")
            return False
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.name          = data.get("name",          self.name)
            self.created_at    = data.get("created_at",    self.created_at)
            self.updated_at    = data.get("updated_at",    time.time())
            self.composite_map = data.get("composite_map", DEFAULT_COMPOSITE_MAP)
            self.thresholds    = data.get("thresholds",    DEFAULT_THRESHOLDS)
            self.calibration   = data.get("calibration",   {})
            print(f"[Profile] Cargado: {self.name} | {len(self.composite_map)} gestos mapeados")
            return True
        except Exception as e:
            print(f"[Profile] Error al cargar: {e}")
            return False

    @classmethod
    def list_profiles(cls):
        os.makedirs(PROFILES_DIR, exist_ok=True)
        return [
            Path(f).stem
            for f in os.listdir(PROFILES_DIR)
            if f.endswith(".json")
        ]

    # ── Resolución de gestos ─────────────────────────────────────────────────
    def resolve(self, composite_gesture):
        """
        Dado un gesto compuesto (ej: "L_OPEN_PALM_R_SWIPE_R"),
        retorna la acción mapeada (ej: "NEXT_SLIDE") o "NONE".
        """
        return self.composite_map.get(composite_gesture, "NONE")

    def resolve_simple(self, simple_gesture, hand="right"):
        """
        Wrapper para gestos simples sin ancla (compatibilidad con modo mono-mano).
        """
        if hand == "right":
            composite = f"L_NONE_R_{simple_gesture}"
        else:
            composite = f"L_{simple_gesture}_R_NONE"
        return self.resolve(composite)

    # ── Remapeo de gestos ────────────────────────────────────────────────────
    def remap(self, composite_gesture, action):
        """
        Asigna un gesto compuesto a una nueva acción.
        Retorna False si la acción no existe en AVAILABLE_ACTIONS.
        """
        if action not in AVAILABLE_ACTIONS and action != "NONE":
            print(f"[Profile] Acción desconocida: '{action}'")
            return False
        self.composite_map[composite_gesture] = action
        self.updated_at = time.time()
        return True

    def add_custom_gesture(self, gesture_name, action, description=""):
        """
        Registra un gesto personalizado (creado por el usuario en gesture_gallery).
        gesture_name: nombre único (ej: "MY_FIST_THEN_POINT")
        action: acción del diccionario AVAILABLE_ACTIONS
        """
        composite = f"CUSTOM_{gesture_name}"
        self.composite_map[composite] = action
        self.updated_at = time.time()
        print(f"[Profile] Gesto personalizado añadido: {composite} → {action}")
        return composite

    # ── Calibración ──────────────────────────────────────────────────────────
    def record_calibration_sample(self, gesture_name, gdata):
        """
        Guarda un sample de landmark data para calibración.
        Se llama 10 veces por gesto desde gesture_gallery.
        gdata: dict con rel_pinch, finger_ratio, etc.
        """
        if gesture_name not in self.calibration:
            self.calibration[gesture_name] = []

        sample = {
            "rel_pinch":    gdata.get("rel_pinch", 0),
            "finger_ratio": gdata.get("finger_ratio", 0),
            "timestamp":    time.time(),
        }
        self.calibration[gesture_name].append(sample)
        return len(self.calibration[gesture_name])

    def compute_calibrated_thresholds(self):
        """
        Analiza los samples de calibración y ajusta los umbrales
        de detección para que se adapten a la anatomía del usuario.
        """
        updated = []

        # Calibrar PINCH
        if "PINCH" in self.calibration and len(self.calibration["PINCH"]) >= 5:
            pinch_vals = [s["rel_pinch"] for s in self.calibration["PINCH"]]
            avg_pinch  = sum(pinch_vals) / len(pinch_vals)
            # El umbral de cierre es el promedio + 15% de margen
            self.thresholds["pinch_close_rel"] = round(avg_pinch * 1.15, 3)
            updated.append("pinch_close_rel -> " + str(self.thresholds["pinch_close_rel"]))

        # Calibrar OPEN_PALM
        if "OPEN_PALM" in self.calibration and len(self.calibration["OPEN_PALM"]) >= 5:
            palm_vals  = [s["finger_ratio"] for s in self.calibration["OPEN_PALM"]]
            avg_palm   = sum(palm_vals) / len(palm_vals)
            self.thresholds["open_palm_thresh"] = round(avg_palm * 0.92, 3)
            updated.append("open_palm_thresh -> " + str(self.thresholds["open_palm_thresh"]))

        # Calibrar GRAB
        if "GRAB" in self.calibration and len(self.calibration["GRAB"]) >= 5:
            grab_vals  = [s["finger_ratio"] for s in self.calibration["GRAB"]]
            avg_grab   = sum(grab_vals) / len(grab_vals)
            self.thresholds["grab_finger_thresh"] = round(avg_grab * 1.10, 3)
            updated.append("grab_finger_thresh -> " + str(self.thresholds["grab_finger_thresh"]))

        if updated:
            print("[Profile] Calibracion aplicada: " + ", ".join(updated))
            self.updated_at = time.time()
        else:
            print("[Profile] No hay suficientes samples para calibrar.")

        return updated

    def calibration_progress(self):
        """Retorna dict con progreso de calibración por gesto (0-10 samples)."""
        key_gestures = ["PINCH", "OPEN_PALM", "GRAB", "SPREAD", "SWIPE_READY"]
        return {
            g: len(self.calibration.get(g, []))
            for g in key_gestures
        }

    # ── Exportar/Importar ────────────────────────────────────────────────────
    def export_json(self):
        """Retorna el perfil como string JSON para compartir/sincronizar con la nube."""
        return json.dumps({
            "name":          self.name,
            "composite_map": self.composite_map,
            "thresholds":    self.thresholds,
        }, indent=2, ensure_ascii=False)

    @classmethod
    def from_json(cls, json_str, save_as=None):
        """Crea un perfil desde un JSON string (importado desde la nube o un compañero)."""
        data = json.loads(json_str)
        profile = cls(name=save_as or data.get("name", "imported"))
        profile.composite_map = data.get("composite_map", DEFAULT_COMPOSITE_MAP)
        profile.thresholds    = data.get("thresholds",    DEFAULT_THRESHOLDS)
        if save_as:
            profile.save()
        return profile

    def __repr__(self):
        return (f"<GestureProfile name='{self.name}' "
                f"gestos={len(self.composite_map)} "
                f"calibrado={bool(self.calibration)}>")


# ── CLI de gestión de perfiles ────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="GestureOS — Gestión de Perfiles de Gestos")
    parser.add_argument("--list",   action="store_true", help="Listar perfiles disponibles")
    parser.add_argument("--create", type=str, metavar="NOMBRE", help="Crear nuevo perfil")
    parser.add_argument("--show",   type=str, metavar="NOMBRE", help="Mostrar mapeo de un perfil")
    parser.add_argument("--export", type=str, metavar="NOMBRE", help="Exportar perfil a JSON")
    args = parser.parse_args()

    if args.list:
        profiles = GestureProfile.list_profiles()
        if profiles:
            print("\nPerfiles disponibles:")
            for p in profiles:
                print(f"  • {p}")
        else:
            print("No hay perfiles guardados. Crea uno con --create NOMBRE")

    elif args.create:
        p = GestureProfile(name=args.create)
        p.save()
        print(f"✓ Perfil '{args.create}' creado con configuración predeterminada.")

    elif args.show:
        p = GestureProfile(name=args.show)
        if p.load():
            print(f"\n=== Perfil: {p.name} ===")
            print(f"Gestos mapeados: {len(p.composite_map)}\n")
            print(f"{'GESTO COMPUESTO':<40} {'ACCIÓN':<25} {'DESCRIPCIÓN'}")
            print("-" * 90)
            for composite, action in sorted(p.composite_map.items()):
                desc = AVAILABLE_ACTIONS.get(action, "")
                print(f"{composite:<40} {action:<25} {desc}")
        else:
            print(f"Perfil '{args.show}' no encontrado.")

    elif args.export:
        p = GestureProfile(name=args.export)
        if p.load():
            print(p.export_json())
        else:
            print(f"Perfil '{args.export}' no encontrado.")

    else:
        parser.print_help()
