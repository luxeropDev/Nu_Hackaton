import { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight, ChevronLeft, ChevronRight, Inbox } from "lucide-react";
import { Meeting } from "./types";
export const labels: Record<string, string> = {
  DRAFT: "Черновик",
  UPLOADED: "Запись загружена",
  PROCESSING: "Обработка",
  TRANSCRIBED: "Распознано",
  ANALYZING: "Анализ",
  READY_FOR_REVIEW: "На проверке",
  APPROVED: "Утверждён",
  REJECTED: "На доработке",
  FAILED: "Ошибка",
  TODO: "К исполнению",
  IN_PROGRESS: "В работе",
  DONE: "Выполнено",
  OVERDUE: "Просрочено",
  CANCELLED: "Отменено",
  ADMIN: "Администратор",
  OPERATOR: "Оператор",
  MANAGER: "Руководитель",
  PARTICIPANT: "Участник",
  IDLE: "Ожидание",
  QUEUED: "В очереди",
  RUNNING: "Выполняется",
  UPLOAD: "Загрузка",
  PREPROCESS_MEDIA: "Подготовка аудио",
  TRANSCRIBE: "Распознавание речи",
  DIARIZE: "Разделение говорящих",
  MERGE: "Сборка транскрипта",
  ANALYZE: "Смысловой анализ",
  GENERATE_PROTOCOL: "Формирование протокола",
};
export const fmtDate = (value: string | null) =>
  value
    ? new Date(value).toLocaleDateString("ru-RU", {
        day: "2-digit",
        month: "short",
        year: "numeric",
      })
    : "Не указан";
export function time(value: number) {
  const seconds = Math.max(0, Math.floor(value));
  return [
    Math.floor(seconds / 3600),
    Math.floor(seconds / 60) % 60,
    seconds % 60,
  ]
    .map((x) => String(x).padStart(2, "0"))
    .join(":");
}
export function Badge({ value }: { value: string }) {
  return (
    <span className={"badge " + value.toLowerCase()}>
      <span className="status-dot" />
      {labels[value] || value}
    </span>
  );
}
export function ErrorBox({ message }: { message: string }) {
  return message ? (
    <div role="alert" className="error">
      {message}
    </div>
  ) : null;
}
export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="empty">
      <Inbox size={30} />
      <p>{children}</p>
    </div>
  );
}
export function Loading() {
  return (
    <div className="loading" role="status">
      Загрузка данных…
    </div>
  );
}
export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="page-header">
      <div>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        {description && <p className="muted">{description}</p>}
      </div>
      <div className="header-actions">{actions}</div>
    </div>
  );
}
export function Pagination({
  page,
  total,
  size,
  onChange,
}: {
  page: number;
  total: number;
  size: number;
  onChange: (p: number) => void;
}) {
  return (
    <div className="pagination">
      <span>Всего: {total}</span>
      <div>
        <button
          className="icon-button"
          aria-label="Предыдущая страница"
          disabled={page === 1}
          onClick={() => onChange(page - 1)}
        >
          <ChevronLeft size={18} />
        </button>
        <span>
          {page} / {Math.max(1, Math.ceil(total / size))}
        </span>
        <button
          className="icon-button"
          aria-label="Следующая страница"
          disabled={page * size >= total}
          onClick={() => onChange(page + 1)}
        >
          <ChevronRight size={18} />
        </button>
      </div>
    </div>
  );
}
export function MeetingsTable({ items }: { items: Meeting[] }) {
  return items.length ? (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th>Совещание</th>
            <th>Дата / длительность</th>
            <th>Участники</th>
            <th>Обработка</th>
            <th>Протокол</th>
            <th>Поручения</th>
            <th>
              <span className="sr-only">Открыть</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {items.map((m) => (
            <tr key={m.id}>
              <td>
                <Link className="table-title" to={"/meetings/" + m.id}>
                  {m.title}
                </Link>
                <div className="table-sub">
                  {m.creator_name}
                  {m.demo && <span className="demo-label">ДЕМО</span>}
                </div>
              </td>
              <td>
                {fmtDate(m.meeting_date)}
                <div className="table-sub">
                  {m.duration ? time(m.duration) : "Запись отсутствует"}
                </div>
              </td>
              <td>{m.participant_count || 0}</td>
              <td>
                <Badge value={m.status} />
              </td>
              <td>
                <Badge value={m.protocol_status} />
              </td>
              <td>
                {m.completed_count || 0} / {m.action_item_count || 0}
              </td>
              <td>
                <Link
                  className="icon-link"
                  aria-label={"Открыть " + m.title}
                  to={"/meetings/" + m.id}
                >
                  <ArrowUpRight size={18} />
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  ) : (
    <Empty>
      Совещания не найдены. Измените фильтры или создайте первое совещание.
    </Empty>
  );
}

export function localDateTime(value: string) {
  const d = new Date(value);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16);
}
