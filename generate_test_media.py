import cv2
import numpy as np
import os

def create_gradient_background(w, h, color1, color2):
    # Genera un gradiente lineal de color1 a color2 de arriba a abajo
    base = np.zeros((h, w, 3), dtype=np.uint8)
    for y in range(h):
        alpha = y / h
        color = [
            int((1 - alpha) * color1[i] + alpha * color2[i])
            for i in range(3)
        ]
        base[y, :] = color
    return base

def draw_grid(img, step=40, color=(40, 40, 50)):
    # Dibuja una cuadrícula sutil de fondo
    h, w = img.shape[:2]
    for x in range(0, w, step):
        cv2.line(img, (x, 0), (x, h), color, 1)
    for y in range(0, h, step):
        cv2.line(img, (0, y), (w, y), color, 1)

def main():
    media_dir = "media"
    if not os.path.exists(media_dir):
        os.makedirs(media_dir)
        print(f"[INFO] Creado directorio: {media_dir}")

    width, height = 1280, 720

    # Slide 1: Bienvenido / Intro
    bg1 = create_gradient_background(width, height, (40, 20, 20), (20, 10, 10))  # Café oscuro a negro
    draw_grid(bg1)
    # Dibujar elementos decorativos
    cv2.circle(bg1, (1000, 360), 200, (80, 50, 220), -1)
    cv2.circle(bg1, (1000, 360), 220, (120, 80, 255), 2, cv2.LINE_AA)
    # Texto
    cv2.putText(bg1, "BIENVENIDO AL FUTURO", (80, 240), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (150, 150, 150), 2, cv2.LINE_AA)
    cv2.putText(bg1, "GestureMedia Controller", (80, 340), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (255, 255, 255), 4, cv2.LINE_AA)
    cv2.putText(bg1, "Controla tus presentaciones con gestos simples", (80, 410), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (200, 200, 200), 1, cv2.LINE_AA)
    cv2.putText(bg1, "[Desliza hacia la izquierda (Swipe Left) para avanzar]", (80, 600), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (120, 120, 120), 1, cv2.LINE_AA)
    cv2.imwrite(os.path.join(media_dir, "slide_01.jpg"), bg1)

    # Slide 2: Características / Tech
    bg2 = create_gradient_background(width, height, (20, 40, 20), (10, 20, 10))  # Verde oscuro a negro
    draw_grid(bg2)
    # Decorativo
    cv2.rectangle(bg2, (850, 160), (1150, 560), (40, 180, 80), 2, cv2.LINE_AA)
    cv2.circle(bg2, (1000, 360), 100, (60, 120, 60), -1)
    # Texto
    cv2.putText(bg2, "FASE 1: MOTOR PYTHON", (80, 200), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (150, 150, 150), 2, cv2.LINE_AA)
    cv2.putText(bg2, "Gestos Soportados:", (80, 280), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (255, 255, 255), 3, cv2.LINE_AA)
    gestures = [
        "- Grab + Mover = Arrastrar (Pan)",
        "- Pinch / Spread = Zoom continuo",
        "- Swipe Left / Right = Cambiar Slide",
        "- Open Palm = Resetear posicion/zoom",
        "- Swipe Up / Down = Ocultar / Mostrar"
    ]
    for i, g in enumerate(gestures):
        cv2.putText(bg2, g, (100, 350 + i*50), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (220, 255, 220), 2, cv2.LINE_AA)
    cv2.imwrite(os.path.join(media_dir, "slide_02.jpg"), bg2)

    # Slide 3: Fin / Dudas
    bg3 = create_gradient_background(width, height, (20, 20, 40), (10, 10, 20))  # Azul oscuro a negro
    draw_grid(bg3)
    # Decorativo
    for r in range(50, 250, 50):
        cv2.circle(bg3, (1000, 360), r, (180, 80, 80), 1, cv2.LINE_AA)
    # Texto
    cv2.putText(bg3, "INTEGRACION COMPLETA", (80, 240), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (150, 150, 150), 2, cv2.LINE_AA)
    cv2.putText(bg3, "¡Listo para Probar!", (80, 340), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (255, 255, 255), 4, cv2.LINE_AA)
    cv2.putText(bg3, "Abre gesture_engine.py y este visor en paralelo.", (80, 420), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (200, 200, 200), 1, cv2.LINE_AA)
    cv2.putText(bg3, "[Desliza hacia la derecha (Swipe Right) para regresar]", (80, 600), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (120, 120, 120), 1, cv2.LINE_AA)
    cv2.imwrite(os.path.join(media_dir, "slide_03.jpg"), bg3)

    print("[SUCCESS] Se han generado 3 slides de prueba de alta resolución en la carpeta 'media/'")

if __name__ == "__main__":
    main()
