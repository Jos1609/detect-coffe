"""
Deteccion web de granos de cafe.

Uso:
    python detect_web.py --input in.jpg --output-json out.json --output-image out.jpg
"""

import argparse
import json
import os
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

if "YOLO_CONFIG_DIR" not in os.environ:
    os.environ["YOLO_CONFIG_DIR"] = str(Path(__file__).resolve().parent / "web" / "storage")

from ultralytics import YOLO

MODELO_PATH = "modelo_cafe.pt"
MIN_AREA_GRANO = 700
MAX_AREA_FRAC = 0.60

COLORES_BGR = {
    "sano": (50, 205, 50),
    "con_broca": (0, 60, 255),
    "coco": (200, 200, 200),
}

ETIQUETAS = {
    "sano": "SANO",
    "con_broca": "BROCA",
    "coco": "COCO",
}


def detectar_granos(frame: np.ndarray):
    alto, ancho = frame.shape[:2]
    area_total = alto * ancho
    min_area = max(MIN_AREA_GRANO, int(area_total * 0.00008))

    def extraer_granos(mask: np.ndarray):
        contornos, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        granos_local = []
        for cnt in contornos:
            x, y, w, h = cv2.boundingRect(cnt)
            if w > ancho * 0.85 or h > alto * 0.85:
                continue
            area = w * h
            if area < min_area:
                continue
            if area > area_total * MAX_AREA_FRAC:
                continue
            granos_local.append((x, y, w, h))
        return granos_local

    lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
    l = clahe.apply(l)
    normalizada = cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)

    gray = cv2.cvtColor(normalizada, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)

    thresh_adapt = cv2.adaptiveThreshold(
        blur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 41, 6
    )
    _, thresh_otsu = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    thresh = cv2.bitwise_or(thresh_adapt, thresh_otsu)
    kernel = np.ones((5, 5), np.uint8)
    thresh = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel, iterations=2)
    thresh = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, kernel, iterations=1)
    thresh_legacy = cv2.adaptiveThreshold(
        cv2.GaussianBlur(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (7, 7), 0),
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        51,
        10,
    )
    thresh_legacy = cv2.morphologyEx(thresh_legacy, cv2.MORPH_CLOSE, kernel, iterations=3)
    thresh_legacy = cv2.morphologyEx(thresh_legacy, cv2.MORPH_OPEN, kernel, iterations=1)

    borde = 10
    for mask in (thresh, thresh_legacy):
        mask[:borde, :] = 0
        mask[-borde:, :] = 0
        mask[:, :borde] = 0
        mask[:, -borde:] = 0

    granos_nuevo = extraer_granos(thresh)
    granos_legacy = extraer_granos(thresh_legacy)
    return granos_nuevo if len(granos_nuevo) >= len(granos_legacy) else granos_legacy


