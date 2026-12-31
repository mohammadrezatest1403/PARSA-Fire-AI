const ADMIN_KEY_STORAGE_KEY = "parsa.adminApiKey";

async function apiFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
  const method = (init.method ?? "GET").toUpperCase();
  const protectedRequest =
    url.includes("/api/v1/packs/pack_fire_smoke/") &&
    ["POST", "PUT", "PATCH", "DELETE"].includes(method);
  const headers = new Headers(init.headers);
  let adminKey = protectedRequest ? sessionStorage.getItem(ADMIN_KEY_STORAGE_KEY) : null;
  if (adminKey) headers.set("X-Admin-Key", adminKey);

  let response = await fetch(input, { ...init, headers });
  if (protectedRequest && response.status === 401) {
    const entered = window.prompt("برای انجام این عملیات، کلید مدیر PARSA را وارد کنید:");
    if (entered?.trim()) {
      adminKey = entered.trim();
      sessionStorage.setItem(ADMIN_KEY_STORAGE_KEY, adminKey);
      headers.set("X-Admin-Key", adminKey);
      response = await fetch(input, { ...init, headers });
    }
  }
  return response;
}

﻿const API_BASE =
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

export interface FireModelOption {
  model_id: string;
  filename: string;
  tier: "free" | "pro";
  description_fa: string;
  installed: boolean;
}

export interface RoiZone {
  zone_id: string;
  name_fa: string;
  zone_type: "ignore" | "critical";
  x_pct: number;
  y_pct: number;
  w_pct: number;
  h_pct: number;
}

export interface CameraChannel {
  camera_id: string;
  name_fa: string;
  location_fa: string;
  source_type: "browser_cam" | "rtsp" | "http_snapshot";
  stream_url: string;
  enabled: boolean;
  zones: RoiZone[];
}

export interface IncidentRecord {
  incident_id: string;
  created_at_iso: string;
  camera_id: string;
  camera_name_fa: string;
  location_fa: string;
  alert_level: string;
  fire_stage: string;
  fire_count: number;
  smoke_count: number;
  max_confidence: number;
  growth_rate: number;
  critical_zones: string;
  status_title_fa: string;
  advice_fa: string;
  has_snapshot: boolean;
  has_clip: boolean;
  acknowledged: boolean;
}

export interface FireDetectionItem {
  label_en: string;
  label_fa: string;
  confidence: number;
  bbox_xywh: number[];
  zone_fa: string;
}

export interface FireDetectionResponse {
  pack_id: string;
  camera_id: string;
  camera_name_fa: string;
  location_fa: string;
  alert_level: "safe" | "warning" | "critical";
  alarm_triggered: boolean;
  latest_incident_id: string | null;
  consecutive_alert_frames: number;
  fire_count: number;
  smoke_count: number;
  ignored_zone_hits: number;
  critical_zones_triggered: string[];
  fire_stage: string;
  flicker_score: number;
  upward_drift_score: number;
  growth_rate_pct_per_sec: number;
  low_light_enhanced: boolean;
  false_alarm_filtered_count: number;
  physics_summary_fa: string;
  status_title_fa: string;
  advice_fa: string;
  image_width: number;
  image_height: number;
  detections: FireDetectionItem[];
  annotated_image_b64: string | null;
  inference_mode: string;
  selected_model_id: string | null;
  elapsed_ms: number;
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface VisualSceneContext {
  image_width: number;
  image_height: number;
  alert_level: string;
  fire_count: number;
  smoke_count: number;
  lighting_status: string;
  inference_mode: string;
  selected_model_id: string | null;
  detected_objects: FireDetectionItem[];
}

export interface CopilotChatResponse {
  reply_fa: string;
  suggestions_fa: string[];
  engine_mode: string;
  in_domain: boolean;
  elapsed_ms: number;
}

export async function fetchInfo(): Promise<PlatformInfo> {
  const res = await apiFetch(`${API_BASE}/api/v1/info`);
  if (!res.ok) throw new Error("خطا در دریافت اطلاعات هسته");
  return res.json();
}

export async function fetchHardware(): Promise<HardwareProfile> {
  const res = await apiFetch(`${API_BASE}/api/v1/system/hardware`);
  if (!res.ok) throw new Error("خطا در دریافت مشخصات سخت‌افزار");
  return res.json();
}

export async function fetchNetworkInfo(): Promise<NetworkAccessInfo> {
  const res = await apiFetch(`${API_BASE}/api/v1/system/network`);
  if (!res.ok) throw new Error("خطا در دریافت آدرس شبکه");
  return res.json();
}

export async function fetchPacks(): Promise<PackMetadata[]> {
  const res = await apiFetch(`${API_BASE}/api/v1/packs`);
  if (!res.ok) throw new Error("خطا در دریافت لیست پک‌ها");
  return res.json();
}

export async function fetchEditions(): Promise<PackEditionStatus[]> {
  const res = await apiFetch(`${API_BASE}/api/v1/editions`);
  if (!res.ok) throw new Error("خطا در دریافت وضعیت نسخه‌ها");
  return res.json();
}

export async function fetchFireModels(): Promise<FireModelOption[]> {
  const res = await apiFetch(`${API_BASE}/api/v1/packs/pack_fire_smoke/models`);
  if (!res.ok) throw new Error("خطا در دریافت لیست مدل‌های آتش‌سوزی");
  return res.json();
}

export async function fetchCameras(): Promise<CameraChannel[]> {
  const res = await apiFetch(`${API_BASE}/api/v1/packs/pack_fire_smoke/cameras`);
  if (!res.ok) throw new Error("خطا در دریافت لیست دوربین‌ها");
  return res.json();
}

export async function saveCamera(camera: CameraChannel): Promise<CameraChannel> {
  const res = await apiFetch(`${API_BASE}/api/v1/packs/pack_fire_smoke/cameras`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(camera)
  });
  if (!res.ok) throw new Error("خطا در ثبت دوربین جدید");
  return res.json();
}

