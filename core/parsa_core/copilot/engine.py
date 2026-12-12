"""Specialized Persian Fire Safety & Risk Analysis Copilot."""

import time
from pathlib import Path

from pydantic import BaseModel, Field


class VisualItemContext(BaseModel):
    """Single detected fire or smoke region passed to Fire Copilot."""

    label_en: str
    label_fa: str
    confidence: float
    bbox_xywh: list[int] = Field(default_factory=list)
    zone_fa: str = "در کادر"


class VisualSceneContext(BaseModel):
    """Structured fire/smoke telemetry from detector or live camera."""

    image_width: int = 0
    image_height: int = 0
    alert_level: str = "safe"
    fire_count: int = 0
    smoke_count: int = 0
    lighting_status: str = "متعادل"
    inference_mode: str = "builtin_fire_sensor"
    selected_model_id: str | None = None
    detected_objects: list[VisualItemContext] = Field(default_factory=list)


class ChatTurn(BaseModel):
    """Single conversational turn in the Fire Safety Copilot chat."""

    role: str
    content: str


class CopilotChatRequest(BaseModel):
    """Request payload for conversing with PARSA Fire Safety Copilot."""

    message: str = Field(..., min_length=1, max_length=2000)
    history: list[ChatTurn] = Field(default_factory=list)
    visual_context: VisualSceneContext | None = None


class CopilotChatResponse(BaseModel):
    """Structured Persian response from PARSA Fire Safety Copilot."""

    reply_fa: str
    suggestions_fa: list[str]
    engine_mode: str
    in_domain: bool
    elapsed_ms: float


class CopilotStatus(BaseModel):
    """Status and capabilities of the Fire Safety Copilot module."""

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
    "فال",
    "طالع",
)


