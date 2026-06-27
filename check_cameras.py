"""
GestureOS — check_cameras.py
==============================
Herramienta de diagnóstico avanzada para detectar y evaluar todas las
cámaras disponibles en el sistema.

Soporta:
  - Webcams USB integradas o externas
  - Cámaras virtuales (EpocCam, Camo, NDI, OBS Virtual Camera)
  - iPhone como cámara Wi-Fi (Windows 11 Enlace con el Teléfono)
  - Cualquier dispositivo reconocido por DirectShow o MSMF en Windows

Uso:
  python check_cameras.py               (diagnóstico rápido)
  python check_cameras.py --live 1      (vista en vivo del índice 1)
  python check_cameras.py --resolutions (probar resoluciones estándar)
  python check_cameras.py --recommend   (sugerir el mejor índice automático)
"""

import cv2
import sys
import time
import argparse

# Resoluciones estándar a probar en modo --resolutions
RESOLUTIONS_TO_TEST = [
    (1920, 1080, "Full HD"),
    (1280, 720,  "HD"),
    (960,  540,  "qHD"),
    (640,  480,  "VGA"),
    (640,  360,  "nHD (Wi-Fi óptimo)"),
    (320,  240,  "QVGA"),
]

# FPS mínimo aceptable para tracking de gestos
MIN_FPS_ACCEPTABLE = 15.0

# Backends a probar en orden de preferencia
BACKENDS = [
    (cv2.CAP_DSHOW, "DirectShow"),
    (cv2.CAP_MSMF,  "MSMF"),
    (cv2.CAP_ANY,   "Default"),
]


def measure_fps(cap: cv2.VideoCapture, n_frames: int = 20) -> float:
    """Mide el FPS real capturando n_frames consecutivos."""
    t0 = time.time()
    captured = 0
    for _ in range(n_frames):
        ret, _ = cap.read()
        if ret:
            captured += 1
    elapsed = time.time() - t0
    return captured / max(elapsed, 0.001)


def scan_cameras(max_index: int = 12, test_fps: bool = False) -> list[dict]:
    """Escanea índices de cámara y retorna lista de cámaras encontradas."""
    cameras = []
    print(f"\n  Escaneando índices 0 – {max_index - 1}...\n")

    for i in range(max_index):
        best_result = None

        for backend_id, backend_name in BACKENDS:
            try:
                cap = cv2.VideoCapture(i, backend_id)
                if not cap.isOpened():
                    cap.release()
                    continue

                ret, frame = cap.read()
                if not ret or frame is None:
                    cap.release()
                    continue

                h, w = frame.shape[:2]

                # FPS nominal del driver
                fps_nominal = cap.get(cv2.CAP_PROP_FPS)

                # FPS real (opcional, toma ~1s)
                fps_real = measure_fps(cap, 15) if test_fps else None

                cap.release()

                best_result = {
                    "index":       i,
                    "backend":     backend_name,
                    "width":       w,
                    "height":      h,
                    "fps_nominal": fps_nominal,
                    "fps_real":    fps_real,
                }
                break   # Usar el primer backend que funcione

            except Exception:
                pass

        if best_result:
            cameras.append(best_result)
            fps_str = f"{best_result['fps_nominal']:.0f} FPS nominales"
            if best_result["fps_real"] is not None:
                fps_str += f"  |  {best_result['fps_real']:.1f} FPS reales"
            quality = _quality_label(best_result["fps_real"] or best_result["fps_nominal"])
            print(f"  ✅ [{i}] {best_result['width']}×{best_result['height']}  "
                  f"({fps_str})  [{best_result['backend']}]  {quality}")
        else:
            pass  # No mostrar índices vacíos

    return cameras


def test_resolutions(index: int):
    """Prueba qué resoluciones soporta el índice de cámara dado."""
    print(f"\n  🔍 Probando resoluciones en cámara [{index}]...\n")
    cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap = cv2.VideoCapture(index)
    if not cap.isOpened():
        print(f"  ❌ No se puede abrir la cámara [{index}]")
        return

    for w, h, label in RESOLUTIONS_TO_TEST:
        cap.set(cv2.CAP_PROP_FRAME_WIDTH,  w)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
        ret, frame = cap.read()
        if ret and frame is not None:
            ah, aw = frame.shape[:2]
            match = "✅ exacta" if (aw == w and ah == h) else f"⚠️  real: {aw}×{ah}"
            print(f"  {w:5d}×{h:<5d}  {label:<22s}  {match}")
        else:
            print(f"  {w:5d}×{h:<5d}  {label:<22s}  ❌ no soportada")

    cap.release()


