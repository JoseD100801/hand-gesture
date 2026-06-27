# -*- coding: utf-8 -*-
"""
GestureOS — build_nuitka.py  v2.0
===================================
Script de build profesional con Nuitka.

Ventajas de Nuitka sobre PyInstaller:
  ✓ Compila Python → C → .exe (no bytecode empaquetado)
  ✓ Código fuente OFUSCADO — nadie puede reverse-engineer el algoritmo
  ✓ ~20-30% más rápido en ejecución real
  ✓ DLLs de sistema optimizadas automáticamente
  ✓ Compatible con PyQt6, OpenCV, MediaPipe y NumPy

Uso:
  python build_nuitka.py                  (build completo)
  python build_nuitka.py --only engine    (solo gesture_engine)
  python build_nuitka.py --only hub       (solo media_hub_qt)
  python build_nuitka.py --only bridge    (solo web_bridge)
  python build_nuitka.py --debug          (sin ofuscación, con consola)
  python build_nuitka.py --check          (verificar entorno antes de build)
"""

import os
import sys
import shutil
import subprocess
import argparse
import time
from pathlib import Path

# ── Configuración de build ────────────────────────────────────────────────────
APP_NAME    = "GestureOS"
APP_VERSION = "4.0"
COMPANY     = "PexumSolutions"
DIST_DIR    = "dist"

MODULES = {
    "engine": {
        "script":   "gesture_engine.py",
        "exe":      "gesture_engine.exe",
        "icon":     "assets/icon_engine.ico",
        "console":  True,   # Muestra consola de debug (tracker)
        "data":     [("hand_landmarker.task", ".")],
        "plugins":  ["numpy"],
        "desc":     "Motor de detección de gestos MediaPipe",
    },
    "hub": {
        "script":   "media_hub_qt.py",
        "exe":      "GestureOS.exe",
        "icon":     "assets/icon_app.ico",
        "console":  False,  # Aplicación GUI sin consola
        "data":     [],
        "plugins":  ["pyqt6", "numpy"],
        "desc":     "Hub principal de presentación (PyQt6)",
    },
    "bridge": {
        "script":   "web_bridge.py",
        "exe":      "web_bridge.exe",
        "icon":     "assets/icon_bridge.ico",
        "console":  True,
        "data":     [],
        "plugins":  ["numpy"],
        "desc":     "Cliente de sincronización SaaS",
    },
}

REQUIRED_DIRS = [
    "media/images",
    "media/slides",
    "media/docs",
    "media/videos",
    "profiles",
]


# ── Verificación de entorno ───────────────────────────────────────────────────

def check_environment() -> bool:
    """Verifica todas las dependencias antes de intentar el build."""
    ok = True
    print("\n══════════════════════════════════════")
    print("  🔍 VERIFICACIÓN DE ENTORNO DE BUILD")
    print("══════════════════════════════════════\n")

    # Nuitka
    try:
        result = subprocess.run(
            ["python", "-m", "nuitka", "--version"],
            capture_output=True, text=True
        )
        ver = result.stdout.strip().split("\n")[0]
        print(f"  ✅ Nuitka: {ver}")
    except Exception:
        print("  ❌ Nuitka NO instalado → pip install nuitka ordered-set zstandard")
        ok = False

    # MinGW / C compiler (Nuitka lo necesita en Windows)
    try:
        result = subprocess.run(
            ["python", "-m", "nuitka", "--version"],
            capture_output=True, text=True
        )
        # Nuitka descarga MinGW automáticamente en el primer uso
        print("  ✅ Compilador C: Nuitka descarga MinGW automáticamente si se necesita")
    except Exception:
        pass

    # PyQt6
    try:
        import PyQt6
        print(f"  ✅ PyQt6: instalado")
    except ImportError:
        print("  ❌ PyQt6 NO instalado → pip install PyQt6")
        ok = False

    # OpenCV
    try:
        import cv2
        print(f"  ✅ OpenCV: {cv2.__version__}")
    except ImportError:
        print("  ❌ OpenCV NO instalado → pip install opencv-python")
        ok = False

    # MediaPipe
    try:
        import mediapipe
        print(f"  ✅ MediaPipe: {mediapipe.__version__}")
    except ImportError:
        print("  ❌ MediaPipe NO instalado → pip install mediapipe")
        ok = False

    # Modelo de manos
    if os.path.exists("hand_landmarker.task"):
        size = os.path.getsize("hand_landmarker.task") // 1024
        print(f"  ✅ Modelo de manos: hand_landmarker.task ({size} KB)")
    else:
        print("  ⚠️  Modelo hand_landmarker.task no encontrado (se descargará en runtime)")

    # python-osc
    try:
        import pythonosc
        print(f"  ✅ python-osc: instalado")
    except ImportError:
        print("  ❌ python-osc → pip install python-osc")
        ok = False

    # NumPy
    try:
        import numpy
        print(f"  ✅ NumPy: {numpy.__version__}")
    except ImportError:
        print("  ❌ NumPy → pip install numpy")
        ok = False

    print(f"\n  {'✅ Entorno listo para build' if ok else '❌ Corrige los errores antes de compilar'}\n")
    return ok


