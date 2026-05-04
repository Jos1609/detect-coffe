"""
PASO 2: Entrenamiento del clasificador de granos de cafe
========================================================
Entrena YOLOv8n-cls mezclando:
  - recortes clasicos de data/imagenes_crop
  - recortes nuevos de data/etiquetado_manual/crops

Uso:
    python 2_train.py
"""

from __future__ import annotations

import shutil
from pathlib import Path

from sklearn.model_selection import train_test_split
from ultralytics import YOLO

CLASES = ["sano", "con_broca", "coco"]
SOURCE_DIRS = [
    ("recorte_clasico", Path("data/imagenes_crop")),
    ("etiquetado_manual", Path("data/etiquetado_manual/crops")),
]
DATASET_DIR = Path("data/dataset")
VAL_SIZE = 0.20
EPOCHS = 80
IMG_SIZE = 224
BATCH = 16
MODELO_BASE = "yolov8n-cls.pt"
RUN_NAME = "cafe_detector"
VALID_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def recolectar_imagenes_por_clase() -> dict[str, list[tuple[str, Path]]]:
    print("\nRecolectando imagenes de entrenamiento...")
    imagenes_por_clase = {clase: [] for clase in CLASES}

    for fuente_nombre, fuente_dir in SOURCE_DIRS:
        print(f"  Fuente: {fuente_nombre} -> {fuente_dir}")
        if not fuente_dir.exists():
            print("    [!] No existe, se omite.")
            continue

        for clase in CLASES:
            carpeta = fuente_dir / clase
            if not carpeta.exists():
                print(f"    [!] Falta clase {clase} en {carpeta}")
                continue

            imagenes = [
                ruta for ruta in carpeta.rglob("*")
                if ruta.is_file() and ruta.suffix.lower() in VALID_EXTS
            ]
            imagenes_por_clase[clase].extend((fuente_nombre, ruta) for ruta in imagenes)
            print(f"    - {clase:10}: {len(imagenes):4} imagenes")

    return imagenes_por_clase


def preparar_dataset() -> tuple[dict[str, dict[str, int]], dict[str, int]]:
    """
    Divide las imagenes en train/val usando una mezcla de ambas fuentes.
    """
    print("\nPreparando dataset mezclado (train/val split)...")

    if DATASET_DIR.exists():
        shutil.rmtree(DATASET_DIR)

    imagenes_por_clase = recolectar_imagenes_por_clase()
    totales = {}
    resumen_fuentes = {fuente: 0 for fuente, _ in SOURCE_DIRS}

    for clase in CLASES:
        imagenes = imagenes_por_clase[clase]
        if not imagenes:
            print(f"  [!] Sin imagenes para clase: {clase}")
            continue

        if len(imagenes) < 2:
            print(f"  [!] Muy pocas imagenes para {clase}. Se necesitan al menos 2.")
            continue

        train_imgs, val_imgs = train_test_split(
            imagenes, test_size=VAL_SIZE, random_state=42
        )

        for split, items in [("train", train_imgs), ("val", val_imgs)]:
            dest = DATASET_DIR / split / clase
            dest.mkdir(parents=True, exist_ok=True)
            for fuente_nombre, img in items:
                nombre_salida = f"{fuente_nombre}__{img.name}"
                shutil.copy2(img, dest / nombre_salida)
                resumen_fuentes[fuente_nombre] += 1

        totales[clase] = {"train": len(train_imgs), "val": len(val_imgs)}
        print(f"  {clase:10} -> train: {len(train_imgs):4} | val: {len(val_imgs):4}")

    print(f"\n  Dataset guardado en: {DATASET_DIR}")
    return totales, resumen_fuentes


def entrenar():
    print("\n" + "=" * 55)
    print("  Iniciando entrenamiento YOLOv8n-cls")
    print("=" * 55)
    print(f"  Epocas   : {EPOCHS}")
    print(f"  Img size : {IMG_SIZE}x{IMG_SIZE}")
    print(f"  Batch    : {BATCH}")
    print("  Device   : CPU")
    print("=" * 55)

    model = YOLO(MODELO_BASE)

    results = model.train(
        data=str(DATASET_DIR),
        epochs=EPOCHS,
        imgsz=IMG_SIZE,
        batch=BATCH,
        device="cpu",
        name=RUN_NAME,
        exist_ok=True,
        patience=20,
        optimizer="Adam",
        lr0=0.001,
        dropout=0.3,
        verbose=True,
        plots=True,
    )

    posibles = list(Path(".").rglob(f"{RUN_NAME}/weights/best.pt"))
    if posibles:
        mejor_modelo = posibles[0]
        shutil.copy2(mejor_modelo, "modelo_cafe.pt")
        print(f"\nModelo guardado como: modelo_cafe.pt (fuente: {mejor_modelo})")
    else:
        print("\n[!] No se encontro best.pt. Revisa la carpeta runs/")

    return results


def main():
    print("=" * 55)
    print("  ENTRENAMIENTO - Detector de Granos de Cafe")
    print("=" * 55)

    totales, resumen_fuentes = preparar_dataset()
    total_imagenes = sum(v["train"] + v["val"] for v in totales.values())

    if total_imagenes == 0:
        print("\n[!] No hay imagenes suficientes para entrenar.")
        print("    Revisa data/imagenes_crop y data/etiquetado_manual/crops")
        return

    print("\nResumen por fuente usada en dataset:")
    for fuente, cantidad in resumen_fuentes.items():
        print(f"  - {fuente:18}: {cantidad:4} imagenes")

    print(f"\nTotal de imagenes para entrenamiento: {total_imagenes}")

    entrenar()

    print("\n" + "=" * 55)
    print("  Entrenamiento completado")
    print("  Modelo actualizado en modelo_cafe.pt")
    print("=" * 55)


if __name__ == "__main__":
    main()
