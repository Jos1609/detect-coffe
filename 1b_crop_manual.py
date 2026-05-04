"""
Herramienta de Recorte Manual de Granos
========================================
Permite dibujar un rectángulo sobre las fotos originales para recortar
el grano manualmente y guardarlo listo para el entrenamiento.

Uso:
    py 1b_crop_manual.py
"""

import tkinter as tk
from tkinter import messagebox
from PIL import Image, ImageTk
import cv2
import numpy as np
from pathlib import Path

# ─── Configuración ───────────────────────────────────────────────────────────
INPUT_DIR  = Path("data/imagenes")
OUTPUT_DIR = Path("data/imagenes_crop")
CLASES     = ["sano", "con_broca", "coco"]  # Carpetas a procesar
TAMAÑO_SALIDA = 224
# ─────────────────────────────────────────────────────────────────────────────

def redimensionar_cuadrado(img: np.ndarray, tamaño: int = TAMAÑO_SALIDA) -> np.ndarray:
    """Escala y añade padding blanco para que sea cuadrada (224x224)."""
    h, w = img.shape[:2]
    escala = tamaño / max(h, w)
    nuevo_w, nuevo_h = int(w * escala), int(h * escala)
    redim = cv2.resize(img, (nuevo_w, nuevo_h), interpolation=cv2.INTER_AREA)

    lienzo = np.ones((tamaño, tamaño, 3), dtype=np.uint8) * 255
    y_off, x_off = (tamaño - nuevo_h) // 2, (tamaño - nuevo_w) // 2
    lienzo[y_off:y_off + nuevo_h, x_off:x_off + nuevo_w] = redim
    return lienzo

