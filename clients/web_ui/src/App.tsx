import { useEffect, useRef, useState } from "react";
import {
  activateLicenseKey,
  analyzeVisionQA,
  ChatTurn,
  fetchEditions,
  fetchHardware,
  fetchInfo,
  fetchNetworkInfo,
  fetchPacks,
  fetchVisionQAModels,
  generateProVisionReport,
  HardwareProfile,
  NetworkAccessInfo,
  PackEditionStatus,
  PackMetadata,
  PlatformInfo,
  ProVisionReport,
  sendCopilotMessage,
  synthesizeSpeechUrl,
  VisionQAModelOption,
  VisionQAResponse,
  VisualSceneContext
} from "./api";
import { generateQrDataUrl } from "./qrcode";

export default function App() {
  const [info, setInfo] = useState<PlatformInfo | null>(null);
  const [hardware, setHardware] = useState<HardwareProfile | null>(null);
  const [networkInfo, setNetworkInfo] = useState<NetworkAccessInfo | null>(null);
  const [packs, setPacks] = useState<PackMetadata[]>([]);
  const [editions, setEditions] = useState<Record<string, "free" | "pro">>({});
  const [yoloModels, setYoloModels] = useState<VisionQAModelOption[]>([]);
  const [selectedModelId, setSelectedModelId] = useState<string>("auto");

  const [licenseInput, setLicenseInput] = useState("");
  const [licenseSuccess, setLicenseSuccess] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [question, setQuestion] = useState("در این تصویر چه می‌بینی؟");
  const [qaResult, setQaResult] = useState<VisionQAResponse | null>(null);
  const [proReport, setProReport] = useState<ProVisionReport | null>(null);
  const [loadingQA, setLoadingQA] = useState(false);
  const [loadingPro, setLoadingPro] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);

  const [chatMessages, setChatMessages] = useState<ChatTurn[]>([
    {
      role: "assistant",
      content:
        "سلام! من دستیار هوشمند بینایی PARSA AI هستم. در کنار مدل‌های YOLO، حالت عکس، نورپردازی، امکانات و جزئیات تصویر را تحلیل می‌کنم. یک تصویر تحلیل کنید و هر سؤالی دارید بپرسید."
    }
  ]);
  const [chatInput, setChatInput] = useState("");
  const [chatSuggestions, setChatSuggestions] = useState<string[]>([
    "حالت و فضای این عکس چطوره؟",
    "امکانات و جزئیات عکس رو بگو",
    "موقعیت مکانی اشیا در کادر کجاست؟",
    "یک توضیح حرفه‌ای برای این عکس بنویس"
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
        fetchVisionQAModels().catch(() => [])
      ]);
      setInfo(infoData);
      setHardware(hwData);
      setNetworkInfo(netData);
      setPacks(packsData);
      setYoloModels(modelsData);
      const map: Record<string, "free" | "pro"> = {};
      editionsData.forEach((item: PackEditionStatus) => {
        map[item.pack_id] = item.edition;
      });
      setEditions(map);
    } catch {
      setError("ارتباط با سرور PARSA AI برقرار نشد. مطمئن شوید سرویس روشن است.");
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

  async function handleInstallPWA() {
    if (!deferredInstallPrompt) return;
    deferredInstallPrompt.prompt();
    await deferredInstallPrompt.userChoice.catch(() => {});
    setDeferredInstallPrompt(null);
  }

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

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0] ?? null;
    setSelectedFile(file);
    setQaResult(null);
    setProReport(null);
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
      setLicenseSuccess("نسخه حرفه‌ای (PRO) با موفقیت فعال شد!");
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در فعال‌سازی لایسنس");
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
      setLatestScene({
        image_width: res.image_width,
        image_height: res.image_height,
        lighting_status: res.lighting_status,
        color_tone_fa: res.color_tone_fa,
        sharpness_status: res.sharpness_status,
        inference_mode: res.inference_mode,
        selected_model_id: res.selected_model_id,
        detected_objects: res.detected_objects
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در تحلیل تصویر");
    } finally {
      setLoadingQA(false);
    }
  }

  async function handleProReport() {
    setLoadingPro(true);
    setError(null);
    try {
      const report = await generateProVisionReport(selectedFile, question, selectedModelId);
      setProReport(report);
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در دریافت گزارش Pro");
    } finally {
      setLoadingPro(false);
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
        { role: "assistant", content: "خطا در ارتباط با دستیار بینایی رخ داد." }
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

  function downloadReportTxt(report: ProVisionReport) {
    const blob = new Blob([report.report_text_fa], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    downloadDataUrl(url, "parsa-ai-pro-report.txt");
    URL.revokeObjectURL(url);
  }

  const mobileConnectUrl = networkInfo?.mobile_urls?.[0] ?? "http://127.0.0.1:8765";
  const qrImageSrc = generateQrDataUrl(mobileConnectUrl);

  return (
    <div className="container">
      <header className="header">
        <div className="brand">
          <h1>{info?.name ?? "PARSA AI"}</h1>
          <p>{info?.tagline ?? "هوش مصنوعی شخصی تو، روی دستگاه‌های خودت"}</p>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          {deferredInstallPrompt && (
            <button type="button" className="btn btn-primary" onClick={handleInstallPWA}>
              نصب اپلیکیشن (PWA)
            </button>
          )}
          <span className={`badge ${info ? "online" : "offline"}`}>
            {info ? `آماده به کار • نسخه ${info.version}` : "قطع ارتباط با هسته"}
          </span>
        </div>
      </header>

      {error && <div className="error-box">{error}</div>}
      {licenseSuccess && (
        <div className="result-box" style={{ marginBottom: 16 }}>
          {licenseSuccess}
        </div>
      )}

      <div className="grid">
        <section className="card">
          <h2>اتصال فوری گوشی (QR Code) و سخت‌افزار</h2>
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
                  موتور پردازشی: {hardware.gpu.available ? hardware.gpu.name : "CPU"} • RAM آزاد:{" "}
                  {hardware.memory.available_gb} GB
                </div>
              )}
            </div>
          </div>
        </section>

        <section className="card">
          <h2>پک‌های نصب‌شده و فعال‌سازی لایسنس</h2>
          {packs.map((pack) => {
            const activeEdition = editions[pack.pack_id] ?? "free";
            return (
              <div key={pack.pack_id} className="pack-item" style={{ marginBottom: 14 }}>
                <div>
                  <strong>{pack.name}</strong>
                  <div className="muted" style={{ fontSize: "0.82rem", marginTop: 4 }}>
                    نسخه نرم‌افزار: {pack.version} • {pack.model_ids.length} موتور YOLO + دستیار بینایی
                  </div>
                </div>
                <span className={`badge ${activeEdition === "pro" ? "pro" : ""}`}>
                  {activeEdition === "pro" ? "نسخه PRO فعال" : "نسخه FREE"}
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
        <h2>تحلیل هوشمند تصویر و کادربندی اشیا</h2>
        <form className="qa-form" onSubmit={handleAnalyze}>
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

          {previewUrl && !qaResult?.annotated_image_b64 && (
            <img src={previewUrl} alt="پیش‌نمایش" className="preview-img" />
          )}

          {qaResult?.annotated_image_b64 && (
            <div>
              <img
                src={qaResult.annotated_image_b64}
                alt="تصویر کادربندی‌شده"
                className="preview-img"
                style={{ borderColor: "#38bdf8" }}
              />
              <div style={{ marginTop: 8, display: "flex", gap: 8, flexWrap: "wrap" }}>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() =>
                    downloadDataUrl(qaResult.annotated_image_b64!, "parsa-detected.jpg")
                  }
                >
                  دانلود تصویر کادربندی‌شده ⬇️
                </button>
                {qaResult.detected_objects.map((obj, idx) => (
                  <span key={idx} className="badge online">
                    #{idx + 1} {obj.label_fa} ({Math.round(obj.confidence * 100)}%)
                  </span>
                ))}
              </div>
            </div>
          )}

          <div>
            <label className="muted" style={{ display: "block", fontSize: "0.82rem", marginBottom: 6 }}>
              انتخاب موتور تشخیص:
            </label>
            <select
              className="input-text"
              value={selectedModelId}
              onChange={(e) => setSelectedModelId(e.target.value)}
            >
              <option value="auto">خودکار (بهترین مدل نصب‌شده متناسب با لایسنس شما)</option>
              {yoloModels.map((m) => (
                <option key={m.model_id} value={m.model_id}>
                  {m.description_fa} ({m.installed ? "آماده" : "نصب‌نشده"})
                </option>
              ))}
            </select>
          </div>
          <input
            type="text"
            className="input-text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="پرسش فارسی خود را درباره تصویر بنویسید..."
          />
          <div className="actions-row">
            <button
              type="submit"
              className="btn btn-primary"
              disabled={!selectedFile || loadingQA}
            >
              {loadingQA ? "در حال پردازش..." : "تحلیل و کادربندی تصویر"}
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={handleProReport}
              disabled={loadingPro}
            >
              {loadingPro ? "در حال تولید گزارش..." : "گزارش تحلیلی جامع (ویژه Pro)"}
            </button>
          </div>
        </form>

        {qaResult && (
          <div className="result-box">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10 }}>
              <div><strong>نتیجه تحلیل:</strong> {qaResult.answer_fa}</div>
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
              مدل: {qaResult.selected_model_id ?? "تحلیل پایه"} • نور: {qaResult.lighting_status} • رنگ: {qaResult.color_tone_fa} • وضوح: {qaResult.sharpness_status} • زمان: {qaResult.elapsed_ms} ms
            </div>
          </div>
        )}

        {proReport && (
          <div className="result-box" style={{ borderColor: "rgba(245, 158, 11, 0.55)" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10 }}>
              <strong>{proReport.executive_summary_fa}</strong>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => downloadReportTxt(proReport)}
                style={{ whiteSpace: "nowrap" }}
              >
                دانلود فایل گزارش (.txt)
              </button>
            </div>
            <pre style={{ whiteSpace: "pre-wrap", fontFamily: "inherit", marginTop: 10, fontSize: "0.88rem" }}>
              {proReport.report_text_fa}
            </pre>
          </div>
        )}
      </section>

      <section className="card">
        <h2>دستیار هوشمند بینایی پارسا (Vision Copilot)</h2>
        <p className="muted" style={{ fontSize: "0.84rem", marginTop: -4, marginBottom: 12 }}>
          هوش مصنوعی سبک و گفت‌وگومحور در کنار YOLO برای بررسی حالت عکس، امکانات و جزئیات صحنه
        </p>

        <div
          style={{
            maxHeight: 280,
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
                    : "rgba(168, 85, 247, 0.16)",
                border:
                  m.role === "user"
                    ? "1px solid rgba(56, 189, 248, 0.35)"
                    : "1px solid rgba(168, 85, 247, 0.35)",
                whiteSpace: "pre-wrap",
                fontSize: "0.9rem"
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                <span>{m.content}</span>
                {m.role === "assistant" && (
                  <button
                    type="button"
                    onClick={() => speakPersianText(m.content)}
                    style={{
                      background: "transparent",
                      border: "none",
                      color: "#cbd5e1",
                      cursor: "pointer"
                    }}
                    title="پخش صوتی پاسخ"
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
            placeholder="درباره حالت عکس، نور، امکانات یا اشیای تصویر سؤال بپرسید..."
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
