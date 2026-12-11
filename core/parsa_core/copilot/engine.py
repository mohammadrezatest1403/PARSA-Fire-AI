"""Domain-specialized lightweight Persian Vision Copilot alongside YOLO detectors."""

import time
from pathlib import Path

from pydantic import BaseModel, Field


class VisualItemContext(BaseModel):
    """Compact representation of a detected object in the active scene."""

    label_en: str
    label_fa: str
    confidence: float
    bbox_xywh: list[int] = Field(default_factory=list)


class VisualSceneContext(BaseModel):
    """Structured visual telemetry passed from YOLO and OpenCV to Vision Copilot."""

    image_width: int = 0
    image_height: int = 0
    lighting_status: str = "نامشخص"
    color_tone_fa: str = "طبیعی"
    sharpness_status: str = "واضح"
    inference_mode: str = "unknown"
    selected_model_id: str | None = None
    detected_objects: list[VisualItemContext] = Field(default_factory=list)


class ChatTurn(BaseModel):
    """Single conversational turn in the Vision Copilot chat."""

    role: str
    content: str


class CopilotChatRequest(BaseModel):
    """Request payload for conversing with PARSA Vision Copilot."""

    message: str = Field(..., min_length=1, max_length=2000)
    history: list[ChatTurn] = Field(default_factory=list)
    visual_context: VisualSceneContext | None = None


class CopilotChatResponse(BaseModel):
    """Structured Persian response from PARSA Vision Copilot."""

    reply_fa: str
    suggestions_fa: list[str]
    engine_mode: str
    in_domain: bool
    elapsed_ms: float


class CopilotStatus(BaseModel):
    """Status and capabilities of the Vision Copilot module."""

    available: bool
    engine_mode: str
    neural_model_installed: bool
    specialization_fa: str


_OFF_TOPIC_KEYWORDS = (
    "بیت کوین",
    "ارز دیجیتال",
    "بورس",
    "انتخابات",
    "سیاست",
    "کد پایتون بنویس",
    "برنامه نویسی",
    "فال",
    "طالع",
    "دارو تجویز",
)


def _describe_spatial_position(
    bbox: list[int],
    img_w: int,
    img_h: int,
) -> str:
    """Translate pixel bbox_xywh into natural Persian spatial description."""
    if len(bbox) != 4 or img_w <= 0 or img_h <= 0:
        return "در کادر"
    x, y, w, h = bbox
    cx = x + w / 2.0
    cy = y + h / 2.0

    if cx < img_w * 0.36:
        horiz = "سمت چپ"
    elif cx > img_w * 0.64:
        horiz = "سمت راست"
    else:
        horiz = "مرکز"

    if cy < img_h * 0.35:
        vert = "بالای"
    elif cy > img_h * 0.68:
        vert = "پایین"
    else:
        vert = "میانه"

    area_ratio = (w * h) / float(img_w * img_h)
    depth = "نزدیک (پیش‌زمینه)" if area_ratio >= 0.18 else "پس‌زمینه"
    return f"{vert} و {horiz} تصویر ({depth})"


def _infer_environment_fa(labels_en: set[str]) -> str:
    """Infer likely environment category from co-occurring detected objects."""
    office_items = {"laptop", "keyboard", "mouse", "tv", "book", "cell phone", "chair"}
    traffic_items = {"car", "motorcycle", "bus", "truck", "bicycle", "traffic light"}
    home_items = {"couch", "bed", "dining table", "cup", "bottle", "refrigerator"}

    if len(labels_en & office_items) >= 2 or "laptop" in labels_en:
        return "فضای کاری، اداری یا میز کار"
    if len(labels_en & traffic_items) >= 1:
        return "محیط بیرونی، خیابان یا فضای ترافیکی"
    if len(labels_en & home_items) >= 2:
        return "فضای داخلی منزل یا پذیرایی"
    if "person" in labels_en:
        return "صحنه پرتره یا محیط حضور افراد"
    return "صحنه عمومی"


def _infer_orientation_fa(width: int, height: int) -> str:
    if width <= 0 or height <= 0:
        return "نامشخص"
    if width > height * 1.12:
        return "افقی (Landscape)"
    if height > width * 1.12:
        return "عمودی (Portrait)"
    return "مربعی (Square)"


