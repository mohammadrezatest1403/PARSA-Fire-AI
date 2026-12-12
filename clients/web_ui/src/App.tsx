import { useEffect, useRef, useState } from "react";
import {
  acknowledgeIncidentById,
  activateLicenseKey,
  CameraChannel,
  ChatTurn,
  deleteIncidentById,
  detectFireImage,
  detectFireLiveFrame,
  fetchCameras,
  fetchEditions,
  fetchFireModels,
  fetchHardware,
  fetchIncidents,
  fetchInfo,
  fetchNetworkInfo,
  fetchPacks,
  FireDetectionItem,
  FireDetectionResponse,
  FireModelOption,
  getExcelCsvReportUrl,
  getIncidentClipUrl,
  getIncidentSnapshotUrl,
  getOfficialReportUrl,
  HardwareProfile,
  IncidentRecord,
  NetworkAccessInfo,
  PackEditionStatus,
  PackMetadata,
  PlatformInfo,
  pollRtspCamera,
  removeCameraById,
  resetFireMonitor,
  RoiZone,
  saveCamera,
  saveCameraZones,
  sendCopilotMessage,
  synthesizeSpeechUrl,
  VisualSceneContext
} from "./api";
import { generateQrDataUrl } from "./qrcode";

function playFireSirenPulse() {
  try {
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sawtooth";
    const now = ctx.currentTime;
    osc.frequency.setValueAtTime(760, now);
    osc.frequency.linearRampToValueAtTime(1180, now + 0.18);
    osc.frequency.linearRampToValueAtTime(760, now + 0.36);
    gain.gain.setValueAtTime(0.16, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.42);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + 0.43);
    osc.onended = () => {
      void ctx.close().catch(() => {});
    };
  } catch {
    // Ignore browser autoplay restrictions until interaction
  }
}

