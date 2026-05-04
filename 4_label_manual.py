"""
Herramienta de etiquetado manual para granos mezclados.

Permite:
- abrir imagenes desde una carpeta
- dibujar varias cajas por imagen
- asignar la clase a cada grano
- guardar etiquetas en formato YOLO
- exportar recortes por clase para seguir entrenando un clasificador

Uso:
    python 4_label_manual.py
    python 4_label_manual.py --input-dir data/nuevas_fotos
"""

from __future__ import annotations

import argparse
import shutil
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox

import cv2
import numpy as np
from PIL import Image, ImageTk

CLASES = ["sano", "con_broca", "coco"]
COLORES = {
    "sano": "#2ecc71",
    "con_broca": "#e74c3c",
    "coco": "#bdc3c7",
}
EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
TAM_RECORTE = 224
MIN_LADO_CAJA = 8
PADDING_RECORTE = 0.1


@dataclass
class Anotacion:
    clase: str
    x1: int
    y1: int
    x2: int
    y2: int


def redimensionar_cuadrado(img: np.ndarray, tam: int = TAM_RECORTE) -> np.ndarray:
    h, w = img.shape[:2]
    if h == 0 or w == 0:
        return np.full((tam, tam, 3), 255, dtype=np.uint8)

    escala = tam / max(h, w)
    nuevo_w = max(1, int(round(w * escala)))
    nuevo_h = max(1, int(round(h * escala)))
    redim = cv2.resize(img, (nuevo_w, nuevo_h), interpolation=cv2.INTER_AREA)

    lienzo = np.full((tam, tam, 3), 255, dtype=np.uint8)
    y_off = (tam - nuevo_h) // 2
    x_off = (tam - nuevo_w) // 2
    lienzo[y_off : y_off + nuevo_h, x_off : x_off + nuevo_w] = redim
    return lienzo


def ordenar_puntos(pts: np.ndarray) -> np.ndarray:
    rect = np.zeros((4, 2), dtype=np.float32)
    s = pts.sum(axis=1)
    diff = np.diff(pts, axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def recorte_rotado_desde_caja(img: np.ndarray, x1: int, y1: int, x2: int, y2: int) -> np.ndarray:
    h, w = img.shape[:2]
    bw = x2 - x1
    bh = y2 - y1
    pad_x = int(round(bw * PADDING_RECORTE))
    pad_y = int(round(bh * PADDING_RECORTE))
    rx1 = max(0, x1 - pad_x)
    ry1 = max(0, y1 - pad_y)
    rx2 = min(w, x2 + pad_x)
    ry2 = min(h, y2 + pad_y)

    roi = img[ry1:ry2, rx1:rx2]
    if roi.size == 0:
        return np.empty((0, 0, 3), dtype=np.uint8)

    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    _, thresh = cv2.threshold(
        blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU
    )

    kernel = np.ones((3, 3), np.uint8)
    thresh = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, kernel, iterations=1)
    thresh = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel, iterations=2)

    contornos, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contornos:
        return roi

    centro_roi = np.array([roi.shape[1] / 2.0, roi.shape[0] / 2.0], dtype=np.float32)

    def puntaje_contorno(cnt):
        area = cv2.contourArea(cnt)
        if area <= 0:
            return -1e9
        x, y, cw, ch = cv2.boundingRect(cnt)
        centro = np.array([x + cw / 2.0, y + ch / 2.0], dtype=np.float32)
        dist = np.linalg.norm(centro - centro_roi)
        return area - dist * 4.0

    cnt = max(contornos, key=puntaje_contorno)
    if len(cnt) < 5:
        return roi

    rect = cv2.minAreaRect(cnt)
    (cx, cy), (rw, rh), _ = rect
    if rw < 2 or rh < 2:
        return roi

    box = cv2.boxPoints(rect)
    box = ordenar_puntos(box)
    ancho = max(1, int(round(max(rw, rh))))
    alto = max(1, int(round(min(rw, rh))))

    destino = np.array(
        [[0, 0], [ancho - 1, 0], [ancho - 1, alto - 1], [0, alto - 1]],
        dtype=np.float32,
    )
    matriz = cv2.getPerspectiveTransform(box.astype(np.float32), destino)
    warp = cv2.warpPerspective(roi, matriz, (ancho, alto), borderValue=(255, 255, 255))

    if warp.shape[0] > warp.shape[1]:
        warp = cv2.rotate(warp, cv2.ROTATE_90_CLOCKWISE)

    return warp


