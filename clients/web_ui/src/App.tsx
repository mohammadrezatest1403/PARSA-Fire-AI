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
  runLabSimulation,
  triggerAlertTestPulse,
  RoiZone,
  saveCamera,
  saveCameraZones,
  sendCopilotMessage,
  synthesizeSpeechUrl,
  VisualSceneContext
} from "./api";
import { generateQrDataUrl } from "./qrcode";
import "./styles.css";

/* ───────────── defensive adapters (schema-aligned) ───────────── */
type Rec = Record<string, unknown>;
type Level = "safe" | "warning" | "critical";
type Tab = "command" | "incidents" | "cameras" | "copilot" | "system";

const R = (o: unknown): Rec => (typeof o === "object" && o !== null ? (o as Rec) : {});
const S = (o: unknown, keys: string[], d = ""): string => {
  const r = R(o);
  for (const k of keys) {
    const v = r[k];
    if (typeof v === "string" || typeof v === "number") return String(v);
  }
  return d;
};
const N = (o: unknown, keys: string[], d = 0): number => {
  const r = R(o);
  for (const k of keys) {
    const v = r[k];
    if (typeof v === "number" && isFinite(v)) return v;
    if (typeof v === "string" && v.trim() !== "" && isFinite(Number(v))) return Number(v);
  }
  return d;
};
const A = (o: unknown, keys: string[] = []): unknown[] => {
  if (Array.isArray(o)) return o;
  const r = R(o);
  for (const k of keys) {
    if (Array.isArray(r[k])) return r[k] as unknown[];
  }
  return [];
};
const nfa = (n: number): string => n.toLocaleString("fa-IR", { maximumFractionDigits: 1 });

function playSirenPulse() {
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
    // Ignore browser autoplay block until user interaction
  }
}

interface Parsed {
  level: Level;
  items: FireDetectionItem[];
  flicker: number;
  drift: number;
  growth: number;
  raw: FireDetectionResponse;
}

const itemLabel = (it: unknown): string =>
  S(it, ["label_fa", "label_en", "label", "class_name", "class", "name"], "هدف");

const parseDetection = (res: unknown): Parsed => {
  const items = A(res, ["detections", "items", "results"]) as FireDetectionItem[];
  const txt = S(res, ["alert_level", "level", "status", "state", "severity"]).toLowerCase();
  const labels = items.map((i) => itemLabel(i).toLowerCase()).join(" ");
  let level: Level = "safe";
  if (/fire|critical|alarm|danger|آتش|حریق/.test(txt) || /fire|آتش|حریق/.test(labels)) level = "critical";
  else if (/smoke|warn|دود|هشدار/.test(txt) || /smoke|دود/.test(labels)) level = "warning";
  const src = { ...R(res), ...R(R(res)["physics"]) };
  const pct = (v: number): number => Math.max(0, Math.min(100, v <= 1 ? v * 100 : v));
  return {
    level,
    items,
    flicker: pct(N(src, ["flicker_score", "flicker_pct", "flicker_percent", "flicker"])),
    drift: pct(N(src, ["upward_drift_score", "smoke_drift_pct", "smoke_drift", "drift"])),
    growth: Math.max(0, Math.min(100, N(src, ["growth_rate_pct_per_sec", "growth_rate_pct_s", "growth_rate", "growth"]))),
    raw: res as FireDetectionResponse
  };
};

const boxOf = (it: unknown, w: number, h: number): [number, number, number, number] | null => {
  const r = R(it);
  if (Array.isArray(r["bbox_xywh"]) && r["bbox_xywh"].length >= 4) {
    const [x, y, bw, bh] = (r["bbox_xywh"] as unknown[]).map((v) => Number(v));
    if ([x, y, bw, bh].every((n) => isFinite(n))) {
      return [x, y, Math.max(2, bw), Math.max(2, bh)];
    }
  }
  const b = (r["bbox"] ?? r["box"] ?? r["xyxy"]) as unknown;
  if (!Array.isArray(b) || b.length < 4) return null;
  const v = b.slice(0, 4).map((x) => Number(x));
  if (v.some((x) => !isFinite(x))) return null;
  const norm = v.every((x) => x <= 1.5);
  const [x1, y1, x2, y2] = norm ? [v[0] * w, v[1] * h, v[2] * w, v[3] * h] : v;
  return [x1, y1, Math.max(2, x2 - x1), Math.max(2, y2 - y1)];
};

const LEVEL_FA: Record<Level, string> = { safe: "ایمن", warning: "هشدار دود", critical: "خطر آتش‌سوزی" };