export async function removeCameraById(cameraId: string): Promise<void> {
  const res = await apiFetch(
    `${API_BASE}/api/v1/packs/pack_fire_smoke/cameras/${encodeURIComponent(cameraId)}`,
    { method: "DELETE" }
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "امکان حذف این دوربین وجود ندارد" }));
    throw new Error(err.detail || "خطا در حذف دوربین");
  }
}

export async function saveCameraZones(
  cameraId: string,
  zones: RoiZone[]
): Promise<CameraChannel> {
  const res = await apiFetch(
    `${API_BASE}/api/v1/packs/pack_fire_smoke/cameras/${encodeURIComponent(cameraId)}/zones`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(zones)
    }
  );
  if (!res.ok) throw new Error("خطا در ذخیره نواحی ROI");
  return res.json();
}

export async function fetchIncidents(): Promise<IncidentRecord[]> {
  const res = await apiFetch(`${API_BASE}/api/v1/packs/pack_fire_smoke/incidents`);
  if (!res.ok) throw new Error("خطا در دریافت آرشیو حوادث");
  return res.json();
}

export async function acknowledgeIncidentById(incidentId: string): Promise<void> {
  const res = await apiFetch(
    `${API_BASE}/api/v1/packs/pack_fire_smoke/incidents/${encodeURIComponent(incidentId)}/ack`,
    { method: "POST" }
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "امکان تأیید حادثه وجود ندارد" }));
    throw new Error(err.detail || "خطا در تأیید حادثه");
  }
}

export async function deleteIncidentById(incidentId: string): Promise<void> {
  const res = await apiFetch(
    `${API_BASE}/api/v1/packs/pack_fire_smoke/incidents/${encodeURIComponent(incidentId)}`,
    { method: "DELETE" }
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "امکان حذف حادثه وجود ندارد" }));
    throw new Error(err.detail || "خطا در حذف حادثه");
  }
}

export function getIncidentSnapshotUrl(incidentId: string): string {
  return `${API_BASE}/api/v1/packs/pack_fire_smoke/incidents/${encodeURIComponent(incidentId)}/snapshot`;
}

export function getIncidentClipUrl(incidentId: string): string {
  return `${API_BASE}/api/v1/packs/pack_fire_smoke/incidents/${encodeURIComponent(incidentId)}/clip`;
}

export function getExcelCsvReportUrl(): string {
  return `${API_BASE}/api/v1/packs/pack_fire_smoke/reports/excel-csv`;
}

export function getOfficialReportUrl(incidentId?: string): string {
  const base = `${API_BASE}/api/v1/packs/pack_fire_smoke/reports/official-html`;
  return incidentId ? `${base}?incident_id=${encodeURIComponent(incidentId)}` : base;
}

