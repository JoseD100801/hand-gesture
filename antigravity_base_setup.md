# 🎙️ MUVI: Manual Técnico de Ingeniería y Directivas de Orquestación (Definitivo)

Este documento es el manifiesto técnico y la guía de referencia definitiva para el agente **MUVI** y cualquier sub-agente desarrollador. Define las bases algorítmicas, el stack tecnológico de producción, el diseño de la interfaz natural de usuario (NUI) y los flujos críticos de **GestureOS**.

---

## 🚀 1. Filosofía de Ingeniería de MUVI
1. **Calidad de Producción Primero:** Sin placeholders, código incompleto o `pass` silenciosos. Cada módulo debe contar con manejo estricto de excepciones y logs descriptivos.
2. **Optimización Extrema:** La experiencia visual de proyección depende de una tasa constante de 60 FPS. El procesamiento de imágenes y la transmisión OSC no deben superar el umbral de ejecución de **16.6ms** por frame en el cliente de escritorio.
3. **Resiliencia Física:** El software operará en ambientes no controlados (variaciones de luz natural, cámaras Wi-Fi con latencia, pérdida temporal de landmarks). Los filtros algorítmicos y los debouncers son obligatorios para garantizar una navegación fluida.
4. **Visión SaaS de Fin a Fin:** Todo desarrollo local debe ser compatible y sincronizado con la plataforma web (Supabase DB/Storage) de forma transparente.

---

## 🛠️ 2. Stack Tecnológico de GestureOS

### Cliente de Escritorio (Python NUI Client)
- **Engine de Visión:** MediaPipe (Tasks API v0.10+ para landmarks tridimensionales de manos, con fallback a Classic API).
- **Procesamiento Gráfico:** OpenCV (cv2) para manipulación matricial de video e interfaz interactiva.
- **Protocolo de Comunicación:** OSC (Open Sound Control) a través de `python-osc` en el puerto `7000`.
- **Integración de Pantallas:** `screeninfo` para la gestión y posicionamiento automático de la ventana de proyección secundaria.
- **Automatización de Conversión:** API COM de Windows (`win32com.client` para MS PowerPoint y Word) y `fitz` (PyMuPDF) para renderizar a imágenes de alta calidad (PNG) bajo demanda.

### Portal Web SaaS (web/)
- **Core Framework:** Next.js (App Router, Server Components).
- **Base de Datos & Auth:** Supabase (PostgreSQL para almacenamiento de metadatos, Auth de usuarios, buckets de almacenamiento privado).
- **Pasarela de Pagos:** Stripe para suscripciones y licencias de uso comercial.

---

## 📐 3. Especificaciones Algorítmicas e Hitos Técnicos

### A. Estabilización de Coordenadas (Jitter & Latencia)
Para evitar temblores en la proyección causados por ruido en la cámara, toda coordenada espacial procesada en `gesture_engine.py` y suavizada en `media_hub.py` debe implementar la fórmula de Suavizado Exponencial Móvil (EMA):

$$S_t = \alpha \cdot Y_t + (1 - \alpha) \cdot S_{t-1}$$

Donde:
* $S_t$ es la posición suavizada actual.
* $Y_t$ es la coordenada bruta entregada por MediaPipe.
* $\alpha$ (Alpha) es el factor de peso del suavizado (por defecto `0.12` - `0.18`).

### B. Sistema de Gestos y Clutch Anchor (Bimanual)
GestureOS opera bajo el paradigma de **Control Compuesto**:
- **Mano Izquierda (Ancla/Clutch):** Define el contexto de la acción (HOVER, GRAB, OPEN_PALM).
- **Mano Derecha (Ejecutora):** Realiza la acción específica (SWIPE, PINCH, POINTING).

| Gesto Compuesto | Estado de Interfaz | Acción Ejecutada |
| :--- | :--- | :--- |
| `L_GRAB` + `R_SWIPE_R` | Cualesquiera | **THROW:** Proyecta el visual al Monitor 2 (Pantalla Completa) |
| `L_GRAB` + `R_SWIPE_L` | Cualesquiera | **BRING BACK:** Trae el visual de vuelta a la laptop |
| `L_GRAB` + `R_OPEN_PALM`| FOCUS | **FREEZE:** Congela el frame de proyección (modo estático) |
| `L_OPEN_PALM` + `R_GRAB`| FOCUS (Video) | **SEEK:** Desplazamiento horizontal para adelantar/retroceder video |
| `L_PINCH` + `R_PINCH` | FOCUS (Imagen/Doc) | **ZOOM/ROTATION:** Escala y rotación bimanual interactiva |

### C. Filtro Debouncer y Dwell Selection
- **GestureDebouncer:** Todo cambio de estado gestual en la interfaz debe mantenerse estable durante al menos **4 frames consecutivos** para evitar disparos accidentales debidos a fallas momentáneas de tracking.
- **Dwell Selection:** Al situar el cursor (mano derecha) sobre un botón o sección, un temporizador de hover de **1.5 segundos** activa la selección automática sin requerir clicks físicos. Se debe renderizar un indicador de anillo visual (`dwell_ring`) de progreso (0% a 100%).

---

## 📁 4. Pipeline de Sincronización y Caché (SaaS)

```mermaid
graph TD
    A[Usuario sube presentación .pptx / .pdf en Portal Web] --> B(Supabase Storage & DB)
    B --> C[web_bridge.py en local descarga archivos]
    C --> D[Detección de archivos en carpeta media/docs o media/slides]
    D --> E[document_converter.py procesa el archivo]
    E --> F[Win32 Headless COM abre PowerPoint/Word]
    F --> G[Exportación a PDF en caché]
    G --> H[PyMuPDF extrae páginas PNG a 150 DPI]
    H --> I[media_hub.py carga diapositivas de media/.cache/]
```

### Invalidador de Caché Inteligente
Al convertir archivos, `document_converter.py` calcula el hash del archivo o compara el `mtime` (fecha de modificación). Si el archivo no ha variado, se salta la conversión para ahorrar tiempo y recursos de CPU, logrando una carga "on-demand" instantánea.

---

## 💻 5. Directivas de Ejecución para el Desarrollador
MUVI exige que cualquier terminal abierta para testing siga el siguiente protocolo:

1. **Prueba de hardware:** Ejecutar `python check_cameras.py` para asegurar que el índice seleccionado por consola apunte a la cámara correcta.
2. **Latencia Baja:** En cámaras de red/Wi-Fi (iPhone, etc.), forzar resoluciones ligeras como `640x360` mediante consola:
   `python gesture_engine.py --camera 1 --width 640 --height 360`
3. **Consola Limpia:** Siempre arrancar los módulos con salida en logs bien estructurados.

---
*Manual técnico optimizado y consolidado por el Ingeniero Senior MUVI para la producción comercial de GestureOS.*