def ordenar_puntos(pts: np.ndarray) -> np.ndarray:
    rect = np.zeros((4, 2), dtype=np.float32)
    s = pts.sum(axis=1)
    diff = np.diff(pts, axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def recorte_rotado_desde_caja(frame: np.ndarray, x: int, y: int, w: int, h: int):
    margen = 10
    alto, ancho = frame.shape[:2]
    x1 = max(0, x - margen)
    y1 = max(0, y - margen)
    x2 = min(ancho, x + w + margen)
    y2 = min(alto, y + h + margen)
    roi = frame[y1:y2, x1:x2]
    if roi.size == 0:
        return roi

    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    _, thresh = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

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
        rx, ry, rw, rh = cv2.boundingRect(cnt)
        centro = np.array([rx + rw / 2.0, ry + rh / 2.0], dtype=np.float32)
        dist = np.linalg.norm(centro - centro_roi)
        return area - dist * 4.0

    cnt = max(contornos, key=puntaje_contorno)
    if len(cnt) < 5:
        return roi

    rect = cv2.minAreaRect(cnt)
    (_, _), (rw, rh), _ = rect
    if rw < 2 or rh < 2:
        return roi

    box = cv2.boxPoints(rect)
    box = ordenar_puntos(box)
    out_w = max(1, int(round(max(rw, rh))))
    out_h = max(1, int(round(min(rw, rh))))

    destino = np.array(
        [[0, 0], [out_w - 1, 0], [out_w - 1, out_h - 1], [0, out_h - 1]],
        dtype=np.float32,
    )
    matriz = cv2.getPerspectiveTransform(box.astype(np.float32), destino)
    warp = cv2.warpPerspective(roi, matriz, (out_w, out_h), borderValue=(255, 255, 255))

    if warp.shape[0] > warp.shape[1]:
        warp = cv2.rotate(warp, cv2.ROTATE_90_CLOCKWISE)

    return warp


def clasificar_recorte(model, frame, x, y, w, h):
    recorte = recorte_rotado_desde_caja(frame, x, y, w, h)
    if recorte.size == 0:
        return None, 0.0
    results = model(recorte, verbose=False)
    probs = results[0].probs
    clase_id = int(probs.top1)
    confianza = float(probs.top1conf)
    clase_str = model.names[clase_id]
    return clase_str, confianza


def analizar_imagen(model, image_path: Path, conf_min: float):
    frame = cv2.imread(str(image_path))
    if frame is None:
        raise RuntimeError("No se pudo leer la imagen de entrada.")

    alto, ancho = frame.shape[:2]
    if ancho > 1920 or alto > 1080:
        escala = min(1920 / ancho, 1080 / alto)
        frame = cv2.resize(frame, (0, 0), fx=escala, fy=escala)

    conteos = {"sano": 0, "con_broca": 0, "coco": 0}
    confs_validas = []
    granos = detectar_granos(frame)

    for (x, y, w, h) in granos:
        clase, conf = clasificar_recorte(model, frame, x, y, w, h)
        if clase is None or conf < conf_min:
            cv2.rectangle(frame, (x, y), (x + w, y + h), (80, 80, 80), 2)
            continue

        color = COLORES_BGR.get(clase, (200, 200, 200))
        label = f"{ETIQUETAS.get(clase, clase)} {conf:.0%}"
        cv2.rectangle(frame, (x, y), (x + w, y + h), color, 2)
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
        ty = max(y - 5, th + 5)
        cv2.rectangle(frame, (x, ty - th - 4), (x + tw + 4, ty + 2), color, -1)
        cv2.putText(frame, label, (x + 2, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)

        conteos[clase] += 1
        confs_validas.append(conf)

    promedio = float(sum(confs_validas) / len(confs_validas)) if confs_validas else 0.0
    return frame, conteos, promedio


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-json", required=True)
    parser.add_argument("--output-image", required=True)
    parser.add_argument("--sample-id", default="")
    parser.add_argument("--sample-code", default="")
    parser.add_argument("--producer-name", default="")
    parser.add_argument("--source", default="web")
    parser.add_argument("--confidence", type=float, default=0.50)
    args = parser.parse_args()

    model_path = Path(MODELO_PATH)
    if not model_path.exists():
        raise RuntimeError("No se encontro modelo_cafe.pt")

    model = YOLO(str(model_path))
    frame, conteos, promedio = analizar_imagen(model, Path(args.input), args.confidence)

    output_image = Path(args.output_image)
    output_json = Path(args.output_json)
    output_image.parent.mkdir(parents=True, exist_ok=True)
    output_json.parent.mkdir(parents=True, exist_ok=True)

    cv2.imwrite(str(output_image), frame)

    payload = {
        "sample_id": args.sample_id,
        "sample_code": args.sample_code,
        "producer_name": args.producer_name,
        "captured_at": datetime.now().isoformat(),
        "source": args.source,
        "counts": conteos,
        "total_detected": int(sum(conteos.values())),
        "average_confidence": promedio,
        "preview_image": str(output_image.resolve()),
        "result_saved": True,
    }

    with output_json.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
