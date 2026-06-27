"""
GestureOS — document_converter.py  v1.0
=======================================
Módulo de conversión de documentos.
Convierte PDF, PPTX y DOCX a secuencias de imágenes optimizadas para visualización.
Usa la fecha de modificación del archivo original para invalidar la caché.
"""

import os
import time
import hashlib
from pathlib import Path
import cv2
import numpy as np

# Intentar importar dependencias opcionales
try:
    import fitz  # PyMuPDF
    PYMUPDF_AVAILABLE = True
except ImportError:
    PYMUPDF_AVAILABLE = False

try:
    import win32com.client
    import pythoncom
    WIN32COM_AVAILABLE = True
except ImportError:
    WIN32COM_AVAILABLE = False

CACHE_DIR = "media/.cache"


def get_file_hash_path(file_path):
    """
    Genera un nombre único de carpeta basado en el nombre del archivo
    y su fecha de última modificación (mtime).
    """
    abs_path = os.path.abspath(file_path)
    if not os.path.exists(abs_path):
        return None
        
    mtime = os.path.getmtime(abs_path)
    # Crear un identificador único
    id_str = f"{abs_path}_{mtime}"
    h = hashlib.md5(id_str.encode("utf-8")).hexdigest()[:12]
    
    # Nombre legible para depurar fácilmente + hash de versión
    file_name = Path(abs_path).stem
    # Eliminar caracteres no deseados en nombres de carpetas
    clean_name = "".join(c for c in file_name if c.isalnum() or c in ("-", "_"))
    
    return os.path.join(CACHE_DIR, f"{clean_name}_{h}")


def convert_document(file_path, force_rebuild=False):
    """
    Punto de entrada principal. Toma un archivo (pdf, pptx, docx) y retorna
    una lista de rutas de imágenes correspondientes a sus páginas.
    """
    if not PYMUPDF_AVAILABLE:
        print("[ERROR] PyMuPDF no está instalado. Instálalo con: pip install PyMuPDF")
        return []

    abs_path = os.path.abspath(file_path)
    if not os.path.exists(abs_path):
        print(f"[ERROR] El archivo no existe: {file_path}")
        return []

    ext = Path(abs_path).suffix.lower()
    if ext not in (".pdf", ".pptx", ".ppt", ".docx", ".doc"):
        print(f"[ERROR] Formato no soportado: {ext}")
        return []

    # Crear carpeta de caché general si no existe
    os.makedirs(CACHE_DIR, exist_ok=True)

    # Obtener subcarpeta de caché para este archivo + mtime
    doc_cache_dir = get_file_hash_path(abs_path)
    os.makedirs(doc_cache_dir, exist_ok=True)

    # Buscar imágenes ya renderizadas en la caché
    cached_images = sorted([
        os.path.join(doc_cache_dir, f) for f in os.listdir(doc_cache_dir)
        if Path(f).suffix.lower() in (".png", ".jpg", ".jpeg")
    ])

    # Si ya está en caché y no forzamos reconstrucción, lo retornamos directo
    if cached_images and not force_rebuild:
        print(f"[Cache] Cargando document desde caché: {file_path} ({len(cached_images)} páginas)")
        return cached_images

    # --- FASE DE CONVERSIÓN ---
    pdf_to_render = abs_path
    temp_pdf = None

    # Si es Office (pptx/docx), primero lo convertimos a PDF usando COM
    if ext in (".pptx", ".ppt", ".docx", ".doc"):
        if not WIN32COM_AVAILABLE:
            print("[ERROR] pywin32 no está instalado. No se puede convertir archivos de Office.")
            print("        Instálalo con: pip install pywin32")
            return []
            
        print(f"[Convert] Convirtiendo archivo de Office a PDF: {Path(file_path).name}...")
        temp_pdf = os.path.join(doc_cache_dir, "converted_presentation.pdf")
        
        success = False
        if ext in (".pptx", ".ppt"):
            success = _pptx_to_pdf(abs_path, temp_pdf)
        elif ext in (".docx", ".doc"):
            success = _docx_to_pdf(abs_path, temp_pdf)
            
        if not success or not os.path.exists(temp_pdf):
            print("[ERROR] Falló la conversión a PDF intermedia.")
            return []
            
        pdf_to_render = temp_pdf

    # Renderizar el PDF (original o el temporal de Office) a imágenes PNG
    print(f"[Render] Renderizando páginas de PDF a imágenes: {Path(pdf_to_render).name}...")
    image_paths = _pdf_to_images(pdf_to_render, doc_cache_dir)

    # Eliminar PDF temporal de conversión si existía para ahorrar espacio
    if temp_pdf and os.path.exists(temp_pdf):
        try:
            os.remove(temp_pdf)
        except Exception:
            pass

    return image_paths


def _pptx_to_pdf(pptx_path, pdf_path):
    """Convierte un archivo PPTX a PDF usando la API COM de PowerPoint."""
    pythoncom.CoInitialize()
    try:
        powerpoint = win32com.client.DispatchEx("PowerPoint.Application")
        # Mantener visible=False o WithWindow=False para no interrumpir al usuario
        powerpoint.Visible = True  # PowerPoint requiere visibilidad para algunas operaciones COM estables en Win11
        
        presentations = powerpoint.Presentations
        pres = presentations.Open(pptx_path, ReadOnly=True, WithWindow=False)
        
        # 32 es el código de formato para guardar como PDF
        pres.SaveAs(pdf_path, 32)
        pres.Close()
        
        # Si no hay otras presentaciones abiertas, cerramos la aplicación
        if len(powerpoint.Presentations) == 0:
            powerpoint.Quit()
        return True
    except Exception as e:
        print(f"[ERROR COM PowerPoint] {e}")
        return False
    finally:
        pythoncom.CoUninitialize()


def _docx_to_pdf(docx_path, pdf_path):
    """Convierte un archivo DOCX a PDF usando la API COM de Word."""
    pythoncom.CoInitialize()
    try:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        
        docs = word.Documents
        doc = docs.Open(docx_path, ReadOnly=True)
        
        # 17 es el código de formato para exportar como PDF
        doc.ExportAsFixedFormat(pdf_path, 17)
        doc.Close()
        
        if len(word.Documents) == 0:
            word.Quit()
        return True
    except Exception as e:
        print(f"[ERROR COM Word] {e}")
        return False
    finally:
        pythoncom.CoUninitialize()


def _pdf_to_images(pdf_path, output_dir, dpi=130):
    """Renderiza todas las páginas de un PDF a archivos PNG usando PyMuPDF."""
    image_paths = []
    try:
        doc = fitz.open(pdf_path)
        for i, page in enumerate(doc):
            # Usar una matriz de zoom para renderizar con buena resolución
            # dpi 130 da aproximadamente 1500px de ancho para páginas carta, excelente para 1280x720.
            zoom = dpi / 72.0
            mat = fitz.Matrix(zoom, zoom)
            pix = page.get_pixmap(matrix=mat, alpha=False)
            
            out_path = os.path.join(output_dir, f"page_{i+1:03d}.png")
            pix.save(out_path)
            image_paths.append(out_path)
            
        doc.close()
        print(f"[Render] Generadas {len(image_paths)} imágenes en {output_dir}")
        return image_paths
    except Exception as e:
        print(f"[ERROR PyMuPDF] No se pudo renderizar el PDF: {e}")
        return []
