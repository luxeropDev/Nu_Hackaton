import { useRef, useState } from "react";
import { useParams, useSearchParams, Link } from "react-router-dom";
import {
  Upload,
  Play,
  Search,
  Users,
  AudioLines,
  FileText,
  RefreshCw,
  ChevronLeft,
  Pencil,
  Check,
} from "lucide-react";
import { api, upload, useApi } from "./api";
import { Job, Meeting, Participant, Page, Segment } from "./types";
import {
  Badge,
  ErrorBox,
  Loading,
  Empty,
  PageHeader,
  fmtDate,
  localDateTime,
  time,
  labels,
  Pagination,
} from "./components";
import { useUser } from "./App";
import Recording from "./recording";
import ProtocolEditor from "./protocol-editor";
export default function MeetingPage() {
  const { id } = useParams();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") || "overview";
  const result = useApi<Meeting>("/meetings/" + id, 5000);
  const user = useUser();
  const m = result.data;
  const job = useApi<Job>("/meetings/" + id + "/processing", 2500);
  const participants = useApi<Participant[]>(
    "/meetings/" + id + "/participants",
    0,
    job.data?.state,
  );
  const speakers = useApi<{ speaker_id: string }[]>(
    "/meetings/" + id + "/speakers",
    0,
    job.data?.state,
  );
  const [protocolDirty, setProtocolDirty] = useState(false);
  const [error, setError] = useState("");
  const [progress, setProgress] = useState(0);
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const transcript = useApi<Page<Segment>>(
    "/meetings/" +
      id +
      "/transcript?q=" +
      encodeURIComponent(query) +
      "&page=" +
      page,
    0,
    job.data?.state,
  );
  const player = useRef<HTMLVideoElement>(null);
  const [current, setCurrent] = useState(0);
  const [edit, setEdit] = useState<string>();
  const [text, setText] = useState("");
  const [focus, setFocus] = useState<string>();
  const [archivedSource, setArchivedSource] = useState<Segment>();
  const directory = useApi<{ id: string; full_name: string; role: string }[]>(
    m?.can_edit && ["ADMIN", "OPERATOR"].includes(user.role)
      ? "/users/directory"
      : null,
  );
  if (!m)
    return (
      <>
        <ErrorBox message={result.error} />
        {result.loading && <Loading />}
      </>
    );
  const canOperate = m.can_edit && ["ADMIN", "OPERATOR"].includes(user.role);
  const processing = ["QUEUED", "RUNNING"].includes(job.data?.state || "");
  const mutable = m.protocol_status !== "APPROVED" && !processing;
  async function accept(file?: File) {
    if (!file) return;
    setBusy(true);
    setError("");
    try {
      await upload("/meetings/" + id + "/media", file, setProgress);
      result.reload();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function seek(segment: Segment) {
    if (player.current) {
      player.current.currentTime = segment.start_time;
      void player.current.play().catch(() => {});
    }
    setFocus(segment.id);
    document
      .getElementById("seg-" + segment.id)
      ?.scrollIntoView({ behavior: "smooth", block: "center" });
  }
  async function evidence(ids: string[]) {
    setParams({ tab: "transcript" });
    setQuery("");
    setFocus(ids[0]);
    try {
      const source = await api<Segment & { archived: boolean }>(
        "/transcript/segments/" + ids[0],
      );
      setArchivedSource(source.archived ? source : undefined);
      if (source.archived) {
        if (player.current) {
          player.current.currentTime = source.start_time;
          void player.current.play().catch(() => {});
        }
        return;
      }
      const all = await api<Page<Segment>>(
        "/meetings/" + id + "/transcript?page_size=500",
      );
      let index = all.items.findIndex((s) => s.id === ids[0]);
      let offset = 0;
      let items = all.items;
      while (index < 0 && offset + items.length < all.total) {
        offset += items.length;
        const next = await api<Page<Segment>>(
          "/meetings/" +
            id +
            "/transcript?page_size=500&page=" +
            (offset / 500 + 1),
        );
        items = next.items;
        index = items.findIndex((s) => s.id === ids[0]);
      }
      if (index >= 0) {
        setPage(Math.floor((offset + index) / 200) + 1);
        const segment = items[index];
        if (player.current) {
          player.current.currentTime = segment.start_time;
          void player.current.play().catch(() => {});
        }
        setTimeout(
          () =>
            document
              .getElementById("seg-" + ids[0])
              ?.scrollIntoView({ behavior: "smooth", block: "center" }),
          300,
        );
      }
    } catch (e) {
      setError((e as Error).message);
    }
  }
  return (
    <>
      <Link className="back-link" to="/meetings">
        <ChevronLeft size={16} />К реестру совещаний
      </Link>
      <PageHeader
        eyebrow={m.demo ? "УЧЕБНЫЕ ДАННЫЕ · ДЕМО" : "СОВЕЩАНИЕ"}
        title={m.title}
        description={`${fmtDate(m.meeting_date)} · ${m.duration ? time(m.duration) : "Без записи"} · ${participants.data?.length || 0} участников`}
        actions={<Badge value={m.protocol_status} />}
      />
      {m.demo && (
        <div className="notice">
          Демонстрационный набор. Транскрипт и протокол созданы при наполнении
          БД, а не распознаванием записи.
        </div>
      )}
      <ErrorBox message={error} />
      <div className="tabs" role="navigation" aria-label="Разделы совещания">
        {[
          ["overview", "Сведения", Users],
          ["transcript", "Транскрипт", AudioLines],
          ["protocol", "Протокол", FileText],
        ].map(([key, title, Icon]) => {
          const I = Icon as typeof Users;
          return (
            <button
              className={tab === key ? "active" : ""}
              key={key as string}
              onClick={() => setParams({ tab: key as string })}
            >
              <I size={18} />
              {title as string}
            </button>
          );
        })}
      </div>
      <div className="meeting-grid">
        <div className="meeting-body">
          <div hidden={tab !== "overview"}>
            <section className="panel section">
              <h2>Сведения о совещании</h2>
              <p>{m.description || "Описание не добавлено."}</p>
              <div className="metadata">
                <div>
                  <small>Дата проведения</small>
                  {new Date(m.meeting_date).toLocaleString("ru-RU")}
                </div>
                <div>
                  <small>Статус обработки</small>
                  <Badge value={m.status} />
                </div>
                <div>
                  <small>Язык</small>
                  {m.language || "Автоматически"}
                </div>
                <div>
                  <small>Срок хранения</small>
                  {fmtDate(m.retention_until)}
                </div>
              </div>
              {canOperate && mutable && (
                <details>
                  <summary>Редактировать сведения</summary>
                  <form
                    className="compact-form"
                    onSubmit={async (e) => {
                      e.preventDefault();
                      const f = new FormData(e.currentTarget);
                      try {
                        await api("/meetings/" + id, "PATCH", {
                          title: f.get("title"),
                          description: f.get("description"),
                          meeting_date: new Date(
                            String(f.get("date")),
                          ).toISOString(),
                          retention_until: f.get("retention")
                            ? new Date(String(f.get("retention"))).toISOString()
                            : null,
                        });
                        result.reload();
                      } catch (e) {
                        setError((e as Error).message);
                      }
                    }}
                  >
                    <label>
                      Название
                      <input name="title" defaultValue={m.title} required />
                    </label>
                    <label>
                      Описание
                      <textarea
                        name="description"
                        defaultValue={m.description}
                      />
                    </label>
                    <label>
                      Дата
                      <input
                        type="datetime-local"
                        name="date"
                        defaultValue={localDateTime(m.meeting_date)}
                        required
                      />
                    </label>
                    <label>
                      Хранить до
                      <input
                        type="date"
                        name="retention"
                        defaultValue={m.retention_until?.slice(0, 10) || ""}
                      />
                    </label>
                    <button>Сохранить сведения</button>
                  </form>
                </details>
              )}
            </section>
            <section className="panel section">
              <div className="panel-header inline">
                <h2>Участники и говорящие</h2>
                <span className="muted">{participants.data?.length || 0}</span>
              </div>
              {participants.data?.map((p) => (
                <div className="participant" key={p.id}>
                  <span className="avatar">{p.full_name[0]}</span>
                  <div>
                    <strong>{p.full_name}</strong>
                    <small>
                      {p.position || p.organization || "Участник"} ·{" "}
                      {p.speaker_id || "Говорящий не связан"}
                    </small>
                  </div>
                  {canOperate && mutable && (
                    <details>
                      <summary>Изменить</summary>
                      <PersonForm
                        person={p}
                        speakers={(speakers.data || []).map(
                          (s) => s.speaker_id,
                        )}
                        directory={directory.data || []}
                        onSave={async (body) => {
                          await api("/participants/" + p.id, "PATCH", body);
                          participants.reload();
                          transcript.reload();
                        }}
                      />
                    </details>
                  )}
                </div>
              ))}
              {!participants.data?.length && (
                <p className="muted">
                  Участники не указаны. Имена не определяются автоматически.
                </p>
              )}
              {canOperate && mutable && (
                <details>
                  <summary>+ Добавить участника</summary>
                  <PersonForm
                    speakers={(speakers.data || []).map((s) => s.speaker_id)}
                    directory={directory.data || []}
                    onSave={async (body) => {
                      await api(
                        "/meetings/" + id + "/participants",
                        "POST",
                        body,
                      );
                      participants.reload();
                      transcript.reload();
                    }}
                  />
                </details>
              )}
              {canOperate && (
                <details>
                  <summary>Доступ к совещанию</summary>
                  <form
                    className="compact-form"
                    onSubmit={async (e) => {
                      e.preventDefault();
                      const f = new FormData(e.currentTarget);
                      try {
                        await api("/meetings/" + id + "/access", "POST", {
                          user_id: f.get("user_id"),
                          can_edit: f.get("edit") === "on",
                        });
                        setError("");
                        alert("Доступ предоставлен.");
                      } catch (e) {
                        setError((e as Error).message);
                      }
                    }}
                  >
                    <label>
                      Пользователь
                      <select name="user_id" required>
                        <option value="">Выберите пользователя</option>
                        {directory.data?.map((u) => (
                          <option key={u.id} value={u.id}>
                            {u.full_name} · {labels[u.role]}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="checkbox">
                      <input name="edit" type="checkbox" />
                      Разрешить редактирование оператору / руководителю
                    </label>
                    <button>Предоставить доступ</button>
                  </form>
                </details>
              )}
            </section>
            {canOperate && !m.media && mutable && (
              <section className="panel section">
                <h2>Добавить запись</h2>
                <div
                  className="dropzone"
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={(e) => {
                    e.preventDefault();
                    if (!busy) void accept(e.dataTransfer.files[0]);
                  }}
                >
                  <Upload size={28} />
                  <strong>Перетащите аудио или видео сюда</strong>
                  <span>
                    MP3, WAV, M4A, MP4, AVI, MKV · до настроенного лимита
                    сервера
                  </span>
                  <label className="button">
                    Выбрать файл
                    <input
                      className="sr-only"
                      type="file"
                      accept=".mp3,.wav,.m4a,.mp4,.avi,.mkv"
                      disabled={busy}
                      onChange={(e) => void accept(e.target.files?.[0])}
                    />
                  </label>
                </div>
                {busy && (
                  <>
                    <progress value={progress} max={100} />
                    <p>
                      {progress}% ·{" "}
                      {progress === 100
                        ? "Проверка записи на сервере"
                        : "Загрузка"}
                    </p>
                  </>
                )}
                <Recording meetingId={m.id} onUploaded={result.reload} />
              </section>
            )}
            {user.role === "ADMIN" && (
              <details className="danger-zone">
                <summary>Удалить совещание и запись</summary>
                <button
                  className="danger"
                  onClick={async () => {
                    if (
                      confirm(
                        "Навсегда удалить совещание, протокол и приватную запись?",
                      )
                    ) {
                      try {
                        await api("/meetings/" + id, "DELETE");
                        window.location.href = "/meetings";
                      } catch (e) {
                        setError((e as Error).message);
                      }
                    }
                  }}
                >
                  Удалить навсегда
                </button>
              </details>
            )}
          </div>
          <div hidden={tab !== "transcript"}>
            {archivedSource && (
              <section className="panel section">
                <h3>Источник из предыдущей версии транскрипта</h3>
                <button
                  className="timestamp"
                  onClick={() => seek(archivedSource)}
                >
                  <Play size={13} />
                  {time(archivedSource.start_time)}
                </button>
                <p>{archivedSource.text}</p>
                <details>
                  <summary>Исходное распознавание</summary>
                  <p>{archivedSource.raw_text}</p>
                </details>
              </section>
            )}
            <section className="panel">
              <div className="panel-header">
                <h2>Транскрипт</h2>
                <span className="muted">
                  {transcript.data?.total || 0} фрагментов
                </span>
              </div>
              <div className="filters">
                <label className="search">
                  <Search size={18} />
                  <input
                    placeholder="Поиск по обсуждению…"
                    aria-label="Поиск в транскрипте"
                    value={query}
                    onChange={(e) => {
                      setQuery(e.target.value);
                      setPage(1);
                    }}
                  />
                </label>
              </div>
              <ErrorBox message={transcript.error} />
              {transcript.loading ? (
                <Loading />
              ) : transcript.data?.items.length ? (
                <div className="transcript">
                  {transcript.data.items.map((s) => (
                    <article
                      id={"seg-" + s.id}
                      key={s.id}
                      className={
                        "utterance " +
                        ((current >= s.start_time && current < s.end_time) ||
                        focus === s.id
                          ? "current"
                          : "")
                      }
                    >
                      <div className="utterance-head">
                        <button className="timestamp" onClick={() => seek(s)}>
                          <Play size={13} />
                          {time(s.start_time)}
                        </button>
                        <strong>
                          {s.speaker_name ||
                            (s.speaker_id
                              ? `Говорящий ${Number(s.speaker_id.replace(/\D/g, "")) + 1}`
                              : "Говорящий неизвестен")}
                        </strong>
                        {s.edited_at && <small>Отредактировано</small>}
                        {canOperate && mutable && (
                          <button
                            className="icon-button"
                            aria-label="Редактировать фрагмент"
                            onClick={() => {
                              setEdit(s.id);
                              setText(s.text);
                            }}
                          >
                            <Pencil size={15} />
                          </button>
                        )}
                      </div>
                      {edit === s.id ? (
                        <div>
                          <textarea
                            value={text}
                            onChange={(e) => setText(e.target.value)}
                            aria-label="Текст фрагмента"
                            rows={4}
                          />
                          <div className="form-actions">
                            <button onClick={() => setEdit(undefined)}>
                              Отмена
                            </button>
                            <button
                              className="primary"
                              onClick={async () => {
                                try {
                                  await api(
                                    "/transcript/segments/" + s.id,
                                    "PATCH",
                                    { text },
                                  );
                                  setEdit(undefined);
                                  transcript.reload();
                                } catch (e) {
                                  setError((e as Error).message);
                                }
                              }}
                            >
                              <Check size={15} />
                              Сохранить
                            </button>
                          </div>
                        </div>
                      ) : (
                        <p>{highlight(s.text, query)}</p>
                      )}
                      {s.edited_at && (
                        <details>
                          <summary>Исходное распознавание</summary>
                          <p className="muted">{s.raw_text}</p>
                        </details>
                      )}
                    </article>
                  ))}
                </div>
              ) : (
                <Empty>
                  {query
                    ? "Совпадений не найдено."
                    : "Транскрипт появится после распознавания записи."}
                </Empty>
              )}
              <Pagination
                page={page}
                size={200}
                total={transcript.data?.total || 0}
                onChange={setPage}
              />
            </section>
          </div>
          <div hidden={tab !== "protocol"}>
            <ProtocolEditor
              meeting={m}
              participants={participants.data || []}
              onEvidence={evidence}
              onUpdated={result.reload}
              onDirtyChange={setProtocolDirty}
            />
          </div>
        </div>
        <aside className="meeting-aside">
          <section className="panel section">
            <h3>Запись совещания</h3>
            {m.media ? (
              <>
                <video
                  ref={player}
                  src={
                    "/api/v1/meetings/" +
                    m.id +
                    "/media" +
                    (m.media.playback_available ? "?playback=true" : "")
                  }
                  controls
                  preload="metadata"
                  onTimeUpdate={(e) => setCurrent(e.currentTarget.currentTime)}
                  className={
                    (m.media.playback_mime || m.media.mime).startsWith("audio")
                      ? "audio-player"
                      : ""
                  }
                />
                <p className="file-name">{m.media.original_name}</p>
                <small className="muted">
                  {(m.media.size / 1024 / 1024).toFixed(1)} МБ ·{" "}
                  {time(m.media.duration)}
                </small>
              </>
            ) : (
              <Empty>
                {m.demo
                  ? "В учебном примере запись не приложена."
                  : "Запись ещё не загружена."}
              </Empty>
            )}
          </section>
          <section className="panel section">
            <h3>Обработка записи</h3>
            <div className="processing-stage">
              <AudioLines size={20} />
              <strong>
                {m.demo && !job.data?.id
                  ? "Демонстрационный набор"
                  : labels[job.data?.stage || "UPLOAD"]}
              </strong>
            </div>
            <progress value={job.data?.progress || 0} max={100} />
            <div className="progress-caption">
              <span>{labels[job.data?.state || "IDLE"]}</span>
              <span>{job.data?.progress || 0}%</span>
            </div>
            <ErrorBox message={job.data?.error || ""} />
            {job.data?.warnings.map((w, i) => (
              <p className="small-warning" key={i}>
                {w}
              </p>
            ))}
            {canOperate && mutable && (
              <div className="stack">
                {m.media && (
                  <button
                    className="primary"
                    disabled={busy || protocolDirty}
                    onClick={async () => {
                      try {
                        await api("/meetings/" + id + "/process", "POST", {
                          mode: "FULL",
                        });
                        job.reload();
                        result.reload();
                      } catch (e) {
                        setError((e as Error).message);
                      }
                    }}
                  >
                    <Play size={16} />
                    Обработать запись
                  </button>
                )}
                {!!transcript.data?.total && (
                  <button
                    disabled={protocolDirty}
                    onClick={async () => {
                      try {
                        await api("/meetings/" + id + "/process", "POST", {
                          mode: "ANALYSIS",
                        });
                        job.reload();
                      } catch (e) {
                        setError((e as Error).message);
                      }
                    }}
                  >
                    <RefreshCw size={16} />
                    Анализ транскрипта
                  </button>
                )}
              </div>
            )}
            <p className="muted text-small">
              Распознавание и анализ выполняются в фоне. Ошибки провайдеров
              отображаются здесь.
            </p>
          </section>
          <section className="source-note">
            <FileText size={23} />
            <h3>Проект требует проверки</h3>
            <p>
              Проверьте решения и поручения по источникам. Отсутствующие
              исполнители и сроки сохраняются как неизвестные.
            </p>
          </section>
        </aside>
      </div>
    </>
  );
}
function highlight(text: string, q: string) {
  if (!q) return text;
  const result = [];
  let from = 0;
  let i = text.toLocaleLowerCase().indexOf(q.toLocaleLowerCase());
  while (i >= 0) {
    result.push(
      text.slice(from, i),
      <mark key={i}>{text.slice(i, i + q.length)}</mark>,
    );
    from = i + q.length;
    i = text.toLocaleLowerCase().indexOf(q.toLocaleLowerCase(), from);
  }
  result.push(text.slice(from));
  return result;
}
function PersonForm({
  person,
  speakers,
  directory,
  onSave,
}: {
  person?: Participant;
  speakers: string[];
  directory: { id: string; full_name: string }[];
  onSave: (body: unknown) => Promise<void>;
}) {
  const [error, setError] = useState("");
  const [userId, setUserId] = useState(person?.user_id || "");
  const [speakerId, setSpeakerId] = useState(person?.speaker_id || "");
  const options = speakers;
  return (
    <form
      className="compact-form"
      onSubmit={async (e) => {
        e.preventDefault();
        const f = new FormData(e.currentTarget);
        try {
          await onSave({
            full_name: f.get("full_name"),
            position: f.get("position") || null,
            organization: f.get("organization") || null,
            user_id: f.get("user_id") || null,
            speaker_id: f.get("speaker_id") || null,
          });
          setError("");
        } catch (e) {
          setError((e as Error).message);
        }
      }}
    >
      <label>
        ФИО
        <input name="full_name" defaultValue={person?.full_name} required />
      </label>
      <label>
        Должность
        <input name="position" defaultValue={person?.position || ""} />
      </label>
      <label>
        Организация
        <input name="organization" defaultValue={person?.organization || ""} />
      </label>
      <label>
        Учётная запись
        <select
          name="user_id"
          value={userId}
          onChange={(e) => setUserId(e.target.value)}
        >
          <option value="">Не связана</option>
          {directory.map((u) => (
            <option key={u.id} value={u.id}>
              {u.full_name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Говорящий
        <select
          name="speaker_id"
          value={speakerId}
          onChange={(e) => setSpeakerId(e.target.value)}
        >
          <option value="">Не связан</option>
          {options.map((s) => (
            <option key={s} value={s!}>
              {s}
            </option>
          ))}
        </select>
      </label>
      <ErrorBox message={error} />
      <button>Сохранить участника</button>
    </form>
  );
}