export async function pollRtspCamera(
  cameraId: string,
  modelId: string = "auto",
  confThreshold: number = 0.35
): Promise<FireDetectionResponse> {
  const formData = new FormData();
  formData.append("model_id", modelId);
  formData.append("conf_threshold", String(confThreshold));
  formData.append("confirm_frames", "2");
  formData.append("include_annotated", "true");

  const res = await apiFetch(
    `${API_BASE}/api/v1/packs/pack_fire_smoke/cameras/${encodeURIComponent(cameraId)}/poll`,
    { method: "POST", body: formData }
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "خطا در دریافت تصویر از دوربین شبکه" }));
    throw new Error(err.detail || "خطا در دریافت تصویر از دوربین شبکه");
  }
  return res.json();
}

export async function activateLicenseKey(
  licenseKey: string
): Promise<PackEditionStatus[]> {
  const res = await apiFetch(`${API_BASE}/api/v1/editions/activate`, {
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

export async function detectFireImage(
  file: File,
  cameraId: string = "cam-main",
  modelId: string = "auto",
  confThreshold: number = 0.35
): Promise<FireDetectionResponse> {
  const formData = new FormData();
  formData.append("image", file);
  formData.append("camera_id", cameraId);
  formData.append("model_id", modelId);
  formData.append("conf_threshold", String(confThreshold));
  formData.append("include_annotated", "true");

  const res = await apiFetch(`${API_BASE}/api/v1/packs/pack_fire_smoke/detect`, {
    method: "POST",
    body: formData
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "خطا در پردازش تصویر" }));
    throw new Error(err.detail || "خطا در پردازش تصویر");
  }
  return res.json();
}

export async function detectFireLiveFrame(
  blob: Blob,
  cameraId: string = "cam-main",
  modelId: string = "auto",
  confThreshold: number = 0.35,
  confirmFrames: number = 2
): Promise<FireDetectionResponse> {
  const formData = new FormData();
  formData.append("image", blob, "stream.jpg");
  formData.append("camera_id", cameraId);
  formData.append("model_id", modelId);
  formData.append("conf_threshold", String(confThreshold));
  formData.append("confirm_frames", String(confirmFrames));

  const res = await apiFetch(`${API_BASE}/api/v1/packs/pack_fire_smoke/detect-stream-frame`, {
    method: "POST",
    body: formData
  });
  if (!res.ok) {
    throw new Error("خطا در پردازش فریم زنده");
  }
  return res.json();
}

export async function resetFireMonitor(cameraId: string = "cam-main"): Promise<void> {
  const formData = new FormData();
  formData.append("camera_id", cameraId);
  const res = await apiFetch(`${API_BASE}/api/v1/packs/pack_fire_smoke/reset-monitor`, {
    method: "POST",
    body: formData
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "امکان بازنشانی پایش وجود ندارد" }));
    throw new Error(err.detail || "خطا در بازنشانی پایش");
  }
}

export async function sendCopilotMessage(
  message: string,
  history: ChatTurn[],
  visualContext: VisualSceneContext | null
): Promise<CopilotChatResponse> {
  const res = await apiFetch(`${API_BASE}/api/v1/copilot/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      message,
      history,
      visual_context: visualContext
    })
  });
  if (!res.ok) throw new Error("خطا در ارتباط با دستیار ایمنی حریق");
  return res.json();
}

export async function synthesizeSpeechUrl(text: string): Promise<string> {
  const res = await apiFetch(`${API_BASE}/api/v1/audio/speak`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, lang: "fa", rate: 1.0 })
  });
  if (!res.ok) throw new Error("خطا در تولید صدای پاسخ");
  const blob = await res.blob();
  return URL.createObjectURL(blob);
}

export interface AlertDispatchConfig {
  webhook_url: string;
  telegram_bot_token: string;
  telegram_chat_id: string;
  iot_relay_url: string;
  enable_spatial_voice: boolean;
  min_alert_level: "warning" | "critical";
}

export async function runLabSimulation(
  scenario: "night_fire" | "early_smoke" | "false_alarm_lamp" | "safe_room"
): Promise<FireDetectionResponse> {
  const res = await apiFetch(
    `${API_BASE}/api/v1/packs/pack_fire_smoke/simulate/${encodeURIComponent(scenario)}`,
    { method: "POST" }
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "خطا در اجرای سناریوی آزمایشگاهی" }));
    throw new Error(err.detail || "خطا در اجرای سناریوی آزمایشگاهی");
  }
  return res.json();
}

export async function triggerAlertTestPulse(): Promise<void> {
  const res = await apiFetch(`${API_BASE}/api/v1/packs/pack_fire_smoke/alerts/test`, {
    method: "POST"
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "امکان اجرای تست هشدار وجود ندارد" }));
    throw new Error(err.detail || "خطا در اجرای تست هشدار");
  }
}
