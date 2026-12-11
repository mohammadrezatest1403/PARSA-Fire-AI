const API_BASE =
  window.location.port === "5173" ? "http://127.0.0.1:8765" : "";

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

export interface NetworkAccessInfo {
  port: number;
  local_url: string;
  mobile_urls: string[];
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
  bbox_xywh: number[];
}

export interface VisionQAResponse {
  pack_id: string;
  question: string;
  answer_fa: string;
  image_width: number;
  image_height: number;
  lighting_status: string;
  color_tone_fa: string;
  sharpness_status: string;
  detected_objects: DetectedObject[];
  annotated_image_b64: string | null;
  inference_mode: string;
  selected_model_id: string | null;
  elapsed_ms: number;
}

export interface ProVisionReport {
  pack_id: string;
  edition: string;
  total_objects: number;
  counts_by_label_fa: Record<string, number>;
  average_confidence: number;
  lighting_status: string;
  resolution: string;
  selected_model_id: string | null;
  executive_summary_fa: string;
  report_text_fa: string;
  elapsed_ms: number;
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface VisualSceneContext {
  image_width: number;
  image_height: number;
  lighting_status: string;
  color_tone_fa: string;
  sharpness_status: string;
  inference_mode: string;
  selected_model_id: string | null;
  detected_objects: DetectedObject[];
}

export interface CopilotChatResponse {
  reply_fa: string;
  suggestions_fa: string[];
  engine_mode: string;
  in_domain: boolean;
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

export async function fetchNetworkInfo(): Promise<NetworkAccessInfo> {
  const res = await fetch(`${API_BASE}/api/v1/system/network`);
  if (!res.ok) throw new Error("خطا در دریافت آدرس شبکه");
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

export async function activateLicenseKey(
  licenseKey: string
): Promise<PackEditionStatus[]> {
  const res = await fetch(`${API_BASE}/api/v1/editions/activate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ license_key: licenseKey })
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "کد لایسنس نامعتبر است" }));
    throw new Error(err.detail || "کد لایسنس نامعتبر است");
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

export async function generateProVisionReport(
  file: File | null,
  question: string,
  modelId: string = "auto"
): Promise<ProVisionReport> {
  const formData = new FormData();
  if (file) {
    formData.append("image", file);
  }
  formData.append("question", question);
  formData.append("model_id", modelId);

  const res = await fetch(`${API_BASE}/api/v1/packs/pack_vision_qa/analyze-pro`, {
    method: "POST",
    body: formData
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "این قابلیت مخصوص نسخه Pro است" }));
    throw new Error(err.detail || "این قابلیت مخصوص نسخه Pro است");
  }
  return res.json();
}

export async function sendCopilotMessage(
  message: string,
  history: ChatTurn[],
  visualContext: VisualSceneContext | null
): Promise<CopilotChatResponse> {
  const res = await fetch(`${API_BASE}/api/v1/copilot/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      message,
      history,
      visual_context: visualContext
    })
  });
  if (!res.ok) throw new Error("خطا در ارتباط با دستیار بینایی");
  return res.json();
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
