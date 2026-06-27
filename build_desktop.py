"""
GestureOS — build_desktop.py
=============================
Script de automatización para empaquetar los módulos Python en ejecutables (.exe) de Windows.
Empaqueta:
  - media_hub.py        -> media_hub.exe
  - gesture_engine.py    -> gesture_engine.exe
  - gesture_gallery.py   -> gesture_gallery.exe
  - web_bridge.py        -> web_bridge.exe

Requisitos:
  pip install pyinstaller
"""

import os
import sys
import shutil
import subprocess

def check_pyinstaller():
    try:
        subprocess.run(["pyinstaller", "--version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except FileNotFoundError:
        return False

def build_module(script_name, add_datas=None, icon=None, console=True):
    print(f"\n==================================================")
    print(f"📦 Empaquetando {script_name}...")
    print(f"==================================================")
    
    cmd = ["pyinstaller", "--noconfirm", "--clean"]
    
    if console:
        cmd.append("--console")
    else:
        cmd.append("--windowed")
        
    if add_datas:
        for src, dest in add_datas:
            # En Windows se usa ";" para separar origen y destino
            cmd.extend(["--add-data", f"{src};{dest}"])
            
    if icon and os.path.exists(icon):
        cmd.extend(["--icon", icon])
        
    cmd.append(script_name)
    
    print(f"Ejecutando: {' '.join(cmd)}")
    result = subprocess.run(cmd)
    
    if result.returncode == 0:
        print(f"✓ {script_name} empaquetado exitosamente en dist/")
    else:
        print(f"❌ Error al empaquetar {script_name}")
        sys.exit(1)

def main():
    if not check_pyinstaller():
        print("[ERR] PyInstaller no está instalado en este entorno.")
        print("Por favor, instálalo ejecutando: pip install pyinstaller")
        sys.exit(1)

    # 1. Empaquetar gesture_engine (requiere el modelo hand_landmarker.task)
    # Copiar hand_landmarker.task al directorio de distribución
    build_module(
        script_name="gesture_engine.py",
        add_datas=[("hand_landmarker.task", ".")],
        console=True
    )
    
    # 2. Empaquetar media_hub (UI principal en Pygame/OpenCV)
    build_module(
        script_name="media_hub.py",
        console=True
    )
    
    # 3. Empaquetar gesture_gallery (Práctica e instrucciones)
    build_module(
        script_name="gesture_gallery.py",
        console=True
    )
    
    # 4. Empaquetar web_bridge (Sincronización en la nube)
    build_module(
        script_name="web_bridge.py",
        console=True
    )

    print("\n==================================================")
    print("✨ Creando estructura de carpetas final en dist/ ...")
    print("==================================================")
    
    # Mapear los ejecutables a una carpeta común para distribución limpia
    dist_dir = os.path.join("dist", "GestureOS")
    os.makedirs(dist_dir, exist_ok=True)
    
    modules = ["gesture_engine", "media_hub", "gesture_gallery", "web_bridge"]
    
    for mod in modules:
        src_exe = os.path.join("dist", mod, f"{mod}.exe")
        dest_exe = os.path.join(dist_dir, f"{mod}.exe")
        
        # Mover ejecutables
        if os.path.exists(src_exe):
            print(f"Copiando executable: {mod}.exe -> {dist_dir}")
            shutil.copy2(src_exe, dest_exe)
            
        # Para el engine, nos aseguramos de que el archivo .task esté en su misma carpeta
        if mod == "gesture_engine":
            # PyInstaller pone el archivo data dentro de la carpeta dist/gesture_engine/
            src_task = os.path.join("dist", "gesture_engine", "hand_landmarker.task")
            dest_task = os.path.join(dist_dir, "hand_landmarker.task")
            if os.path.exists(src_task):
                print(f"Copiando modelo: hand_landmarker.task -> {dist_dir}")
                shutil.copy2(src_task, dest_task)
            elif os.path.exists("hand_landmarker.task"):
                print(f"Copiando modelo original: hand_landmarker.task -> {dist_dir}")
                shutil.copy2("hand_landmarker.task", dest_task)

    # Crear carpetas requeridas vacías en el destino
    required_dirs = [
        os.path.join(dist_dir, "media"),
        os.path.join(dist_dir, "media", "images"),
        os.path.join(dist_dir, "media", "slides"),
        os.path.join(dist_dir, "media", "docs"),
        os.path.join(dist_dir, "media", "videos"),
        os.path.join(dist_dir, "profiles")
    ]
    for rd in required_dirs:
        os.makedirs(rd, exist_ok=True)
        print(f"Creada carpeta de distribución: {rd}")

    # Copiar archivos adicionales si existen
    for f in ["README.md", "session_summary.md"]:
        if os.path.exists(f):
            shutil.copy2(f, os.path.join(dist_dir, f))
            print(f"Copiado archivo de ayuda: {f}")

    print(f"\n🎉 ¡Todo listo! La carpeta distribuible está en: {os.path.abspath(dist_dir)}")
    print("Contenido:")
    print("  - media_hub.exe       (UI Principal)")
    print("  - gesture_engine.exe   (Motor de tracking)")
    print("  - gesture_gallery.exe  (Práctica interactiva)")
    print("  - web_bridge.exe       (Sincronización en la nube)")
    print("  - hand_landmarker.task (Modelo IA)")
    print("  - media/ y profiles/   (Carpetas de datos)")

if __name__ == "__main__":
    main()
