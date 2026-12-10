"""COCO 80 class names and Persian translations for YOLOv8."""

COCO_CLASSES_EN: list[str] = [
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
    "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat",
    "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "backpack",
    "umbrella", "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball",
    "kite", "baseball bat", "baseball glove", "skateboard", "surfboard", "tennis racket",
    "bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple",
    "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair",
    "couch", "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse",
    "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear", "hair drier",
    "toothbrush",
]

COCO_LABELS_FA: dict[str, str] = {
    "person": "شخص",
    "bicycle": "دوچرخه",
    "car": "خودرو",
    "motorcycle": "موتورسیکلت",
    "airplane": "هواپیما",
    "bus": "اتوبوس",
    "train": "قطار",
    "truck": "کامیون",
    "boat": "قایق",
    "bird": "پرنده",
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
    "clock": "ساعت",
    "apple": "سیب",
    "banana": "موز",
    "pizza": "پیتزا",
}


def get_class_name_en(class_id: int) -> str:
    """Map COCO class index (0..79) to English label."""
    if 0 <= class_id < len(COCO_CLASSES_EN):
        return COCO_CLASSES_EN[class_id]
    return f"class_{class_id}"


def translate_label_fa(label_en: str) -> str:
    """Translate an English object label to Persian."""
    return COCO_LABELS_FA.get(label_en.lower().strip(), label_en)
