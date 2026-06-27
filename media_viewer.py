"""
GestureMedia Viewer — media_viewer.py
======================================
Visor de medios interactivo bi-manual que corre en paralelo con gesture_engine.py.
Recibe datos OSC y gestiona un carril (carousel) de imágenes/videos con físicas fluidas.

Lógica de Embrague Asimétrico (Asymmetric Clutch Control):
  - Mano Izquierda (Embrague/Modo):
    - HOVER / NONE: Modo cursor. La mano derecha mueve un cursor sin interactuar.
    - GRAB (Fist): Modo Arrastre/Pan. La mano derecha desliza el carril o panea el medio.
    - PINCH: Modo Zoom/Rotación. El alejamiento/giro entre ambas manos controla escala/rotación.
    - OPEN_PALM: Resetea transformaciones / Pausa video.
  - Mano Derecha (Operador):
    - En Modo Carril: Pinch (tap) abre el medio enfocado.
    - En Modo Enfoque: Swipes cambian de página en diapositivas. Swipe Up/Down sale al carril.
"""

import cv2
import numpy as np
import os
import time
import threading
from pythonosc.dispatcher import Dispatcher
from pythonosc import osc_server

# ── Configuración General ───────────────────────────────────────────────────
PORT = 7000
HOST = "127.0.0.1"
WINDOW_WIDTH = 1280
WINDOW_HEIGHT = 720
LERP_FACTOR = 0.15          # Suavizado de transiciones (físicas)
SCROLL_LERP = 0.12          # Suavizado del carril
PAN_SPEED_MULT = 1.2        # Sensibilidad de arrastre
TRANSITION_SPEED = 0.06     # Fundido cruzado

# ── Variables de Estado Globales (Compartidas por OSC) ──────────────────────
state_lock = threading.Lock()
shared_data = {
    "hands_count": 0,
    
    # Mano Izquierda (Embrague)
    "left_gesture": "NONE",
    "left_cx": 0.5,
    "left_cy": 0.5,
    "left_pinch": 0.0,
    
    # Mano Derecha (Operador)
    "right_gesture": "NONE",
    "right_cx": 0.5,
    "right_cy": 0.5,
    "right_pinch": 0.0,
    
    # Métricas Bi-manuales
    "bimanual_dist": 0.0,
    "bimanual_angle": 0.0,
    
    "last_packet_time": 0.0
}

# ── Handlers OSC ────────────────────────────────────────────────────────────
def handle_hands_count(address, *args):
    with state_lock:
        shared_data["hands_count"] = int(args[0])
        shared_data["last_packet_time"] = time.time()

def handle_left_state(address, *args):
    with state_lock:
        shared_data["left_gesture"] = args[0]
        shared_data["last_packet_time"] = time.time()

def handle_left_cx(address, *args):
    with state_lock:
        shared_data["left_cx"] = float(args[0])

def handle_left_cy(address, *args):
    with state_lock:
        shared_data["left_cy"] = float(args[0])

def handle_left_pinch(address, *args):
    with state_lock:
        shared_data["left_pinch"] = float(args[0])

def handle_right_state(address, *args):
    with state_lock:
        shared_data["right_gesture"] = args[0]
        shared_data["last_packet_time"] = time.time()

def handle_right_cx(address, *args):
    with state_lock:
        shared_data["right_cx"] = float(args[0])

def handle_right_cy(address, *args):
    with state_lock:
        shared_data["right_cy"] = float(args[0])

def handle_right_pinch(address, *args):
    with state_lock:
        shared_data["right_pinch"] = float(args[0])

def handle_bimanual_dist(address, *args):
    with state_lock:
        shared_data["bimanual_dist"] = float(args[0])

def handle_bimanual_angle(address, *args):
    with state_lock:
        shared_data["bimanual_angle"] = float(args[0])

