"""
GestureOS — web_bridge.py
==========================
Cliente de sincronización de escritorio que conecta localmente con la plataforma Web SaaS (Supabase).
Descarga presentaciones y archivos multimedia directamente a las carpetas locales de 'media/'.

Uso:
  python web_bridge.py              # Sincroniza una vez y sale
  python web_bridge.py --watch      # Se queda corriendo y sincroniza cada 30 segundos
  python web_bridge.py --logout     # Cierra la sesión activa
"""

import os
import sys
import json
import time
import argparse
from pathlib import Path

# Intentar importar requests, si no, dar instrucciones claras
try:
    import requests
except ImportError:
    print("\n[ERROR] El módulo 'requests' es requerido.")
    print("Por favor, instálalo ejecutando: pip install requests\n")
    sys.exit(1)

# ── Configuracion Local ───────────────────────────────────────────────────────
CONFIG_DIR = Path("profiles")
SESSION_FILE = CONFIG_DIR / "session.json"
MEDIA_ROOT = Path("media")

MEDIA_DIRS = {
    "slideshow": MEDIA_ROOT / "slides",
    "gallery": MEDIA_ROOT / "images",
    "video": MEDIA_ROOT / "videos",
    "docs": MEDIA_ROOT / "docs"
}

# Crear carpetas si no existen
for d in MEDIA_DIRS.values():
    d.mkdir(parents=True, exist_ok=True)

# ── Parsear .env.local de Next.js para autoconfig ─────────────────────────────
def load_env_config():
    env_path = Path("web/.env.local")
    config = {
        "supabase_url": None,
        "supabase_key": None
    }
    if env_path.exists():
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" in line:
                    k, v = line.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip('"').strip("'")
                    if k == "NEXT_PUBLIC_SUPABASE_URL":
                        config["supabase_url"] = v
                    elif k == "NEXT_PUBLIC_SUPABASE_ANON_KEY":
                        config["supabase_key"] = v
    return config

# Cargar variables
ENV_CONFIG = load_env_config()
SUPABASE_URL = ENV_CONFIG["supabase_url"] or "https://YOUR_PROJECT.supabase.co"
SUPABASE_KEY = ENV_CONFIG["supabase_key"] or "YOUR_ANON_KEY"

# Colores en consola
class Col:
    PRIMARY = '\033[94m'
    SUCCESS = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    END = '\033[0m'
    BOLD = '\033[1m'

def print_info(msg):
    print(f"{Col.PRIMARY}[INFO]{Col.END} {msg}")

def print_success(msg):
    print(f"{Col.SUCCESS}[OK]{Col.END} {msg}")

def print_warn(msg):
    print(f"{Col.WARNING}[WARN]{Col.END} {msg}")

def print_error(msg):
    print(f"{Col.FAIL}[ERR]{Col.END} {msg}")

