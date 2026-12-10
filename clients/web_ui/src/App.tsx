import { useEffect, useState } from "react";
import {
  analyzeVisionQA,
  fetchEditions,
  fetchHardware,
  fetchInfo,
  fetchPacks,
  fetchVisionQAModels,
  HardwareProfile,
  PackEditionStatus,
  PackMetadata,
  PlatformInfo,
  setPackEdition,
  synthesizeSpeechUrl,
  testVisionQAPro,
  VisionQAModelOption,
  VisionQAResponse
} from "./api";

export default function App() {
  const [info, setInfo] = useState<PlatformInfo | null>(null);
  const [hardware, setHardware] = useState<HardwareProfile | null>(null);
  const [packs, setPacks] = useState<PackMetadata[]>([]);
  const [editions, setEditions] = useState<Record<string, "free" | "pro">>({});
  const [yoloModels, setYoloModels] = useState<VisionQAModelOption[]>([]);
  const [selectedModelId, setSelectedModelId] = useState<string>("auto");
  const [adminKey, setAdminKey] = useState("parsa-dev-admin-key");
  const [error, setError] = useState<string | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [question, setQuestion] = useState("در این تصویر چه می‌بینی؟");
  const [qaResult, setQaResult] = useState<VisionQAResponse | null>(null);
  const [proStatusMsg, setProStatusMsg] = useState<string | null>(null);
  const [loadingQA, setLoadingQA] = useState(false);

  const [autoSpeak, setAutoSpeak] = useState(true);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [isListening, setIsListening] = useState(false);

  async function loadDashboard() {
    try {
      setError(null);
      const [infoData, hwData, packsData, editionsData, modelsData] = await Promise.all([
        fetchInfo(),
        fetchHardware(),
        fetchPacks(),
        fetchEditions(),
        fetchVisionQAModels().catch(() => [])
      ]);
      setInfo(infoData);
      setHardware(hwData);
      setPacks(packsData);
      setYoloModels(modelsData);
      const map: Record<string, "free" | "pro"> = {};
      editionsData.forEach((item: PackEditionStatus) => {
        map[item.pack_id] = item.edition;
      });
      setEditions(map);
    } catch {
      setError("ارتباط با سرور PARSA AI (پورت 8765) برقرار نشد. مطمئن شوید بک‌اند در حال اجراست.");
    }
  }

  useEffect(() => {
    loadDashboard();
  }, []);

  async function speakPersianText(text: string) {
    setIsSpeaking(true);
    try {
      if ("speechSynthesis" in window) {
        window.speechSynthesis.cancel();
        const utterance = new SpeechSynthesisUtterance(text);
        utterance.lang = "fa-IR";
        utterance.onend = () => setIsSpeaking(false);
        utterance.onerror = () => setIsSpeaking(false);
        window.speechSynthesis.speak(utterance);
      }
      const audioUrl = await synthesizeSpeechUrl(text);
      const audio = new Audio(audioUrl);
      audio.onended = () => {
        setIsSpeaking(false);
        URL.revokeObjectURL(audioUrl);
      };
      await audio.play().catch(() => setIsSpeaking(false));
    } catch {
      setIsSpeaking(false);
    }
  }

  function handleVoiceQuestion() {
    const SpeechRec =
      (window as unknown as { SpeechRecognition?: new () => any; webkitSpeechRecognition?: new () => any })
        .SpeechRecognition ||
      (window as unknown as { webkitSpeechRecognition?: new () => any }).webkitSpeechRecognition;

    if (!SpeechRec) {
      setError("مرورگر شما از ورودی صوتی میکروفون پشتیبانی نمی‌کند (از Chrome یا Edge استفاده کنید).");
      return;
    }

    const recognition = new SpeechRec();
    recognition.lang = "fa-IR";
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;

    setIsListening(true);
    setError(null);

    recognition.onresult = (event: any) => {
      const transcript = event.results?.[0]?.[0]?.transcript;
      if (transcript) {
        setQuestion(transcript);
      }
      setIsListening(false);
    };
    recognition.onerror = () => {
      setIsListening(false);
      setError("خطا در دریافت صدا از میکروفون.");
    };
    recognition.onend = () => setIsListening(false);
    recognition.start();
  }

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0] ?? null;
    setSelectedFile(file);
    setQaResult(null);
    if (file) {
      setPreviewUrl(URL.createObjectURL(file));
    } else {
      setPreviewUrl(null);
    }
  }

  async function handleToggleEdition(packId: string) {
    const current = editions[packId] ?? "free";
    const next = current === "free" ? "pro" : "free";
    try {
      setError(null);
      const updated = await setPackEdition(packId, next, adminKey);
      setEditions((prev) => ({ ...prev, [packId]: updated.edition }));
      setProStatusMsg(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در تغییر نسخه");
    }
  }

  async function handleAnalyze(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedFile) return;
    setLoadingQA(true);
    setError(null);
    try {
      const res = await analyzeVisionQA(selectedFile, question, selectedModelId);
      setQaResult(res);
      if (autoSpeak) {
        await speakPersianText(res.answer_fa);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در تحلیل تصویر");
    } finally {
      setLoadingQA(false);
    }
  }

  async function handleTestPro() {
    const res = await testVisionQAPro();
    setProStatusMsg(res.message);
  }

  return (
    <div className="container">
      <header className="header">
        <div className="brand">
          <h1>{info?.name ?? "PARSA AI"}</h1>
          <p>{info?.tagline ?? "هوش مصنوعی شخصی تو، روی دستگاه‌های خودت"}</p>
        </div>
        <span className={`badge ${info ? "online" : "offline"}`}>
          {info ? `متصل • نسخه ${info.version}` : "قطع ارتباط با سرور"}
        </span>
      </header>

      {error && <div className="error-box">{error}</div>}

      <div className="grid">
        <section className="card">
          <h2>وضعیت سخت‌افزار میزبان</h2>
          {hardware ? (
            <>
              <div className="stat-row">
                <span className="muted">سیستم‌عامل</span>
                <span>{hardware.os_name} {hardware.os_version}</span>
              </div>
              <div className="stat-row">
                <span className="muted">پردازنده (هسته / رشته)</span>
                <span>{hardware.cpu.physical_cores} / {hardware.cpu.logical_cores}</span>
              </div>
              <div className="stat-row">
                <span className="muted">حافظه RAM</span>
                <span>{hardware.memory.available_gb} از {hardware.memory.total_gb} GB آزاد</span>
              </div>
              <div className="stat-row">
                <span className="muted">کارت گرافیک (GPU)</span>
                <span>
                  {hardware.gpu.available
                    ? `${hardware.gpu.name} (${hardware.gpu.vram_total_mb} MB)`
                    : "ندارد (حالت CPU)"}
                </span>
              </div>
              <div className="stat-row">
                <span className="muted">دستگاه پیشنهادی</span>
                <span className="badge online">{hardware.recommended_device.toUpperCase()}</span>
              </div>
            </>
          ) : (
            <p className="muted">در حال دریافت اطلاعات سخت‌افزار...</p>
          )}
        </section>

        <section className="card">
          <h2>پک‌های قابلیت و مدیریت نسخه (Free / Pro)</h2>
          <div style={{ marginBottom: 12 }}>
            <label className="muted" style={{ display: "block", fontSize: "0.82rem", marginBottom: 6 }}>
              کلید امنیتی مدیر (Admin Key) برای تغییر سطح دسترسی:
            </label>
            <input
              type="password"
              className="input-text"
              value={adminKey}
              onChange={(e) => setAdminKey(e.target.value)}
              placeholder="کلید امنیتی مدیر..."
            />
          </div>
          {packs.length === 0 ? (
            <p className="muted">هیچ پکی بارگذاری نشده است.</p>
          ) : (
            packs.map((pack) => {
              const activeEdition = editions[pack.pack_id] ?? "free";
              return (
                <div key={pack.pack_id} className="pack-item">
                  <div>
                    <strong>{pack.name}</strong>
                    <div className="muted" style={{ fontSize: "0.82rem", marginTop: 4 }}>
                      {pack.pack_id} • v{pack.version} • {pack.model_ids.length} مدل YOLO
                    </div>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <span className={`badge ${activeEdition === "pro" ? "pro" : ""}`}>
                      {activeEdition.toUpperCase()}
                    </span>
                    <button
                      type="button"
                      className="btn btn-secondary"
                      onClick={() => handleToggleEdition(pack.pack_id)}
                    >
                      تغییر به {activeEdition === "free" ? "PRO" : "FREE"}
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </section>
      </div>

      <section className="card">
        <h2>آزمایشگاه چندمدلی و سخنگوی بینایی فارسی (Voice + Multi-YOLO)</h2>
        <form className="qa-form" onSubmit={handleAnalyze}>
          <input type="file" accept="image/*" onChange={handleFileChange} />
          {previewUrl && <img src={previewUrl} alt="پیش‌نمایش" className="preview-img" />}
          <div>
            <label className="muted" style={{ display: "block", fontSize: "0.82rem", marginBottom: 6 }}>
              انتخاب مدل YOLO:
            </label>
            <select
              className="input-text"
              value={selectedModelId}
              onChange={(e) => setSelectedModelId(e.target.value)}
            >
              <option value="auto">خودکار (بهترین مدل نصب‌شده متناسب با نسخه فعال)</option>
              {yoloModels.map((m) => (
                <option key={m.model_id} value={m.model_id}>
                  {m.description_fa} — [{m.tier.toUpperCase()}] ({m.installed ? "نصب‌شده" : "نصب‌نشده"})
                </option>
              ))}
            </select>
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <input
              type="text"
              className="input-text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="پرسش فارسی خود را بنویسید یا با میکروفون بگویید..."
            />
            <button
              type="button"
              className="btn btn-secondary"
              onClick={handleVoiceQuestion}
              disabled={isListening}
              style={{ whiteSpace: "nowrap" }}
            >
              {isListening ? "در حال شنیدن..." : "پرسش صوتی 🎙️"}
            </button>
          </div>

          <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: "0.9rem" }}>
            <input
              type="checkbox"
              checked={autoSpeak}
              onChange={(e) => setAutoSpeak(e.target.checked)}
            />
            <span>پخش صوتی خودکار پاسخ مدل (ویس فارسی)</span>
          </label>

          <div className="actions-row">
            <button
              type="submit"
              className="btn btn-primary"
              disabled={!selectedFile || loadingQA}
            >
              {loadingQA ? "در حال تحلیل..." : "تحلیل تصویر"}
            </button>
            <button type="button" className="btn btn-secondary" onClick={handleTestPro}>
              تست دسترسی مسیر Pro
            </button>
          </div>
        </form>

        {proStatusMsg && (
          <div className="result-box" style={{ borderColor: "rgba(245, 158, 11, 0.5)" }}>
            <strong>نتیجه تست Pro:</strong> {proStatusMsg}
          </div>
        )}

        {qaResult && (
          <div className="result-box">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12 }}>
              <div><strong>پاسخ فارسی:</strong> {qaResult.answer_fa}</div>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => speakPersianText(qaResult.answer_fa)}
                disabled={isSpeaking}
                style={{ whiteSpace: "nowrap" }}
              >
                {isSpeaking ? "در حال پخش..." : "پخش صدا 🔊"}
              </button>
            </div>
            <div className="muted" style={{ fontSize: "0.85rem", marginTop: 8 }}>
              مدل فعال: {qaResult.selected_model_id ?? "تحلیل پایه"} • ابعاد: {qaResult.image_width}×{qaResult.image_height} • حالت: {qaResult.inference_mode} • زمان: {qaResult.elapsed_ms} ms
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