# ── Iniciar Servidor OSC ─────────────────────────────────────────────────────
def start_osc_server():
    dispatcher = Dispatcher()
    dispatcher.map("/gesture/hands_count", handle_hands_count)
    dispatcher.map("/gesture/left/state", handle_left_state)
    dispatcher.map("/gesture/left/cx", handle_left_cx)
    dispatcher.map("/gesture/left/cy", handle_left_cy)
    dispatcher.map("/gesture/left/pinch", handle_left_pinch)
    dispatcher.map("/gesture/right/state", handle_right_state)
    dispatcher.map("/gesture/right/cx", handle_right_cx)
    dispatcher.map("/gesture/right/cy", handle_right_cy)
    dispatcher.map("/gesture/right/pinch", handle_right_pinch)
    dispatcher.map("/gesture/bimanual/dist", handle_bimanual_dist)
    dispatcher.map("/gesture/bimanual/angle", handle_bimanual_angle)

    server = osc_server.ThreadingOSCUDPServer((HOST, PORT), dispatcher)
    print(f"[OSC Server] Escuchando en {HOST}:{PORT}")
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    return server

# ── Cargar Biblioteca de Medios (Imágenes, Videos y Carpetas de Diapositivas) ────
def load_media_library():
    media_dir = "media"
    if not os.path.exists(media_dir):
        os.makedirs(media_dir)
        print(f"[WARN] Carpeta '{media_dir}' no existía. Creada vacía.")
        return []
    
    items = []
    # Ordenar alfabéticamente para mantener consistencia
    for name in sorted(os.listdir(media_dir)):
        full_path = os.path.join(media_dir, name)
        
        # 1. Si es Directorio: Cargar como Diapositiva (Slideshow)
        if os.path.isdir(full_path):
            valid_exts = (".png", ".jpg", ".jpeg", ".bmp")
            slide_files = sorted([
                os.path.join(full_path, f) for f in os.listdir(full_path)
                if f.lower().endswith(valid_exts)
            ])
            if slide_files:
                items.append({
                    "type": "SLIDESHOW",
                    "name": name,
                    "path": full_path,
                    "files": slide_files,
                    "current_page": 0
                })
                print(f"[Cargado] Diapositiva: {name} ({len(slide_files)} págs)")
        
        # 2. Si es Archivo: Determinar si es Imagen o Video
        elif os.path.isfile(full_path):
            ext = os.path.splitext(name)[1].lower()
            if ext in (".png", ".jpg", ".jpeg", ".bmp"):
                img = cv2.imread(full_path)
                if img is not None:
                    items.append({
                        "type": "IMAGE",
                        "name": name,
                        "path": full_path,
                        "image": img
                    })
                    print(f"[Cargado] Imagen: {name}")
            elif ext in (".mp4", ".avi", ".mov", ".mkv"):
                cap = cv2.VideoCapture(full_path)
                if cap.isOpened():
                    ret, frame = cap.read()
                    cap.release()
                    if ret and frame is not None:
                        items.append({
                            "type": "VIDEO",
                            "name": name,
                            "path": full_path,
                            "thumbnail": frame
                        })
                        print(f"[Cargado] Video: {name}")
    return items

# ── Transformación Avanzada (Zoom, Pan y Rotación) ───────────────────────────
def get_transformed_canvas(img, offset_x, offset_y, scale, rotation, opacity):
    canvas = np.zeros((WINDOW_HEIGHT, WINDOW_WIDTH, 3), dtype=np.uint8)
    h_orig, w_orig = img.shape[:2]
    
    # Centro de la imagen original
    cx = w_orig / 2.0
    cy = h_orig / 2.0
    
    # Crear matriz de transformación afín (Rotación y Escala)
    M = cv2.getRotationMatrix2D((cx, cy), rotation, scale)
    
    # Calcular traslación para centrar en canvas y aplicar el Pan
    tx = (WINDOW_WIDTH / 2.0) + offset_x - cx
    ty = (WINDOW_HEIGHT / 2.0) + offset_y - cy
    M[0, 2] += tx
    M[1, 2] += ty
    
    # Aplicar transformación afín con fondo gris oscuro
    warped = cv2.warpAffine(img, M, (WINDOW_WIDTH, WINDOW_HEIGHT), borderValue=(15, 15, 20))
    
    if opacity < 1.0:
        warped = (warped * opacity).astype(np.uint8)
    return warped

