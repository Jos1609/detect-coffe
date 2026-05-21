import os
import shutil
from pathlib import Path
from tqdm import tqdm

# Configuración de rutas
DATA_DIR = Path("data/etiquetado_manual")
IMAGES_DIR = DATA_DIR / "images"
LABELS_DIR = DATA_DIR / "labels"
BACKUP_DIR = DATA_DIR / "basura_detectada"

# Umbrales de limpieza
MIN_BOX_SIZE = 0.005  # 0.5% del tamaño de la imagen (granos demasiado pequeños)
IOU_THRESHOLD = 0.85  # Si dos cajas se solapan más del 85%, una es duplicada

def calcular_iou(box1, box2):
    # box = [clase, x, y, w, h] en formato YOLO (normalizado)
    x1, y1, w1, h1 = box1[1:]
    x2, y2, w2, h2 = box2[1:]
    
    # Convertir a coordenadas min/max
    b1_x1, b1_y1 = x1 - w1/2, y1 - h1/2
    b1_x2, b1_y2 = x1 + w1/2, y1 + h1/2
    b2_x1, b2_y1 = x2 - w2/2, y2 - h2/2
    b2_x2, b2_y2 = x2 + w2/2, y2 + h2/2
    
    inter_x1 = max(b1_x1, b2_x1)
    inter_y1 = max(b1_y1, b2_y1)
    inter_x2 = min(b1_x2, b2_x2)
    inter_y2 = min(b1_y2, b2_y2)
    
    inter_area = max(0, inter_x2 - inter_x1) * max(0, inter_y2 - inter_y1)
    area1 = w1 * h1
    area2 = w2 * h2
    union_area = area1 + area2 - inter_area
    
    return inter_area / union_area if union_area > 0 else 0

def limpiar():
    if not IMAGES_DIR.exists() or not LABELS_DIR.exists():
        print(f"Error: No se encontró el dataset en {DATA_DIR}")
        return

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    (BACKUP_DIR / "images").mkdir(exist_ok=True)
    (BACKUP_DIR / "labels").mkdir(exist_ok=True)

    reporte = {"vacias": 0, "corruptas": 0, "duplicados_fijos": 0, "eliminadas": 0}
    
    label_files = list(LABELS_DIR.glob("*.txt"))
    print(f"--- Iniciando limpieza de {len(label_files)} archivos ---")

    for lbl_path in tqdm(label_files):
        motivo_descarte = None
        
        # 1. Buscar imagen correspondiente
        img_extensions = ['.jpg', '.jpeg', '.png', '.webp', '.bmp']
        img_path = None
        for ext in img_extensions:
            test_path = IMAGES_DIR / (lbl_path.stem + ext)
            if test_path.exists():
                img_path = test_path
                break
        
        if not img_path:
            # Etiqueta sin imagen (huérfana)
            lbl_path.unlink()
            continue

        # 2. Analizar contenido de la etiqueta
        try:
            content = lbl_path.read_text().strip()
            if not content:
                motivo_descarte = "etiqueta_vacia"
            else:
                lines = content.splitlines()
                boxes = []
                for line in lines:
                    parts = [float(x) for x in line.split()]
                    if len(parts) == 5:
                        # Validar que no sea un punto o algo diminuto
                        if parts[3] > MIN_BOX_SIZE and parts[4] > MIN_BOX_SIZE:
                            boxes.append(parts)
                
                if not boxes:
                    motivo_descarte = "sin_anotaciones_validas"
                else:
                    # 3. Eliminar cajas duplicadas (IoU alto)
                    final_boxes = []
                    cajas_antes = len(boxes)
                    for box in boxes:
                        es_duplicado = False
                        for existing in final_boxes:
                            if calcular_iou(box, existing) > IOU_THRESHOLD:
                                es_duplicado = True
                                reporte["duplicados_fijos"] += 1
                                break
                        if not es_duplicado:
                            final_boxes.append(box)
                    
                    # Guardar archivo limpio
                    with open(lbl_path, "w") as f:
                        for b in final_boxes:
                            f.write(f"{int(b[0])} {b[1]:.6f} {b[2]:.6f} {b[3]:.6f} {b[4]:.6f}\n")

        except Exception as e:
            print(f"Error procesando {lbl_path.name}: {e}")
            motivo_descarte = "error_lectura"

        # 4. Mover basura detectada
        if motivo_descarte:
            try:
                shutil.move(str(lbl_path), BACKUP_DIR / "labels" / lbl_path.name)
                shutil.move(str(img_path), BACKUP_DIR / "images" / img_path.name)
                reporte["eliminadas"] += 1
            except Exception as e:
                print(f"Error al mover archivos de {lbl_path.stem}: {e}")

    print("\n" + "="*30)
    print("      REPORTE FINAL")
    print("="*30)
    print(f"Imágenes descartadas (movidas): {reporte['eliminadas']}")
    print(f"Cajas duplicadas corregidas:   {reporte['duplicados_fijos']}")
    print(f"Carpeta de respaldo:          {BACKUP_DIR}")
    print("="*30)

if __name__ == "__main__":
    limpiar()