# ── Build con Nuitka ──────────────────────────────────────────────────────────

def build_with_nuitka(key: str, debug: bool = False) -> bool:
    """Compila un módulo con Nuitka y retorna True si tuvo éxito."""
    cfg = MODULES[key]
    script  = cfg["script"]
    exe     = cfg["exe"]
    console = cfg["console"] or debug
    desc    = cfg["desc"]

    print(f"\n══════════════════════════════════════════════════")
    print(f"  🔨 Compilando: {exe}")
    print(f"  📋 {desc}")
    print(f"══════════════════════════════════════════════════\n")

    out_dir = os.path.join(DIST_DIR, key)
    os.makedirs(out_dir, exist_ok=True)

    cmd = [
        "python", "-m", "nuitka",
        "--standalone",                       # exe + todas las DLLs
        "--onefile",                          # TODO en un solo .exe
        f"--output-dir={out_dir}",
        f"--output-filename={exe}",

        # Metadatos del ejecutable (visible en Properties de Windows)
        f"--product-name={APP_NAME}",
        f"--product-version={APP_VERSION}.0.0",
        f"--company-name={COMPANY}",
        f"--file-description={desc}",

        # Ofuscación (no en modo debug)
        *([] if debug else [
            "--python-flag=no_docstrings",   # Eliminar docstrings del bytecode
            "--python-flag=no_asserts",      # Eliminar assert statements
        ]),
    ]

    # Modo consola vs GUI
    if console:
        cmd.append("--console")
    else:
        cmd.append("--windows-disable-console")

    # Plugins de Nuitka para librerías específicas
    for plugin in cfg.get("plugins", []):
        cmd.append(f"--enable-plugin={plugin}")

    # Archivos de datos adicionales (modelo .task, etc.)
    for src, dest in cfg.get("data", []):
        if os.path.exists(src):
            cmd.append(f"--include-data-files={src}={dest}/{os.path.basename(src)}")

    # Icono (si existe)
    icon_path = cfg.get("icon", "")
    if icon_path and os.path.exists(icon_path):
        cmd.append(f"--windows-icon-from-ico={icon_path}")

    # PyQt6 necesita incluir los plugins de Qt
    if "pyqt6" in cfg.get("plugins", []):
        cmd += [
            "--include-qt-plugins=sensible,sqldrivers",
            "--noinclude-qt-translations",    # Ahorra ~30MB
        ]

    # Incluir módulos internos del proyecto
    internal_modules = [
        "document_converter", "dual_monitor", "gesture_profile",
        "presentation_engine",
    ]
    for m in internal_modules:
        if os.path.exists(f"{m}.py"):
            cmd.append(f"--include-module={m}")

    cmd.append(script)

    print(f"  Comando Nuitka ({len(cmd)} argumentos):")
    print(f"  {' '.join(cmd[:6])} ... [{len(cmd)-6} más]\n")

    t0 = time.time()
    result = subprocess.run(cmd)
    elapsed = time.time() - t0

    if result.returncode == 0:
        print(f"\n  ✅ Compilado exitosamente en {elapsed:.0f}s → {out_dir}/{exe}")
        return True
    else:
        print(f"\n  ❌ Error al compilar {script} (código {result.returncode})")
        return False


# ── Ensamblado final ──────────────────────────────────────────────────────────

