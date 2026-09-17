import { useEffect, useState } from "react";
import {
  Check,
  Download,
  ExternalLink,
  Plus,
  Save,
  Trash2,
  Undo2,
  History,
} from "lucide-react";
import { api, useApi } from "./api";
import {
  Agenda,
  Decision,
  Action,
  Protocol,
  Participant,
  Meeting,
  Segment,
  Page,
} from "./types";
import { Badge, ErrorBox, Empty, Loading, fmtDate } from "./components";
import { useUser } from "./App";
export default function ProtocolEditor({
  meeting,
  participants,
  onEvidence,
  onUpdated,
  onDirtyChange,
}: {
  meeting: Meeting;
  participants: Participant[];
  onEvidence: (ids: string[]) => void;
  onUpdated: () => void;
  onDirtyChange: (dirty: boolean) => void;
}) {
  const user = useUser();
  const resourceVersion =
    meeting.processing_status + ":" + meeting.protocol_status;
  const result = useApi<Protocol>(
    "/meetings/" + meeting.id + "/protocol",
    0,
    resourceVersion,
  );
  const sources = useApi<Page<Segment>>(
    "/meetings/" + meeting.id + "/transcript?page_size=500",
    0,
    resourceVersion,
  );
  const revisions = useApi<
    { id: string; version: number; created_at: string; snapshot: Protocol }[]
  >("/meetings/" + meeting.id + "/protocol/revisions");
  const [draft, setDraft] = useState<Protocol>();
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  useEffect(() => onDirtyChange(dirty), [dirty, onDirtyChange]);
  useEffect(() => {
    if (result.data) {
      setDraft(result.data);
      setDirty(false);
    }
  }, [result.data]);
  useEffect(() => {
    const handler = (e: BeforeUnloadEvent) => {
      if (dirty) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [dirty]);
  if (!draft)
    return (
      <>
        {result.loading ? (
          <Loading />
        ) : (
          <Empty>
            {result.error || "Протокол появится после анализа транскрипта."}
          </Empty>
        )}
      </>
    );
  const editable =
    meeting.can_edit &&
    draft.status !== "APPROVED" &&
    !["RUNNING", "QUEUED"].includes(meeting.processing_status);
  const canReview = ["ADMIN", "MANAGER"].includes(user.role);
  const set = (changes: Partial<Protocol>) => {
    setDraft({ ...draft, ...changes });
    setDirty(true);
  };
  async function action(name: string) {
    setBusy(true);
    setError("");
    try {
      await api("/meetings/" + meeting.id + "/protocol/" + name, "POST", {
        version: draft!.version,
        note,
      });
      result.reload();
      revisions.reload();
      onUpdated();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function save() {
    setBusy(true);
    setError("");
    try {
      await api("/meetings/" + meeting.id + "/protocol", "PATCH", {
        version: draft!.version,
        agenda_items: draft!.agenda_items.map((x) => ({
          title: x.title,
          summary: x.summary,
          evidence_segment_ids: x.evidence_segment_ids,
        })),
        discussion_summary: draft!.discussion_summary,
        decisions: draft!.decisions.map((x) => ({
          text: x.text,
          confidence: x.confidence,
          requires_review: x.requires_review,
          evidence_segment_ids: x.evidence_segment_ids,
        })),
        action_items: draft!.action_items.map((x) => ({
          id: x.id || null,
          description: x.description,
          assignee_name: x.assignee_name,
          participant_id: x.participant_id,
          deadline: x.deadline,
          status: x.status,
          confidence: x.confidence,
          requires_review: x.requires_review,
          evidence_segment_ids: x.evidence_segment_ids,
        })),
        final_summary: draft!.final_summary,
        warnings: draft!.warnings,
      });
      result.reload();
      onUpdated();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const evidence = (ids: string[]) =>
    ids.length ? (
      <button className="source-button" onClick={() => onEvidence(ids)}>
        <ExternalLink size={13} />
        Показать источник · {ids.length}
      </button>
    ) : (
      <span className="small-warning">Источник не указан</span>
    );
  return (
    <>
      <section className="protocol-toolbar panel">
        <div>
          <Badge value={draft.status} />
          <span className="muted">
            Редакция {draft.version} ·{" "}
            {draft.human_edited
              ? "Проверено человеком"
              : (
                  {
                    openai: "AI-проект",
                    extractive: "Локальное извлечение",
                    demo: "Учебный проект",
                  } as Record<string, string>
                )[draft.origin] || "Автоматический проект"}
          </span>
        </div>
        <div className="header-actions">
          <a
            className="button"
            href={"/api/v1/meetings/" + meeting.id + "/export/docx"}
          >
            <Download size={15} />
            DOCX
          </a>
          <a
            className="button"
            href={"/api/v1/meetings/" + meeting.id + "/export/pdf"}
          >
            <Download size={15} />
            PDF
          </a>
          {editable && (
            <button
              className="primary"
              disabled={busy || !dirty}
              onClick={save}
            >
              <Save size={16} />
              Сохранить
            </button>
          )}
        </div>
      </section>
      <ErrorBox message={error} />
      {dirty && (
        <div className="notice">
          Есть несохранённые изменения. Сохраните их перед утверждением или
          экспортом.
        </div>
      )}
      {draft.warnings.length > 0 && (
        <div className="warnings">
          <strong>Требует внимания</strong>
          <ul>
            {draft.warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}
      <article className="protocol-document">
        <header>
          <div className="eyebrow">
            {draft.status === "APPROVED"
              ? "УТВЕРЖДЁННЫЙ ПРОТОКОЛ"
              : "ПРОЕКТ · ТРЕБУЕТ ПРОВЕРКИ"}
          </div>
          <h2>ПРОТОКОЛ</h2>
          <h3>{meeting.title}</h3>
          <p>
            {fmtDate(meeting.meeting_date)} · {participants.length} участников
          </p>
        </header>
        <section>
          <h3>
            01 <span>Повестка</span>
          </h3>
          {draft.agenda_items.map((x, i) => (
            <div className="protocol-item" key={i}>
              {editable ? (
                <>
                  <label>
                    Тема
                    <input
                      value={x.title}
                      onChange={(e) =>
                        set({
                          agenda_items: draft.agenda_items.map((a, j) =>
                            j === i ? { ...a, title: e.target.value } : a,
                          ),
                        })
                      }
                    />
                  </label>
                  <label>
                    Описание
                    <textarea
                      value={x.summary}
                      onChange={(e) =>
                        set({
                          agenda_items: draft.agenda_items.map((a, j) =>
                            j === i ? { ...a, summary: e.target.value } : a,
                          ),
                        })
                      }
                    />
                  </label>
                  <EvidencePicker
                    ids={x.evidence_segment_ids}
                    segments={sources.data?.items || []}
                    onChange={(ids) =>
                      set({
                        agenda_items: draft.agenda_items.map((a, j) =>
                          j === i ? { ...a, evidence_segment_ids: ids } : a,
                        ),
                      })
                    }
                  />
                </>
              ) : (
                <>
                  <h4>
                    {i + 1}. {x.title}
                  </h4>
                  <p>{x.summary}</p>
                </>
              )}
              {evidence(x.evidence_segment_ids)}
              {editable && (
                <button
                  className="icon-button remove"
                  aria-label="Удалить тему"
                  onClick={() =>
                    set({
                      agenda_items: draft.agenda_items.filter(
                        (_, j) => j !== i,
                      ),
                    })
                  }
                >
                  <Trash2 size={14} />
                </button>
              )}
            </div>
          ))}
          {editable && (
            <button
              className="text-button"
              onClick={() =>
                set({
                  agenda_items: [
                    ...draft.agenda_items,
                    {
                      title: "",
                      summary: "",
                      evidence_segment_ids: [],
                    } as Agenda,
                  ],
                })
              }
            >
              <Plus size={15} />
              Добавить тему
            </button>
          )}
        </section>
        <section>
          <h3>
            02 <span>Обсуждение</span>
          </h3>
          {editable ? (
            <textarea
              aria-label="Обсуждение"
              rows={6}
              value={draft.discussion_summary}
              onChange={(e) => set({ discussion_summary: e.target.value })}
            />
          ) : (
            <p className="preserve-lines">{draft.discussion_summary}</p>
          )}
        </section>
        <section>
          <h3>
            03 <span>Решения</span>
          </h3>
          {!draft.decisions.length && (
            <p className="muted">Подтверждённые решения отсутствуют.</p>
          )}
          {draft.decisions.map((x, i) => (
            <div className="protocol-item" key={i}>
              {editable ? (
                <>
                  <textarea
                    aria-label={"Решение " + (i + 1)}
                    value={x.text}
                    onChange={(e) =>
                      set({
                        decisions: draft.decisions.map((a, j) =>
                          j === i ? { ...a, text: e.target.value } : a,
                        ),
                      })
                    }
                  />
                  <EvidencePicker
                    ids={x.evidence_segment_ids}
                    segments={sources.data?.items || []}
                    onChange={(ids) =>
                      set({
                        decisions: draft.decisions.map((a, j) =>
                          j === i ? { ...a, evidence_segment_ids: ids } : a,
                        ),
                      })
                    }
                  />
                  <label className="checkbox">
                    <input
                      type="checkbox"
                      checked={x.requires_review}
                      onChange={(e) =>
                        set({
                          decisions: draft.decisions.map((a, j) =>
                            j === i
                              ? { ...a, requires_review: e.target.checked }
                              : a,
                          ),
                        })
                      }
                    />
                    Требует дополнительной проверки
                  </label>
                </>
              ) : (
                <p>
                  {i + 1}. {x.text}
                </p>
              )}
              {evidence(x.evidence_segment_ids)}
              {x.requires_review && (
                <span className="review-label">Требует проверки</span>
              )}
              {editable && (
                <button
                  className="icon-button remove"
                  aria-label="Удалить решение"
                  onClick={() =>
                    set({
                      decisions: draft.decisions.filter((_, j) => j !== i),
                    })
                  }
                >
                  <Trash2 size={14} />
                </button>
              )}
            </div>
          ))}
          {editable && (
            <button
              className="text-button"
              onClick={() =>
                set({
                  decisions: [
                    ...draft.decisions,
                    {
                      text: "",
                      evidence_segment_ids: [],
                      confidence: 0,
                      requires_review: true,
                    } as Decision,
                  ],
                })
              }
            >
              <Plus size={15} />
              Добавить решение
            </button>
          )}
        </section>
        <section>
          <h3>
            04 <span>Поручения</span>
          </h3>
          {!draft.action_items.length && (
            <p className="muted">Поручения не выделены.</p>
          )}
          {draft.action_items.map((x, i) => {
            const change = (values: Partial<Action>) =>
              set({
                action_items: draft.action_items.map((a, j) =>
                  j === i ? { ...a, ...values } : a,
                ),
              });
            return (
              <div className="protocol-item task-item" key={x.id || i}>
                {editable ? (
                  <>
                    <label>
                      Поручение
                      <textarea
                        value={x.description}
                        onChange={(e) =>
                          change({ description: e.target.value })
                        }
                      />
                    </label>
                    <div className="form-grid">
                      <label>
                        Ответственный
                        <select
                          value={x.participant_id || ""}
                          onChange={(e) => {
                            const p = participants.find(
                              (p) => p.id === e.target.value,
                            );
                            change({
                              participant_id: p?.id || null,
                              assignee_name: p?.full_name || null,
                            });
                          }}
                        >
                          <option value="">
                            Не указан
                            {x.assignee_name
                              ? ` (из текста: ${x.assignee_name})`
                              : ""}
                          </option>
                          {participants.map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.full_name}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label>
                        Срок
                        <input
                          type="date"
                          value={x.deadline?.slice(0, 10) || ""}
                          onChange={(e) =>
                            change({
                              deadline: e.target.value
                                ? e.target.value + "T00:00:00Z"
                                : null,
                            })
                          }
                        />
                      </label>
                    </div>
                    <EvidencePicker
                      ids={x.evidence_segment_ids}
                      segments={sources.data?.items || []}
                      onChange={(ids) => change({ evidence_segment_ids: ids })}
                    />
                    <label className="checkbox">
                      <input
                        type="checkbox"
                        checked={x.requires_review}
                        onChange={(e) =>
                          change({ requires_review: e.target.checked })
                        }
                      />
                      Требует дополнительной проверки
                    </label>
                  </>
                ) : (
                  <>
                    <h4>
                      {i + 1}. {x.description}
                    </h4>
                    <div className="task-metadata">
                      <span>
                        Ответственный:{" "}
                        <strong>
                          {participants.find((p) => p.id === x.participant_id)
                            ?.full_name ||
                            x.assignee_name ||
                            "Не указан"}
                        </strong>
                      </span>
                      <span>
                        Срок: <strong>{fmtDate(x.deadline)}</strong>
                      </span>
                      <Badge value={x.status} />
                    </div>
                  </>
                )}
                {evidence(x.evidence_segment_ids)}
                {x.requires_review && (
                  <span className="review-label">Требует проверки</span>
                )}
                {editable && (
                  <button
                    className="icon-button remove"
                    aria-label="Удалить поручение"
                    onClick={() =>
                      set({
                        action_items: draft.action_items.filter(
                          (_, j) => j !== i,
                        ),
                      })
                    }
                  >
                    <Trash2 size={14} />
                  </button>
                )}
              </div>
            );
          })}
          {editable && (
            <button
              className="text-button"
              onClick={() =>
                set({
                  action_items: [
                    ...draft.action_items,
                    {
                      description: "",
                      assignee_name: null,
                      participant_id: null,
                      deadline: null,
                      status: "TODO",
                      evidence_segment_ids: [],
                      confidence: 0,
                      requires_review: true,
                    },
                  ],
                })
              }
            >
              <Plus size={15} />
              Добавить поручение
            </button>
          )}
        </section>
        <section>
          <h3>
            05 <span>Итоговое резюме</span>
          </h3>
          {editable ? (
            <textarea
              aria-label="Итоговое резюме"
              rows={4}
              value={draft.final_summary}
              onChange={(e) => set({ final_summary: e.target.value })}
            />
          ) : (
            <p>{draft.final_summary}</p>
          )}
        </section>
        {draft.approved_at && (
          <div className="approved-stamp">
            <Check size={22} />
            <div>
              Протокол утверждён<small>{fmtDate(draft.approved_at)}</small>
            </div>
          </div>
        )}
      </article>
      {draft.review_note && (
        <div className="notice">
          Комментарий руководителя: {draft.review_note}
        </div>
      )}
      {canReview && draft.status === "READY_FOR_REVIEW" && (
        <section className="panel section">
          <h3>Проверка и утверждение</h3>
          <p className="muted">
            Утверждение подтверждает, что решения, ответственные и сроки сверены
            с обсуждением.
          </p>
          <label>
            Комментарий
            <textarea
              value={note}
              onChange={(e) => setNote(e.target.value)}
              rows={2}
            />
          </label>
          <div className="form-actions">
            <button disabled={busy || dirty} onClick={() => action("reject")}>
              <Undo2 size={16} />
              Вернуть на доработку
            </button>
            <button
              className="primary"
              disabled={busy || dirty}
              onClick={() => {
                if (confirm("Утвердить текущую редакцию протокола?"))
                  void action("approve");
              }}
            >
              <Check size={16} />
              Утвердить протокол
            </button>
          </div>
        </section>
      )}
      {meeting.can_edit && (
        <section className="panel section">
          <h3>Редакции протокола</h3>
          <p className="muted">
            Создание редакции сохраняет текущий протокол в истории и разрешает
            повторный анализ. Новый анализ заменит содержание текущего проекта.
          </p>
          <button
            disabled={busy || dirty}
            onClick={() => {
              if (
                confirm(
                  "Сохранить текущую версию в истории и создать новую редакцию для правок / повторного анализа?",
                )
              )
                void action("revision");
            }}
          >
            <History size={16} />
            Создать новую редакцию
          </button>
          <details>
            <summary>Предыдущие версии ({revisions.data?.length || 0})</summary>
            {revisions.data?.map((r) => (
              <details key={r.id}>
                <summary>
                  Редакция {r.version} · {fmtDate(r.created_at)} ·{" "}
                  {r.snapshot.status}
                </summary>
                <p>{r.snapshot.discussion_summary}</p>
                <ul>
                  {r.snapshot.decisions.map((d, i) => (
                    <li key={i}>{d.text}</li>
                  ))}
                </ul>
                <p>{r.snapshot.final_summary}</p>
              </details>
            ))}
          </details>
        </section>
      )}
    </>
  );
}
function EvidencePicker({
  ids,
  segments,
  onChange,
}: {
  ids: string[];
  segments: Segment[];
  onChange: (ids: string[]) => void;
}) {
  return (
    <label className="evidence-picker">
      Источники (выберите один или несколько фрагментов)
      <select
        multiple
        value={ids}
        onChange={(e) =>
          onChange(Array.from(e.target.selectedOptions, (x) => x.value))
        }
      >
        {segments.map((s) => (
          <option key={s.id} value={s.id}>
            {Math.floor(s.start_time / 60)}:
            {String(Math.floor(s.start_time % 60)).padStart(2, "0")} ·{" "}
            {s.text.slice(0, 100)}
          </option>
        ))}
      </select>
      <small>
        Ctrl / Cmd для выбора нескольких. При отсутствии источника сохранение
        будет отклонено.
      </small>
    </label>
  );
}
