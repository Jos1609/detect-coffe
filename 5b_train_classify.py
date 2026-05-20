"""
PASO 5b: Entrenamiento YOLO de Clasificación Experta (Clasificador de Café)
========================================================================

Entrena un clasificador experto de café usando recortes individuales de granos:
  - data/etiquetado_manual/crops
  - data/imagenes_crop (de recorte manual)

Salida:
  modelo_cafe_classify.pt
"""

from __future__ import annotations

import argparse
import os
import random
import shutil
from pathlib import Path

from ultralytics import YOLO

# Configuración de rutas
SOURCE_CROPS_1 = Path("data/etiquetado_manual/crops")
SOURCE_CROPS_2 = Path("data/imagenes_crop")
DATASET_DIR = Path("data/classify_dataset")
MODEL_OUTPUT = "modelo_cafe_classify.pt"

# Clases esperadas
CLASES = ["sano", "con_broca", "coco"]


def preparar_dataset(val_split: float = 0.20):
    print("=" * 60)
    print("  PREPARANDO DATASET DE CLASIFICACIÓN EXPERTA DE CAFÉ")
    print("=" * 60)
    
    if DATASET_DIR.exists():
        shutil.rmtree(DATASET_DIR)
        
    for split in ["train", "val"]:
        for clase in CLASES:
            (DATASET_DIR / split / clase).mkdir(parents=True, exist_ok=True)

    total_train = 0
    total_val = 0

    for clase in CLASES:
        # Escanear ambas fuentes de recortes
        imagenes = []
        for carpeta_fuente in [SOURCE_CROPS_1 / clase, SOURCE_CROPS_2 / clase]:
            if carpeta_fuente.exists():
                for ext in [".jpg", ".jpeg", ".png", ".bmp", ".webp"]:
                    imagenes.extend(list(carpeta_fuente.glob(f"*{ext}")))
                    imagenes.extend(list(carpeta_fuente.glob(f"*{ext.upper()}")))

        # Filtrar duplicados por nombre de archivo
        imagenes_unicas = {}
        for im in imagenes:
            imagenes_unicas[im.name] = im
        
        lista_imagenes = list(imagenes_unicas.values())
        random.shuffle(lista_imagenes)
        
        if not lista_imagenes:
            print(f"⚠️ Advertencia: No se encontraron recortes para la clase '{clase}'.")
            continue
            
        split_idx = int(len(lista_imagenes) * (1 - val_split))
        train_ims = lista_imagenes[:split_idx]
        val_ims = lista_imagenes[split_idx:]
        
        print(f"  📂 Clase '{clase:10s}': {len(train_ims):4d} para entrenamiento | {len(val_ims):4d} para validación")
        
        for im in train_ims:
            shutil.copy2(im, DATASET_DIR / "train" / clase / im.name)
            total_train += 1
        for im in val_ims:
            shutil.copy2(im, DATASET_DIR / "val" / clase / im.name)
            total_val += 1

    print("-" * 60)
    print(f"  Resumen: {total_train} imágenes de train | {total_val} de val | Total: {total_train + total_val}")
    print("=" * 60)


def entrenar(epochs: int = 50, imgsz: int = 224, batch: int = 32, device: str = "cpu"):
    print("\n" + "=" * 60)
    print("  INICIANDO ENTRENAMIENTO DEL CLASIFICADOR EXPERTO DE CAFÉ")
    print("=" * 60)
    print(f"  Épocas     : {epochs}")
    print(f"  Img size   : {imgsz}")
    print(f"  Batch      : {batch}")
    print(f"  Device     : {device}")
    print("=" * 60)
    
    # Cargar modelo base preentrenado de clasificación
    model = YOLO("yolov8n-cls.pt")
    
    # Entrenar con hiperparámetros robustos y data augmentation avanzada
    model.train(
        data=str(DATASET_DIR.resolve()),
        epochs=epochs,
        imgsz=imgsz,
        batch=batch,
        device=device,
        project="runs/classify",
        name="cafe_classifier",
        exist_ok=True,
        workers=0,
        # Aumentación extrema para clasificación de granos (rotación de 180° es crítica para café)
        degrees=180.0,
        fliplr=0.5,
        flipud=0.5,
        scale=0.20,
        hsv_h=0.015,
        hsv_s=0.5,
        hsv_v=0.4,
        seed=42,
    )
    
    # Buscar el mejor modelo guardado
    posibles = sorted(list(Path("runs/classify").rglob("best.pt")))
    if posibles:
        best_path = posibles[-1]  # El más reciente
        shutil.copy2(best_path, MODEL_OUTPUT)
        print("\n" + "=" * 60)
        print("  🏆 ENTRENAMIENTO COMPLETADO CON ÉXITO")
        print("=" * 60)
        print(f"  Modelo guardado como: {MODEL_OUTPUT}")
        print(f"  Copiado desde:        {best_path}")
        print("=" * 60 + "\n")
    else:
        print("\n❌ Error: No se encontró el archivo best.pt en runs/classify.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--epochs", type=int, default=50, help="Número de épocas de entrenamiento")
    parser.add_argument("--imgsz", type=int, default=224, help="Resolución de las imágenes de entrada")
    parser.add_argument("--batch", type=int, default=32, help="Tamaño de lote (batch size)")
    parser.add_argument("--device", default="cpu", help="Dispositivo para entrenar (cpu, cuda, mps)")
    parser.add_argument("--val-split", type=float, default=0.20, help="Porcentaje de validación (0.0 a 0.5)")
    args = parser.parse_args()
    
    preparar_dataset(val_split=args.val_split)
    entrenar(epochs=args.epochs, imgsz=args.imgsz, batch=args.batch, device=args.device)


if __name__ == "__main__":
    main()