# ── Renderizar Fondo Degradado ──────────────────────────────────────────────
def draw_gradient_background():
    base = np.zeros((WINDOW_HEIGHT, WINDOW_WIDTH, 3), dtype=np.uint8)
    for y in range(WINDOW_HEIGHT):
        alpha = y / WINDOW_HEIGHT
        # Degradado azul/gris a negro
        c = [
            int((1 - alpha) * 22 + alpha * 10),
            int((1 - alpha) * 16 + alpha * 8),
            int((1 - alpha) * 16 + alpha * 8)
        ]
        base[y, :] = c
    return base

# ── Loop Principal ───────────────────────────────────────────────────────────
def main():
    media_list = load_media_library()
    if not media_list:
        print("[ERROR] No hay imágenes, videos o carpetas en 'media/'.")
        print("Ejecuta 'python generate_test_media.py' para crear archivos de prueba.")
        return

    # Iniciar OSC
    server = start_osc_server()

    # Variables de Estado de la Aplicación
    view_mode = "CAROUSEL" # "CAROUSEL" o "FOCUS"
    current_idx = 0
    prev_idx = -1
    
    # Transformaciones
    target_offset_x, target_offset_y = 0.0, 0.0
    current_offset_x, current_offset_y = 0.0, 0.0
    target_scale, current_scale = 1.0, 1.0
    target_rotation, current_rotation = 0.0, 0.0
    target_opacity, current_opacity = 1.0, 1.0
    
    # Scroll del Carril (Carousel)
    carousel_scroll_target = 0.0
    carousel_scroll_current = 0.0
    
    # Transición de Fundido Cruzado
    transition_progress = 1.0
    
    # Estado del Embrague (Mano Izquierda)
    clutch_mode = "NONE" # "NONE", "PAN", "ZOOM"
    clutch_engaged = False
    clutch_start_dist = 0.0
    clutch_start_angle = 0.0
    clutch_start_scale = 1.0
    clutch_start_rotation = 0.0
    clutch_start_cx, clutch_start_cy = 0.5, 0.5
    clutch_start_offset_x, clutch_start_offset_y = 0.0, 0.0
    
    # Video Playback
    active_cap = None
    video_playing = True
    video_last_frame = None
    
    # Evitar disparos múltiples
    last_swipe_time = 0.0
    swipe_cooldown = 0.8
    last_left_gesture = "NONE"
    last_right_gesture = "NONE"
    
    cv2.namedWindow("GestureMedia Viewer", cv2.WINDOW_NORMAL)
    cv2.resizeWindow("GestureMedia Viewer", WINDOW_WIDTH, WINDOW_HEIGHT)
    
    print("\n[INFO] Visor Bimanual iniciado.")
    print("  Mano Izquierda = Embrague de modo (FIST/GRAB = Pan, PINCH = Zoom/Giro, OPEN PALM = Reset)")
    print("  Mano Derecha = Cursor y Swipes. Q = Salir\n")

    while True:
        loop_start = time.time()
        
        # 1. Copia segura de datos OSC
        with state_lock:
            hands_count = shared_data["hands_count"]
            left_gesture = shared_data["left_gesture"]
            left_cx, left_cy = shared_data["left_cx"], shared_data["left_cy"]
            right_gesture = shared_data["right_gesture"]
            right_cx, right_cy = shared_data["right_cx"], shared_data["right_cy"]
            bimanual_dist = shared_data["bimanual_dist"]
            bimanual_angle = shared_data["bimanual_angle"]
            last_packet = shared_data["last_packet_time"]
            
        osc_active = (time.time() - last_packet) < 1.0
        
        # Backups manuales por teclado
        key = cv2.waitKey(1) & 0xFF
        if key == ord("q") or key == ord("Q"):
            break
        elif key == ord("r") or key == ord("R"): # Reset manual
            target_offset_x, target_offset_y = 0.0, 0.0
            target_scale = 1.0
            target_rotation = 0.0
            target_opacity = 1.0
            carousel_scroll_target = 0.0
        
        # 2. Lógica de Interacción Híbrida (Monomanual / Bimanual)
        if osc_active:
            left_changed = (left_gesture != last_left_gesture)
            right_changed = (right_gesture != last_right_gesture)
            now = time.time()

            # CASO A: OPERACIÓN BIMANUAL (Ambas manos presentes)
            if hands_count == 2:
                # Reset global (OPEN_PALM en mano izquierda)
                if left_gesture == "OPEN_PALM":
                    target_offset_x, target_offset_y = 0.0, 0.0
                    target_scale = 1.0
                    target_rotation = 0.0
                    target_opacity = 1.0
                    clutch_mode = "NONE"
                    if active_cap is not None and left_changed:
                        video_playing = not video_playing
                        print(f"[Video] {'Reproduciendo' if video_playing else 'Pausado'}")
                
                # Embrague Modo PAN/SCROLL (GRAB en mano izquierda)
                elif left_gesture == "GRAB":
                    if clutch_mode != "PAN" or left_changed:
                        clutch_mode = "PAN"
                        clutch_start_cx = right_cx
                        clutch_start_cy = right_cy
                        clutch_start_offset_x = carousel_scroll_target if view_mode == "CAROUSEL" else target_offset_x
                        clutch_start_offset_y = target_offset_y
                    else:
                        dcx = right_cx - clutch_start_cx
                        dcy = right_cy - clutch_start_cy
                        if view_mode == "CAROUSEL":
                            carousel_scroll_target = clutch_start_offset_x + dcx * WINDOW_WIDTH * 1.5
                        else:
                            target_offset_x = clutch_start_offset_x + dcx * WINDOW_WIDTH * PAN_SPEED_MULT
                            target_offset_y = clutch_start_offset_y + dcy * WINDOW_HEIGHT * PAN_SPEED_MULT
                
                # Embrague Modo ZOOM/ROTATE (PINCH en mano izquierda)
                elif left_gesture == "PINCH":
                    if clutch_mode != "ZOOM" or left_changed:
                        clutch_mode = "ZOOM"
                        clutch_start_dist = bimanual_dist
                        clutch_start_angle = bimanual_angle
                        clutch_start_scale = target_scale
                        clutch_start_rotation = target_rotation
                    else:
                        if clutch_start_dist > 0.01:
                            scale_ratio = bimanual_dist / clutch_start_dist
                            target_scale = max(0.2, min(4.0, clutch_start_scale * scale_ratio))
                        angle_delta = bimanual_angle - clutch_start_angle
                        target_rotation = clutch_start_rotation - angle_delta
                
                else:
                    clutch_mode = "NONE"

                # Mano derecha ejecuta clicks y swipes en bimanual
                if view_mode == "CAROUSEL":
                    if right_gesture == "PINCH" and right_changed and clutch_mode == "NONE":
                        view_mode = "FOCUS"
                        transition_progress = 0.0
                        target_offset_x, target_offset_y = 0.0, 0.0
                        target_scale = 1.0
                        target_rotation = 0.0
                        print(f"[Focus] Abriendo {media_list[current_idx]['name']}")
                elif view_mode == "FOCUS":
                    active_item = media_list[current_idx]
                    if (right_gesture in ("SWIPE_U", "SWIPE_D")) and right_changed and (now - last_swipe_time > swipe_cooldown):
                        view_mode = "CAROUSEL"
                        last_swipe_time = now
                        if active_cap is not None:
                            active_cap.release()
                            active_cap = None
                            video_last_frame = None
                        print("[Carril] Regresando al carril de medios")
                    elif active_item["type"] == "SLIDESHOW" and clutch_mode == "NONE":
                        if right_changed and (now - last_swipe_time > swipe_cooldown):
                            if right_gesture == "SWIPE_L":
                                active_item["current_page"] = (active_item["current_page"] + 1) % len(active_item["files"])
                                last_swipe_time = now
                                target_offset_x = 30.0
                                current_offset_x = -30.0
                            elif right_gesture == "SWIPE_R":
                                active_item["current_page"] = (active_item["current_page"] - 1) % len(active_item["files"])
                                last_swipe_time = now
                                target_offset_x = -30.0
                                current_offset_x = 30.0

            # CASO B: OPERACIÓN MONOMANUAL (Una sola mano visible, actúa como Mano Derecha)
            else:
                clutch_mode = "NONE"
                
                # 1. Arrastre directo (GRAB con mano derecha)
                if right_gesture == "GRAB":
                    if not clutch_engaged or right_changed:
                        clutch_engaged = True
                        clutch_start_cx = right_cx
                        clutch_start_cy = right_cy
                        clutch_start_offset_x = carousel_scroll_target if view_mode == "CAROUSEL" else target_offset_x
                        clutch_start_offset_y = target_offset_y
                    else:
                        dcx = right_cx - clutch_start_cx
                        dcy = right_cy - clutch_start_cy
                        if view_mode == "CAROUSEL":
                            carousel_scroll_target = clutch_start_offset_x + dcx * WINDOW_WIDTH * 1.5
                        else:
                            target_offset_x = clutch_start_offset_x + dcx * WINDOW_WIDTH * PAN_SPEED_MULT
                            target_offset_y = clutch_start_offset_y + dcy * WINDOW_HEIGHT * PAN_SPEED_MULT
                else:
                    clutch_engaged = False

                # 2. Zoom continuo por gestos específicos
                if view_mode == "FOCUS":
                    if right_gesture == "SPREAD":
                        target_scale = min(4.0, target_scale + 0.03)
                    elif right_gesture == "PINCH" and not right_changed:
                        # Pinch sostenido hace zoom out
                        target_scale = max(0.2, target_scale - 0.03)

                # 3. Acciones de Click y Swipes
                if view_mode == "CAROUSEL":
                    # Pinch rápido (click) abre el medio
                    if right_gesture == "PINCH" and right_changed and not clutch_engaged:
                        view_mode = "FOCUS"
                        transition_progress = 0.0
                        target_offset_x, target_offset_y = 0.0, 0.0
                        target_scale = 1.0
                        target_rotation = 0.0
                        print(f"[Focus] Abriendo {media_list[current_idx]['name']}")
                elif view_mode == "FOCUS":
                    active_item = media_list[current_idx]
                    
                    # Detectar swipe vertical para salir (cualquiera de las dos manos)
                    vertical_swipe = None
                    if right_gesture in ("SWIPE_U", "SWIPE_D") and right_changed:
                        vertical_swipe = right_gesture
                    elif left_gesture in ("SWIPE_U", "SWIPE_D") and left_changed:
                        vertical_swipe = left_gesture
                        
                    # Detectar swipe horizontal para cambiar página (cualquiera de las dos manos)
                    horizontal_swipe = None
                    if right_gesture in ("SWIPE_L", "SWIPE_R") and right_changed:
                        horizontal_swipe = right_gesture
                    elif left_gesture in ("SWIPE_L", "SWIPE_R") and left_changed:
                        horizontal_swipe = left_gesture
                    
                    if vertical_swipe and (now - last_swipe_time > swipe_cooldown):
                        view_mode = "CAROUSEL"
                        last_swipe_time = now
                        if active_cap is not None:
                            active_cap.release()
                            active_cap = None
                            video_last_frame = None
                        print("[Carril] Regresando al carril de medios")
                    
                    elif active_item["type"] == "SLIDESHOW" and not clutch_engaged:
                        if horizontal_swipe and (now - last_swipe_time > swipe_cooldown):
                            if horizontal_swipe == "SWIPE_L":
                                active_item["current_page"] = (active_item["current_page"] + 1) % len(active_item["files"])
                                last_swipe_time = now
                                target_offset_x = 30.0
                                current_offset_x = -30.0
                                print(f"[Slideshow] Siguiente página: {active_item['current_page'] + 1}")
                            elif horizontal_swipe == "SWIPE_R":
                                active_item["current_page"] = (active_item["current_page"] - 1) % len(active_item["files"])
                                last_swipe_time = now
                                target_offset_x = -30.0
                                current_offset_x = 30.0
                                print(f"[Slideshow] Página anterior: {active_item['current_page'] + 1}")
                    
                    # Reset en monomanual si hace OPEN_PALM
                    elif right_gesture == "OPEN_PALM":
                        target_offset_x, target_offset_y = 0.0, 0.0
                        target_scale = 1.0
                        target_rotation = 0.0
                        if active_cap is not None and right_changed:
                            video_playing = not video_playing
                            print(f"[Video] {'Reproduciendo' if video_playing else 'Pausado'}")

            last_left_gesture = left_gesture
            last_right_gesture = right_gesture
        
        # 4. Interpolación Suave de Físicas (Lerp)
        current_offset_x += (target_offset_x - current_offset_x) * LERP_FACTOR
        current_offset_y += (target_offset_y - current_offset_y) * LERP_FACTOR
        current_scale += (target_scale - current_scale) * LERP_FACTOR
        current_rotation += (target_rotation - current_rotation) * LERP_FACTOR
        current_opacity += (target_opacity - current_opacity) * LERP_FACTOR
        
        carousel_scroll_current += (carousel_scroll_target - carousel_scroll_current) * SCROLL_LERP
        
        # Limitar la posición del carril horizontal para no scrollear al infinito
        max_scroll = (len(media_list) - 1) * 360
        carousel_scroll_target = max(-max_scroll, min(0.0, carousel_scroll_target))
        
        # Calcular el índice enfocado en base al scroll
        current_idx = int(round(-carousel_scroll_current / 360.0))
        current_idx = max(0, min(len(media_list) - 1, current_idx))

        # 5. Renderizado del Lienzo (Canvas)
        canvas = draw_gradient_background()
        
        if view_mode == "CAROUSEL":
            # RENDER MODO CAROUSEL: Dibujar tarjetas de miniaturas en fila horizontal
            card_y = 360
            card_w, card_h = 300, 200
            
            for i, item in enumerate(media_list):
                # Centro X de la tarjeta
                card_x = int(WINDOW_WIDTH / 2 + i * 360 + carousel_scroll_current)
                
                # Descartar si está fuera de pantalla
                if card_x < -200 or card_x > WINDOW_WIDTH + 200:
                    continue
                
                # Obtener imagen base de la miniatura
                if item["type"] == "IMAGE":
                    thumb_img = item["image"]
                elif item["type"] == "VIDEO":
                    thumb_img = item["thumbnail"]
                elif item["type"] == "SLIDESHOW":
                    # Cargar primera diapositiva como miniatura
                    thumb_img = cv2.imread(item["files"][0])
                    if thumb_img is None:
                        thumb_img = np.zeros((100, 150, 3), dtype=np.uint8)
                
                # Escalar tarjeta si es la seleccionada
                is_selected = (i == current_idx)
                w = int(card_w * 1.15) if is_selected else card_w
                h = int(card_h * 1.15) if is_selected else card_h
                
                # Recortar y redimensionar imagen para el contenedor
                resized = cv2.resize(thumb_img, (w, h))
                
                # Dibujar borde brillante a la seleccionada
                border_color = (0, 220, 255) if is_selected else (60, 60, 60)
                border_thickness = 3 if is_selected else 1
                
                # Pintar la tarjeta en el canvas con clipping seguro para bordes de pantalla
                x_start = card_x - int(w/2)
                y_start = card_y - int(h/2)
                
                x1_dest = max(0, x_start)
                y1_dest = max(0, y_start)
                x2_dest = min(WINDOW_WIDTH, x_start + w)
                y2_dest = min(WINDOW_HEIGHT, y_start + h)
                
                if x2_dest > x1_dest and y2_dest > y1_dest:
                    x1_src = x1_dest - x_start
                    y1_src = y1_dest - y_start
                    x2_src = x1_src + (x2_dest - x1_dest)
                    y2_src = y1_src + (y2_dest - y1_dest)
                    canvas[y1_dest:y2_dest, x1_dest:x2_dest] = resized[y1_src:y2_src, x1_src:x2_src]
                
                cv2.rectangle(canvas, (x_start, y_start), (x_start+w, y_start+h), border_color, border_thickness)
                
                # Texto de tipo de archivo
                type_label = f"[{item['type']}]"
                type_color = (0, 255, 0) if item["type"] == "VIDEO" else (255, 200, 0)
                if item["type"] == "SLIDESHOW": type_color = (180, 100, 255)
                
                cv2.putText(canvas, type_label, (x_start + 10, y_start + 25),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, type_color, 1, cv2.LINE_AA)
                cv2.putText(canvas, item["name"][:20], (x_start + 10, y_start + h - 15),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, (240, 240, 240), 1, cv2.LINE_AA)
                
                # Íconos decorativos
                if item["type"] == "VIDEO":
                    # Dibujar triángulo de play en el centro de la miniatura
                    cv2.circle(canvas, (card_x, card_y), 25, (0, 0, 0), -1)
                    cv2.circle(canvas, (card_x, card_y), 25, (0, 255, 0), 2)
                    pts = np.array([[card_x-8, card_y-10], [card_x-8, card_y+10], [card_x+12, card_y]], np.int32)
                    cv2.fillPoly(canvas, [pts], (0, 255, 0))
                elif item["type"] == "SLIDESHOW":
                    # Dibujar indicador de número de páginas
                    pages_text = f"{len(item['files'])} pags"
                    cv2.rectangle(canvas, (x_start+w-75, y_start+10), (x_start+w-10, y_start+30), (100, 50, 150), -1)
                    cv2.putText(canvas, pages_text, (x_start+w-70, y_start+23),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.38, (255, 255, 255), 1, cv2.LINE_AA)
            
            # Instrucciones del carril
            cv2.putText(canvas, "Mano Izquierda Cerrada (Fist/GRAB) + Mover Mano Derecha = Desplazar Carril", (300, 600),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (180, 180, 180), 1, cv2.LINE_AA)
            cv2.putText(canvas, "Mano Derecha PINCH (Click) en el centro = Abrir Medio", (300, 630),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (180, 180, 180), 1, cv2.LINE_AA)
            
        elif view_mode == "FOCUS":
            # RENDER MODO ENFOQUE: Dibujar medio seleccionado a pantalla completa
            active_item = media_list[current_idx]
            
            # Cargar frame/imagen de forma dinámica
            focused_img = None
            
            if active_item["type"] == "IMAGE":
                focused_img = active_item["image"]
                
            elif active_item["type"] == "SLIDESHOW":
                # Cargar página actual
                page_path = active_item["files"][active_item["current_page"]]
                focused_img = cv2.imread(page_path)
                
            elif active_item["type"] == "VIDEO":
                # Inicializar decodificador de video si es necesario
                if active_cap is None:
                    active_cap = cv2.VideoCapture(active_item["path"])
                    video_playing = True
                
                # Leer frame
                if video_playing:
                    ret, frame = active_cap.read()
                    if not ret:
                        # Reiniciar al principio (Bucle)
                        active_cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        ret, frame = active_cap.read()
                    if ret and frame is not None:
                        video_last_frame = frame
                
                focused_img = video_last_frame if video_last_frame is not None else active_item["thumbnail"]
            
            # Renderizar con las transformaciones acumuladas (Zoom, Pan, Rotación)
            if focused_img is not None:
                # Si estamos transicionando, calculamos la mezcla
                if transition_progress < 1.0:
                    transition_progress = min(1.0, transition_progress + TRANSITION_SPEED)
                    # Fondo base mezclado
                    canvas_detail = get_transformed_canvas(focused_img, current_offset_x, current_offset_y, current_scale, current_rotation, transition_progress)
                    canvas = cv2.addWeighted(canvas, 1 - transition_progress, canvas_detail, transition_progress, 0)
                else:
                    canvas = get_transformed_canvas(focused_img, current_offset_x, current_offset_y, current_scale, current_rotation, current_opacity)
            
            # Dibujar barra de progreso e indicadores de video
            if active_item["type"] == "VIDEO" and active_cap is not None:
                total_frames = active_cap.get(cv2.CAP_PROP_FRAME_COUNT)
                curr_frame = active_cap.get(cv2.CAP_PROP_POS_FRAMES)
                if total_frames > 0:
                    prog_w = int(WINDOW_WIDTH * (curr_frame / total_frames))
                    cv2.rectangle(canvas, (0, WINDOW_HEIGHT-10), (WINDOW_WIDTH, WINDOW_HEIGHT), (30, 30, 40), -1)
                    cv2.rectangle(canvas, (0, WINDOW_HEIGHT-10), (prog_w, WINDOW_HEIGHT), (0, 255, 0), -1)
                
                # Indicador de Pause
                if not video_playing:
                    cv2.rectangle(canvas, (WINDOW_WIDTH - 120, 30), (WINDOW_WIDTH - 30, 80), (15, 15, 20), -1)
                    cv2.putText(canvas, "PAUSE", (WINDOW_WIDTH - 105, 62),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 255), 2, cv2.LINE_AA)
            
            # Indicador de diapositiva actual
            if active_item["type"] == "SLIDESHOW":
                page_info = f"Pagina {active_item['current_page'] + 1} / {len(active_item['files'])}"
                cv2.rectangle(canvas, (30, 30), (220, 75), (15, 15, 20), -1)
                cv2.putText(canvas, page_info, (45, 60),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
                cv2.putText(canvas, "Mano Derecha Swipe L/R = Cambiar Pagina", (300, 680),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (160, 160, 160), 1, cv2.LINE_AA)

        # 6. Dibujar Barra de Estado del Embrague (Clutch Panel)
        cv2.rectangle(canvas, (0, 0), (WINDOW_WIDTH, 45), (12, 12, 16), -1)
        
        # Info Embrague
        clutch_text = "EMBRAGUE (L): IDLE"
        clutch_color = (130, 130, 130)
        if clutch_mode == "PAN":
            clutch_text = "EMBRAGUE (L): SCROLL/PAN (FIST/GRAB)"
            clutch_color = (255, 120, 0)
        elif clutch_mode == "ZOOM":
            clutch_text = "EMBRAGUE (L): ZOOM/ROTATE (PINCH)"
            clutch_color = (0, 255, 0)
        elif left_gesture == "OPEN_PALM":
            clutch_text = "EMBRAGUE (L): RESET TRANSFORMS (PALM)"
            clutch_color = (0, 220, 255)
            
        cv2.putText(canvas, clutch_text, (20, 28),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.52, clutch_color, 2, cv2.LINE_AA)
        
        # Info Operador y Modo
        mode_text = f"VISTA: {view_mode} | OSC: {'CONECTADO' if osc_active else 'ESPERANDO'}"
        osc_color = (80, 255, 80) if osc_active else (60, 60, 220)
        cv2.putText(canvas, mode_text, (WINDOW_WIDTH - 350, 28),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.52, osc_color, 1, cv2.LINE_AA)

        # 7. Renderizar Puntero de Mano Derecha (Cursor) si está activa
        if osc_active and right_cx > 0.01:
            rx_px = int(right_cx * WINDOW_WIDTH)
            ry_px = int(right_cy * WINDOW_HEIGHT)
            
            # Dibujar un anillo dinámico que cambia de color según el gesto
            cursor_color = (0, 120, 255)
            if right_gesture == "PINCH":
                cursor_color = (0, 255, 0)
                cv2.circle(canvas, (rx_px, ry_px), 6, cursor_color, -1)
            elif right_gesture in ("SWIPE_L", "SWIPE_R", "SWIPE_U", "SWIPE_D"):
                cursor_color = (255, 0, 255)
                
            cv2.circle(canvas, (rx_px, ry_px), 14, cursor_color, 2)
            cv2.circle(canvas, (rx_px, ry_px), 2, cursor_color, -1)

        # Renderizar en ventana
        cv2.imshow("GestureMedia Viewer", canvas)
        
        # Mantener los 60 FPS estables
        elapsed = time.time() - loop_start
        wait_time = max(1, int((0.016 - elapsed) * 1000))
        time.sleep(wait_time / 1000.0)

    # Liberar recursos al salir
    if active_cap is not None:
        active_cap.release()
    cv2.destroyAllWindows()
    print("[INFO] Visor cerrado.")

if __name__ == "__main__":
    main()