class ParsaVisionCopilot:
    """Lightweight domain-specialized conversational assistant for visual scenes."""

    def __init__(self, models_dir: str | Path = "models") -> None:
        self.models_dir = Path(models_dir)
        self.neural_model_path = self.models_dir / "core" / "vision_copilot.onnx"

    @property
    def has_neural_model(self) -> bool:
        return self.neural_model_path.is_file()

    def get_status(self) -> CopilotStatus:
        mode = "neural_slm_hybrid" if self.has_neural_model else "parsa_vision_copilot_v1"
        return CopilotStatus(
            available=True,
            engine_mode=mode,
            neural_model_installed=self.has_neural_model,
            specialization_fa="دستیار تخصصی تحلیل حالت عکس، امکانات تصویر و چیدمان صحنه پارسا",
        )

    def chat(self, req: CopilotChatRequest) -> CopilotChatResponse:
        start = time.perf_counter()
        msg = req.message.strip()
        msg_lower = msg.lower()

        if any(kw in msg_lower for kw in _OFF_TOPIC_KEYWORDS):
            elapsed = round((time.perf_counter() - start) * 1000, 2)
            return CopilotChatResponse(
                reply_fa=(
                    "من دستیار تخصصی بینایی PARSA AI هستم و در کنار مدل‌های YOLO فقط برای "
                    "تحلیل حالت عکس، بررسی امکانات و جزئیات تصویر و چیدمان صحنه طراحی شده‌ام. "
                    "لطفاً یک عکس تحلیل کنید و درباره همان تصویر سؤال بپرسید."
                ),
                suggestions_fa=[
                    "حالت و فضای این عکس چطوره؟",
                    "امکانات و جزئیات عکس رو بگو",
                    "موقعیت مکانی اشیا کجاست؟",
                ],
                engine_mode=self.get_status().engine_mode,
                in_domain=False,
                elapsed_ms=elapsed,
            )

        ctx = req.visual_context
        if ctx is None or (ctx.image_width == 0 and not ctx.detected_objects):
            elapsed = round((time.perf_counter() - start) * 1000, 2)
            return CopilotChatResponse(
                reply_fa=(
                    "سلام! من دستیار هوشمند بینایی PARSA AI هستم. هنوز عکسی تحلیل نشده است. "
                    "ابتدا در بخش بالا یک تصویر انتخاب کنید و دکمه «تحلیل و کادربندی تصویر» را "
                    "بزنید تا حالت عکس، نورپردازی، امکانات و اشیای داخل آن را توضیح دهم."
                ),
                suggestions_fa=[
                    "حالت و فضای این عکس چطوره؟",
                    "امکانات و جزئیات عکس رو بگو",
                    "یک توضیح حرفه‌ای برای این عکس بنویس",
                ],
                engine_mode=self.get_status().engine_mode,
                in_domain=True,
                elapsed_ms=elapsed,
            )

        objs = ctx.detected_objects
        labels_en = {o.label_en for o in objs}
        env_guess = _infer_environment_fa(labels_en)
        orientation = _infer_orientation_fa(ctx.image_width, ctx.image_height)

        counts: dict[str, int] = {}
        for o in objs:
            counts[o.label_fa] = counts.get(o.label_fa, 0) + 1

        suggestions = [
            "حالت و فضای این عکس چطوره؟",
            "امکانات و جزئیات عکس رو بگو",
            "موقعیت مکانی اشیا در کادر کجاست؟",
            "یک توضیح حرفه‌ای برای این عکس بنویس",
        ]

        if any(k in msg for k in ("حالت", "فضا", "حال", "اتمسفر", "نور", "رنگ", "کیفیت")):
            if ctx.lighting_status == "روشن":
                mood_note = "فضایی پرنور و شفاف دارد که برای تشخیص جزئیات بسیار مناسب است."
            elif ctx.lighting_status == "تاریک":
                mood_note = "فضایی کم‌نور و تاریک دارد؛ نور بیشتر دقت تشخیص را بالا می‌برد."
            else:
                mood_note = "نورپردازی متعادل و طبیعی دارد و جزئیات به‌خوبی تفکیک می‌شوند."

            subject_mood = (
                f"حضور {', '.join(counts.keys())} حال‌وهوای «{env_guess}» به تصویر داده است."
                if counts
                else f"ترکیب بصری تصویر بیشتر شبیه یک «{env_guess}» است."
            )
            reply = (
                f"تحلیل حالت و اتمسفر عکس:\n"
                f"• حس کلی و محیط: {subject_mood}\n"
                f"• نور و رنگ: نور {ctx.lighting_status} با تن رنگ «{ctx.color_tone_fa}» "
                f"({mood_note})\n"
                f"• کیفیت و کادر: وضوح «{ctx.sharpness_status}» و فرم کادر {orientation} "
                f"با ابعاد {ctx.image_width}×{ctx.image_height} پیکسل است."
            )
        elif any(k in msg for k in ("امکانات", "جزئیات", "ویژگی", "محتوا", "چی", "بیشتر")):
            if not objs:
                reply = (
                    f"بررسی امکانات و ویژگی‌های تصویر ({ctx.image_width}×{ctx.image_height}):\n"
                    f"• ویژگی‌های بصری: نور {ctx.lighting_status}، تن رنگ {ctx.color_tone_fa}، "
                    f"وضوح {ctx.sharpness_status} و کادر {orientation}.\n"
                    f"• اشیای شناسایی‌شده: مدل {ctx.selected_model_id or 'YOLO'} "
                    "شیء مشخصی از کلاس‌های پیش‌فرض را ثبت نکرد."
                )
            else:
                detail_lines = []
                for idx, o in enumerate(objs[:10], start=1):
                    pos = _describe_spatial_position(
                        o.bbox_xywh,
                        ctx.image_width,
                        ctx.image_height,
                    )
                    conf_pct = int(o.confidence * 100)
                    detail_lines.append(
                        f"  {idx}. {o.label_fa} ({o.label_en}) — اطمینان {conf_pct}%، در {pos}"
                    )
                reply = (
                    f"امکانات، اجزا و ویژگی‌های شناسایی‌شده در تصویر:\n"
                    f"• محیط تخمینی: {env_guess}\n"
                    f"• ویژگی‌های فنی: نور {ctx.lighting_status} | تن رنگ {ctx.color_tone_fa} | "
                    f"وضوح {ctx.sharpness_status} | ابعاد {ctx.image_width}×{ctx.image_height}\n"
                    f"• اجزای تشخیص‌داده‌شده توسط YOLO ({len(objs)} مورد):\n"
                    + "\n".join(detail_lines)
                )
        elif any(k in msg for k in ("کجا", "موقعیت", "چیدمان", "سمت", "مکان")):
            if not objs:
                reply = "شیئی برای تعیین موقعیت مکانی در کادر فعلی یافت نشد."
            else:
                lines = [
                    f"• {o.label_fa} ({int(o.confidence * 100)}%): "
                    f"{_describe_spatial_position(o.bbox_xywh, ctx.image_width, ctx.image_height)}"
                    for o in objs[:8]
                ]
                reply = "چیدمان فضایی اشیا در کادر:\n" + "\n".join(lines)
        elif any(k in msg for k in ("چند", "تعداد", "شمارش", "آمار")):
            if not objs:
                reply = (
                    f"در تصویر فعلی ({ctx.image_width}×{ctx.image_height} پیکسل) "
                    "هیچ شیء مشخصی توسط مدل YOLO ثبت نشده است."
                )
            else:
                breakdown = "، ".join(f"{cnt} عدد {lbl}" for lbl, cnt in counts.items())
                avg_conf = int(sum(o.confidence for o in objs) / len(objs) * 100)
                reply = (
                    f"در مجموع {len(objs)} مورد در تصویر شناسایی شده است: {breakdown} "
                    f"(میانگین اطمینان تشخیص: {avg_conf}%)."
                )
        elif any(k in msg for k in ("کپشن", "توضیح", "خلاصه", "گزارش", "متن")):
            items_text = (
                " و ".join(f"{cnt} {lbl}" for lbl, cnt in counts.items())
                if counts
                else "فضایی ساده بدون اشیای شاخص"
            )
            reply = (
                f"توضیح پیشنهادی تصویر:\n"
                f"«تصویری {orientation} از یک {env_guess} با نور {ctx.lighting_status} و رنگ‌بندی "
                f"{ctx.color_tone_fa} که در آن {items_text} دیده می‌شود.»"
            )
        else:
            if not objs:
                reply = (
                    f"این تصویر یک کادر {orientation} با نور {ctx.lighting_status} و تن رنگ "
                    f"{ctx.color_tone_fa} است. مدل YOLO شیء خاصی ثبت نکرد، اما می‌توانید "
                    "درباره حالت، نور یا کیفیت تصویر سؤال بپرسید."
                )
            else:
                summary_items = "، ".join(f"{cnt} {lbl}" for lbl, cnt in counts.items())
                reply = (
                    f"در کنار تشخیص YOLO ({summary_items})، بررسی من نشان می‌دهد این تصویر در یک "
                    f"«{env_guess}» با نور {ctx.lighting_status}، تن رنگ {ctx.color_tone_fa} و "
                    f"وضوح {ctx.sharpness_status} ثبت شده است. درباره حالت عکس، امکانات یا "
                    "موقعیت هر شیء می‌توانید بپرسید."
                )

        elapsed = round((time.perf_counter() - start) * 1000, 2)
        return CopilotChatResponse(
            reply_fa=reply,
            suggestions_fa=suggestions,
            engine_mode=self.get_status().engine_mode,
            in_domain=True,
            elapsed_ms=elapsed,
        )