class ParsaVisionCopilot:
    """Domain-specialized conversational assistant exclusively for fire & smoke safety."""

    def __init__(self, models_dir: str | Path = "models") -> None:
        self.models_dir = Path(models_dir)
        self.neural_model_path = self.models_dir / "core" / "fire_copilot.onnx"

    @property
    def has_neural_model(self) -> bool:
        return self.neural_model_path.is_file()

    def get_status(self) -> CopilotStatus:
        mode = "fire_slm_hybrid" if self.has_neural_model else "parsa_fire_copilot_v1"
        return CopilotStatus(
            available=True,
            engine_mode=mode,
            neural_model_installed=self.has_neural_model,
            specialization_fa="دستیار تخصصی تحلیل ریسک حریق، دود و ایمنی پارسا",
        )

    def chat(self, req: CopilotChatRequest) -> CopilotChatResponse:
        start = time.perf_counter()
        msg = req.message.strip()
        msg_lower = msg.lower()

        suggestions = [
            "وضعیت خطر و سطح هشدار چطور است؟",
            "نوع خاموش‌کننده مناسب این صحنه چیست؟",
            "اقدامات ایمنی فوری را بگو",
            "گزارش خلاصه حادثه بنویس",
        ]

        if any(kw in msg_lower for kw in _OFF_TOPIC_KEYWORDS):
            elapsed = round((time.perf_counter() - start) * 1000, 2)
            return CopilotChatResponse(
                reply_fa=(
                    "من دستیار تخصصی ایمنی حریق PARSA Fire AI هستم و فقط برای تحلیل "
                    "آتش‌سوزی، دود، ارزیابی خطر و راهنمای اطفای حریق طراحی شده‌ام."
                ),
                suggestions_fa=suggestions,
                engine_mode=self.get_status().engine_mode,
                in_domain=False,
                elapsed_ms=elapsed,
            )

        ctx = req.visual_context
        if ctx is None or ctx.image_width == 0:
            elapsed = round((time.perf_counter() - start) * 1000, 2)
            return CopilotChatResponse(
                reply_fa=(
                    "سلام! من دستیار هوشمند ایمنی حریق PARSA Fire AI هستم. "
                    "یک تصویر بررسی کنید یا پایش زنده دوربین را روشن کنید تا وضعیت آتش، "
                    "دود، سطح خطر و راهکار ایمنی را اعلام کنم."
                ),
                suggestions_fa=suggestions,
                engine_mode=self.get_status().engine_mode,
                in_domain=True,
                elapsed_ms=elapsed,
            )

        zones = "، ".join(
            dict.fromkeys(obj.zone_fa for obj in ctx.detected_objects if obj.zone_fa)
        ) or "کادر تصویر"

        if any(k in msg for k in ("خاموش", "کپسول", "اطفا", "آب")):
            if ctx.smoke_count > 0 and ctx.fire_count == 0:
                reply = (
                    "در مرحله مشاهده دود اولیه (قبل از شعله‌ور شدن کامل)، ابتدا برق اصلی "
                    "محدوده مشکوک را قطع کنید. برای تجهیزات برقی از کپسول CO2 و برای "
                    "مواد جامد از کپسول پودر و گاز (ABC) استفاده کنید."
                )
            elif ctx.fire_count > 0:
                reply = (
                    f"با توجه به شناسایی {ctx.fire_count} کانون شعله در {zones}، "
                    "از پاشیدن آب روی تجهیزات برقی یا مایعات قابل اشتعال خودداری کنید. "
                    "کپسول پودر و گاز ABC یا CO2 بهترین گزینه برای مهار اولیه است."
                )
            else:
                reply = (
                    "در تصویر فعلی حریقی ثبت نشده است. به‌طور استاندارد نگهداری کپسول "
                    "پودر و گاز ۶ کیلویی در ورودی هر بخش توصیه می‌شود."
                )
        elif any(k in msg for k in ("اقدام", "فوری", "چیکار", "چه کنیم", "تخلیه")):
            if ctx.alert_level == "critical":
                reply = (
                    "اقدامات فوری در وضعیت بحرانی:\n"
                    "۱. فعال‌سازی آژیر تخلیه و خارج کردن افراد از مسیر امن.\n"
                    "۲. قطع کلید اصلی برق و شیر گاز محل.\n"
                    "۳. تماس فوری با سامانه ۱۲۵ آتش‌نشانی.\n"
                    "۴. در صورت کوچک بودن کانون آتش، استفاده از کپسول با حفظ فاصله ایمن."
                )
            elif ctx.alert_level == "warning":
                reply = (
                    "اقدامات فوری در وضعیت هشدار دود:\n"
                    f"۱. بررسی سریع منشأ دود در {zones}.\n"
                    "۲. قطع برق دستگاه‌ها یا تابلو برق مشکوک.\n"
                    "۳. آماده‌باش کپسول اطفا و تهویه کنترل‌شده پس از اطمینان از نبود شعله."
                )
            else:
                reply = "وضعیت فعلی ایمن است و نیاز به اقدام اضطراری نیست."
        elif any(k in msg for k in ("گزارش", "خلاصه", "ثبت", "۱۲۵")):
            reply = (
                "گزارش پایش حریق PARSA Fire AI:\n"
                f"• سطح هشدار: {ctx.alert_level.upper()}\n"
                f"• تعداد کانون شعله: {ctx.fire_count} | توده دود: {ctx.smoke_count}\n"
                f"• موقعیت در تصویر: {zones}\n"
                f"• موتور تشخیص: {ctx.selected_model_id or ctx.inference_mode} "
                f"(ابعاد {ctx.image_width}×{ctx.image_height})"
            )
        else:
            if ctx.alert_level == "critical":
                max_conf = max(
                    (int(o.confidence * 100) for o in ctx.detected_objects),
                    default=0,
                )
                reply = (
                    f"وضعیت بحرانی! {ctx.fire_count} کانون شعله و {ctx.smoke_count} توده دود "
                    f"در {zones} با اطمینان تا {max_conf}% شناسایی شده است. "
                    "ریسک گسترش سریع حریق بالاست؛ تخلیه و قطع برق در اولویت است."
                )
            elif ctx.alert_level == "warning":
                reply = (
                    f"هشدار اولیه! {ctx.smoke_count} توده دود در {zones} مشاهده شد "
                    "اما هنوز شعله آشکار ثبت نشده است. این بهترین زمان برای پیشگیری است."
                )
            else:
                reply = (
                    f"بررسی تصویر ({ctx.image_width}×{ctx.image_height}، "
                    f"نور {ctx.lighting_status}) نشان می‌دهد محیط کاملاً ایمن است "
                    "و هیچ نشانه آتش یا دودی وجود ندارد."
                )

        elapsed = round((time.perf_counter() - start) * 1000, 2)
        return CopilotChatResponse(
            reply_fa=reply,
            suggestions_fa=suggestions,
            engine_mode=self.get_status().engine_mode,
            in_domain=True,
            elapsed_ms=elapsed,
        )
