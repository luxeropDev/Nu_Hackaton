import { useCallback, useEffect, useState } from "react";
export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const response = await fetch("/api/v1" + path, {
    method,
    credentials: "same-origin",
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json();
  if (!response.ok)
    throw new Error(data.error?.message || "Не удалось выполнить запрос.");
  return data;
}
export function useApi<T>(
  path: string | null,
  interval = 0,
  resourceVersion?: string,
) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  const reload = useCallback(() => setRevision((n) => n + 1), []);
  useEffect(() => {
    let alive = true;
    let busy = false;
    setData(undefined);
    setError("");
    setLoading(true);
    async function load() {
      if (!path || busy) {
        setLoading(false);
        return;
      }
      busy = true;
      try {
        const result = await api<T>(path);
        if (alive) {
          setData(result);
          setError("");
        }
      } catch (e) {
        if (alive) setError((e as Error).message);
      } finally {
        busy = false;
        if (alive) setLoading(false);
      }
    }
    void load();
    const timer = interval ? setInterval(load, interval) : undefined;
    return () => {
      alive = false;
      if (timer) clearInterval(timer);
    };
  }, [path, revision, interval, resourceVersion]);
  return { data, error, loading, reload };
}
export function upload(
  path: string,
  file: File,
  onProgress: (value: number) => void,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/v1" + path);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable)
        onProgress(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve();
      else {
        try {
          reject(new Error(JSON.parse(xhr.responseText).error.message));
        } catch {
          reject(new Error("Ошибка загрузки."));
        }
      }
    };
    xhr.onerror = () => reject(new Error("Соединение прервано."));
    const body = new FormData();
    body.append("file", file);
    xhr.send(body);
  });
}
