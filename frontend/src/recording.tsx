import { useEffect, useRef, useState } from "react";
import { Mic, Pause, Play, Square, Upload, Download } from "lucide-react";
import { upload } from "./api";
import { ErrorBox, time } from "./components";
function database(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open("audioprotocol-recordings", 1);
    request.onupgradeneeded = () =>
      request.result.createObjectStore("recordings");
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}
async function saved(
  key: string,
  value?: Blob,
  remove = false,
): Promise<Blob | undefined> {
  const db = await database();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(
      "recordings",
      value || remove ? "readwrite" : "readonly",
    );
    const store = tx.objectStore("recordings");
    const req = remove
      ? store.delete(key)
      : value
        ? store.put(value, key)
        : store.get(key);
    tx.oncomplete = () => {
      db.close();
      resolve(value || req.result);
    };
    tx.onerror = () => {
      db.close();
      reject(tx.error);
    };
  });
}
export default function Recording({
  meetingId,
  onUploaded,
}: {
  meetingId: string;
  onUploaded: () => void;
}) {
  const recorder = useRef<MediaRecorder>();
  const stream = useRef<MediaStream>();
  const chunks = useRef<Blob[]>([]);
  const [state, setState] = useState("IDLE");
  const [elapsed, setElapsed] = useState(0);
  const [blob, setBlob] = useState<Blob>();
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  const [progress, setProgress] = useState(0);
  const [uploading, setUploading] = useState(false);
  const [level, setLevel] = useState(0);
  useEffect(() => {
    void saved(meetingId)
      .then((b) => {
        if (b?.size) {
          setBlob(b);
          setState("STOPPED");
        }
      })
      .catch(() => setError("Локальное сохранение записи недоступно."));
    return () => {
      if (recorder.current?.state !== "inactive") recorder.current?.stop();
      stream.current?.getTracks().forEach((t) => t.stop());
    };
  }, [meetingId]);
  useEffect(() => {
    if (blob) {
      const u = URL.createObjectURL(blob);
      setUrl(u);
      return () => URL.revokeObjectURL(u);
    }
  }, [blob]);
  useEffect(() => {
    if (state !== "RECORDING") return;
    const timer = setInterval(() => setElapsed((n) => n + 1), 1000);
    return () => clearInterval(timer);
  }, [state]);
  useEffect(() => {
    const handler = (e: BeforeUnloadEvent) => {
      if (state === "RECORDING" || state === "PAUSED") {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [state]);
  async function start() {
    setError("");
    try {
      if (!navigator.mediaDevices || !window.MediaRecorder)
        throw new Error(
          "Запись требует HTTPS или localhost и браузера с MediaRecorder.",
        );
      if (blob)
        throw new Error("Сначала загрузите или удалите сохранённую запись.");
      stream.current = await navigator.mediaDevices.getUserMedia({
        audio: true,
      });
      const mime = ["audio/webm;codecs=opus", "audio/mp4"].find((x) =>
        MediaRecorder.isTypeSupported(x),
      );
      const r = new MediaRecorder(
        stream.current,
        mime ? { mimeType: mime } : undefined,
      );
      recorder.current = r;
      chunks.current = [];
      setElapsed(0);
      r.ondataavailable = (e) => {
        if (e.data.size) {
          chunks.current.push(e.data);
          void saved(
            meetingId,
            new Blob(chunks.current, { type: r.mimeType }),
          ).catch(() =>
            setError(
              "Не удалось сохранить резервную копию в браузере. Скачайте запись после остановки.",
            ),
          );
        }
      };
      r.onstop = () => {
        const b = new Blob(chunks.current, { type: r.mimeType });
        setBlob(b);
        setState("STOPPED");
        stream.current?.getTracks().forEach((t) => t.stop());
      };
      r.start(2000);
      setState("RECORDING");
      const context = new AudioContext();
      const analyser = context.createAnalyser();
      context.createMediaStreamSource(stream.current).connect(analyser);
      const buffer = new Uint8Array(analyser.frequencyBinCount);
      const timer = setInterval(() => {
        if (r.state === "inactive") {
          clearInterval(timer);
          void context.close();
          setLevel(0);
          return;
        }
        analyser.getByteTimeDomainData(buffer);
        setLevel(
          Math.min(100, Math.max(...buffer.map((x) => Math.abs(x - 128))) * 3),
        );
      }, 120);
    } catch (e) {
      setError(
        (e as Error).name === "NotAllowedError"
          ? "Доступ к микрофону запрещён. Разрешите его в настройках браузера."
          : (e as Error).message,
      );
    }
  }
  return (
    <section className="recording">
      <div className="recording-head">
        <Mic size={22} />
        <div>
          <strong>Записать совещание</strong>
          <small>
            Запись сохраняется локально в этом браузере до загрузки.
          </small>
        </div>
        <span className={state === "RECORDING" ? "rec-indicator" : ""}>
          {time(elapsed)}
        </span>
      </div>
      <div className="audio-level" aria-label="Уровень микрофона">
        <div style={{ width: level + "%" }} />
      </div>
      <ErrorBox message={error} />
      <div className="record-controls">
        {state === "IDLE" && (
          <button onClick={start}>
            <Mic size={16} />
            Начать запись
          </button>
        )}
        {state === "RECORDING" && (
          <button
            onClick={() => {
              recorder.current?.pause();
              setState("PAUSED");
            }}
          >
            <Pause size={16} />
            Пауза
          </button>
        )}
        {state === "PAUSED" && (
          <button
            onClick={() => {
              recorder.current?.resume();
              setState("RECORDING");
            }}
          >
            <Play size={16} />
            Продолжить
          </button>
        )}
        {["RECORDING", "PAUSED"].includes(state) && (
          <button onClick={() => recorder.current?.stop()}>
            <Square size={16} />
            Завершить
          </button>
        )}
        {blob && (
          <>
            <audio controls src={url} />
            <a
              className="button"
              href={url}
              download={
                blob.type.includes("mp4") ? "recording.m4a" : "recording.webm"
              }
            >
              <Download size={16} />
              Скачать копию
            </a>
            <button
              className="primary"
              disabled={uploading}
              onClick={async () => {
                setUploading(true);
                try {
                  await upload(
                    "/meetings/" + meetingId + "/recordings",
                    new File(
                      [blob],
                      blob.type.includes("mp4")
                        ? "recording.m4a"
                        : "recording.webm",
                      { type: blob.type },
                    ),
                    setProgress,
                  );
                  await saved(meetingId, undefined, true);
                  setBlob(undefined);
                  setState("IDLE");
                  onUploaded();
                } catch (e) {
                  setError((e as Error).message);
                } finally {
                  setUploading(false);
                }
              }}
            >
              <Upload size={16} />
              {uploading ? `Загрузка ${progress}%` : "Загрузить запись"}
            </button>
            <button
              disabled={uploading}
              onClick={async () => {
                if (confirm("Удалить локальную запись?")) {
                  await saved(meetingId, undefined, true);
                  setBlob(undefined);
                  setState("IDLE");
                }
              }}
            >
              Удалить
            </button>
          </>
        )}
      </div>
    </section>
  );
}
