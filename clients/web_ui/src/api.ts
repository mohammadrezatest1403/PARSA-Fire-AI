const API_BASE = "http://127.0.0.1:8765";

export interface PlatformInfo {
  name: string;
  tagline: string;
  version: string;
  architecture: string;
  loaded_packs: string[];
}

export interface HardwareProfile {
  os_name: string;
  os_version: string;
  cpu: {
    processor: string;
    architecture: string;
    physical_cores: number;
    logical_cores: number;
  };
  memory: {
    total_gb: number;
    available_gb: number;
    percent_used: number;
  };
  gpu: {
    available: boolean;
    name: string | null;
    vram_total_mb: number | null;
  };
  recommended_device: string;
}

export interface PackMetadata {
  pack_id: string;
  name: string;
  version: string;
  task_type: string;
  supported_editions: ("free" | "pro")[];
  route_prefix: string;
  model_ids: string[];
}

export interface PackEditionStatus {
  pack_id: string;
  edition: "free" | "pro";
}

export interface VisionQAModelOption {
  model_id: string;
  filename: string;
  tier: "free" | "pro";
  description_fa: string;
  installed: boolean;
}

export interface DetectedObject {
  label_en: string;
  label_fa: string;
  confidence: number;
}

export interface VisionQAResponse {
  pack_id: string;
  question: string;
  answer_fa: string;
  image_width: number;
  image_height: number;
  detected_objects: DetectedObject[];
  inference_mode: string;
  selected_model_id: string | null;
  elapsed_ms: number;
}

export async function fetchInfo(): Promise<PlatformInfo> {
  const res = await fetch(`${API_BASE}/api/v1/info`);
  if (!res.ok) throw new Error("خطا در دریافت اطلاعات هسته");
  return res.json();
}

export async function fetchHardware(): Promise<HardwareProfile> {
  const res = await fetch(`${API_BASE}/api/v1/system/hardware`);
  if (!res.ok) throw new Error("خطا در دریافت مشخصات سخت‌افزار");
  return res.json();
}

export async function fetchPacks(): Promise<PackMetadata[]> {
  const res = await fetch(`${API_BASE}/api/v1/packs`);
  if (!res.ok) throw new Error("خطا در دریافت لیست پک‌ها");
  return res.json();
}

export async function fetchEditions(): Promise<PackEditionStatus[]> {
  const res = await fetch(`${API_BASE}/api/v1/editions`);
  if (!res.ok) throw new Error("خطا در دریافت وضعیت نسخه‌ها");
  return res.json();
}

export async function fetchVisionQAModels(): Promise<VisionQAModelOption[]> {
  const res = await fetch(`${API_BASE}/api/v1/packs/pack_vision_qa/models`);
  if (!res.ok) throw new Error("خطا در دریافت لیست مدل‌های YOLO");
  return res.json();
}

export async function setPackEdition(
  packId: string,
  edition: "free" | "pro",
  adminKey: string
): Promise<PackEditionStatus> {
  const res = await fetch(`${API_BASE}/api/v1/editions/${packId}`, {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
      "X-Admin-Key": adminKey
    },
    body: JSON.stringify({ edition })
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "خطا در تغییر نسخه پک" }));
    throw new Error(err.detail || "خطا در تغییر نسخه پک");
  }
  return res.json();
}

export async function analyzeVisionQA(
  file: File,
  question: string,
  modelId: string = "auto"
): Promise<VisionQAResponse> {
  const formData = new FormData();
  formData.append("image", file);
  formData.append("question", question);
  formData.append("model_id", modelId);

  const res = await fetch(`${API_BASE}/api/v1/packs/pack_vision_qa/analyze`, {
    method: "POST",
    body: formData
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "خطا در تحلیل تصویر" }));
    throw new Error(err.detail || "خطا در تحلیل تصویر");
  }
  return res.json();
}

export async function testVisionQAPro(): Promise<{ ok: boolean; message: string }> {
  const res = await fetch(`${API_BASE}/api/v1/packs/pack_vision_qa/analyze-pro`, {
    method: "POST"
  });
  const data = await res.json().catch(() => ({}));
  if (res.ok) {
    return { ok: true, message: "دسترسی Pro تأیید شد (pro_ready)" };
  }
  return { ok: false, message: data.detail || "دسترسی Pro مسدود است (403)" };
}

export async function synthesizeSpeechUrl(text: string): Promise<string> {
  const res = await fetch(`${API_BASE}/api/v1/audio/speak`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, lang: "fa", rate: 1.0 })
  });
  if (!res.ok) throw new Error("خطا در تولید صدای پاسخ");
  const blob = await res.blob();
  return URL.createObjectURL(blob);
}
