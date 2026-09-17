import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Plus,
  Search,
  CalendarDays,
  AudioLines,
  FileCheck2,
  ListChecks,
  ArrowRight,
  AlertCircle,
} from "lucide-react";
import { api, useApi } from "./api";
import { Meeting, Page, Action, User } from "./types";
import {
  Badge,
  ErrorBox,
  Loading,
  Empty,
  PageHeader,
  MeetingsTable,
  Pagination,
  fmtDate,
  labels,
} from "./components";
import { useUser } from "./App";
export function Dashboard() {
  const user = useUser();
  const stats = useApi<Record<string, number>>("/dashboard");
  const meetings = useApi<Page<Meeting>>("/meetings?page_size=5");
  const tasks = useApi<Page<Action>>("/action-items?page_size=5");
  return (
    <>
      <PageHeader
        eyebrow="ОПЕРАЦИОННЫЙ ОБЗОР"
        title="Рабочий день под контролем"
        description={`Добро пожаловать, ${user.full_name}. Здесь — текущие совещания и поручения.`}
        actions={
          ["ADMIN", "OPERATOR"].includes(user.role) && (
            <Link className="button primary" to="/meetings/new">
              <Plus size={18} />
              Создать совещание
            </Link>
          )
        }
      />
      <ErrorBox message={stats.error} />
      <div className="stats">
        {[
          ["meetings", "Всего совещаний", CalendarDays],
          ["processing", "На обработке", AudioLines],
          ["review", "Ожидают утверждения", FileCheck2],
          ["active", "Активные поручения", ListChecks],
        ].map(([key, title, Icon]) => {
          const I = Icon as typeof CalendarDays;
          return (
            <div className="stat" key={key as string}>
              <div>
                <span>{title as string}</span>
                <I size={20} />
              </div>
              <strong>{stats.data?.[key as string] ?? "—"}</strong>
              <small>
                {key === "active"
                  ? `${stats.data?.overdue ?? "—"} просрочено`
                  : "По доступным вам данным"}
              </small>
            </div>
          );
        })}
      </div>
      <div className="panel">
        <div className="panel-header">
          <h2>Последние совещания</h2>
          <Link to="/meetings">
            Все совещания <ArrowRight size={16} />
          </Link>
        </div>
        <ErrorBox message={meetings.error} />
        {meetings.loading ? (
          <Loading />
        ) : (
          <MeetingsTable items={meetings.data?.items || []} />
        )}
      </div>
      <div className="dashboard-bottom">
        <section className="panel">
          <div className="panel-header">
            <h2>Ближайшие поручения</h2>
            <Link to="/tasks">
              К списку <ArrowRight size={16} />
            </Link>
          </div>
          {tasks.data?.items.length ? (
            <div className="deadline-list">
              {tasks.data.items.map((t) => (
                <Link
                  key={t.id}
                  to={"/meetings/" + t.meeting_id + "?tab=protocol"}
                >
                  <span className="deadline-date">{fmtDate(t.deadline)}</span>
                  <div>
                    <strong>{t.description}</strong>
                    <small>
                      {t.assignee_name || "Ответственный не указан"} ·{" "}
                      {t.meeting_title}
                    </small>
                  </div>
                  <Badge value={t.display_status || t.status} />
                </Link>
              ))}
            </div>
          ) : (
            <Empty>Активных поручений пока нет.</Empty>
          )}
        </section>
        <section className="guide">
          <div className="eyebrow">ПРОЗРАЧНОСТЬ РЕШЕНИЙ</div>
          <h2>
            У каждого вывода
            <br />
            есть источник
          </h2>
          <p>
            Откройте «Показать источник» в протоколе, чтобы перейти к фрагменту
            обсуждения. AI создаёт проект; окончательное решение принимает
            руководитель.
          </p>
          <div>
            <AudioLines size={22} />
            <span>Запись → Транскрипт → Протокол</span>
          </div>
        </section>
      </div>
    </>
  );
}
export function Meetings({ history = false }: { history?: boolean }) {
  const user = useUser();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [sort, setSort] = useState("date_desc");
  const [page, setPage] = useState(1);
  const result = useApi<Page<Meeting>>(
    `/meetings?q=${encodeURIComponent(q)}&status=${status}&sort=${sort}&page=${page}`,
  );
  return (
    <>
      <PageHeader
        eyebrow="РЕЕСТР СОВЕЩАНИЙ"
        title={history ? "История совещаний" : "Совещания"}
        description={
          history
            ? "Протоколы, участники и ход исполнения за всё время."
            : "Записи, транскрипты и протоколы в едином реестре."
        }
        actions={
          ["ADMIN", "OPERATOR"].includes(user.role) && (
            <Link to="/meetings/new" className="button primary">
              <Plus size={18} />
              Создать совещание
            </Link>
          )
        }
      />
      <section className="panel">
        <div className="filters">
          <label className="search">
            <Search size={18} />
            <input
              aria-label="Поиск совещаний"
              placeholder="Название совещания…"
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                setPage(1);
              }}
            />
          </label>
          <select
            aria-label="Статус"
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
          >
            <option value="">Все статусы</option>
            {[
              "DRAFT",
              "UPLOADED",
              "PROCESSING",
              "READY_FOR_REVIEW",
              "APPROVED",
              "FAILED",
            ].map((s) => (
              <option key={s} value={s}>
                {labels[s]}
              </option>
            ))}
          </select>
          <select
            aria-label="Сортировка"
            value={sort}
            onChange={(e) => setSort(e.target.value)}
          >
            <option value="date_desc">Сначала новые</option>
            <option value="date_asc">Сначала старые</option>
            <option value="title">По названию</option>
          </select>
        </div>
        <ErrorBox message={result.error} />
        {result.loading ? (
          <Loading />
        ) : (
          <MeetingsTable items={result.data?.items || []} />
        )}
        <Pagination
          page={page}
          total={result.data?.total || 0}
          size={20}
          onChange={setPage}
        />
      </section>
    </>
  );
}
export function CreateMeeting() {
  const navigate = useNavigate();
  const user = useUser();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!["ADMIN", "OPERATOR"].includes(user.role))
    return <ErrorBox message="Создание доступно оператору." />;
  return (
    <>
      <PageHeader
        eyebrow="НОВОЕ СОВЕЩАНИЕ"
        title="Создать совещание"
        description="Сначала укажите сведения, затем добавьте запись и участников."
      />
      <form
        className="panel form-panel"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          const f = new FormData(e.currentTarget);
          try {
            const m = await api<Meeting>("/meetings", "POST", {
              title: f.get("title"),
              description: f.get("description"),
              meeting_date: new Date(String(f.get("date"))).toISOString(),
              language: f.get("language") || null,
              retention_until: f.get("retention")
                ? new Date(String(f.get("retention"))).toISOString()
                : null,
            });
            navigate("/meetings/" + m.id);
          } catch (e) {
            setError((e as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      >
        <h2>Основные сведения</h2>
        <label>
          Название совещания
          <input
            name="title"
            required
            maxLength={300}
            placeholder="Например: Рабочее совещание по реализации проекта"
          />
        </label>
        <div className="form-grid">
          <label>
            Дата и время
            <input
              name="date"
              type="datetime-local"
              required
              defaultValue={new Date(
                Date.now() - new Date().getTimezoneOffset() * 60000,
              )
                .toISOString()
                .slice(0, 16)}
            />
          </label>
          <label>
            Язык записи
            <select name="language">
              <option value="">Определить автоматически</option>
              <option value="ru">Русский</option>
              <option value="kk">Қазақша</option>
              <option value="en">English</option>
            </select>
          </label>
        </div>
        <label>
          Описание
          <textarea
            name="description"
            rows={4}
            maxLength={10000}
            placeholder="Цель, контекст и дополнительные сведения"
          />
        </label>
        <label>
          Хранить до (необязательно)
          <input type="date" name="retention" />
        </label>
        <ErrorBox message={error} />
        <div className="form-actions">
          <Link className="button" to="/meetings">
            Отмена
          </Link>
          <button className="primary" disabled={busy}>
            {busy ? "Создание…" : "Создать и добавить запись"}
            <ArrowRight size={18} />
          </button>
        </div>
      </form>
    </>
  );
}
export function Tasks() {
  const user = useUser();
  const [status, setStatus] = useState("");
  const [mine, setMine] = useState(user.role === "PARTICIPANT");
  const [page, setPage] = useState(1);
  const [meeting, setMeeting] = useState("");
  const [deadline, setDeadline] = useState("");
  const [assignee, setAssignee] = useState("");
  const [error, setError] = useState("");
  const result = useApi<Page<Action>>(
    `/action-items?status=${status}&mine=${mine}&page=${page}&meeting_id=${meeting}&assignee=${assignee}&deadline_before=${deadline}`,
  );
  const meetings = useApi<Page<Meeting>>("/meetings?page_size=100");
  const people = useApi<{ id: string; full_name: string }[]>(
    meeting ? `/meetings/${meeting}/participants` : null,
  );
  return (
    <>
      <PageHeader
        eyebrow="КОНТРОЛЬ ИСПОЛНЕНИЯ"
        title="Поручения"
        description="Ответственные, сроки и актуальный ход выполнения."
      />
      <section className="panel">
        <div className="filters">
          <label className="checkbox">
            <input
              type="checkbox"
              checked={mine}
              onChange={(e) => {
                setMine(e.target.checked);
                setPage(1);
              }}
            />
            Мои поручения
          </label>
          <select
            aria-label="Статус поручения"
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
          >
            <option value="">Все статусы</option>
            {["TODO", "IN_PROGRESS", "DONE", "OVERDUE", "CANCELLED"].map(
              (s) => (
                <option key={s} value={s}>
                  {labels[s]}
                </option>
              ),
            )}
          </select>
          <select
            aria-label="Совещание"
            value={meeting}
            onChange={(e) => {
              setMeeting(e.target.value);
              setAssignee("");
              setPage(1);
            }}
          >
            <option value="">Все совещания</option>
            {meetings.data?.items.map((m) => (
              <option key={m.id} value={m.id}>
                {m.title}
              </option>
            ))}
          </select>
          {meeting && (
            <select
              aria-label="Ответственный"
              value={assignee}
              onChange={(e) => {
                setAssignee(e.target.value);
                setPage(1);
              }}
            >
              <option value="">Все ответственные</option>
              {people.data?.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.full_name}
                </option>
              ))}
            </select>
          )}
          <label>
            Срок до
            <input
              type="date"
              value={deadline}
              onChange={(e) => {
                setDeadline(e.target.value);
                setPage(1);
              }}
            />
          </label>
        </div>
        <ErrorBox message={error || result.error} />
        {result.loading ? (
          <Loading />
        ) : result.data?.items.length ? (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Поручение / совещание</th>
                  <th>Ответственный</th>
                  <th>Срок</th>
                  <th>Статус</th>
                  <th>Обновить</th>
                </tr>
              </thead>
              <tbody>
                {result.data.items.map((t) => (
                  <tr key={t.id}>
                    <td>
                      <strong>{t.description}</strong>
                      <Link
                        className="table-sub"
                        to={"/meetings/" + t.meeting_id + "?tab=protocol"}
                      >
                        {t.meeting_title}
                      </Link>
                    </td>
                    <td>
                      {t.assignee_name || (
                        <span className="muted">Не указан</span>
                      )}
                    </td>
                    <td>{fmtDate(t.deadline)}</td>
                    <td>
                      <Badge value={t.display_status || t.status} />
                    </td>
                    <td>
                      <select
                        aria-label={"Статус: " + t.description}
                        value={t.status}
                        onChange={async (e) => {
                          try {
                            await api("/action-items/" + t.id, "PATCH", {
                              status: e.target.value,
                            });
                            result.reload();
                          } catch (e) {
                            setError((e as Error).message);
                          }
                        }}
                      >
                        {[
                          "TODO",
                          "IN_PROGRESS",
                          "DONE",
                          ...(user.role === "PARTICIPANT" ? [] : ["CANCELLED"]),
                        ].map((s) => (
                          <option value={s} key={s}>
                            {labels[s]}
                          </option>
                        ))}
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty>
            Поручения не найдены. Для участника они появятся после утверждения
            протокола.
          </Empty>
        )}
        <Pagination
          page={page}
          total={result.data?.total || 0}
          size={30}
          onChange={setPage}
        />
      </section>
    </>
  );
}
export function UsersPage() {
  const [page, setPage] = useState(1);
  const result = useApi<Page<User>>("/admin/users?page=" + page);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  return (
    <>
      <PageHeader
        title="Пользователи"
        description="Учётные записи и права доступа."
        actions={
          <button className="primary" onClick={() => setAdding(!adding)}>
            <Plus size={18} />
            Добавить пользователя
          </button>
        }
      />
      <ErrorBox message={error || result.error} />
      {adding && (
        <form
          className="panel form-panel"
          onSubmit={async (e) => {
            e.preventDefault();
            const form = e.currentTarget;
            const f = new FormData(form);
            try {
              await api("/admin/users", "POST", Object.fromEntries(f));
              form.reset();
              setAdding(false);
              result.reload();
            } catch (e) {
              setError((e as Error).message);
            }
          }}
        >
          <h2>Новая учётная запись</h2>
          <label>
            ФИО
            <input name="full_name" required />
          </label>
          <label>
            Почта
            <input type="email" name="email" required />
          </label>
          <label>
            Пароль (от 12 символов)
            <input
              type="password"
              name="password"
              minLength={12}
              required
              autoComplete="new-password"
            />
          </label>
          <label>
            Роль
            <select name="role">
              {["OPERATOR", "MANAGER", "PARTICIPANT", "ADMIN"].map((r) => (
                <option key={r} value={r}>
                  {labels[r]}
                </option>
              ))}
            </select>
          </label>
          <button className="primary">Создать</button>
        </form>
      )}
      <div className="panel table-scroll">
        <table>
          <thead>
            <tr>
              <th>Пользователь</th>
              <th>Почта</th>
              <th>Роль</th>
              <th>Доступ</th>
            </tr>
          </thead>
          <tbody>
            {result.data?.items.map((u) => (
              <tr key={u.id}>
                <td>{u.full_name}</td>
                <td>{u.email}</td>
                <td>
                  <select
                    aria-label={"Роль " + u.full_name}
                    value={u.role}
                    onChange={async (e) => {
                      try {
                        await api("/admin/users/" + u.id, "PATCH", {
                          role: e.target.value,
                        });
                        result.reload();
                      } catch (e) {
                        setError((e as Error).message);
                      }
                    }}
                  >
                    {["ADMIN", "OPERATOR", "MANAGER", "PARTICIPANT"].map(
                      (r) => (
                        <option key={r} value={r}>
                          {labels[r]}
                        </option>
                      ),
                    )}
                  </select>
                </td>
                <td>
                  <button
                    onClick={async () => {
                      try {
                        await api("/admin/users/" + u.id, "PATCH", {
                          active: !u.active,
                        });
                        result.reload();
                      } catch (e) {
                        setError((e as Error).message);
                      }
                    }}
                  >
                    {u.active ? "Отключить" : "Включить"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <Pagination
          page={page}
          total={result.data?.total || 0}
          size={50}
          onChange={setPage}
        />
      </div>
    </>
  );
}
export function AuditPage() {
  const [page, setPage] = useState(1);
  const [action, setAction] = useState("");
  const result = useApi<
    Page<{
      id: string;
      timestamp: string;
      user_id: string | null;
      action: string;
      entity_type: string;
      entity_id: string;
      details: object;
    }>
  >("/admin/audit-log?page=" + page + "&action=" + action);
  return (
    <>
      <PageHeader
        title="Журнал аудита"
        description="История действий. Записи не редактируются через приложение."
      />
      <section className="panel">
        <div className="filters">
          <select
            aria-label="Действие"
            value={action}
            onChange={(e) => {
              setAction(e.target.value);
              setPage(1);
            }}
          >
            <option value="">Все действия</option>
            {[
              "LOGIN",
              "MEETING_CREATED",
              "MEDIA_UPLOADED",
              "PROCESSING_STARTED",
              "TRANSCRIPT_EDITED",
              "SPEAKER_RENAMED",
              "PROTOCOL_EDITED",
              "PROTOCOL_APPROVED",
              "PROTOCOL_REJECTED",
              "ACTION_ITEM_UPDATED",
              "EXPORT_CREATED",
              "USER_ROLE_CHANGED",
            ].map((a) => (
              <option key={a}>{a}</option>
            ))}
          </select>
        </div>
        <ErrorBox message={result.error} />
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Время</th>
                <th>Действие</th>
                <th>Пользователь</th>
                <th>Объект</th>
                <th>Детали</th>
              </tr>
            </thead>
            <tbody>
              {result.data?.items.map((x) => (
                <tr key={x.id}>
                  <td>{new Date(x.timestamp).toLocaleString("ru-RU")}</td>
                  <td>
                    <code>{x.action}</code>
                  </td>
                  <td>
                    <code>{x.user_id?.slice(0, 8) || "Система"}</code>
                  </td>
                  <td>
                    {x.entity_type}
                    <small className="table-sub">
                      {x.entity_id?.slice(0, 8)}
                    </small>
                  </td>
                  <td>
                    <code>{JSON.stringify(x.details)}</code>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Pagination
          page={page}
          total={result.data?.total || 0}
          size={50}
          onChange={setPage}
        />
      </section>
    </>
  );
}
export function SettingsPage() {
  const result =
    useApi<Record<string, string | number | boolean>>("/admin/settings");
  return (
    <>
      <PageHeader
        title="Настройки системы"
        description="Активная конфигурация серверных провайдеров."
      />
      <ErrorBox message={result.error} />
      <section className="panel form-panel">
        <h2>Обработка и AI</h2>
        {result.data &&
          Object.entries(result.data).map(([key, value]) => (
            <div className="setting-row" key={key}>
              <span>{key}</span>
              <strong>
                {typeof value === "boolean"
                  ? value
                    ? "Настроен"
                    : "Не настроен"
                  : String(value)}
              </strong>
            </div>
          ))}
        <p className="notice">
          <AlertCircle size={18} /> Измените переменные окружения и
          перезапустите backend/worker. Ключи API не передаются браузеру.
        </p>
      </section>
    </>
  );
}