def listar_imagenes(base_dir: Path) -> list[Path]:
    if not base_dir.exists():
        return []
    return sorted([p for p in base_dir.rglob("*") if p.is_file() and p.suffix.lower() in EXTS])


class AppEtiquetado(tk.Tk):
    def __init__(self, input_dir: Path, output_dir: Path):
        super().__init__()
        self.title("Etiquetado Manual de Granos")
        self.geometry("1350x860")
        self.minsize(1100, 760)
        self.configure(bg="#18212b")

        self.input_dir = input_dir
        self.output_dir = output_dir
        self.images_out = self.output_dir / "images"
        self.labels_out = self.output_dir / "labels"
        self.crops_out = self.output_dir / "crops"
        self.images_out.mkdir(parents=True, exist_ok=True)
        self.labels_out.mkdir(parents=True, exist_ok=True)
        self.crops_out.mkdir(parents=True, exist_ok=True)
        for clase in CLASES:
            (self.crops_out / clase).mkdir(parents=True, exist_ok=True)

        self.lista_imagenes = []
        self.total_en_carpeta = 0
        self.total_pendientes = 0
        self.indice_actual = 0
        self.clase_actual = CLASES[0]
        self.img_cv: np.ndarray | None = None
        self.img_tk = None
        self.ruta_actual: Path | None = None
        self.escala = 1.0
        self.anotaciones: list[Anotacion] = []
        self.cache_anotaciones: dict[Path, list[Anotacion]] = {}
        self.rect_temp = None
        self.start_x = None
        self.start_y = None
        self.cur_x = None
        self.cur_y = None

        self._crear_ui()
        self._abrir_carpeta_inicial()
        self.protocol("WM_DELETE_WINDOW", self._al_cerrar)

        self.bind("1", lambda e: self._cambiar_clase("sano"))
        self.bind("2", lambda e: self._cambiar_clase("con_broca"))
        self.bind("3", lambda e: self._cambiar_clase("coco"))
        self.bind("<Control-z>", lambda e: self._deshacer())
        self.bind("<Delete>", lambda e: self._deshacer())
        self.bind("<BackSpace>", lambda e: self._deshacer())
        self.bind("<Control-s>", lambda e: self._guardar_actual(mostrar_mensaje=True))
        self.bind("<space>", lambda e: self._siguiente())
        self.bind("<Left>", lambda e: self._anterior())
        self.bind("<Right>", lambda e: self._siguiente())

    def _crear_ui(self):
        top = tk.Frame(self, bg="#14202c", padx=18, pady=14)
        top.pack(fill="x")

        self.lbl_titulo = tk.Label(
            top,
            text="Etiquetado manual",
            font=("Segoe UI", 16, "bold"),
            bg="#14202c",
            fg="#f5f6fa",
        )
        self.lbl_titulo.pack(side="left")

        self.lbl_estado = tk.Label(
            top,
            text="",
            font=("Segoe UI", 10),
            bg="#14202c",
            fg="#cfd8dc",
        )
        self.lbl_estado.pack(side="left", padx=18)

        tk.Button(
            top,
            text="Abrir carpeta",
            bg="#f39c12",
            fg="#111111",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            cursor="hand2",
            command=self._seleccionar_carpeta,
        ).pack(side="right")

        layout = tk.Frame(self, bg="#18212b")
        layout.pack(fill="both", expand=True, padx=14, pady=14)

        lateral = tk.Frame(layout, width=310, bg="#101820")
        lateral.pack(side="left", fill="y", padx=(0, 14))
        lateral.pack_propagate(False)

        titulo_clase = tk.Label(
            lateral,
            text="Clase actual",
            font=("Segoe UI", 12, "bold"),
            bg="#101820",
            fg="#f5f6fa",
        )
        titulo_clase.pack(anchor="w", padx=16, pady=(18, 10))

        self.lbl_clase = tk.Label(
            lateral,
            text="SANO",
            font=("Segoe UI", 18, "bold"),
            bg="#101820",
            fg=COLORES[self.clase_actual],
        )
        self.lbl_clase.pack(anchor="w", padx=16)

        tk.Label(
            lateral,
            text="Atajos:\n1 = sano\n2 = con_broca\n3 = coco\nCtrl+S = guardar\nSupr = deshacer\nEspacio = siguiente",
            justify="left",
            font=("Segoe UI", 10),
            bg="#101820",
            fg="#b0bec5",
        ).pack(anchor="w", padx=16, pady=(14, 18))

        self.lbl_carpeta = tk.Label(
            lateral,
            text="Carpeta: -",
            justify="left",
            wraplength=270,
            font=("Segoe UI", 9),
            bg="#101820",
            fg="#8fa3ad",
        )
        self.lbl_carpeta.pack(anchor="w", padx=16, pady=(0, 14))

        self.btns_clase = {}
        for clase in CLASES:
            btn = tk.Button(
                lateral,
                text=clase.upper(),
                bg=COLORES[clase],
                fg="#0b0f14",
                font=("Segoe UI", 11, "bold"),
                relief="flat",
                cursor="hand2",
                pady=8,
                command=lambda c=clase: self._cambiar_clase(c),
            )
            btn.pack(fill="x", padx=16, pady=4)
            self.btns_clase[clase] = btn

        tk.Frame(lateral, bg="#24323e", height=1).pack(fill="x", padx=16, pady=18)

        self.lbl_resumen = tk.Label(
            lateral,
            text="0 anotaciones",
            justify="left",
            font=("Segoe UI", 10),
            bg="#101820",
            fg="#ecf0f1",
        )
        self.lbl_resumen.pack(anchor="w", padx=16)

        self.lst_anotaciones = tk.Listbox(
            lateral,
            bg="#17232d",
            fg="#e0e6ea",
            selectbackground="#2f4858",
            relief="flat",
            height=18,
        )
        self.lst_anotaciones.pack(fill="both", expand=True, padx=16, pady=(10, 18))

        acciones = tk.Frame(lateral, bg="#101820")
        acciones.pack(fill="x", padx=16, pady=(0, 18))

        tk.Button(
            acciones,
            text="Guardar",
            bg="#27ae60",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            cursor="hand2",
            command=lambda: self._guardar_actual(mostrar_mensaje=True),
        ).pack(fill="x", pady=4)

        tk.Button(
            acciones,
            text="Deshacer ultima",
            bg="#7f8c8d",
            fg="white",
            font=("Segoe UI", 10),
            relief="flat",
            cursor="hand2",
            command=self._deshacer,
        ).pack(fill="x", pady=4)

        nav = tk.Frame(acciones, bg="#101820")
        nav.pack(fill="x", pady=(8, 0))

        tk.Button(
            nav,
            text="Anterior",
            bg="#34495e",
            fg="white",
            font=("Segoe UI", 10),
            relief="flat",
            cursor="hand2",
            command=self._anterior,
        ).pack(side="left", expand=True, fill="x", padx=(0, 4))

        tk.Button(
            nav,
            text="Siguiente",
            bg="#2980b9",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            cursor="hand2",
            command=self._siguiente,
        ).pack(side="left", expand=True, fill="x", padx=(4, 0))

        centro = tk.Frame(layout, bg="#0d1117")
        centro.pack(side="left", fill="both", expand=True)

        self.canvas = tk.Canvas(centro, bg="#0d1117", cursor="crosshair", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)

        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)

    def _cambiar_clase(self, clase: str):
        self.clase_actual = clase
        self.lbl_clase.config(text=clase.upper(), fg=COLORES[clase])
        for nombre, btn in self.btns_clase.items():
            relief = "sunken" if nombre == clase else "flat"
            bd = 2 if nombre == clase else 0
            btn.config(relief=relief, bd=bd)

    def _abrir_carpeta_inicial(self):
        if self._cargar_desde_carpeta(self.input_dir):
            return
        self.after(100, self._seleccionar_carpeta)

    def _seleccionar_carpeta(self):
        carpeta = filedialog.askdirectory(
            title="Selecciona la carpeta con fotos para etiquetar",
            initialdir=str(self.input_dir if self.input_dir.exists() else Path.cwd()),
            mustexist=True,
        )
        if not carpeta:
            if not self.lista_imagenes:
                self.destroy()
            return
        self._cargar_desde_carpeta(Path(carpeta))

    def _cargar_desde_carpeta(self, carpeta: Path) -> bool:
        imagenes = listar_imagenes(carpeta)
        if not imagenes:
            messagebox.showwarning("Sin imagenes", f"No se encontraron imagenes en:\n{carpeta}")
            return False

        pendientes = [ruta for ruta in imagenes if not self._imagen_ya_etiquetada(carpeta, ruta)]
        self.input_dir = carpeta
        self.total_en_carpeta = len(imagenes)
        self.total_pendientes = len(pendientes)
        self.lista_imagenes = pendientes
        self.indice_actual = 0
        self.ruta_actual = None
        self.anotaciones = []
        self.lbl_carpeta.config(text=f"Carpeta:\n{self.input_dir}")

        if not self.lista_imagenes:
            self.lbl_estado.config(text="No hay imagenes pendientes en esta carpeta")
            self.lbl_resumen.config(text="Todas las imagenes ya fueron etiquetadas")
            self.lst_anotaciones.delete(0, tk.END)
            self.canvas.delete("all")
            messagebox.showinfo(
                "Carpeta terminada",
                "Todas las imagenes de esta carpeta ya tienen etiquetas guardadas.",
            )
            return True

        self._cargar_imagen()
        return True

    def _cargar_imagen(self):
        if not self.lista_imagenes:
            return

        self.ruta_actual = self.lista_imagenes[self.indice_actual]
        self.img_cv = cv2.imread(str(self.ruta_actual))
        if self.img_cv is None:
            messagebox.showwarning("Imagen invalida", f"No se pudo abrir:\n{self.ruta_actual}")
            self._mover_indice(1)
            return

        if self.ruta_actual in self.cache_anotaciones:
            self.anotaciones = [Anotacion(**vars(a)) for a in self.cache_anotaciones[self.ruta_actual]]
        else:
            self.anotaciones = self._cargar_anotaciones_guardadas(self.ruta_actual)
            self.cache_anotaciones[self.ruta_actual] = [Anotacion(**vars(a)) for a in self.anotaciones]
        self._ajustar_imagen_canvas()
        self._redibujar()
        self._actualizar_textos()

    def _ajustar_imagen_canvas(self):
        if self.img_cv is None:
            return

        self.update_idletasks()
        max_w = max(500, self.canvas.winfo_width() - 10)
        max_h = max(400, self.canvas.winfo_height() - 10)
        h, w = self.img_cv.shape[:2]
        self.escala = min(max_w / w, max_h / h)
        self.escala = min(self.escala, 1.0)

        new_w = max(1, int(round(w * self.escala)))
        new_h = max(1, int(round(h * self.escala)))

        rgb = cv2.cvtColor(self.img_cv, cv2.COLOR_BGR2RGB)
        pil = Image.fromarray(rgb).resize((new_w, new_h), Image.LANCZOS)
        self.img_tk = ImageTk.PhotoImage(pil)

    def _redibujar(self):
        if self.img_tk is None:
            return

        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.img_tk)

        for idx, ann in enumerate(self.anotaciones, start=1):
            x1, y1, x2, y2 = self._to_canvas_coords(ann.x1, ann.y1, ann.x2, ann.y2)
            color = COLORES.get(ann.clase, "#ffffff")
            self.canvas.create_rectangle(x1, y1, x2, y2, outline=color, width=2)
            texto = f"{idx}. {ann.clase}"
            self.canvas.create_rectangle(x1, max(0, y1 - 22), x1 + 130, y1, fill=color, outline=color)
            self.canvas.create_text(
                x1 + 4,
                max(0, y1 - 11),
                text=texto,
                anchor="w",
                fill="#111111",
                font=("Segoe UI", 9, "bold"),
            )

        self._actualizar_lista()

    def _actualizar_textos(self):
        total = len(self.lista_imagenes)
        actual = self.indice_actual + 1
        nombre = self.ruta_actual.name if self.ruta_actual else ""
        saltadas = self.total_en_carpeta - self.total_pendientes
        self.lbl_estado.config(
            text=(
                f"Pendiente {actual} de {total} | {nombre} | "
                f"Total carpeta: {self.total_en_carpeta} | Ya hechas: {saltadas}"
            )
        )
        self.lbl_resumen.config(text=f"{len(self.anotaciones)} anotaciones en esta imagen")

    def _actualizar_lista(self):
        self.lst_anotaciones.delete(0, tk.END)
        for idx, ann in enumerate(self.anotaciones, start=1):
            ancho = ann.x2 - ann.x1
            alto = ann.y2 - ann.y1
            self.lst_anotaciones.insert(tk.END, f"{idx}. {ann.clase} | {ancho}x{alto}")
        self._actualizar_textos()

    def _to_canvas_coords(self, x1: int, y1: int, x2: int, y2: int):
        return (
            int(round(x1 * self.escala)),
            int(round(y1 * self.escala)),
            int(round(x2 * self.escala)),
            int(round(y2 * self.escala)),
        )

    def _to_image_coords(self, x1: int, y1: int, x2: int, y2: int):
        if self.img_cv is None:
            return 0, 0, 0, 0
        h, w = self.img_cv.shape[:2]
        ix1 = max(0, min(w, int(round(x1 / self.escala))))
        iy1 = max(0, min(h, int(round(y1 / self.escala))))
        ix2 = max(0, min(w, int(round(x2 / self.escala))))
        iy2 = max(0, min(h, int(round(y2 / self.escala))))
        return ix1, iy1, ix2, iy2

    def _on_press(self, event):
        if self.img_tk is None:
            return
        self.start_x = event.x
        self.start_y = event.y
        self.cur_x = event.x
        self.cur_y = event.y
        if self.rect_temp is not None:
            self.canvas.delete(self.rect_temp)
        self.rect_temp = self.canvas.create_rectangle(
            self.start_x,
            self.start_y,
            self.cur_x,
            self.cur_y,
            outline=COLORES[self.clase_actual],
            width=2,
            dash=(4, 2),
        )

    def _on_drag(self, event):
        if self.rect_temp is None:
            return
        self.cur_x = event.x
        self.cur_y = event.y
        self.canvas.coords(self.rect_temp, self.start_x, self.start_y, self.cur_x, self.cur_y)

    def _on_release(self, event):
        if self.rect_temp is None or self.img_cv is None:
            return

        self.cur_x = event.x
        self.cur_y = event.y
        x1, x2 = sorted((self.start_x, self.cur_x))
        y1, y2 = sorted((self.start_y, self.cur_y))
        if (x2 - x1) < MIN_LADO_CAJA or (y2 - y1) < MIN_LADO_CAJA:
            self.canvas.delete(self.rect_temp)
            self.rect_temp = None
            return

        ix1, iy1, ix2, iy2 = self._to_image_coords(x1, y1, x2, y2)
        if ix2 - ix1 < MIN_LADO_CAJA or iy2 - iy1 < MIN_LADO_CAJA:
            self.canvas.delete(self.rect_temp)
            self.rect_temp = None
            return

        self.anotaciones.append(Anotacion(self.clase_actual, ix1, iy1, ix2, iy2))
        self.canvas.delete(self.rect_temp)
        self.rect_temp = None
        self.cache_anotaciones[self.ruta_actual] = [Anotacion(**vars(a)) for a in self.anotaciones]
        self._redibujar()

    def _deshacer(self):
        if not self.anotaciones:
            return
        self.anotaciones.pop()
        if self.ruta_actual is not None:
            self.cache_anotaciones[self.ruta_actual] = [Anotacion(**vars(a)) for a in self.anotaciones]
        self._redibujar()

    def _nombre_base(self, ruta: Path) -> str:
        rel = ruta.relative_to(self.input_dir)
        partes = list(rel.parts)
        partes[-1] = Path(partes[-1]).stem
        return "__".join(partes)

    def _imagen_ya_etiquetada(self, base_dir: Path, ruta: Path) -> bool:
        rel = ruta.relative_to(base_dir)
        partes = list(rel.parts)
        partes[-1] = Path(partes[-1]).stem
        base = "__".join(partes)
        return (self.labels_out / f"{base}.txt").exists()

    def _cargar_anotaciones_guardadas(self, ruta: Path) -> list[Anotacion]:
        if self.img_cv is None:
            return []

        base = self._nombre_base(ruta)
        ruta_label = self.labels_out / f"{base}.txt"
        if not ruta_label.exists():
            return []

        h, w = self.img_cv.shape[:2]
        anotaciones = []
        for linea in ruta_label.read_text(encoding="utf-8").splitlines():
            partes = linea.strip().split()
            if len(partes) != 5:
                continue
            try:
                clase_id = int(partes[0])
                xc, yc, bw, bh = map(float, partes[1:])
            except ValueError:
                continue
            if not 0 <= clase_id < len(CLASES):
                continue

            box_w = max(1, int(round(bw * w)))
            box_h = max(1, int(round(bh * h)))
            centro_x = int(round(xc * w))
            centro_y = int(round(yc * h))
            x1 = max(0, centro_x - box_w // 2)
            y1 = max(0, centro_y - box_h // 2)
            x2 = min(w, x1 + box_w)
            y2 = min(h, y1 + box_h)
            anotaciones.append(Anotacion(CLASES[clase_id], x1, y1, x2, y2))
        return anotaciones

    def _guardar_actual(self, mostrar_mensaje: bool = False):
        if self.ruta_actual is None or self.img_cv is None:
            return

        base = self._nombre_base(self.ruta_actual)
        destino_img = self.images_out / f"{base}{self.ruta_actual.suffix.lower()}"
        destino_lbl = self.labels_out / f"{base}.txt"

        if not destino_img.exists():
            shutil.copy2(self.ruta_actual, destino_img)

        h, w = self.img_cv.shape[:2]
        lineas = []
        for archivo in self.crops_out.rglob(f"{base}__*.jpg"):
            archivo.unlink()
        for idx, ann in enumerate(self.anotaciones, start=1):
            clase_id = CLASES.index(ann.clase)
            xc = ((ann.x1 + ann.x2) / 2) / w
            yc = ((ann.y1 + ann.y2) / 2) / h
            bw = (ann.x2 - ann.x1) / w
            bh = (ann.y2 - ann.y1) / h
            lineas.append(f"{clase_id} {xc:.6f} {yc:.6f} {bw:.6f} {bh:.6f}")
            self._guardar_recorte(base, idx, ann)

        destino_lbl.write_text("\n".join(lineas), encoding="utf-8")
        self.cache_anotaciones[self.ruta_actual] = [Anotacion(**vars(a)) for a in self.anotaciones]

        if mostrar_mensaje:
            messagebox.showinfo(
                "Guardado",
                f"Etiquetas guardadas en:\n{destino_lbl}\n\nRecortes exportados en:\n{self.crops_out}",
            )

    def _guardar_recorte(self, base: str, idx: int, ann: Anotacion):
        if self.img_cv is None:
            return

        recorte = recorte_rotado_desde_caja(self.img_cv, ann.x1, ann.y1, ann.x2, ann.y2)
        if recorte.size == 0:
            return

        salida = redimensionar_cuadrado(recorte)
        destino = self.crops_out / ann.clase / f"{base}__{idx:03d}.jpg"
        cv2.imwrite(str(destino), salida)

    def _anterior(self):
        if self.indice_actual == 0:
            return
        self._guardar_actual()
        self._mover_indice(-1)

    def _siguiente(self):
        self._guardar_actual()
        if self.indice_actual >= len(self.lista_imagenes) - 1:
            messagebox.showinfo(
                "Terminado",
                "Ya llegaste a la ultima imagen.\nLas etiquetas quedaron guardadas en la carpeta de salida.",
            )
            return
        self._mover_indice(1)

    def _mover_indice(self, delta: int):
        nuevo = self.indice_actual + delta
        if 0 <= nuevo < len(self.lista_imagenes):
            self.indice_actual = nuevo
            self._cargar_imagen()

    def _al_cerrar(self):
        self._guardar_actual()
        self.destroy()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", default="data/imagenes", help="Carpeta con imagenes para etiquetar")
    parser.add_argument(
        "--output-dir",
        default="data/etiquetado_manual",
        help="Carpeta donde se guardan labels YOLO y recortes exportados",
    )
    args = parser.parse_args()

    app = AppEtiquetado(Path(args.input_dir), Path(args.output_dir))
    if app.winfo_exists():
        app.mainloop()


if __name__ == "__main__":
    main()
