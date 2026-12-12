import { useEffect, useRef, useState } from "react";
import {
  activateLicenseKey,
  ChatTurn,
  detectFireImage,
  detectFireLiveFrame,
  fetchEditions,
  fetchFireModels,
  fetchHardware,
  fetchInfo,
  fetchNetworkInfo,
  fetchPacks,
  FireDetectionItem,
  FireDetectionResponse,
  FireModelOption,
  HardwareProfile,
  NetworkAccessInfo,
  PackEditionStatus,
  PackMetadata,
  PlatformInfo,
  resetFireMonitor,
  sendCopilotMessage,
  synthesizeSpeechUrl,
  VisualSceneContext
} from "./api";
import { generateQrDataUrl } from "./qrcode";

function playFireSirenPulse() {
  try {
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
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
    // Ignore audio autoplay block if user hasn't interacted yet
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

  const [licenseInput, setLicenseInput] = useState("");
  const [licenseSuccess, setLicenseSuccess] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Monitor Mode: "live" or "photo"
  const [monitorMode, setMonitorMode] = useState<"live" | "photo">("live");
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
        "سلام! من دستیار تخصصی ایمنی حریق PARSA Fire AI هستم. دوربین زنده را روشن کنید یا یک تصویر بررسی کنید تا وضعیت شعله، دود، نوع خاموش‌کننده مناسب و اقدامات ایمنی را اعلام کنم."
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

  async function loadDashboard() {
    try {
      setError(null);
      const [infoData, hwData, netData, packsData, editionsData, modelsData] = await Promise.all([
        fetchInfo(),
        fetchHardware(),
        fetchNetworkInfo().catch(() => null),
        fetchPacks(),
        fetchEditions(),
        fetchFireModels().catch(() => [])
      ]);
      setInfo(infoData);
      setHardware(hwData);
      setNetworkInfo(netData);
      setPacks(packsData);
      setFireModels(modelsData);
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
  }, [monitorMode]);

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

        const res = await detectFireLiveFrame(blob, selectedModelId, sensitivity, 2);
        setLiveResult(res);
        drawLiveFireOverlay(vw, vh, res.detections);

        if (res.alarm_triggered && sirenEnabled) {
          playFireSirenPulse();
        }

        setLatestScene({
          image_width: res.image_width,
          image_height: res.image_height,
          alert_level: res.alert_level,
          fire_count: res.fire_count,
          smoke_count: res.smoke_count,
          lighting_status: "پایش زنده",
          inference_mode: res.inference_mode,
          selected_model_id: res.selected_model_id,
          detected_objects: res.detections
        });
      } catch {
        // Ignore transient frame error
      } finally {
        liveBusyRef.current = false;
      }
    }, 650);

    return () => window.clearInterval(timer);
  }, [liveActive, selectedModelId, sensitivity, sirenEnabled]);

  function drawLiveFireOverlay(vw: number, vh: number, detections: FireDetectionItem[]) {
    const canvas = overlayCanvasRef.current;
    if (!canvas) return;
    canvas.width = vw;
    canvas.height = vh;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.clearRect(0, 0, vw, vh);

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

  async function startLiveCamera() {
    setError(null);
    setLiveResult(null);
    await resetFireMonitor();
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
    void resetFireMonitor();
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
      const res = await detectFireImage(selectedFile, selectedModelId, sensitivity);
      setPhotoResult(res);
      if (res.alarm_triggered && sirenEnabled) {
        playFireSirenPulse();
      }
      setLatestScene({
        image_width: res.image_width,
        image_height: res.image_height,
        alert_level: res.alert_level,
        fire_count: res.fire_count,
        smoke_count: res.smoke_count,
        lighting_status: "تحلیل تصویر",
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
  const activeAlert = monitorMode === "live" ? liveResult : photoResult;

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
              ????? ?????: {activeAlert.physics_summary_fa}
              {activeAlert.false_alarm_filtered_count > 0
                ? ` | ????? ???? ????????: ${activeAlert.false_alarm_filtered_count}`
                : ""}
            </span>
          </div>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => speakBilingualText(`${activeAlert.status_title_fa}. ${activeAlert.advice_fa}`)}
            disabled={isSpeaking}
          >
            {isSpeaking ? "در حال پخش..." : "اعلام صوتی 🔊"}
          </button>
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
                    نسخه {pack.version} • تشخیص شعله، دود و تایید چندفریمی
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
          <h2 style={{ margin: 0 }}>اتاق پایش آتش‌سوزی و دود (Live & Photo)</h2>
          <div style={{ display: "flex", gap: 8 }}>
            <button
              type="button"
              className={`btn ${monitorMode === "live" ? "btn-primary" : "btn-secondary"}`}
              onClick={() => setMonitorMode("live")}
            >
              پایش زنده دوربین 🎥
            </button>
            <button
              type="button"
              className={`btn ${monitorMode === "photo" ? "btn-primary" : "btn-secondary"}`}
              onClick={() => setMonitorMode("photo")}
            >
              بررسی عکس / دوربین گوشی 🔥
            </button>
          </div>
        </div>

        <div className="grid" style={{ marginBottom: 12 }}>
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
              حساسیت تشخیص شعله و دود: {Math.round(sensitivity * 100)}%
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

        {monitorMode === "live" ? (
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
                  شعله: {liveResult.fire_count} • دود: {liveResult.smoke_count} • زمان پردازش:{" "}
                  {liveResult.elapsed_ms} ms
                </span>
              )}
            </div>

            <div
              style={{
                position: "relative",
                width: "100%",
                maxWidth: 680,
                borderRadius: 12,
                overflow: "hidden",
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
              <canvas ref={captureCanvasRef} style={{ display: "none" }} />
            </div>
          </div>
        ) : (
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
      </section>

      <section className="card">
        <h2>دستیار هوشمند ایمنی حریق پارسا (Fire Safety Copilot)</h2>
        <p className="muted" style={{ fontSize: "0.84rem", marginTop: -4, marginBottom: 12 }}>
          تحلیل سطح خطر، پیشنهاد خاموش‌کننده مناسب و صدور گزارش حادثه بر اساس تصویر یا دوربین زنده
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