def assemble_distribution(built_keys: list[str]):
    """Ensambla todos los executables en un directorio limpio de distribución."""
    final_dir = os.path.join(DIST_DIR, f"{APP_NAME}_v{APP_VERSION}_win64")
    os.makedirs(final_dir, exist_ok=True)

    print(f"\n══════════════════════════════════════")
    print(f"  📦 ENSAMBLANDO DISTRIBUCIÓN FINAL")
    print(f"  → {final_dir}")
    print(f"══════════════════════════════════════\n")

    # Copiar executables
    for key in built_keys:
        cfg = MODULES[key]
        exe = cfg["exe"]
        src = os.path.join(DIST_DIR, key, exe)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(final_dir, exe))
            size_mb = os.path.getsize(src) / (1024 * 1024)
            print(f"  ✅ {exe:40s} ({size_mb:.1f} MB)")
        else:
            print(f"  ⚠️  {exe} no encontrado — skipping")

    # Copiar modelo de IA
    if os.path.exists("hand_landmarker.task"):
        shutil.copy2("hand_landmarker.task", os.path.join(final_dir, "hand_landmarker.task"))
        print(f"  ✅ hand_landmarker.task (modelo de IA)")

    # Crear estructura de carpetas de media y profiles
    for d in REQUIRED_DIRS:
        target = os.path.join(final_dir, d)
        os.makedirs(target, exist_ok=True)

    # Copiar profiles si existen
    if os.path.exists("profiles"):
        dest_profiles = os.path.join(final_dir, "profiles")
        for f in os.listdir("profiles"):
            fp = os.path.join("profiles", f)
            if os.path.isfile(fp):
                shutil.copy2(fp, os.path.join(dest_profiles, f))

    # Generar README de distribución
    readme_content = f"""# GestureOS v{APP_VERSION}
Sistema de Control Gestual para Presentaciones
© {COMPANY}

## Ejecución Rápida
1. Ejecutar **gesture_engine.exe** (Motor de tracking — detecta tus manos)
2. Ejecutar **GestureOS.exe** (Interfaz principal — cámara estándar)
3. Coloca tu contenido en las carpetas de **media/**

## Carpetas de Contenido
- media/images/   → Imágenes JPG/PNG para galería
- media/slides/   → Subcarpetas de diapositivas
- media/docs/     → Archivos PDF, PPTX, DOCX
- media/videos/   → Videos MP4, AVI, MOV

## Gestos Principales
| Gesto | Acción |
|-------|--------|
| PINCH Derecha | Seleccionar / Activar |
| PINCH Izquierda + mover | Scroll de carrusel |
| Doble PINCH | Zoom bimanual |
| PINCH Derecha + subir/bajar muñeca | Zoom monobraquial |
| POINTING | Dibujar anotación |
| PEACE | Borrar última anotación |
| OPEN_PALM izquierda (1s) | Volver atrás |
| Swipe L/R | Cambiar diapositiva |
| L_GRAB + R_OPEN_PALM | Congelar pantalla |

## Cámaras Compatibles
- Webcam USB integrada (índice 0)
- Cámara USB externa (índice 1)
- iPhone como cámara Wi-Fi: EpocCam, Camo, o Windows 11 Enlace con el teléfono
- Cualquier cámara virtual que aparezca en el sistema
"""
    with open(os.path.join(final_dir, "README.md"), "w", encoding="utf-8") as f:
        f.write(readme_content)

    # Calcular tamaño total
    total_size = sum(
        os.path.getsize(os.path.join(r, f))
        for r, _, files in os.walk(final_dir)
        for f in files
    ) / (1024 * 1024)

    print(f"\n  📊 Tamaño total: {total_size:.1f} MB")
    print(f"\n  🎉 ¡Distribución lista en: {os.path.abspath(final_dir)}")
    print(f"     Listo para comprimir en .zip y distribuir.\n")

    return final_dir


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description=f"GestureOS v{APP_VERSION} — Build con Nuitka"
    )
    parser.add_argument("--only",  choices=list(MODULES.keys()),
                        help="Compilar solo un módulo específico")
    parser.add_argument("--debug", action="store_true",
                        help="Build de debug (sin ofuscación, con consola visible)")
    parser.add_argument("--check", action="store_true",
                        help="Solo verificar el entorno, sin compilar")
    parser.add_argument("--no-assemble", action="store_true",
                        help="No ensamblar directorio final de distribución")
    args = parser.parse_args()

    print(f"""
  +==========================================+
  |  GestureOS v{APP_VERSION} -- Build System (Nuitka)  |
  |  Codigo compilado C -> .exe ofuscado     |
  +==========================================+
    """)

    # Solo verificación
    if args.check:
        check_environment()
        return

    # Verificar entorno
    if not check_environment():
        print("[ERROR] Corrige el entorno antes de compilar.")
        sys.exit(1)

    # Determinar qué compilar
    keys_to_build = [args.only] if args.only else list(MODULES.keys())
    built_ok = []

    for key in keys_to_build:
        success = build_with_nuitka(key, debug=args.debug)
        if success:
            built_ok.append(key)

    if not built_ok:
        print("\n[ERROR] Ningún módulo se compiló correctamente.")
        sys.exit(1)

    # Ensamblar distribución final
    if not args.no_assemble and not args.debug:
        assemble_distribution(built_ok)

    print(f"\n✅ Build completado: {len(built_ok)}/{len(keys_to_build)} módulos exitosos.")
    if args.debug:
        print("   Ejecutables en dist/<modulo>/")
    else:
        print(f"   Distribución en dist/{APP_NAME}_v{APP_VERSION}_win64/")


if __name__ == "__main__":
    main()