def recommend_camera(cameras: list[dict]) -> dict | None:
    """Selecciona la mejor cámara para tracking de gestos."""
    if not cameras:
        return None

    # Priorizar: mayor resolución útil (máx 1280), mejor FPS, backend DirectShow
    def score(c):
        res_score  = min(c["width"], 1280) * min(c["height"], 720)
        fps_score  = min((c["fps_real"] or c["fps_nominal"]), 60) * 1000
        back_score = 500 if c["backend"] == "DirectShow" else 0
        return res_score + fps_score + back_score

    return max(cameras, key=score)


def live_preview(index: int, width: int = 1280, height: int = 720):
    """Abre una ventana de vista en vivo para verificar la cámara."""
    print(f"\n  🎥 Vista en vivo: cámara [{index}] a {width}×{height}")
    print("  Presiona Q para salir.\n")

    cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap = cv2.VideoCapture(index)
    if not cap.isOpened():
        print(f"  ❌ No se puede abrir la cámara [{index}]")
        return

    cap.set(cv2.CAP_PROP_FRAME_WIDTH,  width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)

    fps_smoother = []
    t_prev = time.time()

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        # FPS en vivo
        t_now = time.time()
        fps_smoother.append(1.0 / max(t_now - t_prev, 0.001))
        t_prev = t_now
        if len(fps_smoother) > 20:
            fps_smoother.pop(0)
        fps_avg = sum(fps_smoother) / len(fps_smoother)

        h, w = frame.shape[:2]
        cv2.putText(frame, f"Camara [{index}]  {w}x{h}  {fps_avg:.1f} FPS",
                    (10, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
        cv2.putText(frame, "Q = salir", (10, 62),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)

        cv2.imshow(f"GestureOS — Cámara [{index}]", frame)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break

    cap.release()
    cv2.destroyAllWindows()


def _quality_label(fps: float) -> str:
    if fps >= 30:
        return "🟢 Óptima"
    elif fps >= MIN_FPS_ACCEPTABLE:
        return "🟡 Aceptable"
    else:
        return "🔴 Lenta"


def main():
    parser = argparse.ArgumentParser(description="GestureOS — Diagnóstico de Cámaras")
    parser.add_argument("--live",        type=int,  metavar="IDX",
                        help="Abrir vista en vivo del índice dado")
    parser.add_argument("--width",       type=int,  default=1280)
    parser.add_argument("--height",      type=int,  default=720)
    parser.add_argument("--resolutions", type=int,  metavar="IDX", default=None,
                        help="Probar resoluciones disponibles en el índice dado")
    parser.add_argument("--fps",         action="store_true",
                        help="Medir FPS real (más lento, más preciso)")
    parser.add_argument("--recommend",   action="store_true",
                        help="Sugerir configuración óptima para gesture_engine.py")
    parser.add_argument("--max",         type=int,  default=12,
                        help="Índice máximo a escanear (default: 12)")
    args = parser.parse_args()

    print("""
╔═══════════════════════════════════════════════════╗
║  GestureOS — Diagnóstico de Cámaras               ║
║  Detecta webcams, cámaras virtuales e iPhone      ║
╚═══════════════════════════════════════════════════╝
""")

    # Vista en vivo
    if args.live is not None:
        live_preview(args.live, args.width, args.height)
        return

    # Probar resoluciones
    if args.resolutions is not None:
        test_resolutions(args.resolutions)
        return

    # Escaneo completo
    cameras = scan_cameras(max_index=args.max, test_fps=args.fps)

    if not cameras:
        print("""
  ❌ No se encontró ninguna cámara activa.

  Soluciones:
  1. Si usas iPhone: abre EpocCam Viewer, Camo Studio o activa 
     "Enlace con el teléfono" en Windows 11 (teléfono cerca y desbloqueado).
  2. Si usas webcam USB: desconecta y reconecta el cable.
  3. Cierra Zoom, Teams o cualquier app que bloquee la cámara.
  4. Reinstala drivers desde el Administrador de dispositivos.
""")
        return

    print(f"\n  📊 Total de cámaras detectadas: {len(cameras)}\n")

    # Recomendación automática
    if args.recommend or True:  # Siempre mostrar recomendación
        best = recommend_camera(cameras)
        if best:
            fps_flag = ""
            if best["width"] > 960:
                fps_flag = " --skip-frames"
            print(f"  ⭐ RECOMENDADO para gesture_engine.py:")
            print(f"     python gesture_engine.py "
                  f"--camera {best['index']} "
                  f"--width {min(best['width'], 1280)} "
                  f"--height {min(best['height'], 720)}"
                  f"{fps_flag}")
            print(f"\n  💡 Si la cámara es Wi-Fi (iPhone), usar 640×360 para menor latencia:")
            print(f"     python gesture_engine.py "
                  f"--camera {best['index']} --width 640 --height 360\n")


if __name__ == "__main__":
    main()