export default function App() {
  const [info, setInfo] = useState<PlatformInfo | null>(null);
  const [hardware, setHardware] = useState<HardwareProfile | null>(null);
  const [networkInfo, setNetworkInfo] = useState<NetworkAccessInfo | null>(null);
  const [packs, setPacks] = useState<PackMetadata[]>([]);
  const [editions, setEditions] = useState<Record<string, "free" | "pro">>({});
  const [fireModels, setFireModels] = useState<FireModelOption[]>([]);
  const [selectedModelId, setSelectedModelId] = useState<string>("auto");
  const [sensitivity, setSensitivity] = useState<number>(0.35);

  // Multi-Cam, ROI & Blackbox states
  const [cameras, setCameras] = useState<CameraChannel[]>([]);
  const [activeCameraId, setActiveCameraId] = useState<string>("cam-main");
  const [newCamName, setNewCamName] = useState("");
  const [newCamLocation, setNewCamLocation] = useState("");
  const [newCamUrl, setNewCamUrl] = useState("");
  const [matrixPolling, setMatrixPolling] = useState(false);
  const [matrixResults, setMatrixResults] = useState<Record<string, FireDetectionResponse>>({});
  const [incidents, setIncidents] = useState<IncidentRecord[]>([]);

  // ROI drawing states
  const [zoneDrawType, setZoneDrawType] = useState<"ignore" | "critical">("ignore");
  const [zoneDrawName, setZoneDrawName] = useState("");
  const [dragStart, setDragStart] = useState<{ x: number; y: number } | null>(null);
  const [dragCurrent, setDragCurrent] = useState<{ x: number; y: number } | null>(null);

  const [licenseInput, setLicenseInput] = useState("");
  const [licenseSuccess, setLicenseSuccess] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Navigation & Audio controls
  const [monitorMode, setMonitorMode] = useState<"live" | "matrix" | "photo" | "blackbox">("live");
  const [sirenEnabled, setSirenEnabled] = useState<boolean>(true);
  const [autoVoiceAlert, setAutoVoiceAlert] = useState<boolean>(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const lastSpokenIncidentRef = useRef<string | null>(null);

  // Photo scan states
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [photoResult, setPhotoResult] = useState<FireDetectionResponse | null>(null);
  const [loadingPhoto, setLoadingPhoto] = useState(false);

  // Live Camera Fire Watch states
  const [liveActive, setLiveActive] = useState(false);
  const [liveResult, setLiveResult] = useState<FireDetectionResponse | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const overlayCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const captureCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const liveBusyRef = useRef<boolean>(false);

  // Fire Safety Copilot Chat states
  const [chatMessages, setChatMessages] = useState<ChatTurn[]>([
    {
      role: "assistant",
      content:
        "مرکز فرماندهی PARSA Fire AI آماده است. پایش زنده دوربین یا دیوار چنددوربینه را فعال کنید تا وضعیت شعله، دود، نواحی حساس و دستورالعمل اطفای حریق را به‌صورت لحظه‌ای تحلیل کنم."
    }
  ]);
  const [chatInput, setChatInput] = useState("");
  const [chatSuggestions, setChatSuggestions] = useState<string[]>([
    "وضعیت خطر و سطح هشدار چطور است؟",
    "نوع خاموش‌کننده مناسب این صحنه چیست؟",
    "اقدامات ایمنی فوری را بگو",
    "گزارش خلاصه حادثه بنویس"
  ]);
  const [chatLoading, setChatLoading] = useState(false);
  const [latestScene, setLatestScene] = useState<VisualSceneContext | null>(null);

  const [deferredInstallPrompt, setDeferredInstallPrompt] = useState<any>(null);
  const galleryInputRef = useRef<HTMLInputElement | null>(null);
  const cameraInputRef = useRef<HTMLInputElement | null>(null);

  const activeCamera =
    cameras.find((c) => c.camera_id === activeCameraId) ?? {
      camera_id: "cam-main",
      name_fa: "دوربین اصلی",
      location_fa: "محوطه مرکزی",
      source_type: "browser_cam" as const,
      stream_url: "",
      enabled: true,
      zones: []
    };

  async function refreshIncidents() {
    const list = await fetchIncidents().catch(() => []);
    setIncidents(list);
  }

  async function loadDashboard() {
    try {
      setError(null);
      const [infoData, hwData, netData, packsData, editionsData, modelsData, camsData, incData] =
        await Promise.all([
          fetchInfo(),
          fetchHardware(),
          fetchNetworkInfo().catch(() => null),
          fetchPacks(),
          fetchEditions(),
          fetchFireModels().catch(() => []),
          fetchCameras().catch(() => []),
          fetchIncidents().catch(() => [])
        ]);
      setInfo(infoData);
      setHardware(hwData);
      setNetworkInfo(netData);
      setPacks(packsData);
      setFireModels(modelsData);
      setIncidents(incData);
      if (camsData.length > 0) {
        setCameras(camsData);
      }
      const map: Record<string, "free" | "pro"> = {};
      editionsData.forEach((item: PackEditionStatus) => {
        map[item.pack_id] = item.edition;
      });
      setEditions(map);
    } catch {
      setError("ارتباط با هسته PARSA Fire AI برقرار نشد. مطمئن شوید سرویس روشن است.");
    }
  }

  useEffect(() => {
    loadDashboard();
    const handler = (e: Event) => {
      e.preventDefault();
      setDeferredInstallPrompt(e);
    };
    window.addEventListener("beforeinstallprompt", handler);
    return () => window.removeEventListener("beforeinstallprompt", handler);
  }, []);

  useEffect(() => {
    if (monitorMode !== "live" && liveActive) {
      stopLiveCamera();
    }
    if (monitorMode !== "matrix" && matrixPolling) {
      setMatrixPolling(false);
    }
    if (monitorMode === "blackbox") {
      void refreshIncidents();
    }
  }, [monitorMode]);

  function triggerAlarmEffects(res: FireDetectionResponse) {
    if (res.latest_incident_id) {
      void refreshIncidents();
    }
    if (res.alarm_triggered && sirenEnabled) {
      playFireSirenPulse();
    }
    if (
      res.alarm_triggered &&
      autoVoiceAlert &&
      res.latest_incident_id &&
      lastSpokenIncidentRef.current !== res.latest_incident_id
    ) {
      lastSpokenIncidentRef.current = res.latest_incident_id;
      void speakBilingualText(`${res.status_title_fa}. ${res.advice_fa}`);
    }
  }

  // Live webcam frame loop
  useEffect(() => {
    if (!liveActive) return;
    const timer = window.setInterval(async () => {
      if (liveBusyRef.current) return;
      const video = videoRef.current;
      const capCanvas = captureCanvasRef.current;
      if (!video || !capCanvas || video.readyState < 2) return;

      liveBusyRef.current = true;
      try {
        const vw = video.videoWidth || 640;
        const vh = video.videoHeight || 480;
        capCanvas.width = vw;
        capCanvas.height = vh;
        const ctx = capCanvas.getContext("2d");
        if (!ctx) return;
        ctx.drawImage(video, 0, 0, vw, vh);

        const blob: Blob | null = await new Promise((resolve) =>
          capCanvas.toBlob(resolve, "image/jpeg", 0.8)
        );
        if (!blob) return;

        const res = await detectFireLiveFrame(blob, activeCameraId, selectedModelId, sensitivity, 2);
        setLiveResult(res);
        setMatrixResults((prev) => ({ ...prev, [activeCameraId]: res }));
        drawLiveFireOverlay(vw, vh, res.detections, activeCamera.zones);
        triggerAlarmEffects(res);

        setLatestScene({
          image_width: res.image_width,
          image_height: res.image_height,
          alert_level: res.alert_level,
          fire_count: res.fire_count,
          smoke_count: res.smoke_count,
          lighting_status: `${res.camera_name_fa} (${res.location_fa})`,
          inference_mode: res.inference_mode,
          selected_model_id: res.selected_model_id,
          detected_objects: res.detections
        });
      } catch {
        // Ignore transient frame errors
      } finally {
        liveBusyRef.current = false;
      }
    }, 650);

    return () => window.clearInterval(timer);
  }, [
    liveActive,
    activeCameraId,
    activeCamera.zones,
    selectedModelId,
    sensitivity,
    sirenEnabled,
    autoVoiceAlert
  ]);

  // Multi-cam RTSP / IP polling loop
  useEffect(() => {
    if (!matrixPolling) return;
    const rtspCams = cameras.filter((c) => c.enabled && c.stream_url.trim().length > 0);
    if (rtspCams.length === 0) return;

    const timer = window.setInterval(async () => {
      for (const cam of rtspCams) {
        try {
          const res = await pollRtspCamera(cam.camera_id, selectedModelId, sensitivity);
          setMatrixResults((prev) => ({ ...prev, [cam.camera_id]: res }));
          triggerAlarmEffects(res);
          if (res.alert_level !== "safe") {
            setLatestScene({
              image_width: res.image_width,
              image_height: res.image_height,
              alert_level: res.alert_level,
              fire_count: res.fire_count,
              smoke_count: res.smoke_count,
              lighting_status: `${res.camera_name_fa} (${res.location_fa})`,
              inference_mode: res.inference_mode,
              selected_model_id: res.selected_model_id,
              detected_objects: res.detections
            });
          }
        } catch {
          // Keep polling remaining streams
        }
      }
    }, 1200);

    return () => window.clearInterval(timer);
  }, [matrixPolling, cameras, selectedModelId, sensitivity, sirenEnabled, autoVoiceAlert]);

  function drawLiveFireOverlay(
    vw: number,
    vh: number,
    detections: FireDetectionItem[],
    zones: RoiZone[]
  ) {
    const canvas = overlayCanvasRef.current;
    if (!canvas) return;
    canvas.width = vw;
    canvas.height = vh;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.clearRect(0, 0, vw, vh);

    zones.forEach((z) => {
      const zx = z.x_pct * vw;
      const zy = z.y_pct * vh;
      const zw = z.w_pct * vw;
      const zh = z.h_pct * vh;
      const zColor = z.zone_type === "ignore" ? "#10b981" : "#e879f9";
      ctx.save();
      ctx.setLineDash([8, 5]);
      ctx.strokeStyle = zColor;
      ctx.lineWidth = 2;
      ctx.strokeRect(zx, zy, zw, zh);
      ctx.fillStyle = z.zone_type === "ignore" ? "rgba(16,185,129,0.14)" : "rgba(232,121,249,0.14)";
      ctx.fillRect(zx, zy, zw, zh);
      ctx.font = "bold 13px Vazirmatn, Tahoma, sans-serif";
      ctx.fillStyle = zColor;
      ctx.fillText(
        `${z.zone_type === "ignore" ? "مجاز" : "فوق‌حساس"}: ${z.name_fa}`,
        zx + 6,
        Math.max(16, zy + 18)
      );
      ctx.restore();
    });

    detections.forEach((det) => {
      if (det.bbox_xywh.length !== 4) return;
      const [x, y, w, h] = det.bbox_xywh;
      const isFire = det.label_en.toLowerCase() === "fire";
      const color = isFire ? "#ef4444" : "#f59e0b";

      ctx.strokeStyle = color;
      ctx.lineWidth = 4;
      ctx.strokeRect(x, y, w, h);

      const label = `${det.label_fa} (${Math.round(det.confidence * 100)}%)`;
      ctx.font = "bold 15px Vazirmatn, Tahoma, sans-serif";
      const textW = ctx.measureText(label).width + 16;
      const tagY = Math.max(0, y - 30);
      ctx.fillStyle = color;
      ctx.fillRect(x, tagY, textW, 28);
      ctx.fillStyle = "#ffffff";
      ctx.fillText(label, x + 8, tagY + 20);
    });
  }

  function handleCanvasMouseDown(e: React.MouseEvent<HTMLDivElement>) {
    const rect = e.currentTarget.getBoundingClientRect();
    const x = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const y = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
    setDragStart({ x, y });
    setDragCurrent({ x, y });
  }

  function handleCanvasMouseMove(e: React.MouseEvent<HTMLDivElement>) {
    if (!dragStart) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const x = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const y = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
    setDragCurrent({ x, y });
  }

  async function handleCanvasMouseUp() {
    if (!dragStart || !dragCurrent) return;
    const xPct = Math.min(dragStart.x, dragCurrent.x);
    const yPct = Math.min(dragStart.y, dragCurrent.y);
    const wPct = Math.abs(dragCurrent.x - dragStart.x);
    const hPct = Math.abs(dragCurrent.y - dragStart.y);
    setDragStart(null);
    setDragCurrent(null);

    if (wPct < 0.05 || hPct < 0.05) return;

    const defaultLabel =
      zoneDrawType === "ignore" ? "ناحیه مجاز (اجاق/جوشکاری)" : "ناحیه فوق‌حساس (تابلو برق)";
    const newZone: RoiZone = {
      zone_id: `zone-${Date.now()}`,
      name_fa: zoneDrawName.trim() || defaultLabel,
      zone_type: zoneDrawType,
      x_pct: Number(xPct.toFixed(3)),
      y_pct: Number(yPct.toFixed(3)),
      w_pct: Number(wPct.toFixed(3)),
      h_pct: Number(hPct.toFixed(3))
    };

    try {
      const updated = await saveCameraZones(activeCameraId, [...activeCamera.zones, newZone]);
      setCameras((prev) =>
        prev.map((c) => (c.camera_id === updated.camera_id ? updated : c))
      );
      setZoneDrawName("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در ذخیره ناحیه ROI");
    }
  }

  async function handleRemoveSingleZone(zoneId: string) {
    try {
      const nextZones = activeCamera.zones.filter((z) => z.zone_id !== zoneId);
      const updated = await saveCameraZones(activeCameraId, nextZones);
      setCameras((prev) =>
        prev.map((c) => (c.camera_id === updated.camera_id ? updated : c))
      );
    } catch {
      setError("خطا در حذف ناحیه انتخاب‌شده");
    }
  }

  async function handleAddRtspCamera(e: React.FormEvent) {
    e.preventDefault();
    if (!newCamName.trim() || !newCamUrl.trim()) return;
    const camId = `cam-${Date.now()}`;
    const camObj: CameraChannel = {
      camera_id: camId,
      name_fa: newCamName.trim(),
      location_fa: newCamLocation.trim() || "بخش صنعتی",
      source_type: newCamUrl.trim().startsWith("http") ? "http_snapshot" : "rtsp",
      stream_url: newCamUrl.trim(),
      enabled: true,
      zones: []
    };
    try {
      const saved = await saveCamera(camObj);
      setCameras((prev) => [...prev, saved]);
      setNewCamName("");
      setNewCamLocation("");
      setNewCamUrl("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در افزودن دوربین");
    }
  }

  async function handleDeleteCamera(camId: string) {
    try {
      await removeCameraById(camId);
      setCameras((prev) => prev.filter((c) => c.camera_id !== camId));
      if (activeCameraId === camId) {
        setActiveCameraId("cam-main");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در حذف دوربین");
    }
  }

  async function handleAcknowledgeIncident(incId: string) {
    await acknowledgeIncidentById(incId);
    await refreshIncidents();
  }

  async function handleDeleteIncident(incId: string) {
    await deleteIncidentById(incId);
    await refreshIncidents();
  }

  async function startLiveCamera() {
    setError(null);
    setLiveResult(null);
    await resetFireMonitor(activeCameraId);
    if (!navigator.mediaDevices?.getUserMedia) {
      setError(
        "مرورگر گوشی در اتصال HTTP اجازه دوربین زنده نمی‌دهد. از تب «اسکن عکس» استفاده کنید."
      );
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "environment" },
        audio: false
      });
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      setLiveActive(true);
    } catch {
      setError("دسترسی به دوربین مجاز نشد یا دوربینی روی دستگاه متصل نیست.");
    }
  }

  function stopLiveCamera() {
    setLiveActive(false);
    void resetFireMonitor(activeCameraId);
    const video = videoRef.current;
    if (video && video.srcObject) {
      const tracks = (video.srcObject as MediaStream).getTracks();
      tracks.forEach((t) => t.stop());
      video.srcObject = null;
    }
    const canvas = overlayCanvasRef.current;
    if (canvas) {
      const ctx = canvas.getContext("2d");
      ctx?.clearRect(0, 0, canvas.width, canvas.height);
    }
  }

  async function handleInstallPWA() {
    if (!deferredInstallPrompt) return;
    deferredInstallPrompt.prompt();
    await deferredInstallPrompt.userChoice.catch(() => {});
    setDeferredInstallPrompt(null);
  }

  function splitBilingualChunks(
    text: string
  ): { lang: "fa-IR" | "en-US"; text: string }[] {
    const regex = /([A-Za-z][A-Za-z0-9_.\-/+]*(?:\s+[A-Za-z][A-Za-z0-9_.\-/+]*)*)/g;
    const chunks: { lang: "fa-IR" | "en-US"; text: string }[] = [];
    let lastIndex = 0;
    let match: RegExpExecArray | null;

    while ((match = regex.exec(text)) !== null) {
      if (match.index > lastIndex) {
        const faPart = text.slice(lastIndex, match.index).trim();
        if (faPart) chunks.push({ lang: "fa-IR", text: faPart });
      }
      const enPart = match[0].replace(/[_-]+/g, " ").trim();
      if (enPart) chunks.push({ lang: "en-US", text: enPart });
      lastIndex = match.index + match[0].length;
    }

    if (lastIndex < text.length) {
      const tail = text.slice(lastIndex).trim();
      if (tail) chunks.push({ lang: "fa-IR", text: tail });
    }

    return chunks.length > 0 ? chunks : [{ lang: "fa-IR", text }];
  }

  async function playBackendFallbackAudio(text: string) {
    try {
      const audioUrl = await synthesizeSpeechUrl(text);
      const audio = new Audio(audioUrl);
      audio.onended = () => {
        setIsSpeaking(false);
        URL.revokeObjectURL(audioUrl);
      };
      audio.onerror = () => setIsSpeaking(false);
      await audio.play();
    } catch {
      setIsSpeaking(false);
    }
  }

  async function speakBilingualText(text: string) {
    setIsSpeaking(true);
    if (!("speechSynthesis" in window)) {
      await playBackendFallbackAudio(text);
      return;
    }

    window.speechSynthesis.cancel();
    const voices = window.speechSynthesis.getVoices();
    const faVoice = voices.find((v) => v.lang.toLowerCase().startsWith("fa"));
    const enVoice =
      voices.find(
        (v) =>
          v.lang.toLowerCase().startsWith("en-us") &&
          (v.name.includes("Natural") || v.name.includes("Aria") || v.name.includes("Jenny"))
      ) ?? voices.find((v) => v.lang.toLowerCase().startsWith("en"));

    const chunks = splitBilingualChunks(text);

    const speakChunk = (index: number) => {
      if (index >= chunks.length) {
        setIsSpeaking(false);
        return;
      }
      const chunk = chunks[index];
      const utterance = new SpeechSynthesisUtterance(chunk.text);
      utterance.lang = chunk.lang;
      if (chunk.lang === "en-US" && enVoice) {
        utterance.voice = enVoice;
        utterance.rate = 0.96;
      } else if (chunk.lang === "fa-IR" && faVoice) {
        utterance.voice = faVoice;
        utterance.rate = 1.0;
      }
      utterance.onend = () => speakChunk(index + 1);
      utterance.onerror = () => {
        void playBackendFallbackAudio(text);
      };
      window.speechSynthesis.speak(utterance);
    };

    speakChunk(0);
  }

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0] ?? null;
    setSelectedFile(file);
    setPhotoResult(null);
    if (file) {
      setPreviewUrl(URL.createObjectURL(file));
    } else {
      setPreviewUrl(null);
    }
  }

  async function handleActivateLicense(e: React.FormEvent) {
    e.preventDefault();
    if (!licenseInput.trim()) return;
    try {
      setError(null);
      setLicenseSuccess(null);
      const updatedList = await activateLicenseKey(licenseInput.trim());
      setEditions((prev) => {
        const next = { ...prev };
        updatedList.forEach((item) => {
          next[item.pack_id] = item.edition;
        });
        return next;
      });
      setLicenseInput("");
      setLicenseSuccess("نسخه صنعتی (PRO) تشخیص حریق با موفقیت فعال شد!");
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در فعال‌سازی لایسنس");
    }
  }

  async function handlePhotoDetect(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedFile) return;
    setLoadingPhoto(true);
    setError(null);
    try {
      const res = await detectFireImage(
        selectedFile,
        activeCameraId,
        selectedModelId,
        sensitivity
      );
      setPhotoResult(res);
      triggerAlarmEffects(res);
      setLatestScene({
        image_width: res.image_width,
        image_height: res.image_height,
        alert_level: res.alert_level,
        fire_count: res.fire_count,
        smoke_count: res.smoke_count,
        lighting_status: `${res.camera_name_fa} (${res.location_fa})`,
        inference_mode: res.inference_mode,
        selected_model_id: res.selected_model_id,
        detected_objects: res.detections
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در بررسی آتش‌سوزی");
    } finally {
      setLoadingPhoto(false);
    }
  }

  async function handleSendChat(customText?: string) {
    const text = (customText ?? chatInput).trim();
    if (!text || chatLoading) return;
    const nextHistory: ChatTurn[] = [...chatMessages, { role: "user", content: text }];
    setChatMessages(nextHistory);
    if (!customText) setChatInput("");
    setChatLoading(true);
    try {
      const resp = await sendCopilotMessage(text, nextHistory, latestScene);
      setChatMessages([...nextHistory, { role: "assistant", content: resp.reply_fa }]);
      if (resp.suggestions_fa.length > 0) {
        setChatSuggestions(resp.suggestions_fa);
      }
    } catch {
      setChatMessages([
        ...nextHistory,
        { role: "assistant", content: "خطا در ارتباط با دستیار ایمنی حریق رخ داد." }
      ]);
    } finally {
      setChatLoading(false);
    }
  }

  function downloadDataUrl(dataUrl: string, filename: string) {
    const a = document.createElement("a");
    a.href = dataUrl;
    a.download = filename;
    a.click();
  }

  const mobileConnectUrl = networkInfo?.mobile_urls?.[0] ?? "http://127.0.0.1:8765";
  const qrImageSrc = generateQrDataUrl(mobileConnectUrl);
  const spotlightAlert =
    Object.values(matrixResults).find((r) => r.alert_level === "critical") ??
    Object.values(matrixResults).find((r) => r.alert_level === "warning") ??
    null;

  const activeAlert =
    monitorMode === "matrix"
      ? spotlightAlert
      : monitorMode === "live"
      ? liveResult
      : monitorMode === "photo"
      ? photoResult
      : null;

  const threatClass =
    activeAlert?.alert_level === "critical"
      ? "threat-critical"
      : activeAlert?.alert_level === "warning"
      ? "threat-warning"
      : "";

  const flickerPct = Math.round((activeAlert?.flicker_score ?? 0) * 100);
  const driftPct = Math.round((activeAlert?.upward_drift_score ?? 0) * 100);
  const growthPct = Math.min(100, Math.max(0, Math.round(activeAlert?.growth_rate_pct_per_sec ?? 0)));

  return (
    <div className={`app-shell ${threatClass}`}>
      <div className="container">
        {/* Tactical Command Header */}
        <header className="command-header">
          <div className="brand-cluster">
            <div className="brand-emblem" aria-hidden="true">
              <svg width="26" height="26" viewBox="0 0 24 24" fill="none">
                <path
                  d="M12 2C12 2 7 7.2 7 12.5C7 15.5 9.2 18 12 18C14.8 18 17 15.5 17 12.5C17 10.6 16.1 8.8 15 7.4C14.8 9.2 13.7 10.3 12.5 10.3C11.4 10.3 10.7 9.3 11 7.8C11.4 5.8 12 2 12 2Z"
                  fill="#ef4444"
                />
                <path
                  d="M12 11C10.5 12.6 10 14 10 15.2C10 16.5 10.9 17.5 12 17.5C13.1 17.5 14 16.5 14 15.2C14 14 13.5 12.6 12 11Z"
                  fill="#fbbf24"
                />
                <circle cx="12" cy="12" r="10.2" stroke="rgba(56,189,248,0.45)" strokeWidth="1.2" strokeDasharray="3 3" />
              </svg>
            </div>
            <div>
              <h1 className="brand-title">{info?.name ?? "PARSA Fire AI"}</h1>
              <p className="brand-sub">
                {info?.tagline ?? "مرکز فرماندهی تشخیص زودهنگام آتش‌سوزی، دود و تحلیل فیزیک شعله"}
              </p>
            </div>
          </div>

          <div className="header-controls">
            <button
              type="button"
              className={`btn btn-sm ${sirenEnabled ? "btn-danger" : "btn-secondary"}`}
              onClick={() => {
                const next = !sirenEnabled;
                setSirenEnabled(next);
                if (next) playFireSirenPulse();
              }}
            >
              {sirenEnabled ? "آژیر هشدار: فعال 🔔" : "آژیر: بی‌صدا 🔇"}
            </button>

            <button
              type="button"
              className={`btn btn-sm ${autoVoiceAlert ? "btn-primary" : "btn-secondary"}`}
              onClick={() => setAutoVoiceAlert((v) => !v)}
            >
              {autoVoiceAlert ? "اعلام صوتی خودکار: روشن 🗣️" : "اعلام صوتی خودکار: خاموش"}
            </button>

            {deferredInstallPrompt && (
              <button type="button" className="btn btn-sm btn-secondary" onClick={handleInstallPWA}>
                نصب اپلیکیشن 📲
              </button>
            )}

            <span className={`status-pill ${info ? "online" : "offline"}`}>
              <span className="pulse-dot" />
              {info ? `سیستم آماده • v${info.version}` : "قطع ارتباط"}
            </span>
          </div>
        </header>

        {error && <div className="error-toast">{error}</div>}
        {licenseSuccess && <div className="success-toast">{licenseSuccess}</div>}

        {/* Active Threat Banner */}
        {activeAlert && (
          <div className={`alert-banner ${activeAlert.alert_level}`}>
            <div>
              <strong style={{ fontSize: "1.06rem", display: "block" }}>
                {activeAlert.status_title_fa}
              </strong>
              <span style={{ fontSize: "0.88rem", display: "block", marginTop: 2 }}>
                {activeAlert.advice_fa}
              </span>
              <span style={{ fontSize: "0.78rem", opacity: 0.9, marginTop: 5, display: "inline-block" }}>
                تله‌متری فیزیک: {activeAlert.physics_summary_fa}
              </span>
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              {activeAlert.latest_incident_id && (
                <a
                  href={getOfficialReportUrl(activeAlert.latest_incident_id)}
                  target="_blank"
                  rel="noreferrer"
                  className="btn btn-sm btn-secondary"
                >
                  برگه گزارش PDF 📄
                </a>
              )}
              <button
                type="button"
                className="btn btn-sm btn-secondary"
                onClick={() =>
                  speakBilingualText(`${activeAlert.status_title_fa}. ${activeAlert.advice_fa}`)
                }
                disabled={isSpeaking}
              >
                {isSpeaking ? "در حال پخش..." : "خواندن هشدار 🔊"}
              </button>
            </div>
          </div>
        )}

        {/* Real-Time Command KPI Strip */}
        <div className="kpi-strip">
          <div className="kpi-card">
            <div className="kpi-label">
              <span>وضعیت لحظه‌ای پایش</span>
              <span>🛡️</span>
            </div>
            <div
              className="kpi-value"
              style={{
                color:
                  activeAlert?.alert_level === "critical"
                    ? "#f87171"
                    : activeAlert?.alert_level === "warning"
                    ? "#fbbf24"
                    : "#34d399"
              }}
            >
              {activeAlert?.alert_level === "critical"
                ? "هشدار بحرانی (FIRE)"
                : activeAlert?.alert_level === "warning"
                ? "هشدار دود (SMOKE)"
                : "وضعیت عادی و ایمن"}
            </div>
            <div className="kpi-sub">
              {activeAlert
                ? `زمان پردازش: ${activeAlert.elapsed_ms} میلی‌ثانیه`
                : "در انتظار فریم دوربین"}
            </div>
          </div>

          <div className="kpi-card">
            <div className="kpi-label">
              <span>دینامیک فیزیک شعله</span>
              <span>🔥</span>
            </div>
            <div className="kpi-value">
              لرزش {flickerPct}% • رشد {activeAlert?.growth_rate_pct_per_sec ?? 0}%/s
            </div>
            <div className="kpi-sub">
              {activeAlert?.low_light_enhanced
                ? "دید در شب خودکار (CLAHE) فعال"
                : "نور محیط متعادل"}
            </div>
          </div>

          <div className="kpi-card">
            <div className="kpi-label">
              <span>سپر ضد آلارم کاذب</span>
              <span>🎯</span>
            </div>
            <div className="kpi-value">
              {activeAlert?.false_alarm_filtered_count ?? 0} نور ثابت مسدودشده
            </div>
            <div className="kpi-sub">
              {activeCamera.zones.length} ناحیه ROI فعال روی {activeCamera.name_fa}
            </div>
          </div>

          <div className="kpi-card">
            <div className="kpi-label">
              <span>کانال‌ها و جعبه‌سیاه</span>
              <span>📼</span>
            </div>
            <div className="kpi-value">
              {cameras.length} دوربین • {incidents.length} پرونده
            </div>
            <div className="kpi-sub">
              <button
                type="button"
                onClick={() => setMonitorMode("blackbox")}
                style={{
                  background: "none",
                  border: "none",
                  color: "#38bdf8",
                  padding: 0,
                  cursor: "pointer",
                  fontFamily: "inherit",
                  fontSize: "0.76rem"
                }}
              >
                مشاهده آرشیو ویدیویی و گزارش‌ها ←
              </button>
            </div>
          </div>
        </div>

        {/* Main Tactical Monitoring Console */}
        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">اتاق پایش زنده، چنددوربینه و جعبه‌سیاه حریق</h2>
            <div className="tab-bar">
              <button
                type="button"
                className={`tab-btn ${monitorMode === "live" ? "active" : ""}`}
                onClick={() => setMonitorMode("live")}
              >
                پایش زنده + ROI 🎥
              </button>
              <button
                type="button"
                className={`tab-btn ${monitorMode === "matrix" ? "active" : ""}`}
                onClick={() => setMonitorMode("matrix")}
              >
                دیوار چنددوربینه ({cameras.length}) 🛰️
              </button>
              <button
                type="button"
                className={`tab-btn ${monitorMode === "photo" ? "active" : ""}`}
                onClick={() => setMonitorMode("photo")}
              >
                اسکن عکس 🔥
              </button>
              <button
                type="button"
                className={`tab-btn ${monitorMode === "blackbox" ? "active" : ""}`}
                onClick={() => setMonitorMode("blackbox")}
              >
                جعبه‌سیاه حوادث ({incidents.length}) 📼
              </button>
            </div>
          </div>

          {monitorMode !== "blackbox" && (
            <div className="grid-3" style={{ marginBottom: 16 }}>
              <div>
                <label style={{ display: "block", fontSize: "0.78rem", color: "#94a3b8", marginBottom: 5 }}>
                  دوربین فعال:
                </label>
                <select
                  className="input-control"
                  value={activeCameraId}
                  onChange={(e) => setActiveCameraId(e.target.value)}
                >
                  {cameras.map((cam) => (
                    <option key={cam.camera_id} value={cam.camera_id}>
                      {cam.name_fa} — {cam.location_fa} ({cam.zones.length} ROI)
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label style={{ display: "block", fontSize: "0.78rem", color: "#94a3b8", marginBottom: 5 }}>
                  موتور تشخیص حریق:
                </label>
                <select
                  className="input-control"
                  value={selectedModelId}
                  onChange={(e) => setSelectedModelId(e.target.value)}
                >
                  <option value="auto">خودکار (ONNX اختصاصی یا حسگر فوری داخلی)</option>
                  {fireModels.map((m) => (
                    <option key={m.model_id} value={m.model_id}>
                      {m.description_fa} ({m.installed ? "نصب‌شده" : "آماده نصب"})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label style={{ display: "block", fontSize: "0.78rem", color: "#94a3b8", marginBottom: 5 }}>
                  آستانه حساسیت تشخیص: <strong>{Math.round(sensitivity * 100)}%</strong>
                </label>
                <input
                  type="range"
                  min="0.20"
                  max="0.75"
                  step="0.05"
                  value={sensitivity}
                  onChange={(e) => setSensitivity(parseFloat(e.target.value))}
                  style={{ width: "100%", marginTop: 9, accentColor: "#38bdf8" }}
                />
              </div>
            </div>
          )}

          {monitorMode === "live" && (
            <div className="grid-2" style={{ alignItems: "start" }}>
              <div>
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
                  {!liveActive ? (
                    <button type="button" className="btn btn-primary" onClick={startLiveCamera}>
                      شروع پایش زنده دوربین ▶️
                    </button>
                  ) : (
                    <button type="button" className="btn btn-danger" onClick={stopLiveCamera}>
                      توقف پایش زنده ⏹️
                    </button>
                  )}
                  {liveResult && (
                    <span className="status-pill online">
                      شعله: {liveResult.fire_count} • دود: {liveResult.smoke_count}
                    </span>
                  )}
                </div>

                <div
                  onMouseDown={handleCanvasMouseDown}
                  onMouseMove={handleCanvasMouseMove}
                  onMouseUp={handleCanvasMouseUp}
                  className={`viewfinder-wrap ${
                    liveResult?.alert_level === "critical" ? "crit-border" : ""
                  }`}
                >
                  <span className="hud-corner hud-tl" />
                  <span className="hud-corner hud-tr" />
                  <span className="hud-corner hud-bl" />
                  <span className="hud-corner hud-br" />
                  {liveActive && (
                    <span className="hud-rec-badge">
                      <span className="pulse-dot" />
                      LIVE • BLACKBOX BUFFER
                    </span>
                  )}
                  <video
                    ref={videoRef}
                    playsInline
                    muted
                    style={{ width: "100%", display: "block", minHeight: 280 }}
                  />
                  <canvas
                    ref={overlayCanvasRef}
                    style={{
                      position: "absolute",
                      inset: 0,
                      width: "100%",
                      height: "100%",
                      pointerEvents: "none"
                    }}
                  />
                  {dragStart && dragCurrent && (
                    <div
                      style={{
                        position: "absolute",
                        left: `${Math.min(dragStart.x, dragCurrent.x) * 100}%`,
                        top: `${Math.min(dragStart.y, dragCurrent.y) * 100}%`,
                        width: `${Math.abs(dragCurrent.x - dragStart.x) * 100}%`,
                        height: `${Math.abs(dragCurrent.y - dragStart.y) * 100}%`,
                        border: `2px dashed ${zoneDrawType === "ignore" ? "#10b981" : "#e879f9"}`,
                        background:
                          zoneDrawType === "ignore"
                            ? "rgba(16, 185, 129, 0.22)"
                            : "rgba(232, 121, 249, 0.22)",
                        pointerEvents: "none"
                      }}
                    />
                  )}
                  <canvas ref={captureCanvasRef} style={{ display: "none" }} />
                </div>
              </div>

              {/* Right Column: Live Physics Meters & ROI Zone Builder */}
              <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
                <div
                  style={{
                    padding: 14,
                    borderRadius: 14,
                    background: "rgba(7, 11, 20, 0.72)",
                    border: "1px solid rgba(148, 163, 184, 0.16)"
                  }}
                >
                  <strong style={{ fontSize: "0.9rem", display: "block", marginBottom: 10 }}>
                    آنالیز لحظه‌ای فیزیک حریق
                  </strong>

                  <div className="meter-row">
                    <div className="meter-header">
                      <span>لرزش فرکانسی شعله (Flicker)</span>
                      <span>{flickerPct}%</span>
                    </div>
                    <div className="meter-track">
                      <div
                        className="meter-fill"
                        style={{
                          width: `${flickerPct}%`,
                          background: "linear-gradient(90deg, #f59e0b, #ef4444)"
                        }}
                      />
                    </div>
                  </div>

                  <div className="meter-row">
                    <div className="meter-header">
                      <span>بردار صعود دود (Smoke Drift)</span>
                      <span>{driftPct}%</span>
                    </div>
                    <div className="meter-track">
                      <div
                        className="meter-fill"
                        style={{
                          width: `${driftPct}%`,
                          background: "linear-gradient(90deg, #38bdf8, #818cf8)"
                        }}
                      />
                    </div>
                  </div>

                  <div className="meter-row" style={{ marginBottom: 0 }}>
                    <div className="meter-header">
                      <span>سرعت گسترش کادر آتش</span>
                      <span>{activeAlert?.growth_rate_pct_per_sec ?? 0}% / ثانیه</span>
                    </div>
                    <div className="meter-track">
                      <div
                        className="meter-fill"
                        style={{
                          width: `${growthPct}%`,
                          background: "linear-gradient(90deg, #10b981, #ef4444)"
                        }}
                      />
                    </div>
                  </div>
                </div>

                <div
                  style={{
                    padding: 14,
                    borderRadius: 14,
                    background: "rgba(7, 11, 20, 0.72)",
                    border: "1px solid rgba(148, 163, 184, 0.16)"
                  }}
                >
                  <strong style={{ fontSize: "0.9rem", display: "block", marginBottom: 4 }}>
                    ویرایشگر نواحی هوشمند (ROI Zones)
                  </strong>
                  <p style={{ margin: "0 0 10px", fontSize: "0.78rem", color: "#94a3b8" }}>
                    روی کادر دوربین موس را بکشید تا ناحیه جدید ثبت شود:
                  </p>

                  <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                    <select
                      className="input-control"
                      value={zoneDrawType}
                      onChange={(e) => setZoneDrawType(e.target.value as "ignore" | "critical")}
                    >
                      <option value="ignore">ناحیه مجاز (نادیده گرفتن شعله اجاق / جوشکاری)</option>
                      <option value="critical">ناحیه فوق‌حساس (تابلو برق / مخزن سوخت)</option>
                    </select>
                    <input
                      type="text"
                      className="input-control"
                      value={zoneDrawName}
                      onChange={(e) => setZoneDrawName(e.target.value)}
                      placeholder="نام ناحیه (مثلاً: اجاق گاز یا تابلو برق)"
                    />
                  </div>

                  {activeCamera.zones.length > 0 && (
                    <div style={{ marginTop: 10, display: "flex", flexDirection: "column", gap: 6 }}>
                      {activeCamera.zones.map((z) => (
                        <div
                          key={z.zone_id}
                          style={{
                            display: "flex",
                            justifyContent: "space-between",
                            alignItems: "center",
                            padding: "6px 10px",
                            borderRadius: 8,
                            background: "rgba(15, 23, 42, 0.9)",
                            border: `1px solid ${
                              z.zone_type === "ignore"
                                ? "rgba(16, 185, 129, 0.4)"
                                : "rgba(232, 121, 249, 0.4)"
                            }`,
                            fontSize: "0.78rem"
                          }}
                        >
                          <span>
                            {z.zone_type === "ignore" ? "🟢 مجاز:" : "🟣 فوق‌حساس:"} {z.name_fa}
                          </span>
                          <button
                            type="button"
                            className="btn btn-sm btn-secondary"
                            style={{ padding: "2px 8px" }}
                            onClick={() => handleRemoveSingleZone(z.zone_id)}
                          >
                            ✕
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}

          {monitorMode === "matrix" && (
            <div>
              <form
                onSubmit={handleAddRtspCamera}
                style={{
                  display: "flex",
                  gap: 8,
                  flexWrap: "wrap",
                  marginBottom: 14,
                  padding: 12,
                  borderRadius: 12,
                  background: "rgba(7, 11, 20, 0.72)",
                  border: "1px solid rgba(56, 189, 248, 0.25)"
                }}
              >
                <input
                  type="text"
                  className="input-control"
                  style={{ flex: 1, minWidth: 140 }}
                  value={newCamName}
                  onChange={(e) => setNewCamName(e.target.value)}
                  placeholder="نام دوربین (مثلاً: دوربین انبار ۱)"
                />
                <input
                  type="text"
                  className="input-control"
                  style={{ flex: 1, minWidth: 140 }}
                  value={newCamLocation}
                  onChange={(e) => setNewCamLocation(e.target.value)}
                  placeholder="محل نصب (مثلاً: سالن تولید)"
                />
                <input
                  type="text"
                  dir="ltr"
                  className="input-control"
                  style={{ flex: 2, minWidth: 220 }}
                  value={newCamUrl}
                  onChange={(e) => setNewCamUrl(e.target.value)}
                  placeholder="rtsp://user:pass@192.168.1.50:554/stream1"
                />
                <button type="submit" className="btn btn-primary">
                  افزودن دوربین +
                </button>
              </form>

              <div style={{ marginBottom: 14 }}>
                <button
                  type="button"
                  className={`btn ${matrixPolling ? "btn-danger" : "btn-primary"}`}
                  onClick={() => setMatrixPolling((v) => !v)}
                >
                  {matrixPolling
                    ? "توقف پایش ماتریسی دوربین‌های شبکه ⏹️"
                    : "شروع پایش هم‌زمان تمام دوربین‌های شبکه 🛰️"}
                </button>
              </div>

              {spotlightAlert && (
                <div
                  style={{
                    border: "2px solid #ef4444",
                    borderRadius: 14,
                    padding: 14,
                    marginBottom: 16,
                    background: "rgba(239, 68, 68, 0.16)"
                  }}
                >
                  <strong style={{ color: "#fecaca", display: "block", marginBottom: 8 }}>
                    زوم خودکار روی کانون خطر: {spotlightAlert.camera_name_fa} (
                    {spotlightAlert.location_fa})
                  </strong>
                  {spotlightAlert.annotated_image_b64 && (
                    <img
                      src={spotlightAlert.annotated_image_b64}
                      alt="زوم کانون خطر"
                      className="preview-frame"
                      style={{ maxHeight: 320, borderColor: "#ef4444" }}
                    />
                  )}
                </div>
              )}

              <div className="grid-2">
                {cameras.map((cam) => {
                  const res = matrixResults[cam.camera_id];
                  const isCrit = res?.alert_level === "critical";
                  return (
                    <div
                      key={cam.camera_id}
                      style={{
                        padding: 14,
                        borderRadius: 14,
                        background: "rgba(7, 11, 20, 0.72)",
                        border: isCrit
                          ? "2px solid #ef4444"
                          : "1px solid rgba(148, 163, 184, 0.2)"
                      }}
                    >
                      <div
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "center",
                          marginBottom: 8
                        }}
                      >
                        <div>
                          <strong>{cam.name_fa}</strong>
                          <div style={{ fontSize: "0.78rem", color: "#94a3b8" }}>
                            {cam.location_fa} • {cam.source_type}
                          </div>
                        </div>
                        {cam.camera_id !== "cam-main" && (
                          <button
                            type="button"
                            className="btn btn-sm btn-secondary"
                            onClick={() => handleDeleteCamera(cam.camera_id)}
                          >
                            حذف
                          </button>
                        )}
                      </div>

                      {res?.annotated_image_b64 ? (
                        <img
                          src={res.annotated_image_b64}
                          alt={cam.name_fa}
                          style={{ width: "100%", borderRadius: 10, marginBottom: 8 }}
                        />
                      ) : (
                        <div
                          style={{
                            padding: 24,
                            textAlign: "center",
                            borderRadius: 10,
                            background: "rgba(15, 23, 42, 0.8)",
                            color: "#94a3b8",
                            fontSize: "0.82rem",
                            marginBottom: 8
                          }}
                        >
                          {cam.stream_url
                            ? "آماده دریافت فریم از جریان RTSP / IP"
                            : "دوربین مرورگر (فعال در تب پایش زنده)"}
                        </div>
                      )}

                      <div style={{ fontSize: "0.82rem" }}>
                        وضعیت:{" "}
                        <strong style={{ color: isCrit ? "#f87171" : "#34d399" }}>
                          {res ? res.status_title_fa : "در انتظار پایش"}
                        </strong>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {monitorMode === "photo" && (
            <form onSubmit={handlePhotoDetect}>
              <input
                ref={galleryInputRef}
                type="file"
                accept="image/*"
                onChange={handleFileChange}
                style={{ display: "none" }}
              />
              <input
                ref={cameraInputRef}
                type="file"
                accept="image/*"
                capture="environment"
                onChange={handleFileChange}
                style={{ display: "none" }}
              />

              <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginBottom: 14 }}>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => cameraInputRef.current?.click()}
                >
                  عکاسی با دوربین گوشی 📷
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => galleryInputRef.current?.click()}
                >
                  انتخاب فایل تصویر 📁
                </button>
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={!selectedFile || loadingPhoto}
                >
                  {loadingPhoto ? "در حال اسکن حریق..." : "اسکن آتش‌سوزی و دود 🔥"}
                </button>
              </div>

              {previewUrl && !photoResult?.annotated_image_b64 && (
                <img src={previewUrl} alt="پیش‌نمایش" className="preview-frame" />
              )}

              {photoResult?.annotated_image_b64 && (
                <div>
                  <img
                    src={photoResult.annotated_image_b64}
                    alt="نتیجه تشخیص آتش‌سوزی"
                    className="preview-frame"
                    style={{
                      borderColor: photoResult.alert_level === "critical" ? "#ef4444" : "#38bdf8"
                    }}
                  />
                  <div style={{ marginTop: 10, display: "flex", gap: 8, flexWrap: "wrap" }}>
                    <button
                      type="button"
                      className="btn btn-sm btn-secondary"
                      onClick={() =>
                        downloadDataUrl(photoResult.annotated_image_b64!, "parsa-fire-alert.jpg")
                      }
                    >
                      دانلود تصویر هشدار ⬇️
                    </button>
                    {photoResult.detections.map((det, idx) => (
                      <span
                        key={idx}
                        className={`status-pill ${det.label_en === "fire" ? "offline" : "pro"}`}
                      >
                        #{idx + 1} {det.label_fa} ({Math.round(det.confidence * 100)}%) •{" "}
                        {det.zone_fa}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </form>
          )}

          {monitorMode === "blackbox" && (
            <div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 14 }}>
                <a
                  href={getExcelCsvReportUrl()}
                  download="parsa-fire-incidents.csv"
                  className="btn btn-primary"
                >
                  دانلود خروجی اکسل (Excel CSV) 📊
                </a>
                <a
                  href={getOfficialReportUrl()}
                  target="_blank"
                  rel="noreferrer"
                  className="btn btn-secondary"
                >
                  گزارش رسمی آتش‌نشانی و بیمه (PDF) 📄
                </a>
                <button type="button" className="btn btn-secondary" onClick={refreshIncidents}>
                  به‌روزرسانی آرشیو 🔄
                </button>
              </div>

              {incidents.length === 0 ? (
                <div
                  style={{
                    padding: 28,
                    textAlign: "center",
                    borderRadius: 12,
                    background: "rgba(7, 11, 20, 0.65)",
                    color: "#94a3b8"
                  }}
                >
                  هنوز هیچ هشدار حریقی در جعبه‌سیاه ثبت نشده است. با شناسایی اولین شعله یا دود،
                  ویدیوی قبل از حادثه و برگه گزارش رسمی به‌طور خودکار اینجا ثبت می‌شود.
                </div>
              ) : (
                <div className="grid-2">
                  {incidents.map((inc) => (
                    <div
                      key={inc.incident_id}
                      style={{
                        padding: 14,
                        borderRadius: 14,
                        background: "rgba(7, 11, 20, 0.72)",
                        border:
                          inc.alert_level === "critical"
                            ? "1px solid rgba(239, 68, 68, 0.6)"
                            : "1px solid rgba(245, 158, 11, 0.6)"
                      }}
                    >
                      <div
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "center",
                          marginBottom: 8
                        }}
                      >
                        <strong style={{ fontSize: "0.9rem" }}>{inc.incident_id}</strong>
                        <span className={`status-pill ${inc.acknowledged ? "online" : "pro"}`}>
                          {inc.acknowledged ? "تأیید و بررسی شد ✅" : "نیازمند بررسی"}
                        </span>
                      </div>

                      <div style={{ fontSize: "0.78rem", color: "#94a3b8", marginBottom: 8 }}>
                        زمان: {inc.created_at_iso} • {inc.camera_name_fa} ({inc.location_fa})
                      </div>

                      {inc.has_snapshot && (
                        <img
                          src={getIncidentSnapshotUrl(inc.incident_id)}
                          alt={inc.incident_id}
                          style={{
                            width: "100%",
                            maxHeight: 190,
                            objectFit: "cover",
                            borderRadius: 10,
                            marginBottom: 8
                          }}
                        />
                      )}

                      <div style={{ fontSize: "0.84rem", marginBottom: 10 }}>
                        <strong>{inc.status_title_fa}</strong>
                        <div style={{ fontSize: "0.78rem", color: "#94a3b8", marginTop: 4 }}>
                          شعله: {inc.fire_count} • دود: {inc.smoke_count} • اطمینان:{" "}
                          {Math.round(inc.max_confidence * 100)}% • نرخ رشد: {inc.growth_rate}%/s
                        </div>
                      </div>

                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                        {inc.has_clip && (
                          <a
                            href={getIncidentClipUrl(inc.incident_id)}
                            download={`${inc.incident_id}.avi`}
                            className="btn btn-sm btn-primary"
                          >
                            ویدیوی جعبه‌سیاه (AVI) 🎬
                          </a>
                        )}
                        <a
                          href={getOfficialReportUrl(inc.incident_id)}
                          target="_blank"
                          rel="noreferrer"
                          className="btn btn-sm btn-secondary"
                        >
                          گزارش PDF 🖨️
                        </a>
                        {!inc.acknowledged && (
                          <button
                            type="button"
                            className="btn btn-sm btn-secondary"
                            onClick={() => handleAcknowledgeIncident(inc.incident_id)}
                          >
                            تأیید ✅
                          </button>
                        )}
                        <button
                          type="button"
                          className="btn btn-sm btn-secondary"
                          onClick={() => handleDeleteIncident(inc.incident_id)}
                        >
                          حذف
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </section>

        {/* Bottom Command Split: Fire Safety Copilot + System/Mobile Bridge */}
        <div className="grid-2" style={{ alignItems: "start" }}>
          <section className="panel" style={{ marginBottom: 0 }}>
            <div className="panel-header">
              <h2 className="panel-title">دستیار هوشمند ایمنی حریق (Fire Safety Copilot)</h2>
              <span className="status-pill online">متصل به تله‌متری زنده</span>
            </div>

            <div className="chat-feed">
              {chatMessages.map((m, idx) => (
                <div key={idx} className={`chat-bubble ${m.role}`}>
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 10 }}>
                    <span>{m.content}</span>
                    {m.role === "assistant" && (
                      <button
                        type="button"
                        onClick={() => speakBilingualText(m.content)}
                        style={{
                          background: "transparent",
                          border: "none",
                          color: "#cbd5e1",
                          cursor: "pointer",
                          flexShrink: 0
                        }}
                        title="خواندن صوتی"
                      >
                        🔊
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>

            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 10 }}>
              {chatSuggestions.map((sug, i) => (
                <button
                  key={i}
                  type="button"
                  className="btn btn-sm btn-secondary"
                  onClick={() => handleSendChat(sug)}
                >
                  {sug}
                </button>
              ))}
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                handleSendChat();
              }}
              style={{ display: "flex", gap: 8 }}
            >
              <input
                type="text"
                className="input-control"
                value={chatInput}
                onChange={(e) => setChatInput(e.target.value)}
                placeholder="درباره خاموش‌کننده مناسب، تخلیه یا گزارش حادثه بپرسید..."
              />
              <button
                type="submit"
                className="btn btn-primary"
                disabled={chatLoading || !chatInput.trim()}
                style={{ whiteSpace: "nowrap" }}
              >
                {chatLoading ? "..." : "ارسال"}
              </button>
            </form>
          </section>

          <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
            <section className="panel" style={{ marginBottom: 0 }}>
              <div className="panel-header">
                <h2 className="panel-title">اتصال بی‌سیم دوربین گوشی (QR Bridge)</h2>
                <span className="status-pill">Wi-Fi آفلاین</span>
              </div>
              <div style={{ display: "flex", gap: 16, alignItems: "center", flexWrap: "wrap" }}>
                <img
                  src={qrImageSrc}
                  alt="QR Code اتصال گوشی"
                  style={{
                    width: 112,
                    height: 112,
                    borderRadius: 12,
                    padding: 4,
                    border: "1px solid rgba(56, 189, 248, 0.45)",
                    background: "#ffffff"
                  }}
                />
                <div style={{ flex: 1, minWidth: 180 }}>
                  <div style={{ fontSize: "0.82rem", color: "#94a3b8" }}>
                    بارکد را با دوربین گوشی (آیفون یا اندروید) اسکن کنید:
                  </div>
                  <div
                    dir="ltr"
                    style={{ color: "#38bdf8", fontWeight: 700, fontSize: "0.95rem", marginTop: 4 }}
                  >
                    {mobileConnectUrl}
                  </div>
                  {hardware && (
                    <div style={{ fontSize: "0.78rem", color: "#94a3b8", marginTop: 10 }}>
                      موتور پردازش: {hardware.gpu.available ? hardware.gpu.name : "CPU"} • حافظه آزاد:{" "}
                      {hardware.memory.available_gb} GB از {hardware.memory.total_gb} GB
                    </div>
                  )}
                </div>
              </div>
            </section>

            <section className="panel" style={{ marginBottom: 0 }}>
              <div className="panel-header">
                <h2 className="panel-title">مدیریت لایسنس صنعتی (PRO Edition)</h2>
                {packs.map((pack) => {
                  const activeEdition = editions[pack.pack_id] ?? "free";
                  return (
                    <span
                      key={pack.pack_id}
                      className={`status-pill ${activeEdition === "pro" ? "pro" : ""}`}
                    >
                      {activeEdition === "pro" ? "نسخه PRO فعال ⭐" : "نسخه FREE"}
                    </span>
                  );
                })}
              </div>

              <form onSubmit={handleActivateLicense} style={{ display: "flex", gap: 8 }}>
                <input
                  type="text"
                  className="input-control"
                  value={licenseInput}
                  onChange={(e) => setLicenseInput(e.target.value)}
                  placeholder="کد لایسنس Pro را وارد کنید (PARSA-FIRE-PRO-...)"
                />
                <button type="submit" className="btn btn-primary" style={{ whiteSpace: "nowrap" }}>
                  فعال‌سازی
                </button>
              </form>
            </section>
          </div>
        </div>
      </div>
    </div>
  );
}
