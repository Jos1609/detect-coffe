from __future__ import annotations

import os
import secrets
import sqlite3
import sys
import uuid
import webbrowser
from datetime import datetime
from functools import wraps
from pathlib import Path
from threading import Timer
from typing import Any

from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename


def runtime_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


PROJECT_ROOT = runtime_root()
os.environ.setdefault("CAFE_APP_ROOT", str(PROJECT_ROOT))

import detect_web
import detector_ia

BASE_DIR = Path(__file__).resolve().parent
STORAGE_DIR = BASE_DIR / "web" / "storage"
APP_STORAGE_DIR = STORAGE_DIR / "internal_app"
UPLOAD_DIR = APP_STORAGE_DIR / "uploads"
RESULT_DIR = APP_STORAGE_DIR / "results"
DB_PATH = STORAGE_DIR / "coffee_system.sqlite"
CREDENTIALS_FILE = STORAGE_DIR / "credenciales_iniciales.txt"
ALLOWED_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
MAX_TESTS_PER_LOT = 3
CONSISTENCY_SPREAD_LIMIT = 12.0
CONSISTENCY_TOTAL_VARIATION_LIMIT = 0.60

CATEGORY_LABELS = {
    "sano": "Sano",
    "con_broca": "Con broca",
    "coco": "Coco",
}

CATEGORY_COLORS = {
    "sano": "#2f9e62",
    "con_broca": "#c64b38",
    "coco": "#a68568",
}


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def ensure_dirs() -> None:
    for path in (STORAGE_DIR, APP_STORAGE_DIR, UPLOAD_DIR, RESULT_DIR):
        path.mkdir(parents=True, exist_ok=True)


def create_app() -> Flask:
    ensure_dirs()
    app = Flask(
        __name__,
        template_folder=str(BASE_DIR / "templates"),
        static_folder=str(BASE_DIR / "static"),
    )
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024
    app.config["SECRET_KEY"] = os.environ.get("CAFE_APP_SECRET_KEY") or secrets.token_hex(32)
    app.config["UPLOAD_DIR"] = str(UPLOAD_DIR)
    app.jinja_env.globals.update(
        category_labels=CATEGORY_LABELS,
        category_colors=CATEGORY_COLORS,
        max_tests_per_lot=MAX_TESTS_PER_LOT,
    )

    with app.app_context():
        init_db()

    register_routes(app)
    app.teardown_appcontext(close_db)
    return app


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        g.db = conn
    return g.db