/* ───────────── inline icons ───────────── */
function Icon({ n }: { n: string }) {
  const p: Record<string, string> = {
    radar: "M12 3a9 9 0 100 18 9 9 0 000-18zm0 4a5 5 0 100 10 5 5 0 000-10zm0 4l6-6",
    alert: "M12 3l10 18H2L12 3zm0 7v5m0 3v.5",
    cam: "M3 7h12v10H3zM15 11l6-3v8l-6-3",
    chat: "M4 5h16v11H9l-5 4V5zm4 4h8m-8 3h5",
    cpu: "M7 7h10v10H7zM10 3v4m4-4v4M10 17v4m4-4v4M3 10h4m-4 4h4m10-4h4m-4 4h4",
    play: "M7 4l13 8-13 8V4z",
    stop: "M6 6h12v12H6z",
    up: "M12 16V4m0 0l-5 5m5-5l5 5M4 20h16",
    trash: "M5 7h14M9 7V4h6v3m-8 0l1 13h8l1-13",
    check: "M4 12l5 5L20 6",
    down: "M12 4v12m0 0l-5-5m5 5l5-5M4 20h16",
    mic: "M12 3a3 3 0 00-3 3v6a3 3 0 006 0V6a3 3 0 00-3-3zm-6 9a6 6 0 0012 0m-6 6v3",
    reset: "M4 12a8 8 0 108-8H7m0 0l3-3M7 4l3 3",
    plus: "M12 5v14M5 12h14"
  };
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <path d={p[n] ?? p["radar"]} />
    </svg>
  );
}

function Logo() {
  return (
    <svg className="logo" width="38" height="38" viewBox="0 0 48 48" fill="none">
      <circle cx="24" cy="24" r="21" stroke="var(--accent)" strokeWidth="1.2" strokeDasharray="3 4" />
      <path d="M24 6l15 8v14c0 8-7 12-15 15C16 40 9 36 9 28V14l15-8z" stroke="var(--accent2)" strokeWidth="1.6" fill="rgba(56,189,248,.06)" />
      <path d="M24 14c1 5 6 7 6 13a6 6 0 11-12 0c0-3 2-4 3-7 1 2 2 2 3 0z" fill="var(--accent)" />
    </svg>
  );
}

