"""
Inferencia compartida para el detector de granos.

Prioriza un modelo YOLO de deteccion completa si existe:
    modelo_cafe_detect.pt

Si todavia no existe, puede caer al clasificador legado:
    modelo_cafe.pt
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import cv2
import numpy as np

def _runtime_root() -> Path:
    if "CAFE_APP_ROOT" in os.environ:
        return Path(os.environ["CAFE_APP_ROOT"]).resolve()
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


RUNTIME_ROOT = _runtime_root()

if "YOLO_CONFIG_DIR" not in os.environ:
    os.environ["YOLO_CONFIG_DIR"] = str((RUNTIME_ROOT / "web" / "storage").resolve())

from ultralytics import YOLO

DETECT_MODEL_PATH = RUNTIME_ROOT / "modelo_cafe_detect.pt"
CLASSIFY_MODEL_PATH = RUNTIME_ROOT / "modelo_cafe_classify.pt"
CLASSIFY_MODEL_FALLBACK = RUNTIME_ROOT / "modelo_cafe.pt"

# Con el detector puro, 0.20 recupera mejor los granos faltantes
# sin disparar el ruido que metia el flujo legacy.
CONF_MINIMA = 0.20
DETECT_IMGSZ = 1280
DETECT_IOU = 0.30
DETECT_MAX_DET = 800
DETECT_AGNOSTIC_NMS = True
DETECT_TILE_SIZE = 960
DETECT_TILE_OVERLAP = 0.18
DEDUP_IOU = 0.30
DEDUP_CONTAINMENT = 0.65
DETECT_USE_CONTRAST_PASS = True
CLASSIFY_MINIMA = 0.35
BOX_MARGIN = 10

COLORES_BGR = {
    "sano": (50, 205, 50),
    "con_broca": (0, 0, 255),
    "coco": (0, 215, 255),
}

COLORES_HEX = {
    "sano": "#27ae60",
    "con_broca": "#e74c3c",
    "coco": "#f1c40f",
}

ETIQUETAS = {
    "sano": "SANO",
    "con_broca": "BROCA",
    "coco": "COCO",
}


def cargar_modelo():
    # 1. Buscar clasificador
    classifier = None
    if CLASSIFY_MODEL_PATH.exists():
        classifier = YOLO(str(CLASSIFY_MODEL_PATH))
    elif CLASSIFY_MODEL_FALLBACK.exists():
        classifier = YOLO(str(CLASSIFY_MODEL_FALLBACK))

    # 2. Buscar detector
    detector = None
    if DETECT_MODEL_PATH.exists():
        detector = YOLO(str(DETECT_MODEL_PATH))

    if detector and classifier:
        return {"detector": detector, "classifier": classifier}, "hybrid"
    elif detector:
        return {"detector": detector, "classifier": None}, "detect_only"
    elif classifier:
        return classifier, "classify"
    raise FileNotFoundError("No se encontro ningun modelo detector o clasificador.")


def ordenar_puntos(pts: np.ndarray) -> np.ndarray:
    rect = np.zeros((4, 2), dtype=np.float32)
    s = pts.sum(axis=1)
    diff = np.diff(pts, axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def recorte_rotado_desde_caja(frame: np.ndarray, x1: int, y1: int, x2: int, y2: int):
    alto, ancho = frame.shape[:2]
    rx1 = max(0, x1 - BOX_MARGIN)
    ry1 = max(0, y1 - BOX_MARGIN)
    rx2 = min(ancho, x2 + BOX_MARGIN)
    ry2 = min(alto, y2 + BOX_MARGIN)
    roi = frame[ry1:ry2, rx1:rx2]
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
        bx, by, bw, bh = cv2.boundingRect(cnt)
        centro = np.array([bx + bw / 2.0, by + bh / 2.0], dtype=np.float32)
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


def clasificar_recorte(classifier, frame: np.ndarray, x1: int, y1: int, x2: int, y2: int):
    if classifier is None:
        return None, 0.0
    recorte = recorte_rotado_desde_caja(frame, x1, y1, x2, y2)
    if recorte.size == 0:
        return None, 0.0
    results = classifier(recorte, verbose=False)
    probs = results[0].probs
    clase_id = int(probs.top1)
    confianza = float(probs.top1conf)
    clase_str = classifier.names[clase_id]
    return clase_str, confianza


def dibujar_deteccion(frame: np.ndarray, clase: str, conf: float, x1: int, y1: int, x2: int, y2: int):
    color = COLORES_BGR.get(clase, (200, 200, 200))
    # Dibujar solo el rectángulo para que la imagen de granos de café sea súper clara
    cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)


def calcular_iou_xyxy(box_a, box_b):
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)
    iw = max(0, ix2 - ix1)
    ih = max(0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(1, ax2 - ax1) * max(1, ay2 - ay1)
    area_b = max(1, bx2 - bx1) * max(1, by2 - by1)
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def _intersection_area(box_a, box_b) -> int:
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)
    return max(0, ix2 - ix1) * max(0, iy2 - iy1)


def _box_area(box) -> int:
    x1, y1, x2, y2 = box
    return max(1, x2 - x1) * max(1, y2 - y1)


def _clip_bbox(x1: int, y1: int, x2: int, y2: int, width: int, height: int):
    return (
        max(0, min(int(x1), width - 1)),
        max(0, min(int(y1), height - 1)),
        max(1, min(int(x2), width)),
        max(1, min(int(y2), height)),
    )


def _generar_tiles(frame: np.ndarray):
    height, width = frame.shape[:2]
    if width <= DETECT_TILE_SIZE and height <= DETECT_TILE_SIZE:
        return []

    paso = max(128, int(round(DETECT_TILE_SIZE * (1.0 - DETECT_TILE_OVERLAP))))
    xs = list(range(0, max(1, width - DETECT_TILE_SIZE + 1), paso))
    ys = list(range(0, max(1, height - DETECT_TILE_SIZE + 1), paso))

    if not xs or xs[-1] != max(0, width - DETECT_TILE_SIZE):
        xs.append(max(0, width - DETECT_TILE_SIZE))
    if not ys or ys[-1] != max(0, height - DETECT_TILE_SIZE):
        ys.append(max(0, height - DETECT_TILE_SIZE))

    tiles = []
    vistos = set()
    for oy in ys:
        for ox in xs:
            x2 = min(width, ox + DETECT_TILE_SIZE)
            y2 = min(height, oy + DETECT_TILE_SIZE)
            key = (ox, oy, x2, y2)
            if key in vistos:
                continue
            vistos.add(key)
            tiles.append(key)
    return tiles


def _realzar_granos_claros(frame: np.ndarray) -> np.ndarray:
    # Mejora el contraste local para que granos claros sobre fondo blanco
    # recuperen borde y textura visibles para el detector.
    lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
    l = clahe.apply(l)
    realzada = cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)

    lut = np.array([min(255, int(((i / 255.0) ** 1.15) * 255.0)) for i in range(256)], dtype=np.uint8)
    return cv2.LUT(realzada, lut)


def _inferir_en_region(detector, classifier, frame: np.ndarray, region: np.ndarray, conf_min: float, offset_x: int = 0, offset_y: int = 0):
    results = detector.predict(
        region,
        conf=conf_min,
        iou=DETECT_IOU,
        imgsz=DETECT_IMGSZ,
        max_det=DETECT_MAX_DET,
        agnostic_nms=DETECT_AGNOSTIC_NMS,
        verbose=False,
    )
    result = results[0]
    names = result.names
    frame_h, frame_w = frame.shape[:2]
    detecciones = []

    for box in result.boxes:
        det_conf = float(box.conf.item())
        rx1, ry1, rx2, ry2 = [int(v) for v in box.xyxy[0].tolist()]
        x1, y1, x2, y2 = _clip_bbox(rx1 + offset_x, ry1 + offset_y, rx2 + offset_x, ry2 + offset_y, frame_w, frame_h)
        if x2 <= x1 or y2 <= y1:
            continue

        clase = None
        conf = det_conf

        if classifier is not None:
            clase_cls, conf_cls = clasificar_recorte(classifier, frame, x1, y1, x2, y2)
            if clase_cls is not None:
                clase = clase_cls
                conf = conf_cls
                if conf < CLASSIFY_MINIMA and det_conf > conf:
                    conf = det_conf
        if clase is None:
            clase_id = int(box.cls.item())
            clase = names[clase_id]

        detecciones.append({"clase": clase, "conf": float(conf), "bbox": (x1, y1, x2, y2)})

    return detecciones


def _deduplicar_detecciones(detecciones: list[dict]):
    if not detecciones:
        return []

    ordenadas = sorted(detecciones, key=lambda det: float(det["conf"]), reverse=True)
    filtradas: list[dict] = []

    for det in ordenadas:
        bbox = tuple(int(v) for v in det["bbox"])
        area_bbox = _box_area(bbox)
        duplicada = False

        for kept in filtradas:
            kept_bbox = tuple(int(v) for v in kept["bbox"])
            iou = calcular_iou_xyxy(bbox, kept_bbox)
            inter = _intersection_area(bbox, kept_bbox)
            containment = inter / max(1, min(area_bbox, _box_area(kept_bbox)))

            if iou >= DEDUP_IOU or containment >= DEDUP_CONTAINMENT:
                duplicada = True
                break

        if not duplicada:
            filtradas.append(det)

    return sorted(filtradas, key=lambda det: tuple(int(v) for v in det["bbox"]))


def predecir_detecciones(models, frame: np.ndarray, conf_min: float):
    detector = models["detector"] if isinstance(models, dict) else models
    classifier = models.get("classifier") if isinstance(models, dict) else None

    detecciones = _inferir_en_region(detector, classifier, frame, frame, conf_min)

    if DETECT_USE_CONTRAST_PASS:
        frame_realzada = _realzar_granos_claros(frame)
        detecciones.extend(_inferir_en_region(detector, classifier, frame, frame_realzada, conf_min))

    for x1, y1, x2, y2 in _generar_tiles(frame):
        tile = frame[y1:y2, x1:x2]
        detecciones.extend(
            _inferir_en_region(detector, classifier, frame, tile, conf_min, offset_x=x1, offset_y=y1)
        )
        if DETECT_USE_CONTRAST_PASS:
            tile_realzada = _realzar_granos_claros(tile)
            detecciones.extend(
                _inferir_en_region(detector, classifier, frame, tile_realzada, conf_min, offset_x=x1, offset_y=y1)
            )

    return _deduplicar_detecciones(detecciones)


def resumir_detecciones(frame: np.ndarray, detecciones: list[dict]):
    conteos = {"sano": 0, "con_broca": 0, "coco": 0}
    confs_validas = []

    for det in detecciones:
        clase = det["clase"]
        conf = float(det["conf"])
        x1, y1, x2, y2 = [int(v) for v in det["bbox"]]
        dibujar_deteccion(frame, clase, conf, x1, y1, x2, y2)
        if clase in conteos:
            conteos[clase] += 1
            confs_validas.append(conf)

    return frame, conteos, confs_validas


def analizar_con_detector(models, frame: np.ndarray, conf_min: float):
    detecciones = predecir_detecciones(models, frame, conf_min)
    return resumir_detecciones(frame, detecciones)