def close_db(_: BaseException | None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db() -> None:
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    cur = db.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            full_name TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS producers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            document TEXT,
            phone TEXT,
            location TEXT,
            notes TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS lots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            producer_id INTEGER NOT NULL,
            lot_code TEXT NOT NULL UNIQUE,
            reception_date TEXT NOT NULL,
            farm_name TEXT,
            variety TEXT,
            process_type TEXT,
            harvest_year TEXT,
            lot_size_kg REAL,
            status TEXT NOT NULL DEFAULT 'pending',
            notes TEXT,
            legacy_sample_id INTEGER UNIQUE,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (producer_id) REFERENCES producers(id) ON DELETE CASCADE
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS lot_tests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lot_id INTEGER NOT NULL,
            test_number INTEGER NOT NULL,
            image_original_path TEXT,
            image_processed_path TEXT,
            result_json_path TEXT,
            source TEXT,
            total_detected INTEGER NOT NULL DEFAULT 0,
            sano_count INTEGER NOT NULL DEFAULT 0,
            broca_count INTEGER NOT NULL DEFAULT 0,
            coco_count INTEGER NOT NULL DEFAULT 0,
            confidence_avg REAL,
            consistency_note TEXT,
            captured_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (lot_id, test_number),
            FOREIGN KEY (lot_id) REFERENCES lots(id) ON DELETE CASCADE
        )
        """
    )
    cur.execute("CREATE INDEX IF NOT EXISTS idx_lots_producer ON lots(producer_id)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_lot_tests_lot ON lot_tests(lot_id)")

    db.commit()
    migrate_legacy_samples(db)
    ensure_supported_admin(db)
    db.commit()
    db.close()


def migrate_legacy_samples(db: sqlite3.Connection) -> None:
    cur = db.cursor()
    tables = {row["name"] for row in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "samples" not in tables:
        return

    sample_rows = cur.execute(
        """
        SELECT s.*, p.name AS producer_name
        FROM samples s
        INNER JOIN producers p ON p.id = s.producer_id
        ORDER BY s.id
        """
    ).fetchall()

    for sample in sample_rows:
        lot_exists = cur.execute(
            "SELECT id FROM lots WHERE legacy_sample_id = ?",
            (sample["id"],),
        ).fetchone()
        if lot_exists:
            continue

        lot_code = sample["sample_code"] or f"LEG-{sample['id']:04d}"
        timestamp = sample["taken_at"] or sample["created_at"] or now_iso()
        status = "completed" if (sample["sano_count"] + sample["broca_count"] + sample["coco_count"]) > 0 else "pending"
        cur.execute(
            """
            INSERT INTO lots (
                producer_id, lot_code, reception_date, notes, status, legacy_sample_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sample["producer_id"],
                lot_code,
                timestamp,
                f"Migrado desde muestra legacy {sample['sample_code']}. {sample['notes'] or ''}".strip(),
                status,
                sample["id"],
                sample["created_at"] or timestamp,
                sample["updated_at"] or timestamp,
            ),
        )
        lot_id = cur.lastrowid

        total_detected = int(sample["sano_count"] + sample["broca_count"] + sample["coco_count"])
        if total_detected <= 0 and not sample["detection_output_path"]:
            continue

        result_json_rel = storage_relative(sample["detection_output_path"])
        image_rel = storage_relative(sample["preview_image_path"])
        cur.execute(
            """
            INSERT INTO lot_tests (
                lot_id, test_number, image_original_path, image_processed_path, result_json_path, source,
                total_detected, sano_count, broca_count, coco_count, confidence_avg, captured_at, created_at
            ) VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                lot_id,
                image_rel,
                image_rel,
                result_json_rel,
                sample["detection_source"] or "legacy",
                total_detected,
                int(sample["sano_count"]),
                int(sample["broca_count"]),
                int(sample["coco_count"]),
                sample["confidence_avg"],
                sample["completed_at"] or sample["taken_at"] or now_iso(),
                sample["created_at"] or now_iso(),
            ),
        )


def ensure_supported_admin(db: sqlite3.Connection) -> None:
    cur = db.cursor()
    users = cur.execute("SELECT * FROM users ORDER BY id").fetchall()
    supported_users = [user for user in users if is_supported_hash(user["password_hash"])]

    admin_username = os.environ.get("CAFE_ADMIN_USER", "admin").strip() or "admin"
    admin_name = os.environ.get("CAFE_ADMIN_NAME", "Administrador del sistema").strip() or "Administrador del sistema"
    preset_password = os.environ.get("CAFE_ADMIN_PASSWORD", "").strip()
    generated_password = ""

    if not users:
        generated_password = preset_password or secrets.token_urlsafe(12)
        cur.execute(
            """
            INSERT INTO users (username, password_hash, full_name, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (admin_username, generate_password_hash(generated_password), admin_name, now_iso()),
        )
        write_initial_credentials(admin_username, generated_password, created=True, generated=not bool(preset_password))
        return

    if supported_users:
        return

    generated_password = preset_password or secrets.token_urlsafe(12)
    existing_admin = cur.execute(
        "SELECT id FROM users WHERE username = ?",
        (admin_username,),
    ).fetchone()
    if existing_admin:
        cur.execute(
            """
            UPDATE users
            SET password_hash = ?, full_name = ?
            WHERE id = ?
            """,
            (generate_password_hash(generated_password), admin_name, existing_admin["id"]),
        )
    else:
        cur.execute(
            """
            INSERT INTO users (username, password_hash, full_name, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (admin_username, generate_password_hash(generated_password), admin_name, now_iso()),
        )

    write_initial_credentials(admin_username, generated_password, created=False, generated=not bool(preset_password))


def write_initial_credentials(username: str, password: str, *, created: bool, generated: bool) -> None:
    if not password:
        return
    notice = [
        "Sistema interno de analisis de cafe",
        "",
        f"Usuario: {username}",
        f"Contrasena temporal: {password}",
        "",
        "Estas credenciales se generaron para dejar operativo el login local.",
        "Se recomienda cambiar la contrasena despues del primer ingreso.",
        f"Fecha: {now_iso()}",
        f"Accion: {'creacion inicial' if created else 'normalizacion de acceso'}",
        f"Generada automaticamente: {'si' if generated else 'no'}",
    ]
    CREDENTIALS_FILE.write_text("\n".join(notice), encoding="utf-8")


def is_supported_hash(password_hash: str) -> bool:
    return password_hash.startswith("scrypt:") or password_hash.startswith("pbkdf2:")


def verify_password(password_hash: str, plain_password: str) -> bool:
    if not is_supported_hash(password_hash):
        return False
    try:
        return check_password_hash(password_hash, plain_password)
    except ValueError:
        return False


def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if session.get("user_id") is None:
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapped_view


def current_user() -> sqlite3.Row | None:
    user_id = session.get("user_id")
    if not user_id:
        return None
    return get_db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def storage_relative(value: str | None) -> str | None:
    if not value:
        return None
    path = Path(value)
    if not path.is_absolute():
        return value.replace("\\", "/")
    try:
        return path.resolve().relative_to(STORAGE_DIR.resolve()).as_posix()
    except ValueError:
        return value.replace("\\", "/")


def storage_absolute(relative_path: str | None) -> Path | None:
    if not relative_path:
        return None
    candidate = Path(relative_path)
    if candidate.is_absolute():
        return candidate
    return (STORAGE_DIR / candidate).resolve()


def allowed_file(filename: str) -> bool:
    return Path(filename).suffix.lower() in ALLOWED_EXTS


def count_tests_for_lot(lot_id: int) -> int:
    row = get_db().execute("SELECT COUNT(*) AS total FROM lot_tests WHERE lot_id = ?", (lot_id,)).fetchone()
    return int(row["total"])


def lot_status_from_count(test_count: int) -> str:
    return "completed" if test_count >= MAX_TESTS_PER_LOT else "pending"


def update_lot_status(db: sqlite3.Connection, lot_id: int) -> None:
    test_count = db.execute("SELECT COUNT(*) AS total FROM lot_tests WHERE lot_id = ?", (lot_id,)).fetchone()["total"]
    db.execute(
        "UPDATE lots SET status = ?, updated_at = ? WHERE id = ?",
        (lot_status_from_count(int(test_count)), now_iso(), lot_id),
    )


def get_dashboard_metrics() -> dict[str, Any]:
    db = get_db()
    metrics = {
        "producers": db.execute("SELECT COUNT(*) AS total FROM producers").fetchone()["total"],
        "lots": db.execute("SELECT COUNT(*) AS total FROM lots").fetchone()["total"],
        "pending_lots": db.execute("SELECT COUNT(*) AS total FROM lots WHERE status != 'completed'").fetchone()["total"],
        "completed_lots": db.execute("SELECT COUNT(*) AS total FROM lots WHERE status = 'completed'").fetchone()["total"],
        "tests": db.execute("SELECT COUNT(*) AS total FROM lot_tests").fetchone()["total"],
    }
    recent_lots = db.execute(
        """
        SELECT lots.*, producers.name AS producer_name,
               (SELECT COUNT(*) FROM lot_tests WHERE lot_tests.lot_id = lots.id) AS tests_count
        FROM lots
        INNER JOIN producers ON producers.id = lots.producer_id
        ORDER BY lots.updated_at DESC, lots.id DESC
        LIMIT 6
        """
    ).fetchall()
    metrics["recent_lots"] = [decorate_lot_row(row) for row in recent_lots]
    return metrics


def decorate_lot_row(row: sqlite3.Row) -> dict[str, Any]:
    lot = dict(row)
    lot["tests_count"] = int(lot.get("tests_count", 0) or 0)
    lot["tests_progress"] = f"{lot['tests_count']}/{MAX_TESTS_PER_LOT}"
    lot["status_label"] = "Listo" if lot["tests_count"] >= MAX_TESTS_PER_LOT else "Pendiente"
    return lot


def list_producers() -> list[dict[str, Any]]:
    rows = get_db().execute(
        """
        SELECT p.*,
               COUNT(DISTINCT l.id) AS lots_count,
               COUNT(t.id) AS tests_count
        FROM producers p
        LEFT JOIN lots l ON l.producer_id = p.id
        LEFT JOIN lot_tests t ON t.lot_id = l.id
        GROUP BY p.id
        ORDER BY p.created_at DESC, p.id DESC
        """
    ).fetchall()
    return [dict(row) for row in rows]


def get_producer_detail(producer_id: int) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    db = get_db()
    producer = db.execute(
        """
        SELECT p.*,
               COUNT(DISTINCT l.id) AS lots_count,
               COUNT(t.id) AS tests_count
        FROM producers p
        LEFT JOIN lots l ON l.producer_id = p.id
        LEFT JOIN lot_tests t ON t.lot_id = l.id
        WHERE p.id = ?
        GROUP BY p.id
        """,
        (producer_id,),
    ).fetchone()
    if producer is None:
        abort(404)

    lots_rows = db.execute(
        """
        SELECT l.*,
               COUNT(t.id) AS tests_count,
               AVG(t.confidence_avg) AS confidence_avg
        FROM lots l
        LEFT JOIN lot_tests t ON t.lot_id = l.id
        WHERE l.producer_id = ?
        GROUP BY l.id
        ORDER BY l.updated_at DESC, l.id DESC
        """,
        (producer_id,),
    ).fetchall()
    return dict(producer), [decorate_lot_row(row) for row in lots_rows]


def list_lots() -> list[dict[str, Any]]:
    rows = get_db().execute(
        """
        SELECT l.*, p.name AS producer_name,
               COUNT(t.id) AS tests_count,
               AVG(t.confidence_avg) AS confidence_avg
        FROM lots l
        INNER JOIN producers p ON p.id = l.producer_id
        LEFT JOIN lot_tests t ON t.lot_id = l.id
        GROUP BY l.id
        ORDER BY l.updated_at DESC, l.id DESC
        """
    ).fetchall()
    return [decorate_lot_row(row) for row in rows]


def list_completed_results() -> list[dict[str, Any]]:
    lots = []
    for row in get_db().execute(
        """
        SELECT l.*, p.name AS producer_name,
               COUNT(t.id) AS tests_count
        FROM lots l
        INNER JOIN producers p ON p.id = l.producer_id
        LEFT JOIN lot_tests t ON t.lot_id = l.id
        GROUP BY l.id
        HAVING COUNT(t.id) > 0
        ORDER BY l.updated_at DESC, l.id DESC
        """
    ).fetchall():
        summary = compute_lot_summary(row["id"])
        decorated = decorate_lot_row(row)
        decorated["summary"] = summary
        lots.append(decorated)
    return lots


def get_lot_with_details(lot_id: int) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    row = get_db().execute(
        """
        SELECT l.*, p.name AS producer_name, p.document AS producer_document, p.location AS producer_location
        FROM lots l
        INNER JOIN producers p ON p.id = l.producer_id
        WHERE l.id = ?
        """,
        (lot_id,),
    ).fetchone()
    if row is None:
        abort(404)

    tests_rows = get_db().execute(
        """
        SELECT *
        FROM lot_tests
        WHERE lot_id = ?
        ORDER BY test_number ASC, id ASC
        """,
        (lot_id,),
    ).fetchall()

    tests = []
    for test in tests_rows:
        total = int(test["total_detected"] or 0)
        percentages = {
            "sano": percentage(test["sano_count"], total),
            "con_broca": percentage(test["broca_count"], total),
            "coco": percentage(test["coco_count"], total),
        }
        test_dict = dict(test)
        test_dict["total_detected"] = total
        test_dict["percentages"] = percentages
        test_dict["processed_image_url"] = media_url(test["image_processed_path"])
        test_dict["original_image_url"] = media_url(test["image_original_path"])
        test_dict["result_json_url"] = media_url(test["result_json_path"])
        tests.append(test_dict)

    lot = decorate_lot_row(row)
    summary = compute_lot_summary(lot_id, tests)
    return lot, tests, summary


def percentage(value: int | float, total: int | float) -> float:
    if not total:
        return 0.0
    return round((float(value) / float(total)) * 100.0, 2)


def compute_lot_summary(lot_id: int, tests: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    if tests is None:
        test_rows = get_db().execute(
            """
            SELECT *
            FROM lot_tests
            WHERE lot_id = ?
            ORDER BY test_number ASC, id ASC
            """,
            (lot_id,),
        ).fetchall()
        tests = []
        for test in test_rows:
            total = int(test["total_detected"] or 0)
            tests.append(
                {
                    **dict(test),
                    "total_detected": total,
                    "percentages": {
                        "sano": percentage(test["sano_count"], total),
                        "con_broca": percentage(test["broca_count"], total),
                        "coco": percentage(test["coco_count"], total),
                    },
                }
            )

    tests_count = len(tests)
    ready = tests_count == MAX_TESTS_PER_LOT
    counts_avg = {key: 0.0 for key in CATEGORY_LABELS}
    pct_avg = {key: 0.0 for key in CATEGORY_LABELS}
    variation = {key: None for key in CATEGORY_LABELS}
    total_counts = [int(test["total_detected"]) for test in tests]

    if tests_count:
        for key in CATEGORY_LABELS:
            field_name = {"sano": "sano_count", "con_broca": "broca_count", "coco": "coco_count"}[key]
            counts_values = [int(test[field_name]) for test in tests]
            pct_values = [float(test["percentages"][key]) for test in tests]
            counts_avg[key] = round(sum(counts_values) / tests_count, 2)
            global_total = sum(total_counts)
            pct_avg[key] = percentage(sum(counts_values), global_total) if global_total > 0 else 0.0
            variation[key] = round(max(pct_values) - min(pct_values), 2)

    consistent = False
    consistency_message = "Aun faltan pruebas para emitir el resultado final del lote."
    total_variation_ratio = None
    dynamic_spread_limit = CONSISTENCY_SPREAD_LIMIT
    consistency_details: list[str] = []
    if ready:
        mean_total = sum(total_counts) / max(1, len(total_counts))
        total_variation_ratio = (
            (max(total_counts) - min(total_counts)) / mean_total if mean_total else 0.0
        )
        total_beans = sum(total_counts)
        dynamic_spread_limit = CONSISTENCY_SPREAD_LIMIT * 2.0 if total_beans < 45 else CONSISTENCY_SPREAD_LIMIT
        spread_failures = [
            f"{CATEGORY_LABELS[key]} ({variation[key]} pts > {round(dynamic_spread_limit, 2)} pts)"
            for key in CATEGORY_LABELS
            if (variation[key] or 0.0) > dynamic_spread_limit
        ]
        total_variation_failed = total_variation_ratio > CONSISTENCY_TOTAL_VARIATION_LIMIT
        consistent = not spread_failures and not total_variation_failed
        if consistent:
            consistency_message = (
                "Las tres pruebas son consistentes con la regla global por suma de granos. "
                "El analisis final del lote se considera confiable."
            )
        else:
            if spread_failures:
                consistency_details.append(
                    "La dispersion entre fotos excede el margen permitido en: " + ", ".join(spread_failures) + "."
                )
            if total_variation_failed:
                consistency_details.append(
                    "La variacion del volumen total entre fotos "
                    f"({round(total_variation_ratio * 100.0, 2)}%) supera el limite relajado de "
                    f"{round(CONSISTENCY_TOTAL_VARIATION_LIMIT * 100.0, 2)}%."
                )
            consistency_message = " ".join(
                [
                    "Las tres pruebas no pasaron la validacion de consistencia con la regla global por suma de granos.",
                    *consistency_details,
                    "Conviene revisar la toma de muestras antes de confiar en este analisis final.",
                ]
            )

    dominant_category = max(pct_avg.items(), key=lambda item: item[1])[0] if tests_count else None
    lot_projection = None
    lot_row = get_db().execute("SELECT lot_size_kg FROM lots WHERE id = ?", (lot_id,)).fetchone()
    if lot_row and lot_row["lot_size_kg"] and ready:
        lot_projection = {
            "lot_size_kg": float(lot_row["lot_size_kg"]),
            "percentages": pct_avg,
        }

    return {
        "tests_count": tests_count,
        "tests_progress": f"{tests_count}/{MAX_TESTS_PER_LOT}",
        "ready": ready,
        "counts_avg": counts_avg,
        "percentages_avg": pct_avg,
        "variation": variation,
        "consistent": consistent,
        "consistency_message": consistency_message,
        "consistency_details": consistency_details,
        "dynamic_spread_limit": round(dynamic_spread_limit, 2),
        "global_total_detected": sum(total_counts),
        "dominant_category": dominant_category,
        "total_variation_ratio": round(total_variation_ratio * 100.0, 2) if total_variation_ratio is not None else None,
        "lot_projection": lot_projection,
    }


def media_url(relative_path: str | None) -> str | None:
    if not relative_path:
        return None
    return url_for("media_file", rel_path=relative_path)


def create_producer_from_form() -> tuple[bool, str | None]:
    name = request.form.get("name", "").strip()
    document = request.form.get("document", "").strip()
    phone = request.form.get("phone", "").strip()
    location = request.form.get("location", "").strip()
    notes = request.form.get("notes", "").strip()

    if not name:
        return False, "El nombre del productor es obligatorio."

    timestamp = now_iso()
    db = get_db()
    db.execute(
        """
        INSERT INTO producers (name, document, phone, location, notes, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (name, document or None, phone or None, location or None, notes or None, timestamp, timestamp),
    )
    db.commit()
    return True, None


def create_lot_from_form(producer_id_override: int | None = None) -> tuple[bool, str | None]:
    producer_id = str(producer_id_override) if producer_id_override is not None else request.form.get("producer_id", "").strip()
    reception_date = request.form.get("reception_date", "").strip()
    farm_name = request.form.get("farm_name", "").strip()
    variety = request.form.get("variety", "").strip()
    process_type = request.form.get("process_type", "").strip()
    harvest_year = request.form.get("harvest_year", "").strip()
    notes = request.form.get("notes", "").strip()
    lot_size_kg_raw = request.form.get("lot_size_kg", "").strip()

    if not producer_id or not producer_id.isdigit():
        return False, "Debes seleccionar un productor valido."
    if not reception_date:
        return False, "La fecha de recepcion del lote es obligatoria."

    lot_size_kg = None
    if lot_size_kg_raw:
        try:
            lot_size_kg = float(lot_size_kg_raw)
        except ValueError:
            return False, "El peso total del lote debe ser numerico."

    db = get_db()
    last_lot = db.execute("SELECT MAX(id) as max_id FROM lots").fetchone()
    next_id = (last_lot["max_id"] or 0) + 1
    lot_code = f"LOTE-{next_id:05d}"

    timestamp = now_iso()
    db.execute(
        """
        INSERT INTO lots (
            producer_id, lot_code, reception_date, farm_name, variety, process_type, harvest_year,
            lot_size_kg, status, notes, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)
        """,
        (
            int(producer_id),
            lot_code,
            reception_date,
            farm_name or None,
            variety or None,
            process_type or None,
            harvest_year or None,
            lot_size_kg,
            notes or None,
            timestamp,
            timestamp,
        ),
    )
    db.commit()
    return True, None


def run_detection_for_lot(lot_id: int, upload) -> tuple[bool, str | None]:
    if upload is None or upload.filename == "":
        return False, "Debes subir una imagen para registrar la prueba."
    if not allowed_file(upload.filename):
        return False, "Formato de archivo no permitido."

    db = get_db()
    lot = db.execute(
        """
        SELECT l.*, p.name AS producer_name
        FROM lots l
        INNER JOIN producers p ON p.id = l.producer_id
        WHERE l.id = ?
        """,
        (lot_id,),
    ).fetchone()
    if lot is None:
        return False, "El lote no existe."

    existing_tests = count_tests_for_lot(lot_id)
    if existing_tests >= MAX_TESTS_PER_LOT:
        return False, "Este lote ya tiene sus 3 pruebas registradas."

    token = uuid.uuid4().hex[:12]
    safe_name = secure_filename(upload.filename) or f"lote_{lot_id}_prueba_{existing_tests + 1}.jpg"
    upload_name = f"{token}_{safe_name}"
    result_image_name = f"{token}_resultado.jpg"
    result_json_name = f"{token}_resultado.json"
    upload_rel = f"internal_app/uploads/{upload_name}"
    result_image_rel = f"internal_app/results/{result_image_name}"
    result_json_rel = f"internal_app/results/{result_json_name}"
    upload_path = STORAGE_DIR / upload_rel
    result_image_path = STORAGE_DIR / result_image_rel
    result_json_path = STORAGE_DIR / result_json_rel

    upload.save(upload_path)
    model, model_mode = detector_ia.cargar_modelo()

    try:
        result = detect_web.procesar_archivo(
            input_path=upload_path,
            output_json=result_json_path,
            output_image=result_image_path,
            sample_id=str(lot_id),
            sample_code=lot["lot_code"],
            producer_name=lot["producer_name"],
            source="internal_app",
            model=model,
            model_mode=model_mode,
            confidence=detector_ia.CONF_MINIMA,
        )
    except Exception as exc:
        upload_path.unlink(missing_ok=True)
        result_image_path.unlink(missing_ok=True)
        result_json_path.unlink(missing_ok=True)
        return False, f"No se pudo procesar la imagen: {exc}"

    counts = result["counts"]
    next_test = existing_tests + 1
    timestamp = now_iso()
    db.execute(
        """
        INSERT INTO lot_tests (
            lot_id, test_number, image_original_path, image_processed_path, result_json_path, source,
            total_detected, sano_count, broca_count, coco_count, confidence_avg, captured_at, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            lot_id,
            next_test,
            upload_rel,
            result_image_rel,
            result_json_rel,
            "internal_app",
            int(result["total_detected"]),
            int(counts["sano"]),
            int(counts["con_broca"]),
            int(counts["coco"]),
            float(result["average_confidence"]),
            result["captured_at"],
            timestamp,
        ),
    )
    update_lot_status(db, lot_id)
    db.commit()
    return True, None


def register_routes(flask_app: Flask) -> None:
    @flask_app.context_processor
    def inject_layout_context() -> dict[str, Any]:
        user = current_user()
        return {
            "current_user": dict(user) if user else None,
        }

    @flask_app.get("/login")
    def login():
        if session.get("user_id"):
            return redirect(url_for("dashboard"))
        return render_template("login.html")

    @flask_app.post("/login")
    def login_post():
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()

        if user is None or not verify_password(user["password_hash"], password):
            flash("Usuario o contrasena incorrectos.", "error")
            return render_template("login.html"), 401

        session.clear()
        session["user_id"] = user["id"]
        next_url = request.args.get("next") or url_for("dashboard")
        flash(f"Bienvenido, {user['full_name']}.", "success")
        return redirect(next_url)

    @flask_app.post("/logout")
    @login_required
    def logout():
        session.clear()
        flash("Sesion cerrada correctamente.", "success")
        return redirect(url_for("login"))

    @flask_app.get("/")
    @login_required
    def root():
        return redirect(url_for("dashboard"))

    @flask_app.get("/dashboard")
    @login_required
    def dashboard():
        return render_template("dashboard.html", metrics=get_dashboard_metrics())

    @flask_app.route("/producers", methods=["GET", "POST"])
    @login_required
    def producers():
        if request.method == "POST":
            ok, error = create_producer_from_form()
            if ok:
                flash("Productor registrado correctamente.", "success")
                return redirect(url_for("producers"))
            flash(error, "error")

        return render_template("producers.html", producers=list_producers())

    @flask_app.route("/producers/<int:producer_id>", methods=["GET", "POST"])
    @login_required
    def producer_detail(producer_id: int):
        if request.method == "POST":
            ok, error = create_lot_from_form(producer_id)
            if ok:
                flash("Lote registrado correctamente.", "success")
                return redirect(url_for("producer_detail", producer_id=producer_id))
            flash(error, "error")

        producer, lots = get_producer_detail(producer_id)
        return render_template(
            "producer_detail.html",
            producer=producer,
            producer_lots=lots,
        )

    @flask_app.route("/lots", methods=["GET", "POST"])
    @login_required
    def lots():
        flash("La gestion principal de lotes ahora vive dentro de cada productor.", "success")
        return redirect(url_for("producers"))

    @flask_app.get("/lots/<int:lot_id>")
    @login_required
    def lot_detail(lot_id: int):
        lot, tests, summary = get_lot_with_details(lot_id)
        return render_template("lot_detail.html", lot=lot, tests=tests, summary=summary)

    @flask_app.post("/lots/<int:lot_id>/tests")
    @login_required
    def lot_add_test(lot_id: int):
        ok, error = run_detection_for_lot(lot_id, request.files.get("image"))
        if ok:
            flash("Prueba registrada y procesada correctamente.", "success")
        else:
            flash(error, "error")
        return redirect(url_for("lot_detail", lot_id=lot_id))


    @flask_app.route("/account/password", methods=["GET", "POST"])
    @login_required
    def account_password():
        user = current_user()
        if request.method == "POST":
            current_password = request.form.get("current_password", "")
            new_password = request.form.get("new_password", "")
            confirm_password = request.form.get("confirm_password", "")

            if not verify_password(user["password_hash"], current_password):
                flash("La contrasena actual no coincide.", "error")
            elif len(new_password) < 8:
                flash("La nueva contrasena debe tener al menos 8 caracteres.", "error")
            elif new_password != confirm_password:
                flash("La confirmacion de la contrasena no coincide.", "error")
            else:
                db = get_db()
                db.execute(
                    "UPDATE users SET password_hash = ? WHERE id = ?",
                    (generate_password_hash(new_password), user["id"]),
                )
                db.commit()
                flash("Contrasena actualizada correctamente.", "success")
                return redirect(url_for("account_password"))

        return render_template("account_password.html")

    @flask_app.get("/media/<path:rel_path>")
    @login_required
    def media_file(rel_path: str):
        safe_path = storage_absolute(rel_path)
        if safe_path is None:
            abort(404)
        try:
            safe_path.relative_to(STORAGE_DIR.resolve())
        except ValueError:
            abort(404)
        if not safe_path.exists():
            abort(404)
        return send_file(safe_path)


def open_browser(url: str) -> None:
    try:
        webbrowser.open(url)
    except Exception:
        pass


def run_server(*, open_browser_on_start: bool = False, port: int = 8010) -> None:
    url = f"http://127.0.0.1:{port}/login"
    if open_browser_on_start:
        Timer(1.2, open_browser, args=(url,)).start()
    app.run(host="127.0.0.1", port=port, debug=False)


app = create_app()


if __name__ == "__main__":
    run_server(open_browser_on_start=True)
