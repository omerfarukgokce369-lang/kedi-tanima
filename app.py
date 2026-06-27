"""Kedi Tanıma Web Uygulaması — Flask sunucusu."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_from_directory
from werkzeug.utils import secure_filename

from services.cat_analyzer import analyze_image, load_category_data

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "uploads"
DATA_FILE = BASE_DIR / "data" / "cats.json"
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16 MB

UPLOAD_DIR.mkdir(exist_ok=True)
DATA_FILE.parent.mkdir(exist_ok=True)


def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def load_cats() -> list[dict]:
    if not DATA_FILE.exists():
        return []
    with open(DATA_FILE, encoding="utf-8") as f:
        return json.load(f)


def save_cats(cats: list[dict]) -> None:
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(cats, f, ensure_ascii=False, indent=2)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/uploads/<filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOAD_DIR, filename)


@app.route("/api/analyze", methods=["POST"])
def analyze():
    if "photo" not in request.files:
        return jsonify({"success": False, "error": "Fotoğraf seçilmedi."}), 400

    file = request.files["photo"]
    if not file or file.filename == "":
        return jsonify({"success": False, "error": "Dosya boş."}), 400

    if not allowed_file(file.filename):
        return jsonify({"success": False, "error": "Geçersiz dosya türü. PNG, JPG, WEBP kullanın."}), 400

    ext = file.filename.rsplit(".", 1)[1].lower()
    unique_name = f"{uuid.uuid4().hex}.{ext}"
    save_path = UPLOAD_DIR / unique_name
    file.save(save_path)

    result = analyze_image(save_path)
    if not result.get("success"):
        save_path.unlink(missing_ok=True)
        return jsonify(result), 422

    cat_record = {
        "id": uuid.uuid4().hex,
        "filename": unique_name,
        "original_name": secure_filename(file.filename),
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
        **{k: v for k, v in result.items() if k != "success"},
    }

    cats = load_cats()
    cats.append(cat_record)
    save_cats(cats)

    return jsonify({"success": True, "cat": cat_record})


@app.route("/api/categories", methods=["GET"])
def list_categories():
    return jsonify({"success": True, "categories": load_category_data()})


@app.route("/api/cats", methods=["GET"])
def list_cats():
    cats = load_cats()
    sort_by = request.args.get("sort", "uploaded_at")
    order = request.args.get("order", "desc")
    category_filter = request.args.get("category", "")

    if category_filter:
        cats = [c for c in cats if c.get("category") == category_filter]

    sort_keys = {
        "uploaded_at": lambda c: c.get("uploaded_at", ""),
        "age": lambda c: c.get("estimated_age_years", 0),
        "breed": lambda c: c.get("breed_name_tr", "").lower(),
        "confidence": lambda c: c.get("confidence", 0),
        "avg_age": lambda c: c.get("avg_age_years", 0),
        "category": lambda c: c.get("category_label", "").lower(),
        "weight": lambda c: c.get("estimated_weight_kg", 0),
        "health": lambda c: c.get("health_checkups_per_year", 0),
    }

    key_fn = sort_keys.get(sort_by, sort_keys["uploaded_at"])
    reverse = order != "asc"
    cats_sorted = sorted(cats, key=key_fn, reverse=reverse)

    for rank, cat in enumerate(cats_sorted, start=1):
        cat["rank"] = rank

    return jsonify({"success": True, "cats": cats_sorted, "total": len(cats_sorted)})


@app.route("/api/cats/<cat_id>", methods=["DELETE"])
def delete_cat(cat_id: str):
    cats = load_cats()
    target = next((c for c in cats if c["id"] == cat_id), None)
    if not target:
        return jsonify({"success": False, "error": "Kedi bulunamadı."}), 404

    (UPLOAD_DIR / target["filename"]).unlink(missing_ok=True)
    cats = [c for c in cats if c["id"] != cat_id]
    save_cats(cats)
    return jsonify({"success": True})


@app.route("/api/cats", methods=["DELETE"])
def clear_cats():
    cats = load_cats()
    for cat in cats:
        (UPLOAD_DIR / cat["filename"]).unlink(missing_ok=True)
    save_cats([])
    return jsonify({"success": True})


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
