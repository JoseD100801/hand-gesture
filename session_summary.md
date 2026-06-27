# GestureOS — Resumen de Sesión (Sprints 1, 2 y 3)

Este documento guarda el contexto técnico exacto del proyecto **GestureOS** para ser utilizado por el desarrollador de IA en el inicio de la siguiente sesión.

---

## 🎯 Objetivo General del Proyecto
Desarrollar un sistema de presentación y navegación gestual bimanual comercial (**SaaS**).
* **Portal Web SaaS (Futuro):** Next.js + Supabase + Stripe (Cobros y carga de presentaciones).
* **Cliente de Escritorio (Actual):** Aplicación interactiva basada en Python + MediaPipe que se empaquetará en **Electron** para distribución comercial.

---

## 💻 Estado de los Archivos del Proyecto

El código está alojado en `c:\Users\Jose Colmenarez\Downloads\Kinect project\`

### ⭐ NUEVO: [media_hub_qt.py](file:///c:/Users/Jose%20Colmenarez/Downloads/Kinect%20project/media_hub_qt.py) (Hub v4.0 — PyQt6)
El hub principal ha sido reescrito con PyQt6. **Este es el archivo principal a partir del Sprint 3.**
* **Arquitectura de hilos:**
  * `OSCListenerThread(QThread)` — recibe paquetes OSC sin locks manuales
  * `VideoThread(QThread)` — decodifica frames de video sin bloquear UI
  * `MediaLoader(QThread)` — convierte PDFs/docs en background
* **QGraphicsScene con 3 capas:**
  * `BackgroundLayer` — slides, imágenes, frames de video
  * `AnnotationLayer` — dibujo libre vectorial (QPainterPath)
  * `SpotlightItem` — cursor gestual con anillo de dwell animado
* **Nuevas funcionalidades:**
  * 🖊️ **Canvas de Anotaciones:** `POINTING` = dibujar, `PEACE` = borrar trazo, `OPEN_PALM` sostenido = limpiar
  * 🔍 **Zoom Monobraquial:** `R_PINCH` + mover muñeca verticalmente = zoom (sin necesitar ambas manos)
  * 🎯 **Zoom Bimanual** preservado como alternativa premium
  * 🎬 **Video nativo:** VideoThread independiente del render loop
  * 📄 **PDF async:** conversión en MediaLoader sin congelar la UI
* **Fallback automático:** Si PyQt6 no está, lanza `media_hub.py` (OpenCV)

### 1. [gesture_engine.py](file:///c:/Users/Jose%20Colmenarez/Downloads/Kinect%20project/gesture_engine.py) (Motor de Tracking — NO MODIFICAR)
* Motor de detección de gestos completamente maduro. **Esta es la fuente de verdad gestual.**
* Todos los algoritmos de detección, EMA, debounce, IlluminationAdapter y OSC están en producción.

### 2. [media_hub.py](file:///c:/Users/Jose%20Colmenarez/Downloads/Kinect%20project/media_hub.py) (Hub v2.0 — OpenCV legacy)
* Se mantiene como fallback. Se lanza automáticamente si PyQt6 no está disponible.
* Completamente funcional pero limitado a 30 FPS por el single-thread de OpenCV.

### 3. [presentation_engine.py](file:///c:/Users/Jose%20Colmenarez/Downloads/Kinect%20project/presentation_engine.py) (Motor de Presentación)
* Motor de estados de presentación con SlideTransition, VideoPlayer, ImageTransform.

### 4. [document_converter.py](file:///c:/Users/Jose%20Colmenarez/Downloads/Kinect%20project/document_converter.py) (Conversor)
* Convierte `.pdf`, `.pptx`, `.docx` a PNG usando win32com + PyMuPDF.

---

## ⚡ Configuración de Hardware Actual
* **Cámara de Prueba (iPhone):** Detectada en el **índice 1** (`--camera 1`)
* **Conexión:** Wi-Fi → resolución óptima **640x360** para eliminar latencia

---

## 🚀 Comandos para Ejecutar en la Siguiente Sesión

```powershell
# Terminal 1: Motor de gestos
cd "c:\Users\Jose Colmenarez\Downloads\Kinect project"
python gesture_engine.py --camera 1 --width 640 --height 360

# Terminal 2: Hub v4.0 (PyQt6) — RECOMENDADO
cd "c:\Users\Jose Colmenarez\Downloads\Kinect project"
python media_hub_qt.py

# Terminal 2 (alternativa): Hub v2.0 (OpenCV legacy)
python media_hub_qt.py --force-opencv
```

---

## 🏗️ Decisiones Arquitecturales del Sprint 3

### Por qué PyQt6
* `media_hub.py` (OpenCV) tenía todo en un solo hilo → max 30 FPS con cuellos de botella
* PyQt6 da: QThread nativo, QGraphicsScene con capas, QPainter vectorial, QMediaPlayer
* La comunicación OSC se convierte en señales Qt (thread-safe sin locks)

### Qué conservamos del v2.0
* **Todo** de `gesture_engine.py` — el motor de gestos es oro puro
* El protocolo OSC en el puerto 7000 (contrato entre los dos procesos)
* El `GestureDebouncer` (reutilizado en `media_hub_qt.py`)
* La lógica de navegación HOME → Carrusel → FOCUS

### Qué es nuevo en v4.0
* Zoom monobraquial por altura de muñeca (del paper de investigación competitiva)
* Canvas de anotaciones vectoriales (QPainterPath, sin rasterización)
* Hilos QThread para OSC, video y carga de docs (sin bloqueo UI)
* Dead zone 10px y grace period 150ms para tracking robusto
* SpotlightItem con anillo de dwell animado nativo Qt

---

## 📅 Siguiente Paso: Sprint 4
* Integrar `media_hub_qt.py` con `presentation_engine.py` (transiciones de slide animadas)
* Añadir selector de color de anotación gestual (gesto THUMBS_UP/DOWN)
* Portal Web SaaS: upload drag-and-drop con Supabase Storage
* Configurar `web_bridge.py` con WebSocket Realtime en lugar de polling