class AppRecorte(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("✂️  Recorte Manual de Granos")
        self.geometry("1000x700")
        self.configure(bg="#2d3436")

        self.lista_imagenes = []
        for c in CLASES:
            carpeta_in = INPUT_DIR / c
            if carpeta_in.exists():
                for f in carpeta_in.glob("*"):
                    if f.suffix.lower() in [".jpg", ".jpeg", ".png"]:
                        self.lista_imagenes.append((c, f))

        if not self.lista_imagenes:
            messagebox.showerror("Error", f"No se encontraron imágenes en {INPUT_DIR}")
            self.destroy()
            return

        self.indice_actual = 0
        self.img_cv = None
        self.img_tk = None
        self.escala = 1.0

        # Variables para dibujo
        self.rect_id = None
        self.start_x = None
        self.start_y = None
        self.cur_x = None
        self.cur_y = None

        self._crear_ui()
        self._cargar_imagen()

        # Atajos de teclado
        self.bind("<Return>", lambda e: self._guardar_recorte())
        self.bind("<space>", lambda e: self._siguiente())
        self.bind("<Escape>", lambda e: self.destroy())

    def _crear_ui(self):
        # Panel superior (Controles)
        panel_top = tk.Frame(self, bg="#2d3436", pady=10)
        panel_top.pack(fill="x")

        self.lbl_info = tk.Label(panel_top, text="...", font=("Segoe UI", 12, "bold"), bg="#2d3436", fg="white")
        self.lbl_info.pack(side="left", padx=20)

        tk.Label(panel_top, text="[Enter]=Guardar   [Espacio]=Saltar", font=("Segoe UI", 10), bg="#2d3436", fg="#b2bec3").pack(side="left", padx=20)

        btn_guardar = tk.Button(panel_top, text="Guardar (Enter)", command=self._guardar_recorte, bg="#00b894", fg="white", font=("Segoe UI", 11, "bold"), relief="flat", cursor="hand2")
        btn_guardar.pack(side="right", padx=10)

        btn_saltar = tk.Button(panel_top, text="Saltar (Espacio)", command=self._siguiente, bg="#636e72", fg="white", font=("Segoe UI", 10), relief="flat")
        btn_saltar.pack(side="right", padx=10)

        # Canvas central para dibujar
        self.canvas_frame = tk.Frame(self, bg="#000000")
        self.canvas_frame.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(self.canvas_frame, bg="#000000", cursor="crosshair", highlightthickness=0)
        self.canvas.pack(anchor="center", expand=True)

        self.canvas.bind("<ButtonPress-1>", self._on_clic_izq)
        self.canvas.bind("<B1-Motion>", self._on_arrastrar)
        self.canvas.bind("<ButtonRelease-1>", self._on_soltar_clic)

    def _cargar_imagen(self):
        if self.indice_actual >= len(self.lista_imagenes):
            messagebox.showinfo("¡Terminado!", "Has revisado todas las imágenes. 🎉\nYa puedes ejecutar 2_train.py")
            self.destroy()
            return

        clase, ruta = self.lista_imagenes[self.indice_actual]
        self.lbl_info.config(text=f"📂 {clase.upper()}   |   Imagen {self.indice_actual + 1} de {len(self.lista_imagenes)}")

        # Leer imagen
        self.img_cv = cv2.imread(str(ruta))
        if self.img_cv is None:
            self._siguiente()
            return

        alto_orig, ancho_orig = self.img_cv.shape[:2]

        # Calcular tamaño máximo para la pantalla (asumimos max 800x600 para el canvas)
        max_w, max_h = 900, 600
        self.escala = min(max_w / ancho_orig, max_h / alto_orig)
        
        # Redimensionar para mostrar usando Pillow
        nuevo_w = int(ancho_orig * self.escala)
        nuevo_h = int(alto_orig * self.escala)

        img_rgb = cv2.cvtColor(self.img_cv, cv2.COLOR_BGR2RGB)
        img_pil = Image.fromarray(img_rgb).resize((nuevo_w, nuevo_h), Image.LANCZOS)
        
        self.img_tk = ImageTk.PhotoImage(img_pil)

        self.canvas.config(width=nuevo_w, height=nuevo_h)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.img_tk)

        self.rect_id = None
        self.start_x = self.start_y = None
        self.cur_x = self.cur_y = None

    def _on_clic_izq(self, event):
        self.start_x = event.x
        self.start_y = event.y
        if self.rect_id:
            self.canvas.delete(self.rect_id)
        self.rect_id = self.canvas.create_rectangle(self.start_x, self.start_y, self.start_x, self.start_y, outline="#00ff00", width=2)

    def _on_arrastrar(self, event):
        self.cur_x, self.cur_y = event.x, event.y
        self.canvas.coords(self.rect_id, self.start_x, self.start_y, self.cur_x, self.cur_y)

    def _on_soltar_clic(self, event):
        self.cur_x, self.cur_y = event.x, event.y

    def _guardar_recorte(self):
        clase, ruta = self.lista_imagenes[self.indice_actual]

        if not self.rect_id or self.start_x is None or self.cur_x is None:
            messagebox.showwarning("Advertencia", "Dibuja un rectángulo primero arrastrando el mouse sobre el grano.")
            return

        # Coordenadas en la ventana
        x1, x2 = min(self.start_x, self.cur_x), max(self.start_x, self.cur_x)
        y1, y2 = min(self.start_y, self.cur_y), max(self.start_y, self.cur_y)

        # Evitar recortes microscópicos
        if (x2 - x1) < 10 or (y2 - y1) < 10:
            return

        # Escalar a la imagen original
        ox1, ox2 = int(x1 / self.escala), int(x2 / self.escala)
        oy1, oy2 = int(y1 / self.escala), int(y2 / self.escala)

        # Margen (10%)
        w, h = ox2 - ox1, oy2 - oy1
        px, py = int(w * 0.10), int(h * 0.10)
        
        alto, ancho = self.img_cv.shape[:2]
        fx1, fxt2 = max(0, ox1 - px), min(ancho, ox2 + px)
        fy1, fyt2 = max(0, oy1 - py), min(alto, oy2 + py)

        # Recortar original
        recorte = self.img_cv[fy1:fyt2, fx1:fxt2]

        # Guardar
        carpeta_out = OUTPUT_DIR / clase
        carpeta_out.mkdir(parents=True, exist_ok=True)
        img_final = redimensionar_cuadrado(recorte)
        cv2.imwrite(str(carpeta_out / ruta.name), img_final)

        # Flash visual en el canvas
        self.canvas.create_rectangle(x1, y1, x2, y2, outline="white", width=4, fill="white", stipple="gray25")
        self.after(50, self._siguiente)

    def _siguiente(self):
        self.indice_actual += 1
        self._cargar_imagen()


if __name__ == "__main__":
    app = AppRecorte()
    app.mainloop()