# ── Cliente Supabase REST ─────────────────────────────────────────────────────
class SupabaseClient:
    def __init__(self, url, key):
        self.url = url.rstrip('/')
        self.key = key
        self.access_token = None
        self.refresh_token = None
        self.user_id = None
        self.email = None

    def get_headers(self, authenticated=True):
        headers = {
            "apikey": self.key,
            "Content-Type": "application/json"
        }
        if authenticated and self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        return headers

    def login(self, email, password):
        """Inicia sesión usando email y password (Supabase Auth API)."""
        auth_url = f"{self.url}/auth/v1/token?grant_type=password"
        payload = {"email": email, "password": password}
        try:
            r = requests.post(auth_url, json=payload, headers=self.get_headers(authenticated=False))
            if r.status_code == 200:
                data = r.json()
                self.access_token = data.get("access_token")
                self.refresh_token = data.get("refresh_token")
                self.user_id = data.get("user", {}).get("id")
                self.email = data.get("user", {}).get("email")
                self.save_session()
                return True
            else:
                print_error(f"Fallo de login ({r.status_code}): {r.json().get('error_description', r.text)}")
                return False
        except Exception as e:
            print_error(f"Error conectando a Supabase Auth: {e}")
            return False

    def refresh_session(self):
        """Usa el refresh token para obtener un nuevo access token."""
        if not self.refresh_token:
            return False
        auth_url = f"{self.url}/auth/v1/token?grant_type=refresh_token"
        payload = {"refresh_token": self.refresh_token}
        try:
            r = requests.post(auth_url, json=payload, headers=self.get_headers(authenticated=False))
            if r.status_code == 200:
                data = r.json()
                self.access_token = data.get("access_token")
                self.refresh_token = data.get("refresh_token")
                self.user_id = data.get("user", {}).get("id")
                self.email = data.get("user", {}).get("email")
                self.save_session()
                return True
            else:
                print_warn("No se pudo refrescar sesión, requiere login de nuevo.")
                return False
        except Exception as e:
            print_error(f"Error refrescando sesión: {e}")
            return False

    def save_session(self):
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        session_data = {
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "user_id": self.user_id,
            "email": self.email
        }
        with open(SESSION_FILE, "w", encoding="utf-8") as f:
            json.dump(session_data, f, indent=2)

    def load_session(self):
        if SESSION_FILE.exists():
            try:
                with open(SESSION_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.access_token = data.get("access_token")
                    self.refresh_token = data.get("refresh_token")
                    self.user_id = data.get("user_id")
                    self.email = data.get("email")
                return True
            except Exception:
                return False
        return False

    def logout(self):
        if SESSION_FILE.exists():
            SESSION_FILE.unlink()
        self.access_token = None
        self.refresh_token = None
        self.user_id = None
        self.email = None
        print_success("Sesión cerrada correctamente.")

    # ── Consultas REST (PostgREST) ───────────────────────────────────────────
    def get_presentations(self):
        """Trae las presentaciones del usuario logueado."""
        url = f"{self.url}/rest/v1/presentations?select=*"
        try:
            r = requests.get(url, headers=self.get_headers())
            if r.status_code == 200:
                return r.json()
            elif r.status_code == 401: # Token expirado
                if self.refresh_session():
                    return self.get_presentations()
            print_error(f"Error cargando presentaciones ({r.status_code}): {r.text}")
        except Exception as e:
            print_error(f"Error de red al consultar presentaciones: {e}")
        return []

    def get_media_files(self, presentation_id):
        """Trae los archivos de una presentación en particular, ordenados."""
        url = f"{self.url}/rest/v1/media_files?presentation_id=eq.{presentation_id}&order=sort_order.asc"
        try:
            r = requests.get(url, headers=self.get_headers())
            if r.status_code == 200:
                return r.json()
            elif r.status_code == 401:
                if self.refresh_session():
                    return self.get_media_files(presentation_id)
            print_error(f"Error cargando archivos multimedia ({r.status_code}): {r.text}")
        except Exception as e:
            print_error(f"Error de red al consultar archivos: {e}")
        return []

    def download_file(self, storage_path, dest_path):
        """Descarga un objeto privado de Supabase Storage mediante la API autenticada."""
        # storage_path tiene formato: {user_id}/presentations/{id}/{filename}
        # Bucket privado: "presentations"
        url = f"{self.url}/storage/v1/object/authenticated/presentations/{storage_path}"
        try:
            # Crear carpeta contenedora
            Path(dest_path).parent.mkdir(parents=True, exist_ok=True)
            
            # Request de descarga stream
            with requests.get(url, headers=self.get_headers(), stream=True) as r:
                if r.status_code == 200:
                    with open(dest_path, "wb") as f:
                        for chunk in r.iter_content(chunk_size=8192):
                            f.write(chunk)
                    return True
                elif r.status_code == 401:
                    if self.refresh_session():
                        return self.download_file(storage_path, dest_path)
                print_error(f"Error descargando archivo {storage_path} ({r.status_code})")
        except Exception as e:
            print_error(f"Error de descarga: {e}")
        return False

# ── Lógica de sincronización ──────────────────────────────────────────────────
def sanitize_filename(name):
    # Reemplazar caracteres no permitidos en nombres de archivos
    for c in '<>:"/\\|?*':
        name = name.replace(c, "_")
    return name.strip()

def sync_cloud_to_local(client: SupabaseClient):
    print_info(f"Iniciando sincronización para: {Col.BOLD}{client.email}{Col.END}")
    
    presentations = client.get_presentations()
    if not presentations:
        print_info("No se encontraron presentaciones en la nube.")
        return

    print_info(f"Encontradas {len(presentations)} presentaciones en la nube.")
    
    # Mantener registro de lo que existe en la nube para limpiar carpetas huérfanas
    active_cloud_dirs = set()
    active_cloud_files = set()

    for pres in presentations:
        pres_id = pres["id"]
        title = sanitize_filename(pres["title"])
        pres_type = pres["type"] or "slideshow"
        
        print(f"\n📁 Procesando presentación: {Col.BOLD}{title}{Col.END} ({pres_type})")
        
        # Obtener los archivos multimedia de la nube
        files = client.get_media_files(pres_id)
        print_info(f"Contiene {len(files)} archivo(s).")

        if not files:
            continue

        # Determinar directorio destino según el tipo de presentación
        if pres_type == "slideshow":
            # Para slideshows creamos una subcarpeta dedicada
            folder_name = f"{title}_cloud_{pres_id[:8]}"
            dest_dir = MEDIA_DIRS["slideshow"] / folder_name
            dest_dir.mkdir(parents=True, exist_ok=True)
            active_cloud_dirs.add(dest_dir.resolve())
            
            # Descargar archivos ordenados
            for idx, m_file in enumerate(files):
                orig_name = m_file["name"]
                storage_path = m_file["storage_path"]
                size_bytes = m_file.get("size_bytes", 0)
                
                # Para slideshows, prefijar el orden para que os.listdir los lea bien
                ext = Path(orig_name).suffix
                filename = f"{idx+1:03d}_{Path(orig_name).stem}{ext}"
                local_path = dest_dir / filename
                active_cloud_files.add(local_path.resolve())

                # Verificar si ya existe y coincide el tamaño
                if local_path.exists() and local_path.stat().st_size == size_bytes:
                    # Coincide, omitir descarga
                    continue

                print_info(f"Descargando diapositiva: {filename} ({size_bytes / 1024:.1f} KB)...")
                if client.download_file(storage_path, local_path):
                    print_success(f"Guardado: {filename}")

        else:
            # Para gallery, video, docs van directamente a sus carpetas raíz correspondientes
            root_dir = MEDIA_DIRS.get(pres_type, MEDIA_ROOT)
            
            for m_file in files:
                orig_name = m_file["name"]
                storage_path = m_file["storage_path"]
                size_bytes = m_file.get("size_bytes", 0)
                
                # Para evitar colisiones en la raíz, prefijamos con ID corto
                filename = f"{pres_id[:8]}_{sanitize_filename(orig_name)}"
                local_path = root_dir / filename
                active_cloud_files.add(local_path.resolve())

                # Verificar si existe y tiene el mismo tamaño
                if local_path.exists() and local_path.stat().st_size == size_bytes:
                    continue

                print_info(f"Descargando archivo ({pres_type}): {filename} ({size_bytes / (1024*1024):.2f} MB)...")
                if client.download_file(storage_path, local_path):
                    print_success(f"Guardado: {filename}")

    # ── Limpieza de archivos locales que ya no existen en la nube ─────────────
    print("\n🔍 Buscando archivos locales huérfanos para limpiar...")
    
    # 1. Limpiar subcarpetas en media/slides
    for path in MEDIA_DIRS["slideshow"].iterdir():
        if path.is_dir() and "_cloud_" in path.name:
            if path.resolve() not in active_cloud_dirs:
                print_warn(f"Eliminando carpeta local huérfana: {path.name}")
                # Eliminar recursivamente
                for f in path.iterdir():
                    if f.is_file():
                        f.unlink()
                path.rmdir()
            else:
                # Si la carpeta está activa, limpiar archivos huérfanos dentro de ella
                for f in path.iterdir():
                    if f.is_file() and f.resolve() not in active_cloud_files:
                        print_warn(f"Eliminando archivo huérfano: {path.name}/{f.name}")
                        f.unlink()

    # 2. Limpiar archivos huérfanos prefijados con id en images, videos, docs
    for pres_type in ["gallery", "video", "docs"]:
        root_dir = MEDIA_DIRS[pres_type]
        for f in root_dir.iterdir():
            # Si el archivo está prefijado con un id de presentación (ej: "8d3e21a5_")
            if f.is_file() and "_" in f.name and len(f.name.split("_")[0]) == 8:
                try:
                    # Verificar si el prefijo es un hex
                    int(f.name.split("_")[0], 16)
                    is_prefixed = True
                except ValueError:
                    is_prefixed = False
                
                if is_prefixed and f.resolve() not in active_cloud_files:
                    print_warn(f"Eliminando archivo huérfano de {pres_type}: {f.name}")
                    f.unlink()

    print_success("¡Sincronización finalizada con éxito!\n")

# ── Ejecución Principal ────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="Cliente de sincronización de nube GestureOS.")
    parser.add_argument("--watch", action="store_true", help="Mantener sincronizando en bucle.")
    parser.add_argument("--interval", type=int, default=30, help="Intervalo en segundos para modo watch.")
    parser.add_argument("--logout", action="store_true", help="Cerrar la sesión de usuario.")
    args = parser.parse_args()

    client = SupabaseClient(SUPABASE_URL, SUPABASE_KEY)

    # Validar que Supabase esté configurado
    if "YOUR_PROJECT" in SUPABASE_URL or "YOUR_ANON_KEY" in SUPABASE_KEY:
        print_error("Supabase no está configurado en 'web/.env.local'.")
        print("Por favor, llena las variables NEXT_PUBLIC_SUPABASE_URL y NEXT_PUBLIC_SUPABASE_ANON_KEY.")
        sys.exit(1)

    if args.logout:
        client.logout()
        return

    # Intentar cargar sesión guardada
    session_loaded = client.load_session()
    
    if session_loaded:
        print_info(f"Sesión cargada para: {Col.BOLD}{client.email}{Col.END}")
        # Refrescar token por si expiró
        if not client.refresh_session():
            print_warn("Token expirado. Inicia sesión nuevamente.")
            session_loaded = False

    if not session_loaded:
        print(f"\n{Col.BOLD}🖐️ Bienvenido a GestureOS Cloud Sync{Col.END}")
        print("Es necesario autenticarse con tu cuenta de la plataforma web.\n")
        email = input("Email: ").strip()
        import getpass
        password = getpass.getpass("Contraseña: ").strip()
        
        if not client.login(email, password):
            print_error("Credenciales incorrectas. Abortando.")
            sys.exit(1)
        print_success("Inicio de sesión exitoso.")

    # Sincronizar
    if args.watch:
        print_info(f"Corriendo en modo WATCH. Sincronizando cada {args.interval}s. Presiona Ctrl+C para salir.")
        try:
            while True:
                sync_cloud_to_local(client)
                time.sleep(args.interval)
        except KeyboardInterrupt:
            print_info("Saliendo del modo WATCH...")
    else:
        sync_cloud_to_local(client)

if __name__ == "__main__":
    main()
