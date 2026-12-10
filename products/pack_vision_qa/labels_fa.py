"""Persian translations for common COCO object detection labels."""

COCO_LABELS_FA: dict[str, str] = {
    "person": "شخص",
    "bicycle": "دوچرخه",
    "car": "خودرو",
    "motorcycle": "موتورسیکلت",
    "bus": "اتوبوس",
    "truck": "کامیون",
    "cat": "گربه",
    "dog": "سگ",
    "chair": "صندلی",
    "couch": "مبل",
    "bed": "تخت‌خواب",
    "dining table": "میز غذاخوری",
    "tv": "تلویزیون",
    "laptop": "لپ‌تاپ",
    "mouse": "موس",
    "keyboard": "کیبورد",
    "cell phone": "تلفن همراه",
    "book": "کتاب",
    "bottle": "بطری",
    "cup": "فنجان",
    "backpack": "کوله‌پشتی",
}


def translate_label_fa(label_en: str) -> str:
    """Translate an English object label to Persian."""
    return COCO_LABELS_FA.get(label_en.lower().strip(), label_en)
