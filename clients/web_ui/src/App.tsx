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
    // Ignore autoplay restrictions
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

  // Multi-Cam, ROI & Incident Blackbox states
  const [cameras, setCameras] = useState<CameraChannel[]>([]);
  const [activeCameraId, setActiveCameraId] = useState<string>("cam-main");
  const [newCamName, setNewCamName] = useState("");
  const [newCamLocation, setNewCamLocation] = useState("");
  const [newCamUrl, setNewCamUrl] = useState("");
  const [matrixPolling, setMatrixPolling] = useState(false);
  const [matrixResults, setMatrixResults] = useState<Record<string, FireDetectionResponse>>({});
  const [incidents, setIncidents] = useState<IncidentRecord[]>([]);

  // ROI Zone drawing states
  const [zoneDrawType, setZoneDrawType] = useState<"ignore" | "critical">("ignore");
  const [zoneDrawName, setZoneDrawName] = useState("");
  const [dragStart, setDragStart] = useState<{ x: number; y: number } | null>(null);
  const [dragCurrent, setDragCurrent] = useState<{ x: number; y: number } | null>(null);

  const [licenseInput, setLicenseInput] = useState("");
  const [licenseSuccess, setLicenseSuccess] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Monitor Mode: "live" | "matrix" | "photo" | "blackbox"
  const [monitorMode, setMonitorMode] = useState<"live" | "matrix" | "photo" | "blackbox">("live");
  const [sirenEnabled, setSirenEnabled] = useState<boolean>(true);
  const [isSpeaking, setIsSpeaking] = useState(false);

  // Single photo inspection states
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
        "سلام! من دستیار تخصصی ایمنی حریق PARSA Fire AI هستم. دوربین زنده یا ماتریس چنددوربینه را روشن کنید تا وضعیت شعله، دود، نواحی حساس و گزارش‌های جعبه‌سیاه را بررسی کنم."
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
      setError("ارتباط با سرور PARSA Fire AI برقرار نشد. مطمئن شوید سرویس روشن است.");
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

        if (res.latest_incident_id) {
          void refreshIncidents();
        }
        if (res.alarm_triggered && sirenEnabled) {
          playFireSirenPulse();
        }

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
  }, [liveActive, activeCameraId, activeCamera.zones, selectedModelId, sensitivity, sirenEnabled]);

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
          if (res.latest_incident_id) {
            void refreshIncidents();
          }
          if (res.alarm_triggered && sirenEnabled) {
            playFireSirenPulse();
          }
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
          // Keep polling other cameras even if one RTSP stream hiccups
        }
      }
    }, 1200);

    return () => window.clearInterval(timer);
  }, [matrixPolling, cameras, selectedModelId, sensitivity, sirenEnabled]);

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
      ctx.fillStyle = z.zone_type === "ignore" ? "rgba(16,185,129,0.12)" : "rgba(232,121,249,0.12)";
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
      ctx.font = "bold 16px Vazirmatn, Tahoma, sans-serif";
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

  async function handleClearZones() {
    try {
      const updated = await saveCameraZones(activeCameraId, []);
      setCameras((prev) =>
        prev.map((c) => (c.camera_id === updated.camera_id ? updated : c))
      );
    } catch {
      setError("خطا در پاک کردن نواحی دوربین");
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
        "مرورگر گوشی در اتصال HTTP اجازه دوربین زنده نمی‌دهد. از تب «بررسی عکس / دوربین گوشی» استفاده کنید."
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
      if (res.latest_incident_id) {
        void refreshIncidents();
      }
      if (res.alarm_triggered && sirenEnabled) {
        playFireSirenPulse();
      }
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

  function getAlertBannerStyle(level: "safe" | "warning" | "critical") {
    if (level === "critical") {
      return {
        background: "rgba(239, 68, 68, 0.22)",
        border: "1px solid #ef4444",
        color: "#fecaca"
      };
    }
    if (level === "warning") {
      return {
        background: "rgba(245, 158, 11, 0.22)",
        border: "1px solid #f59e0b",
        color: "#fde68a"
      };
    }
    return {
      background: "rgba(16, 185, 129, 0.16)",
      border: "1px solid rgba(16, 185, 129, 0.55)",
      color: "#a7f3d0"
    };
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

  return (
    <div className="container">
      <header className="header">
        <div className="brand">
          <h1>{info?.name ?? "PARSA Fire AI"}</h1>
          <p>{info?.tagline ?? "سامانه هوشمند تشخیص زودهنگام آتش‌سوزی و دود"}</p>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <button
            type="button"
            className={`btn ${sirenEnabled ? "btn-primary" : "btn-secondary"}`}
            onClick={() => {
              const next = !sirenEnabled;
              setSirenEnabled(next);
              if (next) playFireSirenPulse();
            }}
          >
            {sirenEnabled ? "آژیر هشدار: فعال 🔔" : "آژیر هشدار: بی‌صدا 🔇"}
          </button>
          {deferredInstallPrompt && (
            <button type="button" className="btn btn-secondary" onClick={handleInstallPWA}>
              نصب روی گوشی (PWA)
            </button>
          )}
          <span className={`badge ${info ? "online" : "offline"}`}>
            {info ? `آماده پایش • نسخه ${info.version}` : "قطع ارتباط با هسته"}
          </span>
        </div>
      </header>

      {error && <div className="error-box">{error}</div>}
      {licenseSuccess && (
        <div className="result-box" style={{ marginBottom: 16 }}>
          {licenseSuccess}
        </div>
      )}

      {activeAlert && (
        <div
          style={{
            ...getAlertBannerStyle(activeAlert.alert_level),
            borderRadius: 14,
            padding: "14px 18px",
            marginBottom: 18,
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            gap: 12,
            flexWrap: "wrap"
          }}
        >
          <div>
            <strong style={{ fontSize: "1.05rem", display: "block" }}>
              {activeAlert.status_title_fa}
            </strong>
            <span style={{ fontSize: "0.88rem", display: "block" }}>{activeAlert.advice_fa}</span>
            <span style={{ fontSize: "0.78rem", opacity: 0.9, marginTop: 4, display: "inline-block" }}>
              تحلیل فیزیک: {activeAlert.physics_summary_fa}
              {activeAlert.false_alarm_filtered_count > 0
                ? ` | آلارم کاذب مسدودشده: ${activeAlert.false_alarm_filtered_count}`
                : ""}
            </span>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {activeAlert.latest_incident_id && (
              <a
                href={getOfficialReportUrl(activeAlert.latest_incident_id)}
                target="_blank"
                rel="noreferrer"
                className="btn btn-secondary"
                style={{ textDecoration: "none" }}
              >
                گزارش رسمی حادثه (PDF) 📄
              </a>
            )}
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() =>
                speakBilingualText(`${activeAlert.status_title_fa}. ${activeAlert.advice_fa}`)
              }
              disabled={isSpeaking}
            >
              {isSpeaking ? "در حال پخش..." : "اعلام صوتی 🔊"}
            </button>
          </div>
        </div>
      )}

      <div className="grid">
        <section className="card">
          <h2>اتصال گوشی به دوربین پایش (QR Code)</h2>
          <div style={{ display: "flex", gap: 14, alignItems: "center", flexWrap: "wrap" }}>
            <img
              src={qrImageSrc}
              alt="QR Code اتصال گوشی"
              style={{
                width: 112,
                height: 112,
                borderRadius: 10,
                border: "2px solid rgba(56, 189, 248, 0.45)",
                background: "#fff"
              }}
            />
            <div style={{ flex: 1, minWidth: 180 }}>
              <div className="muted" style={{ fontSize: "0.82rem" }}>
                اسکن با دوربین آیفون یا اندروید (روی همان Wi-Fi):
              </div>
              <div
                dir="ltr"
                style={{ color: "#38bdf8", fontWeight: 700, fontSize: "0.95rem", marginTop: 4 }}
              >
                {mobileConnectUrl}
              </div>
              {hardware && (
                <div className="muted" style={{ fontSize: "0.8rem", marginTop: 8 }}>
                  پردازشگر: {hardware.gpu.available ? hardware.gpu.name : "CPU"} • RAM آزاد:{" "}
                  {hardware.memory.available_gb} GB
                </div>
              )}
            </div>
          </div>
        </section>

        <section className="card">
          <h2>ماژول تشخیص حریق و فعال‌سازی لایسنس</h2>
          {packs.map((pack) => {
            const activeEdition = editions[pack.pack_id] ?? "free";
            return (
              <div key={pack.pack_id} className="pack-item" style={{ marginBottom: 14 }}>
                <div>
                  <strong>{pack.name}</strong>
                  <div className="muted" style={{ fontSize: "0.82rem", marginTop: 4 }}>
                    نسخه {pack.version} • جعبه‌سیاه ویدیویی، گزارش PDF/Excel و چنددوربینه
                  </div>
                </div>
                <span className={`badge ${activeEdition === "pro" ? "pro" : ""}`}>
                  {activeEdition === "pro" ? "نسخه PRO صنعتی" : "نسخه FREE"}
                </span>
              </div>
            );
          })}

          <form onSubmit={handleActivateLicense} style={{ display: "flex", gap: 8 }}>
            <input
              type="text"
              className="input-text"
              value={licenseInput}
              onChange={(e) => setLicenseInput(e.target.value)}
              placeholder="کد لایسنس Pro را وارد کنید (PARSA-...)"
            />
            <button type="submit" className="btn btn-primary" style={{ whiteSpace: "nowrap" }}>
              فعال‌سازی
            </button>
          </form>
        </section>
      </div>

      <section className="card" style={{ marginBottom: 20 }}>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            gap: 10,
            flexWrap: "wrap",
            marginBottom: 14
          }}
        >
          <h2 style={{ margin: 0 }}>اتاق کنترل حریق، چنددوربینه و جعبه‌سیاه حوادث</h2>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button
              type="button"
              className={`btn ${monitorMode === "live" ? "btn-primary" : "btn-secondary"}`}
              onClick={() => setMonitorMode("live")}
            >
              پایش زنده + ROI 🎥
            </button>
            <button
              type="button"
              className={`btn ${monitorMode === "matrix" ? "btn-primary" : "btn-secondary"}`}
              onClick={() => setMonitorMode("matrix")}
            >
              دیوار چنددوربینه 🛰️
            </button>
            <button
              type="button"
              className={`btn ${monitorMode === "photo" ? "btn-primary" : "btn-secondary"}`}
              onClick={() => setMonitorMode("photo")}
            >
              بررسی عکس 🔥
            </button>
            <button
              type="button"
              className={`btn ${monitorMode === "blackbox" ? "btn-primary" : "btn-secondary"}`}
              onClick={() => setMonitorMode("blackbox")}
            >
              جعبه‌سیاه حوادث ({incidents.length}) 📼
            </button>
          </div>
        </div>

        {monitorMode !== "blackbox" && (
          <div className="grid" style={{ marginBottom: 12 }}>
            <div>
              <label className="muted" style={{ display: "block", fontSize: "0.82rem", marginBottom: 6 }}>
                دوربین فعال:
              </label>
              <select
                className="input-text"
                value={activeCameraId}
                onChange={(e) => setActiveCameraId(e.target.value)}
              >
                {cameras.map((cam) => (
                  <option key={cam.camera_id} value={cam.camera_id}>
                    {cam.name_fa} — {cam.location_fa} ({cam.zones.length} ناحیه ROI)
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="muted" style={{ display: "block", fontSize: "0.82rem", marginBottom: 6 }}>
                مدل تشخیص حریق:
              </label>
              <select
                className="input-text"
                value={selectedModelId}
                onChange={(e) => setSelectedModelId(e.target.value)}
              >
                <option value="auto">خودکار (مدل ONNX اختصاصی یا حسگر فوری داخلی)</option>
                {fireModels.map((m) => (
                  <option key={m.model_id} value={m.model_id}>
                    {m.description_fa} ({m.installed ? "نصب‌شده" : "آماده نصب"})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="muted" style={{ display: "block", fontSize: "0.82rem", marginBottom: 6 }}>
                حساسیت تشخیص: {Math.round(sensitivity * 100)}%
              </label>
              <input
                type="range"
                min="0.20"
                max="0.75"
                step="0.05"
                value={sensitivity}
                onChange={(e) => setSensitivity(parseFloat(e.target.value))}
                style={{ width: "100%", marginTop: 8 }}
              />
            </div>
          </div>
        )}

        {monitorMode === "live" && (
          <div>
            <div className="actions-row" style={{ marginBottom: 12 }}>
              {!liveActive ? (
                <button type="button" className="btn btn-primary" onClick={startLiveCamera}>
                  شروع پایش زنده دوربین ▶️
                </button>
              ) : (
                <button type="button" className="btn btn-secondary" onClick={stopLiveCamera}>
                  توقف دوربین زنده ⏹️
                </button>
              )}
              {liveResult && (
                <span className="badge online">
                  شعله: {liveResult.fire_count} • دود: {liveResult.smoke_count} • پردازش:{" "}
                  {liveResult.elapsed_ms} ms
                </span>
              )}
            </div>

            <div
              style={{
                display: "flex",
                gap: 8,
                flexWrap: "wrap",
                alignItems: "center",
                padding: "10px 12px",
                borderRadius: 10,
                background: "rgba(15, 23, 42, 0.75)",
                border: "1px solid rgba(148, 163, 184, 0.2)",
                marginBottom: 12
              }}
            >
              <span style={{ fontSize: "0.82rem", color: "#cbd5e1" }}>
                رسم ناحیه با کشیدن موس روی تصویر:
              </span>
              <select
                className="input-text"
                style={{ width: "auto" }}
                value={zoneDrawType}
                onChange={(e) => setZoneDrawType(e.target.value as "ignore" | "critical")}
              >
                <option value="ignore">ناحیه مجاز (نادیده گرفتن شعله اجاق/جوشکاری)</option>
                <option value="critical">ناحیه فوق‌حساس (تابلو برق / انبار)</option>
              </select>
              <input
                type="text"
                className="input-text"
                style={{ width: 190 }}
                value={zoneDrawName}
                onChange={(e) => setZoneDrawName(e.target.value)}
                placeholder="نام ناحیه (مثلاً: اجاق گاز)"
              />
              {activeCamera.zones.length > 0 && (
                <button type="button" className="btn btn-secondary" onClick={handleClearZones}>
                  پاک کردن نواحی ({activeCamera.zones.length})
                </button>
              )}
            </div>

            <div
              onMouseDown={handleCanvasMouseDown}
              onMouseMove={handleCanvasMouseMove}
              onMouseUp={handleCanvasMouseUp}
              style={{
                position: "relative",
                width: "100%",
                maxWidth: 720,
                borderRadius: 12,
                overflow: "hidden",
                cursor: "crosshair",
                userSelect: "none",
                border:
                  liveResult?.alert_level === "critical"
                    ? "2px solid #ef4444"
                    : "1px solid rgba(56, 189, 248, 0.35)",
                background: "#070b14"
              }}
            >
              <video
                ref={videoRef}
                playsInline
                muted
                style={{ width: "100%", display: "block", minHeight: 240 }}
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
                        ? "rgba(16, 185, 129, 0.2)"
                        : "rgba(232, 121, 249, 0.2)",
                    pointerEvents: "none"
                  }}
                />
              )}
              <canvas ref={captureCanvasRef} style={{ display: "none" }} />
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
                borderRadius: 10,
                background: "rgba(15, 23, 42, 0.7)",
                border: "1px solid rgba(56, 189, 248, 0.25)"
              }}
            >
              <input
                type="text"
                className="input-text"
                style={{ flex: 1, minWidth: 140 }}
                value={newCamName}
                onChange={(e) => setNewCamName(e.target.value)}
                placeholder="نام دوربین (مثلاً: دوربین انبار ۱)"
              />
              <input
                type="text"
                className="input-text"
                style={{ flex: 1, minWidth: 140 }}
                value={newCamLocation}
                onChange={(e) => setNewCamLocation(e.target.value)}
                placeholder="محل نصب (مثلاً: سالن تولید)"
              />
              <input
                type="text"
                dir="ltr"
                className="input-text"
                style={{ flex: 2, minWidth: 220 }}
                value={newCamUrl}
                onChange={(e) => setNewCamUrl(e.target.value)}
                placeholder="rtsp://user:pass@192.168.1.50:554/stream1"
              />
              <button type="submit" className="btn btn-primary">
                افزودن دوربین +
              </button>
            </form>

            <div className="actions-row" style={{ marginBottom: 14 }}>
              <button
                type="button"
                className={`btn ${matrixPolling ? "btn-secondary" : "btn-primary"}`}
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
                  borderRadius: 12,
                  padding: 12,
                  marginBottom: 14,
                  background: "rgba(239, 68, 68, 0.14)"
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
                    className="preview-img"
                    style={{ maxHeight: 320, borderColor: "#ef4444" }}
                  />
                )}
              </div>
            )}

            <div className="grid">
              {cameras.map((cam) => {
                const res = matrixResults[cam.camera_id];
                const isCrit = res?.alert_level === "critical";
                return (
                  <div
                    key={cam.camera_id}
                    className="card"
                    style={{
                      borderColor: isCrit ? "#ef4444" : "rgba(148, 163, 184, 0.25)",
                      marginBottom: 0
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
                        <div className="muted" style={{ fontSize: "0.78rem" }}>
                          {cam.location_fa} • {cam.source_type}
                        </div>
                      </div>
                      {cam.camera_id !== "cam-main" && (
                        <button
                          type="button"
                          className="btn btn-secondary"
                          style={{ padding: "4px 8px", fontSize: "0.75rem" }}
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
                        style={{ width: "100%", borderRadius: 8, marginBottom: 8 }}
                      />
                    ) : (
                      <div
                        className="muted"
                        style={{
                          padding: 20,
                          textAlign: "center",
                          borderRadius: 8,
                          background: "rgba(7, 11, 20, 0.6)",
                          fontSize: "0.82rem",
                          marginBottom: 8
                        }}
                      >
                        {cam.stream_url
                          ? "آماده دریافت تصویر از جریان RTSP / IP"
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
          <form className="qa-form" onSubmit={handlePhotoDetect}>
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

            <div className="actions-row">
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => cameraInputRef.current?.click()}
              >
                گرفتن عکس با دوربین گوشی 📷
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => galleryInputRef.current?.click()}
              >
                انتخاب تصویر از فایل / گالری 📁
              </button>
            </div>

            {previewUrl && !photoResult?.annotated_image_b64 && (
              <img src={previewUrl} alt="پیش‌نمایش" className="preview-img" />
            )}

            {photoResult?.annotated_image_b64 && (
              <div>
                <img
                  src={photoResult.annotated_image_b64}
                  alt="خروجی تشخیص آتش‌سوزی"
                  className="preview-img"
                  style={{
                    borderColor:
                      photoResult.alert_level === "critical" ? "#ef4444" : "#38bdf8"
                  }}
                />
                <div style={{ marginTop: 8, display: "flex", gap: 8, flexWrap: "wrap" }}>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() =>
                      downloadDataUrl(photoResult.annotated_image_b64!, "parsa-fire-alert.jpg")
                    }
                  >
                    دانلود تصویر هشدار ⬇️
                  </button>
                  {photoResult.detections.map((det, idx) => (
                    <span
                      key={idx}
                      className="badge"
                      style={{
                        borderColor: det.label_en === "fire" ? "#ef4444" : "#f59e0b",
                        color: det.label_en === "fire" ? "#fecaca" : "#fde68a"
                      }}
                    >
                      #{idx + 1} {det.label_fa} ({Math.round(det.confidence * 100)}%) • {det.zone_fa}
                    </span>
                  ))}
                </div>
              </div>
            )}

            <div className="actions-row">
              <button
                type="submit"
                className="btn btn-primary"
                disabled={!selectedFile || loadingPhoto}
              >
                {loadingPhoto ? "در حال اسکن حریق..." : "اسکن آتش‌سوزی و دود 🔥"}
              </button>
            </div>
          </form>
        )}

        {monitorMode === "blackbox" && (
          <div>
            <div className="actions-row" style={{ marginBottom: 14 }}>
              <a
                href={getExcelCsvReportUrl()}
                download="parsa-fire-incidents.csv"
                className="btn btn-primary"
                style={{ textDecoration: "none" }}
              >
                دانلود خروجی اکسل (Excel CSV) 📊
              </a>
              <a
                href={getOfficialReportUrl()}
                target="_blank"
                rel="noreferrer"
                className="btn btn-secondary"
                style={{ textDecoration: "none" }}
              >
                گزارش رسمی آتش‌نشانی و بیمه (PDF / چاپ) 📄
              </a>
              <button type="button" className="btn btn-secondary" onClick={refreshIncidents}>
                به‌روزرسانی آرشیو 🔄
              </button>
            </div>

            {incidents.length === 0 ? (
              <div
                className="muted"
                style={{
                  padding: 24,
                  textAlign: "center",
                  borderRadius: 12,
                  background: "rgba(7, 11, 20, 0.65)"
                }}
              >
                هنوز هیچ هشدار حریقی در جعبه‌سیاه ثبت نشده است. با شناسایی اولین شعله یا دود، ویدیوی
                قبل از حادثه و گزارش مستند به‌صورت خودکار اینجا ذخیره می‌شود.
              </div>
            ) : (
              <div className="grid">
                {incidents.map((inc) => (
                  <div
                    key={inc.incident_id}
                    className="card"
                    style={{
                      borderColor:
                        inc.alert_level === "critical"
                          ? "rgba(239, 68, 68, 0.65)"
                          : "rgba(245, 158, 11, 0.65)",
                      marginBottom: 0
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
                      <span className={`badge ${inc.acknowledged ? "online" : ""}`}>
                        {inc.acknowledged ? "تأیید و بررسی شد ✅" : "نیازمند بررسی اپراتور"}
                      </span>
                    </div>

                    <div className="muted" style={{ fontSize: "0.8rem", marginBottom: 8 }}>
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
                          borderRadius: 8,
                          marginBottom: 8
                        }}
                      />
                    )}

                    <div style={{ fontSize: "0.85rem", marginBottom: 10 }}>
                      <strong>{inc.status_title_fa}</strong>
                      <div className="muted" style={{ fontSize: "0.8rem", marginTop: 4 }}>
                        شعله: {inc.fire_count} • دود: {inc.smoke_count} • اطمینان:{" "}
                        {Math.round(inc.max_confidence * 100)}% • نرخ رشد: {inc.growth_rate}%/s
                      </div>
                    </div>

                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      {inc.has_clip && (
                        <a
                          href={getIncidentClipUrl(inc.incident_id)}
                          download={`${inc.incident_id}.avi`}
                          className="btn btn-primary"
                          style={{ fontSize: "0.78rem", padding: "6px 10px", textDecoration: "none" }}
                        >
                          ویدیوی جعبه‌سیاه (AVI) 🎬
                        </a>
                      )}
                      <a
                        href={getOfficialReportUrl(inc.incident_id)}
                        target="_blank"
                        rel="noreferrer"
                        className="btn btn-secondary"
                        style={{ fontSize: "0.78rem", padding: "6px 10px", textDecoration: "none" }}
                      >
                        برگه گزارش PDF 🖨️
                      </a>
                      {!inc.acknowledged && (
                        <button
                          type="button"
                          className="btn btn-secondary"
                          style={{ fontSize: "0.78rem", padding: "6px 10px" }}
                          onClick={() => handleAcknowledgeIncident(inc.incident_id)}
                        >
                          تأیید ✅
                        </button>
                      )}
                      <button
                        type="button"
                        className="btn btn-secondary"
                        style={{ fontSize: "0.78rem", padding: "6px 10px" }}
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

      <section className="card">
        <h2>دستیار هوشمند ایمنی حریق پارسا (Fire Safety Copilot)</h2>
        <p className="muted" style={{ fontSize: "0.84rem", marginTop: -4, marginBottom: 12 }}>
          تحلیل سطح خطر، پیشنهاد خاموش‌کننده مناسب و صدور گزارش حادثه بر اساس دوربین فعال
        </p>

        <div
          style={{
            maxHeight: 260,
            overflowY: "auto",
            display: "flex",
            flexDirection: "column",
            gap: 10,
            padding: 12,
            borderRadius: 12,
            background: "rgba(7, 11, 20, 0.65)",
            border: "1px solid rgba(148, 163, 184, 0.16)",
            marginBottom: 12
          }}
        >
          {chatMessages.map((m, idx) => (
            <div
              key={idx}
              style={{
                alignSelf: m.role === "user" ? "flex-start" : "flex-end",
                maxWidth: "85%",
                padding: "10px 14px",
                borderRadius: 12,
                background:
                  m.role === "user"
                    ? "rgba(56, 189, 248, 0.18)"
                    : "rgba(239, 68, 68, 0.14)",
                border:
                  m.role === "user"
                    ? "1px solid rgba(56, 189, 248, 0.35)"
                    : "1px solid rgba(239, 68, 68, 0.35)",
                whiteSpace: "pre-wrap",
                fontSize: "0.9rem"
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                <span>{m.content}</span>
                {m.role === "assistant" && (
                  <button
                    type="button"
                    onClick={() => speakBilingualText(m.content)}
                    style={{
                      background: "transparent",
                      border: "none",
                      color: "#cbd5e1",
                      cursor: "pointer"
                    }}
                    title="پخش صوتی"
                  >
                    🔊
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>

        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 10 }}>
          {chatSuggestions.map((sug, i) => (
            <button
              key={i}
              type="button"
              className="btn btn-secondary"
              style={{ fontSize: "0.8rem", padding: "6px 10px" }}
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
            className="input-text"
            value={chatInput}
            onChange={(e) => setChatInput(e.target.value)}
            placeholder="درباره وضعیت خطر، خاموش‌کننده مناسب یا گزارش حادثه بپرسید..."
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
    </div>
  );
}