function Gauge({ label, unit, value }: { label: string; unit: string; value: number }) {
  const r = 38;
  const c = 2 * Math.PI * r;
  const arc = c * 0.75;
  const off = arc - (arc * Math.max(0, Math.min(100, value))) / 100;
  return (
    <div className="gauge">
      <svg viewBox="0 0 100 100">
        <g transform="rotate(135 50 50)" fill="none" strokeWidth="7" strokeLinecap="round">
          <circle className="track" cx="50" cy="50" r={r} strokeDasharray={`${arc} ${c}`} />
          <circle className="bar" cx="50" cy="50" r={r} strokeDasharray={`${arc} ${c}`} strokeDashoffset={off} />
        </g>
        {Array.from({ length: 11 }).map((_, i) => {
          const a = ((135 + i * 27) * Math.PI) / 180;
          return <line key={i} x1={50 + 46 * Math.cos(a)} y1={50 + 46 * Math.sin(a)} x2={50 + 49 * Math.cos(a)} y2={50 + 49 * Math.sin(a)} stroke="rgba(120,170,255,.4)" strokeWidth="1" />;
        })}
        <text className="v" x="50" y="53" textAnchor="middle">{nfa(value)}</text>
        <text className="u" x="50" y="66" textAnchor="middle">{unit}</text>
      </svg>
      <span>{label}</span>

      {showPwaHelp && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 90,
            background: "rgba(2, 5, 12, 0.84)",
            display: "grid",
            placeItems: "center",
            padding: 16
          }}
          onClick={() => setShowPwaHelp(false)}
        >
          <div
            className="panel"
            style={{ maxWidth: 460, width: "100%", background: "#091122" }}
            onClick={(e) => e.stopPropagation()}
          >
            <h2>??? PARSA Fire AI ??? ???? (PWA)</h2>
            <p style={{ fontSize: 12, color: "var(--muted)", lineHeight: 1.8 }}>
              ???? ??? ?????? ??? ???? ???? ???? (????? ? ???????) ????? ??? ?? ????? ????:
            </p>
            <div className="list" style={{ marginBottom: 14 }}>
              <div className="row">
                <div className="grow">
                  <strong>??????? (?????? Chrome):</strong>
                  <div className="sub">
                    ???? ??????? ???? ??? ???? (?) ?? ????? ? ?????{" "}
                    <b>Add to Home screen / ??? ??????</b> ?? ?????? ????.
                  </div>
                </div>
              </div>
              <div className="row">
                <div className="grow">
                  <strong>????? ? ???? (?????? Safari):</strong>
                  <div className="sub">
                    ???? <b>Share (???? ? ??? ?? ?? ????)</b> ?? ????? ? ?????{" "}
                    <b>Add to Home Screen</b> ?? ?????? ????.
                  </div>
                </div>
              </div>
            </div>
            <div className="toolbar" style={{ justifyContent: "space-between" }}>
              <span dir="ltr" style={{ fontSize: 11, color: "var(--accent2)" }}>
                {window.location.origin}
              </span>
              <button type="button" className="btn primary" onClick={() => setShowPwaHelp(false)}>
                ????? ???
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

/* ───────────── App ───────────── */
export default function App() {
  const [tab, setTab] = useState<Tab>("command");
  const [now, setNow] = useState(new Date());
  const [det, setDet] = useState<Parsed | null>(null);
  const [frame, setFrame] = useState({ w: 1280, h: 720 });
  const [mode, setMode] = useState<"idle" | "live" | "image">("idle");
  const [imgUrl, setImgUrl] = useState("");
  const [feed, setFeed] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [sirenEnabled, setSirenEnabled] = useState(true);
  const [installPrompt, setInstallPrompt] = useState<any>(null);
  const [showPwaHelp, setShowPwaHelp] = useState(false);

  const [models, setModels] = useState<FireModelOption[]>([]);
  const [model, setModel] = useState("auto");
  const [incidents, setIncidents] = useState<IncidentRecord[]>([]);
  const [cams, setCams] = useState<CameraChannel[]>([]);
  const [info, setInfo] = useState<PlatformInfo | null>(null);
  const [hw, setHw] = useState<HardwareProfile | null>(null);
  const [editions, setEditions] = useState<PackEditionStatus[]>([]);
  const [packs, setPacks] = useState<PackMetadata[]>([]);
  const [net, setNet] = useState<NetworkAccessInfo | null>(null);
  const [qr, setQr] = useState("");
  const [licenseKey, setLicenseKey] = useState("");

  const [camName, setCamName] = useState("");
  const [camUrl, setCamUrl] = useState("");
  const [zoneCam, setZoneCam] = useState("cam-main");
  const [zones, setZones] = useState<RoiZone[]>([]);
  const [zoneType, setZoneType] = useState<"ignore" | "critical">("ignore");
  const [drag, setDrag] = useState<[number, number, number, number] | null>(null);

  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [draft, setDraft] = useState("");
  const [thinking, setThinking] = useState(false);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const timerRef = useRef<number | null>(null);
  const busyRef = useRef(false);
  const modelRef = useRef("auto");
  const sirenRef = useRef(true);
  const padRef = useRef<HTMLDivElement | null>(null);
  const logRef = useRef<HTMLDivElement | null>(null);

  const level: Level = det?.level ?? "safe";

  const log = (m: string) =>
    setFeed((f) => [`${new Date().toLocaleTimeString("fa-IR")}|${m}`, ...f].slice(0, 60));

  useEffect(() => {
    document.documentElement.lang = "fa";
    document.documentElement.dir = "rtl";
    const onPrompt = (e: Event) => {
      e.preventDefault();
      setInstallPrompt(e);
    };
    window.addEventListener("beforeinstallprompt", onPrompt);
    return () => window.removeEventListener("beforeinstallprompt", onPrompt);
  }, []);
  useEffect(() => {
    document.documentElement.dataset.threat = level;
  }, [level]);
  useEffect(() => {
    const t = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(t);
  }, []);
  useEffect(() => { modelRef.current = model; }, [model]);
  useEffect(() => { sirenRef.current = sirenEnabled; }, [sirenEnabled]);

  const loadIncidents = async () => {
    try {
      const list = await fetchIncidents();
      setIncidents(Array.isArray(list) ? list : []);
    } catch { /* offline */ }
  };
  const loadCams = async () => {
    try {
      const list = await fetchCameras();
      if (Array.isArray(list)) {
        setCams(list);
        const active = list.find((c) => c.camera_id === zoneCam) ?? list[0];
        if (active) {
          setZoneCam(active.camera_id);
          setZones(active.zones ?? []);
        }
      }
    } catch { /* offline */ }
  };
  const loadSystem = async () => {
    try {
      const m = await fetchFireModels();
      setModels(Array.isArray(m) ? m : []);
    } catch { /* offline */ }
    try { setInfo(await fetchInfo()); } catch { /* offline */ }
    try { setHw(await fetchHardware()); } catch { /* offline */ }
    try {
      const ed = await fetchEditions();
      setEditions(Array.isArray(ed) ? ed : []);
    } catch { /* offline */ }
    try {
      const pk = await fetchPacks();
      setPacks(Array.isArray(pk) ? pk : []);
    } catch { /* offline */ }
    try {
      const n = await fetchNetworkInfo();
      setNet(n);
      const u = n.mobile_urls?.[0] || n.local_url;
      if (u) setQr(generateQrDataUrl(u));
    } catch { /* offline */ }
  };

  useEffect(() => {
    void loadIncidents();
    void loadCams();
    void loadSystem();
    const t = window.setInterval(() => void loadIncidents(), 8000);
    return () => {
      window.clearInterval(t);
      if (timerRef.current !== null) window.clearInterval(timerRef.current);
      streamRef.current?.getTracks().forEach((x) => x.stop());
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [turns, thinking]);

  const applyResult = (res: FireDetectionResponse, w: number, h: number) => {
    const p = parseDetection(res);
    setDet(p);
    setFrame({ w: res.image_width || w, h: res.image_height || h });
    if (res.alarm_triggered && sirenRef.current) {
      playSirenPulse();
    }
    if (res.latest_incident_id) {
      void loadIncidents();
    }
    if (p.level !== "safe") {
      log(`${LEVEL_FA[p.level]} — ${res.status_title_fa || `${p.items.length} هدف`}`);
    }
  };

  const stopLive = () => {
    if (timerRef.current !== null) window.clearInterval(timerRef.current);
    timerRef.current = null;
    streamRef.current?.getTracks().forEach((x) => x.stop());
    streamRef.current = null;
    setMode("idle");
    log("پخش زنده متوقف شد");
  };

  const tick = async () => {
    const v = videoRef.current;
    const c = canvasRef.current;
    if (!v || !c || busyRef.current || !v.videoWidth) return;
    busyRef.current = true;
    try {
      c.width = v.videoWidth;
      c.height = v.videoHeight;
      c.getContext("2d")?.drawImage(v, 0, 0);
      const blob = await new Promise<Blob | null>((r) => c.toBlob(r, "image/jpeg", 0.8));
      if (blob) {
        const res = await detectFireLiveFrame(blob, "cam-main", modelRef.current || "auto", 0.35, 2);
        applyResult(res, c.width, c.height);
      }
    } catch {
      log("خطا در تحلیل فریم");
    } finally {
      busyRef.current = false;
    }
  };

  const startLive = async () => {
    try {
      const s = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
      streamRef.current = s;
      setImgUrl("");
      setMode("live");
      window.setTimeout(async () => {
        if (videoRef.current) {
          videoRef.current.srcObject = s;
          await videoRef.current.play().catch(() => undefined);
        }
      }, 50);
      timerRef.current = window.setInterval(() => void tick(), 750);
      log("پخش زنده آغاز شد");
    } catch {
      log("دسترسی به دوربین ممکن نشد");
    }
  };

  const onFile = async (f: File | undefined) => {
    if (!f) return;
    if (mode === "live") stopLive();
    setBusy(true);
    const url = URL.createObjectURL(f);
    setImgUrl(url);
    setMode("image");
    try {
      const img = new Image();
      img.src = url;
      await img.decode().catch(() => undefined);
      const res = await detectFireImage(f, "cam-main", model || "auto", 0.35);
      if (res.annotated_image_b64) {
        setImgUrl(res.annotated_image_b64);
      }
      applyResult(res, img.naturalWidth || 1280, img.naturalHeight || 720);
      log(`تصویر تحلیل شد: ${f.name}`);
    } catch {
      log("تحلیل تصویر ناموفق بود");
    } finally {
      setBusy(false);
    }
  };

  const reset = async () => {
    try { await resetFireMonitor("cam-main"); } catch { /* ignore */ }
    setDet(null);
    log("پایشگر بازنشانی شد");
  };

  /* incidents */
  const ack = async (id: string) => { try { await acknowledgeIncidentById(id); } catch { /* */ } void loadIncidents(); };
  const del = async (id: string) => { try { await deleteIncidentById(id); } catch { /* */ } void loadIncidents(); };

  /* cameras */
  const addCam = async () => {
    if (!camName.trim() || !camUrl.trim()) return;
    const payload: CameraChannel = {
      camera_id: `cam-${Date.now()}`,
      name_fa: camName.trim(),
      location_fa: "بخش صنعتی",
      source_type: camUrl.trim().startsWith("http") ? "http_snapshot" : "rtsp",
      stream_url: camUrl.trim(),
      enabled: true,
      zones: []
    };
    try {
      await saveCamera(payload);
      log(`دوربین ${camName.trim()} ثبت شد`);
    } catch {
      log("ثبت دوربین ناموفق بود");
    }
    setCamName("");
    setCamUrl("");
    void loadCams();
  };

  const rmCam = async (id: string) => {
    try {
      await removeCameraById(id);
      log(`دوربین ${id} حذف شد`);
    } catch {
      log("حذف دوربین مجاز نبود");
    }
    void loadCams();
  };

  const pollCam = async (id: string) => {
    try {
      const res = await pollRtspCamera(id, model || "auto", 0.35);
      if (res.annotated_image_b64) {
        setImgUrl(res.annotated_image_b64);
        setMode("image");
      }
      applyResult(res, 1280, 720);
      log(`پایش دوربین ${res.camera_name_fa || id}`);
      setTab("command");
    } catch {
      log("پایش دوربین شبکه ناموفق بود");
    }
  };

  const padPos = (e: React.PointerEvent): [number, number] => {
    const r = padRef.current?.getBoundingClientRect();
    if (!r) return [0, 0];
    return [
      Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)),
      Math.max(0, Math.min(1, (e.clientY - r.top) / r.height))
    ];
  };

  const endDrag = () => {
    if (drag && Math.abs(drag[2] - drag[0]) > 0.03 && Math.abs(drag[3] - drag[1]) > 0.03) {
      const x1 = Math.min(drag[0], drag[2]);
      const y1 = Math.min(drag[1], drag[3]);
      const x2 = Math.max(drag[0], drag[2]);
      const y2 = Math.max(drag[1], drag[3]);
      const z: RoiZone = {
        zone_id: `zone-${Date.now()}`,
        name_fa: zoneType === "ignore" ? `ناحیه مجاز ${zones.length + 1}` : `ناحیه فوق‌حساس ${zones.length + 1}`,
        zone_type: zoneType,
        x_pct: Number(x1.toFixed(3)),
        y_pct: Number(y1.toFixed(3)),
        w_pct: Number((x2 - x1).toFixed(3)),
        h_pct: Number((y2 - y1).toFixed(3))
      };
      setZones((zs) => [...zs, z]);
    }
    setDrag(null);
  };

  const persistZones = async () => {
    if (!zoneCam) return;
    try {
      await saveCameraZones(zoneCam, zones);
      log("نواحی ROI ذخیره شد");
      void loadCams();
    } catch {
      log("ذخیرهٔ نواحی ناموفق بود");
    }
  };

  /* copilot */
  const ask = async () => {
    const text = draft.trim();
    if (!text || thinking) return;
    const user: ChatTurn = { role: "user", content: text };
    const history = [...turns, user];
    setTurns(history);
    setDraft("");
    setThinking(true);
    const ctx: VisualSceneContext | null = det
      ? {
          image_width: det.raw.image_width || frame.w,
          image_height: det.raw.image_height || frame.h,
          alert_level: det.raw.alert_level || level,
          fire_count: det.raw.fire_count ?? 0,
          smoke_count: det.raw.smoke_count ?? 0,
          lighting_status: det.raw.low_light_enhanced ? "دید در شب" : "متعادل",
          inference_mode: det.raw.inference_mode || "builtin_fire_sensor",
          selected_model_id: det.raw.selected_model_id || model,
          detected_objects: det.items
        }
      : null;
    try {
      const out = await sendCopilotMessage(text, turns, ctx);
      setTurns([...history, { role: "assistant", content: out.reply_fa }]);
    } catch {
      setTurns([...history, { role: "assistant", content: "ارتباط با دستیار برقرار نشد." }]);
    } finally {
      setThinking(false);
    }
  };

  const speak = async (text: string) => {
    try {
      const u = await synthesizeSpeechUrl(text);
      await new Audio(u).play();
    } catch {
      log("پخش صوت ممکن نشد");
    }
  };

  const activate = async () => {
    if (!licenseKey.trim()) return;
    try {
      await activateLicenseKey(licenseKey.trim());
      log("نسخه PRO با موفقیت فعال شد");
      setLicenseKey("");
      void loadSystem();
    } catch {
      log("کد لایسنس نامعتبر است");
    }
  };

  /* ───────── views ───────── */
  const tabs: { id: Tab; label: string; icon: string }[] = [
    { id: "command", label: "فرماندهی", icon: "radar" },
    { id: "incidents", label: "رخدادها", icon: "alert" },
    { id: "cameras", label: "دوربین‌ها", icon: "cam" },
    { id: "copilot", label: "دستیار", icon: "chat" },
    { id: "system", label: "سامانه", icon: "cpu" }
  ];

  const stage = (
    <div className="stage">
      <video ref={videoRef} muted playsInline style={{ display: mode === "live" ? "block" : "none" }} />
      {mode === "image" && imgUrl && <img src={imgUrl} alt="نمای تحلیل حریق" />}
      {mode === "idle" && (
        <div className="empty">
          ورودی تصویری انتخاب نشده است
          <br />
          دوربین زنده را فعال یا تصویر بارگذاری کنید
        </div>
      )}
      <svg className="overlay" viewBox={`0 0 ${frame.w} ${frame.h}`} preserveAspectRatio="xMidYMid meet">
        {mode === "live" &&
          det?.items.map((it, i) => {
            const b = boxOf(it, frame.w, frame.h);
            if (!b) return null;
            const c = N(it, ["confidence", "conf", "score"]);
            const pct = c <= 1 ? c * 100 : c;
            return (
              <g key={i}>
                <rect className="det-box" x={b[0]} y={b[1]} width={b[2]} height={b[3]} />
                <text
                  x={b[0]}
                  y={Math.max(18, b[1] - 6)}
                  fill="var(--accent)"
                  fontSize={Math.max(14, frame.w / 60)}
                  fontFamily="Vazirmatn, Tahoma"
                >
                  {itemLabel(it)} {nfa(pct)}٪
                </text>
              </g>
            );
          })}
      </svg>
      <svg className="overlay" viewBox="0 0 160 90" preserveAspectRatio="none">
        <g stroke="var(--accent)" strokeWidth=".5" fill="none" opacity=".85">
          <path d="M4 12V4h8M148 4h8v8M156 78v8h-8M12 86H4v-8" />
          <circle cx="80" cy="45" r="14" strokeDasharray="1 2" />
          <path d="M80 27v8m0 20v8M62 45h8m20 0h8" />
        </g>
        {mode === "live" && <line className="sweep" x1="80" y1="45" x2="80" y2="31" stroke="var(--accent2)" strokeWidth=".6" />}
      </svg>
      {(mode === "live" || busy) && <div className="scan" />}
    </div>
  );

  const command = (
    <div className="grid cols-main">
      <section className="panel">
        <h2><Icon n="radar" />نمای تاکتیکی زنده</h2>
        {stage}
        <canvas ref={canvasRef} style={{ display: "none" }} />
        <div className="toolbar">
          {mode === "live" ? (
            <button className="btn danger" onClick={stopLive}><Icon n="stop" />توقف</button>
          ) : (
            <button className="btn primary" onClick={() => void startLive()}><Icon n="play" />پخش زنده</button>
          )}
          <label className="btn"><Icon n="up" />بارگذاری تصویر
            <input type="file" accept="image/*" hidden onChange={(e) => void onFile(e.target.files?.[0])} />
          </label>
          <button className="btn" onClick={() => void reset()}><Icon n="reset" />بازنشانی پایشگر</button>
          <select value={model} onChange={(e) => setModel(e.target.value)} aria-label="مدل">
            <option value="auto">خودکار (ONNX / حسگر فوری)</option>
            {models.map((m) => (
              <option key={m.model_id} value={m.model_id}>
                {m.description_fa}
              </option>
            ))}
          </select>
        </div>
      </section>

      <div className="grid">
        <section className="panel">
          <h2><Icon n="cpu" />تلمتری فیزیکی</h2>
          <div className="gauges">
            <Gauge label="سوسوی شعله" unit="٪" value={det?.flicker ?? 0} />
            <Gauge label="رانش دود" unit="٪" value={det?.drift ?? 0} />
            <Gauge label="نرخ رشد" unit="٪/ثانیه" value={det?.growth ?? 0} />
          </div>
        </section>
        <section className="panel">
          <h2><Icon n="alert" />اهداف شناسایی‌شده</h2>
          <div className="list">
            {(det?.items.length ?? 0) === 0 && <div className="empty-note">هدفی شناسایی نشده است</div>}
            {det?.items.map((it, i) => {
              const c = N(it, ["confidence", "conf", "score"]);
              const pct = c <= 1 ? c * 100 : c;
              return (
                <div className="row" key={i}>
                  <div className="grow">
                    <div>{itemLabel(it)} — <span style={{ color: "var(--muted)" }}>{it.zone_fa}</span></div>
                    <div className="bar-conf"><i style={{ width: `${Math.min(100, pct)}%` }} /></div>
                  </div>
                  <span className="tag hot">{nfa(pct)}٪</span>
                </div>
              );
            })}
          </div>
        </section>
        <section className="panel">
          <h2><Icon n="chat" />گزارش رویدادها</h2>
          <div className="feed">
            {feed.length === 0 && <span>رویدادی ثبت نشده است</span>}
            {feed.map((f, i) => { const [t, m] = f.split("|"); return <div key={i}><b>{t}</b>{m}</div>; })}
          </div>
        </section>
      </div>
    </div>
  );

  const incidentsView = (
    <section className="panel">
      <h2><Icon n="alert" />بایگانی جعبه‌سیاه رخدادها</h2>
      <div className="toolbar" style={{ marginTop: 0, marginBottom: 12 }}>
        <a className="btn" href={getExcelCsvReportUrl()} download="parsa-fire-incidents.csv"><Icon n="down" />خروجی اکسل (CSV)</a>
        <a className="btn" href={getOfficialReportUrl()} target="_blank" rel="noreferrer"><Icon n="down" />گزارش جامع PDF</a>
        <button className="btn" onClick={() => void loadIncidents()}><Icon n="reset" />به‌روزرسانی</button>
      </div>
      <div className="list">
        {incidents.length === 0 && <div className="empty-note">رخدادی ثبت نشده است</div>}
        {incidents.map((inc) => (
          <div className="row" key={inc.incident_id}>
            {inc.has_snapshot && <img className="thumb" alt="" src={getIncidentSnapshotUrl(inc.incident_id)} />}
            <div className="grow">
              <div>{inc.status_title_fa || `رخداد ${inc.incident_id}`}</div>
              <div className="sub">{inc.created_at_iso} · {inc.camera_name_fa} ({inc.location_fa})</div>
            </div>
            <span className={`tag ${inc.acknowledged ? "ok" : "hot"}`}>{inc.acknowledged ? "تأیید شده" : "باز"}</span>
            {!inc.acknowledged && <button className="btn sm" onClick={() => void ack(inc.incident_id)}><Icon n="check" />تأیید</button>}
            {inc.has_clip && <a className="btn sm" href={getIncidentClipUrl(inc.incident_id)} download={`${inc.incident_id}.avi`}><Icon n="play" />کلیپ</a>}
            <a className="btn sm" href={getOfficialReportUrl(inc.incident_id)} target="_blank" rel="noreferrer"><Icon n="down" />گزارش رسمی</a>
            <button className="btn sm danger" onClick={() => void del(inc.incident_id)}><Icon n="trash" /></button>
          </div>
        ))}
      </div>
    </section>
  );

  const camerasView = (
    <div className="grid cols-2">
      <section className="panel">
        <h2><Icon n="cam" />کانال‌های دوربین</h2>
        <div className="toolbar" style={{ marginTop: 0, marginBottom: 12 }}>
          <input type="text" placeholder="نام دوربین" value={camName} onChange={(e) => setCamName(e.target.value)} />
          <input type="text" dir="ltr" placeholder="rtsp://…" value={camUrl} onChange={(e) => setCamUrl(e.target.value)} style={{ flex: 1 }} />
          <button className="btn primary" onClick={() => void addCam()}><Icon n="plus" />افزودن</button>
        </div>
        <div className="list">
          {cams.length === 0 && <div className="empty-note">دوربینی ثبت نشده است</div>}
          {cams.map((c) => (
            <div className="row" key={c.camera_id}>
              <div className="grow">
                <div>{c.name_fa} <span className="tag">{c.location_fa}</span></div>
                <div className="sub" dir="ltr" style={{ textAlign: "right" }}>{c.stream_url || "وب‌کم / دوربین مرورگر"}</div>
              </div>
              {c.stream_url && <button className="btn sm" onClick={() => void pollCam(c.camera_id)}><Icon n="radar" />پایش</button>}
              <button className="btn sm" onClick={() => { setZoneCam(c.camera_id); setZones(c.zones ?? []); }}>نواحی ({c.zones?.length ?? 0})</button>
              {c.camera_id !== "cam-main" && <button className="btn sm danger" onClick={() => void rmCam(c.camera_id)}><Icon n="trash" /></button>}
            </div>
          ))}
        </div>
      </section>
      <section className="panel">
        <h2><Icon n="radar" />ویرایشگر ناحیهٔ پایش {zoneCam && `(${zoneCam})`}</h2>
        <div className="toolbar" style={{ marginTop: 0, marginBottom: 10 }}>
          <select value={zoneType} onChange={(e) => setZoneType(e.target.value as "ignore" | "critical")}>
            <option value="ignore">ناحیه مجاز (نادیده گرفتن شعله اجاق/جوشکاری)</option>
            <option value="critical">ناحیه فوق‌حساس (تابلو برق / مخزن سوخت)</option>
          </select>
        </div>
        <div
          className="zone-pad"
          ref={padRef}
          onPointerDown={(e) => { const [x, y] = padPos(e); setDrag([x, y, x, y]); }}
          onPointerMove={(e) => { if (drag) { const [x, y] = padPos(e); setDrag([drag[0], drag[1], x, y]); } }}
          onPointerUp={endDrag}
          onPointerLeave={endDrag}
        >
          <svg viewBox="0 0 100 100" preserveAspectRatio="none">
            {zones.map((z) => {
              const isIgnore = z.zone_type === "ignore";
              return (
                <rect
                  key={z.zone_id}
                  x={z.x_pct * 100}
                  y={z.y_pct * 100}
                  width={z.w_pct * 100}
                  height={z.h_pct * 100}
                  fill={isIgnore ? "rgba(16,185,129,.18)" : "rgba(232,121,249,.18)"}
                  stroke={isIgnore ? "#10b981" : "#e879f9"}
                  strokeWidth=".6"
                />
              );
            })}
            {drag && (
              <rect
                x={Math.min(drag[0], drag[2]) * 100}
                y={Math.min(drag[1], drag[3]) * 100}
                width={Math.abs(drag[2] - drag[0]) * 100}
                height={Math.abs(drag[3] - drag[1]) * 100}
                fill="rgba(245,158,11,.15)"
                stroke="var(--warn)"
                strokeWidth=".5"
                strokeDasharray="2 1"
              />
            )}
          </svg>
        </div>
        <div className="toolbar">
          <button className="btn primary" disabled={!zoneCam} onClick={() => void persistZones()}><Icon n="check" />ذخیرهٔ نواحی</button>
          <button className="btn" onClick={() => setZones([])}><Icon n="trash" />پاک‌سازی</button>
          <span className="tag">{nfa(zones.length)} ناحیه</span>
        </div>
      </section>
    </div>
  );

  const copilotView = (
    <section className="panel chat">
      <h2><Icon n="chat" />دستیار هوشمند عملیات</h2>
      <div className="log" ref={logRef}>
        {turns.length === 0 && <div className="empty-note">دربارهٔ وضعیت صحنه، پروتکل واکنش، خاموش‌کننده مناسب یا رخدادها بپرسید.</div>}
        {turns.map((t, i) => {
          const isUser = t.role === "user";
          return (
            <div key={i} className={`bubble ${isUser ? "user" : "ai"}`}>
              {t.content}
              {!isUser && <div style={{ marginTop: 6 }}><button className="btn sm" onClick={() => void speak(t.content)}><Icon n="mic" />پخش صوتی</button></div>}
            </div>
          );
        })}
        {thinking && <div className="bubble ai">در حال تحلیل…</div>}
      </div>
      <form onSubmit={(e) => { e.preventDefault(); void ask(); }}>
        <input type="text" placeholder="پیام خود را بنویسید…" value={draft} onChange={(e) => setDraft(e.target.value)} />
        <button className="btn primary" type="submit" disabled={thinking}>ارسال</button>
      </form>
    </section>
  );

  const systemView = (
    <div className="grid cols-3">
      <section className="panel">
        <h2><Icon n="cpu" />پلتفرم و سخت‌افزار</h2>
        <dl className="kv">
          <dt>نام</dt><dd>{info?.name ?? "PARSA Fire AI"}</dd>
          <dt>نسخه</dt><dd dir="ltr">{info?.version ?? "—"}</dd>
          <dt>پردازنده</dt><dd dir="ltr">{hw?.cpu.processor ?? "—"}</dd>
          <dt>شتاب‌دهنده</dt><dd dir="ltr">{hw ? (hw.gpu.available ? hw.gpu.name : hw.recommended_device.toUpperCase()) : "—"}</dd>
          <dt>حافظه</dt><dd dir="ltr">{hw ? `${hw.memory.available_gb} / ${hw.memory.total_gb} GB` : "—"}</dd>
          <dt>سیستم‌عامل</dt><dd dir="ltr">{hw?.os_name ?? "—"}</dd>
        </dl>
      </section>
      <section className="panel">
        <h2><Icon n="radar" />دسترسی شبکه و گوشی</h2>
        <dl className="kv">
          <dt>نشانی گوشی</dt><dd dir="ltr">{net?.mobile_urls?.[0] ?? net?.local_url ?? "—"}</dd>
          <dt>پورت</dt><dd dir="ltr">{net?.port ?? 8765}</dd>
        </dl>
        {qr && <div style={{ marginTop: 12 }}><img className="qr" src={qr} alt="QR" /></div>}
      </section>
      <section className="panel">
        <h2><Icon n="check" />لایسنس صنعتی</h2>
        <div className="toolbar" style={{ marginTop: 0 }}>
          <input type="password" dir="ltr" placeholder="PARSA-FIRE-PRO-..." value={licenseKey} onChange={(e) => setLicenseKey(e.target.value)} style={{ flex: 1 }} />
          <button className="btn primary" onClick={() => void activate()}>فعال‌سازی</button>
        </div>
        <div className="list" style={{ marginTop: 12 }}>
          {editions.map((e) => (
            <div className="row" key={e.pack_id}>
              <div className="grow">{e.pack_id}</div>
              <span className={`tag ${e.edition === "pro" ? "ok" : ""}`}>
                {e.edition === "pro" ? "نسخه PRO فعال" : "نسخه FREE"}
              </span>
            </div>
          ))}
        </div>
      </section>
      <section className="panel" style={{ gridColumn: "1 / -1" }}>
        <h2><Icon n="cpu" />بسته‌های آفلاین</h2>
        <div className="list">
          {packs.length === 0 && <div className="empty-note">بسته‌ای نصب نشده است</div>}
          {packs.map((p) => (
            <div className="row" key={p.pack_id}>
              <div className="grow">
                <div>{p.name}</div>
                <div className="sub" dir="ltr" style={{ textAlign: "right" }}>v{p.version} · {p.route_prefix}</div>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );

  return (
    <div className="app" data-threat={level} dir="rtl">
      <div className="grid-bg" />
      <div className="vignette" />
      <header className="topbar">
        <div className="brand">
          <Logo />
          <h1>PARSA Fire AI<small>مرکز فرماندهی تاکتیکی تشخیص زودهنگام آتش و دود</small></h1>
        </div>
        <div className="spacer" />
        <button
          type="button"
          className="btn sm primary"
          onClick={async () => {
            if (installPrompt) {
              installPrompt.prompt();
              await installPrompt.userChoice.catch(() => {});
              setInstallPrompt(null);
            } else {
              setShowPwaHelp(true);
            }
          }}
        >
          ??? ?? ?????? (PWA)
        </button>
        <button
          type="button"
          className="btn sm primary"
          onClick={async () => {
            if (installPrompt) {
              installPrompt.prompt();
              await installPrompt.userChoice.catch(() => {});
              setInstallPrompt(null);
            } else {
              setShowPwaHelp(true);
            }
          }}
        >
          ??? ???????? ?????? (PWA)
        </button>
        <button
          type="button"
          className={`btn sm ${sirenEnabled ? "primary" : ""}`}
          onClick={() => {
            const next = !sirenEnabled;
            setSirenEnabled(next);
            if (next) playSirenPulse();
          }}
        >
          {sirenEnabled ? "آژیر: فعال" : "آژیر: بی‌صدا"}
        </button>
        <span className="chip"><i />آفلاین · امن</span>
        <span className="chip">{nfa(incidents.length)} رخداد</span>
        <span className="threat-badge">{LEVEL_FA[level]}</span>
        <span className="clock" dir="ltr">{now.toLocaleTimeString("fa-IR")}</span>
      </header>
      {level === "critical" && <div className="alert-banner">⚠ هشدار اضطراری: آتش‌سوزی شناسایی شد — پروتکل تخلیه را فعال کنید ⚠</div>}
      <div className="shell">
        <nav className="rail">
          {tabs.map((t) => (
            <button key={t.id} className={tab === t.id ? "on" : ""} onClick={() => setTab(t.id)}>
              <span style={{ width: 22, height: 22, display: "block" }}><Icon n={t.icon} /></span>
              {t.label}
            </button>
          ))}
        </nav>
        <main className="main">
          {tab === "command" && command}
          {tab === "incidents" && incidentsView}
          {tab === "cameras" && camerasView}
          {tab === "copilot" && copilotView}
          {tab === "system" && systemView}
        </main>
      </div>

      {showPwaHelp && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 90,
            background: "rgba(2, 5, 12, 0.84)",
            display: "grid",
            placeItems: "center",
            padding: 16
          }}
          onClick={() => setShowPwaHelp(false)}
        >
          <div
            className="panel"
            style={{ maxWidth: 460, width: "100%", background: "#091122" }}
            onClick={(e) => e.stopPropagation()}
          >
            <h2>??? PARSA Fire AI ??? ???? (PWA)</h2>
            <p style={{ fontSize: 12, color: "var(--muted)", lineHeight: 1.8 }}>
              ???? ??? ?????? ??? ???? ???? ???? (????? ? ???????) ????? ??? ?? ????? ????:
            </p>
            <div className="list" style={{ marginBottom: 14 }}>
              <div className="row">
                <div className="grow">
                  <strong>??????? (?????? Chrome):</strong>
                  <div className="sub">
                    ???? ??????? ???? ??? ???? (?) ?? ????? ? ?????{" "}
                    <b>Add to Home screen / ??? ??????</b> ?? ?????? ????.
                  </div>
                </div>
              </div>
              <div className="row">
                <div className="grow">
                  <strong>????? ? ???? (?????? Safari):</strong>
                  <div className="sub">
                    ???? <b>Share (???? ? ??? ?? ?? ????)</b> ?? ????? ? ?????{" "}
                    <b>Add to Home Screen</b> ?? ?????? ????.
                  </div>
                </div>
              </div>
            </div>
            <div className="toolbar" style={{ justifyContent: "space-between" }}>
              <span dir="ltr" style={{ fontSize: 11, color: "var(--accent2)" }}>
                {window.location.origin}
              </span>
              <button type="button" className="btn primary" onClick={() => setShowPwaHelp(false)}>
                ????? ???
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
