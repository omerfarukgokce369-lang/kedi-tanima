"""Kedi fotoğraf analiz servisi — ırk tanıma, yaş tahmini ve beslenme bilgisi."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

from PIL import Image

logger = logging.getLogger(__name__)

BREEDS_PATH = Path(__file__).resolve().parent.parent / "data" / "breeds.json"
CATEGORIES_PATH = Path(__file__).resolve().parent.parent / "data" / "categories.json"
MODEL_NAME = "nateraw/vit-base-patch16-224-in21k-finetuned-cats"
DEFAULT_HEALTH_CHECKUPS = {"yavru": 4, "yetiskin": 1, "yasli": 2}
DEFAULT_WEIGHT_KG = [3.0, 6.0]

WILD_BREEDS = {"Bengal", "Egyptian Mau"}
DOMESTIC_BREEDS = {"default", "American Shorthair"}

_processor = None
_model = None
_breed_data: dict[str, Any] | None = None
_category_data: dict[str, Any] | None = None


def load_breed_data() -> dict[str, Any]:
    global _breed_data
    if _breed_data is None:
        with open(BREEDS_PATH, encoding="utf-8") as f:
            _breed_data = json.load(f)
    return _breed_data


def load_category_data() -> dict[str, Any]:
    global _category_data
    if _category_data is None:
        with open(CATEGORIES_PATH, encoding="utf-8") as f:
            _category_data = json.load(f)
    return _category_data


def _load_model():
    global _processor, _model
    if _model is not None:
        return _processor, _model

    import torch
    from transformers import AutoImageProcessor, AutoModelForImageClassification

    logger.info("Model yükleniyor: %s", MODEL_NAME)
    _processor = AutoImageProcessor.from_pretrained(MODEL_NAME)
    _model = AutoModelForImageClassification.from_pretrained(MODEL_NAME)
    _model.eval()
    return _processor, _model


def _normalize_breed_label(label: str) -> str:
    """Model etiketini breeds.json anahtarına dönüştür."""
    label = label.strip()
    mapping = {
        "american_shorthair": "American Shorthair",
        "british_shorthair": "British Shorthair",
        "egyptian_mau": "Egyptian Mau",
        "exotic_shorthair": "Exotic Shorthair",
        "maine_coon": "Maine Coon",
        "russian_blue": "Russian Blue",
    }
    key = label.lower().replace("-", "_").replace(" ", "_")
    if key in mapping:
        return mapping[key]
    return label.replace("_", " ").title()


def _detect_coat_pattern(image: Image.Image) -> dict[str, Any]:
    """Tekir (çizgili) veya Sarman (turuncu) tüy deseni tespiti."""
    rgb = image.convert("RGB").resize((80, 80))
    pixels = list(rgb.getdata())
    w, h = rgb.size

    orange_count = 0
    gray_brown_count = 0
    dark_spot_count = 0

    for r, g, b in pixels:
        if r > 110 and r > g * 1.25 and r > b * 1.15 and g > 50:
            orange_count += 1
        if 60 < r < 180 and 50 < g < 150 and 30 < b < 120 and abs(r - g) < 40:
            gray_brown_count += 1
        if r < 60 and g < 60 and b < 60:
            dark_spot_count += 1

    total = len(pixels)
    orange_ratio = orange_count / total
    gray_ratio = gray_brown_count / total
    spot_ratio = dark_spot_count / total

    gray = rgb.convert("L")
    lum = list(gray.getdata())
    stripe_score = 0.0
    for y in range(h):
        row = lum[y * w : (y + 1) * w]
        if len(row) < 3:
            continue
        diffs = [abs(row[i] - row[i + 1]) for i in range(len(row) - 1)]
        stripe_score += sum(1 for d in diffs if d > 35) / max(len(diffs), 1)
    stripe_score /= h

    if orange_ratio > 0.22:
        return {
            "coat_pattern": "sarman",
            "coat_label": "Sarman",
            "coat_detail": "Turuncu/kızıl tüylü sarman kedi",
        }
    if stripe_score > 0.18 and gray_ratio > 0.2:
        return {
            "coat_pattern": "tekir",
            "coat_label": "Tekir",
            "coat_detail": "Çizgili desenli tekir kedi",
        }
    if orange_ratio > 0.12 and stripe_score > 0.12:
        return {
            "coat_pattern": "tekir_sarman",
            "coat_label": "Tekir / Sarman",
            "coat_detail": "Tekir-sarman karışık desen",
        }
    if spot_ratio > 0.15 and gray_ratio > 0.15:
        return {
            "coat_pattern": "leopar",
            "coat_label": "Benekli (Leopar desen)",
            "coat_detail": "Benekli yaban kedisi deseni",
        }
    return {"coat_pattern": None, "coat_label": None, "coat_detail": None}


def _detect_wild_features(image: Image.Image, breed_key: str, confidence: float) -> bool:
    """Yaban kedisi görsel özelliklerini kontrol et."""
    if breed_key in WILD_BREEDS:
        return True

    coat = _detect_coat_pattern(image)
    if coat["coat_pattern"] == "leopar" and confidence < 0.55:
        return True

    rgb = image.convert("RGB").resize((64, 64))
    pixels = list(rgb.getdata())
    avg_r = sum(p[0] for p in pixels) / len(pixels)
    avg_g = sum(p[1] for p in pixels) / len(pixels)
    avg_b = sum(p[2] for p in pixels) / len(pixels)
    # düşük güven + koyu tonlar = yaban kedisi olabilir
    if confidence < 0.28 and (avg_r + avg_g + avg_b) / 3 < 100:
        return True
    return False


def _classify_cat(
    breed_key: str,
    confidence: float,
    image: Image.Image,
    breed_info: dict[str, Any],
) -> dict[str, Any]:
    """Kediyi 5 ana gruba ayır: Evcil, Tekir/Sarman, Cins, Yaban, Kedigiller."""
    categories = load_category_data()
    coat = _detect_coat_pattern(image)
    breed_category = breed_info.get("category", "evcil_kedi")
    is_wild = _detect_wild_features(image, breed_key, confidence)

    # Kedigiller — tüm kediler bu familyaya aittir
    family = {
        "key": "kedigiller",
        "label": categories["kedigiller"]["label_tr"],
        "icon": categories["kedigiller"]["icon"],
        "description": categories["kedigiller"]["description"],
    }

    # Ana kategori belirleme (öncelik sırası)
    if is_wild or breed_category == "yaban_kedisi":
        primary_key = "yaban_kedisi"
    elif coat["coat_pattern"] in ("tekir", "sarman", "tekir_sarman") and breed_key in DOMESTIC_BREEDS:
        primary_key = "tekir_sarman"
    elif breed_category == "cins_kedi" and confidence >= 0.25:
        primary_key = "cins_kedi"
    elif breed_key in DOMESTIC_BREEDS or breed_category == "evcil_kedi":
        primary_key = "evcil_kedi"
    elif confidence < 0.22:
        primary_key = "kedigiller"
    else:
        primary_key = breed_category

    primary = categories[primary_key]
    category_diet = list(primary.get("diet_extra", []))

    # Tüm geçerli kategorileri listele
    all_categories = [family]
    seen = {"kedigiller"}

    def add_cat(key: str):
        if key not in seen and key in categories:
            seen.add(key)
            all_categories.append(
                {
                    "key": key,
                    "label": categories[key]["label_tr"],
                    "icon": categories[key]["icon"],
                }
            )

    add_cat(primary_key)
    if coat["coat_pattern"] in ("tekir", "sarman", "tekir_sarman") and primary_key != "tekir_sarman":
        add_cat("tekir_sarman")
    if breed_category == "cins_kedi" and primary_key != "cins_kedi":
        add_cat("cins_kedi")
    if is_wild and primary_key != "yaban_kedisi":
        add_cat("yaban_kedisi")
    if breed_key in DOMESTIC_BREEDS and primary_key not in ("evcil_kedi", "tekir_sarman"):
        add_cat("evcil_kedi")

    return {
        "category": primary_key,
        "category_label": primary["label_tr"],
        "category_icon": primary["icon"],
        "category_description": primary["description"],
        "coat_pattern": coat["coat_pattern"],
        "coat_label": coat["coat_label"],
        "coat_detail": coat["coat_detail"],
        "family": family,
        "categories": all_categories,
        "category_diet": category_diet,
    }


def _detect_life_stage(image: Image.Image, estimated_age: float) -> str:
    if estimated_age < 1.0:
        return "yavru"
    if estimated_age >= 8.0:
        return "yasli"
    return "yetiskin"


def _life_stage_label(stage: str) -> str:
    return {"yavru": "Yavru", "yetiskin": "Yetişkin", "yasli": "Yaşlı"}.get(stage, "Yetişkin")


def _estimate_age(image: Image.Image, breed_key: str, confidence: float) -> float:
    """Görüntü özelliklerine dayalı tutarlı yaş tahmini."""
    breeds = load_breed_data()
    info = breeds.get(breed_key, breeds["default"])
    lo, hi = info["typical_age_range"]

    thumb = image.convert("RGB").resize((48, 48))
    pixel_bytes = thumb.tobytes()
    digest = hashlib.sha256(pixel_bytes + breed_key.encode()).hexdigest()
    seed = int(digest[:8], 16) / 0xFFFFFFFF

    gray = thumb.convert("L")
    pixels = list(gray.getdata())
    brightness = sum(pixels) / len(pixels)
    variance = sum((p - brightness) ** 2 for p in pixels) / len(pixels)

    # Parlak, yüksek kontrastlı görüntüler yavrulara daha yakın tahmin edilir
    youth_bias = 0.0
    if brightness > 140:
        youth_bias += 0.15
    if variance > 2500:
        youth_bias += 0.1
    youth_bias += (1 - confidence) * 0.05

    normalized = max(0.05, min(0.95, seed * 0.7 + youth_bias))
    age = lo + (hi - lo) * normalized
    return round(age, 1)


def _estimate_weight(
    image: Image.Image,
    breed_key: str,
    breed_info: dict[str, Any],
    life_stage: str,
    estimated_age: float,
) -> dict[str, Any]:
    """Yaşam evresine göre tahmini kilo (kg)."""
    adult_lo, adult_hi = breed_info.get("weight_kg_adult", DEFAULT_WEIGHT_KG)

    if life_stage == "yavru":
        fraction = min(max(estimated_age, 0.2), 1.0)
        est = 0.4 + (adult_lo - 0.4) * fraction
        w_lo = max(0.3, est - 0.4)
        w_hi = est + 0.5
    elif life_stage == "yasli":
        w_lo = round(adult_lo * 0.88, 1)
        w_hi = round(adult_hi * 0.95, 1)
    else:
        w_lo, w_hi = adult_lo, adult_hi

    thumb = image.convert("RGB").resize((32, 32))
    digest = hashlib.sha256(thumb.tobytes() + breed_key.encode() + life_stage.encode()).hexdigest()
    seed = int(digest[:8], 16) / 0xFFFFFFFF
    weight = w_lo + (w_hi - w_lo) * (0.25 + seed * 0.5)

    return {
        "estimated_weight_kg": round(weight, 1),
        "weight_range_kg": [round(w_lo, 1), round(w_hi, 1)],
        "weight_label": f"{round(weight, 1)} kg (tahmini)",
    }


def _health_checkup_info(
    breed_info: dict[str, Any],
    life_stage: str,
    category: str,
) -> dict[str, Any]:
    """Yıllık veteriner kontrol sıklığı."""
    checkups = breed_info.get("health_checkups", DEFAULT_HEALTH_CHECKUPS)
    count = checkups.get(life_stage, DEFAULT_HEALTH_CHECKUPS.get(life_stage, 1))

    if category == "yaban_kedisi" and count < 3:
        count += 1
    if category == "tekir_sarman" and life_stage == "yetiskin" and count < 2:
        count = 2

    notes = {
        "yavru": "Aşı, parazit ve büyüme takibi için 3 ayda bir kontrol önerilir.",
        "yetiskin": "Yıllık genel sağlık, diş ve kilo kontrolü yapılmalıdır.",
        "yasli": "Yaşlı kedilerde 6 ayda bir kontrol, böbrek ve tiroid taraması önerilir.",
    }

    if count >= 4:
        interval = "3 ayda bir"
    elif count == 3:
        interval = "4 ayda bir"
    elif count == 2:
        interval = "6 ayda bir"
    else:
        interval = "yılda bir"

    return {
        "health_checkups_per_year": count,
        "health_checkup_label": f"Yılda {count} kez",
        "health_checkup_interval": interval,
        "health_checkup_note": notes.get(life_stage, notes["yetiskin"]),
    }


def _build_health_profile(
    image: Image.Image,
    breed_key: str,
    breed_info: dict[str, Any],
    life_stage: str,
    estimated_age: float,
    category: str,
) -> dict[str, Any]:
    weight = _estimate_weight(image, breed_key, breed_info, life_stage, estimated_age)
    health = _health_checkup_info(breed_info, life_stage, category)
    return {**weight, **health}


def analyze_image(image_path: str | Path) -> dict[str, Any]:
    """Fotoğrafı analiz et ve sonuç sözlüğü döndür."""
    path = Path(image_path)
    if not path.exists():
        raise FileNotFoundError(f"Dosya bulunamadı: {path}")

    image = Image.open(path).convert("RGB")
    breeds = load_breed_data()

    try:
        import torch

        processor, model = _load_model()
        inputs = processor(images=image, return_tensors="pt")

        with torch.no_grad():
            outputs = model(**inputs)
            probs = torch.nn.functional.softmax(outputs.logits, dim=-1)[0]

        top_k = min(5, len(probs))
        top_probs, top_indices = torch.topk(probs, top_k)

        predictions = []
        for prob, idx in zip(top_probs.tolist(), top_indices.tolist()):
            label = model.config.id2label[idx]
            breed_key = _normalize_breed_label(label)
            predictions.append(
                {
                    "breed_key": breed_key,
                    "confidence": round(prob, 4),
                    "raw_label": label,
                }
            )
        MIN_CONFIDENCE = 0.7
        best = predictions[0]
        if best["confidence"] < MIN_CONFIDENCE:
            return {
                "success": False,
                "error": "Bu fotoğrafta kedi tespit edilemedi. Lütfen net bir kedi fotoğrafı yükleyin.",
            }

        breed_key = best["breed_key"]
        confidence = best["confidence"]
        breed_info = breeds.get(breed_key, breeds["default"])

        estimated_age = _estimate_age(image, breed_key, confidence)
        life_stage = _detect_life_stage(image, estimated_age)
        stage_diet = breed_info.get("life_stage_diet", {})
        stage_diet_text = stage_diet.get(life_stage, "")

        diet_list = list(breed_info.get("diet", []))
        if stage_diet_text:
            diet_list = [stage_diet_text] + diet_list

        classification = _classify_cat(breed_key, confidence, image, breed_info)
        diet_list = classification["category_diet"] + diet_list
        health_profile = _build_health_profile(
            image, breed_key, breed_info, life_stage, estimated_age, classification["category"]
        )

        return {
            "success": True,
            "breed_key": breed_key,
            "breed_name_tr": breed_info["name_tr"],
            "breed_name_en": breed_key,
            "confidence": confidence,
            "confidence_percent": round(confidence * 100, 1),
            "estimated_age_years": estimated_age,
            "avg_age_years": breed_info["avg_age_years"],
            "age_range": breed_info["typical_age_range"],
            "life_stage": life_stage,
            "life_stage_label": _life_stage_label(life_stage),
            "diet": diet_list,
            "predictions": predictions,
            **classification,
            **health_profile,
        }

    except Exception as exc:
        logger.exception("Model analizi başarısız, yedek mod kullanılıyor")
        return _fallback_analyze(image, breeds, str(exc))


def _fallback_analyze(image: Image.Image, breeds: dict, reason: str) -> dict[str, Any]:
    """Model yüklenemezse basit analiz."""
    breed_key = "default"
    breed_info = breeds[breed_key]
    confidence = 0.5
    estimated_age = _estimate_age(image, breed_key, confidence)
    life_stage = _detect_life_stage(image, estimated_age)
    classification = _classify_cat(breed_key, confidence, image, breed_info)
    diet_list = classification["category_diet"] + list(breed_info["diet"])
    health_profile = _build_health_profile(
        image, breed_key, breed_info, life_stage, estimated_age, classification["category"]
    )

    return {
        "success": True,
        "breed_key": breed_key,
        "breed_name_tr": breed_info["name_tr"],
        "breed_name_en": breed_key,
        "confidence": confidence,
        "confidence_percent": 50.0,
        "estimated_age_years": estimated_age,
        "avg_age_years": breed_info["avg_age_years"],
        "age_range": breed_info["typical_age_range"],
        "life_stage": life_stage,
        "life_stage_label": _life_stage_label(life_stage),
        "diet": diet_list,
        "predictions": [],
        "fallback": True,
        "fallback_reason": reason,
        **classification,
        **health_profile,
    }
