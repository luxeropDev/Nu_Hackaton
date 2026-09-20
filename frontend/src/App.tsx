import { createContext, useContext, useState } from "react";
import {
  Link,
  NavLink,
  Navigate,
  Route,
  Routes,
  useLocation,
} from "react-router-dom";
import {
  AudioLines,
  LayoutDashboard,
  CalendarDays,
  ListChecks,
  History,
  Users,
  ShieldCheck,
  Settings,
  LogOut,
  Menu,
  ChevronRight,
  Moon,
  Sun,
} from "lucide-react";
import { api, useApi } from "./api";
import { User } from "./types";
import { ErrorBox, Loading, labels } from "./components";
import {
  Dashboard,
  Meetings,
  CreateMeeting,
  Tasks,
  UsersPage,
  AuditPage,
  SettingsPage,
} from "./pages";
import MeetingPage from "./meeting";
import { applyTheme, initialTheme } from "./theme";
const Auth = createContext<User | null>(null);
export const useUser = () => useContext(Auth)!;
function Login({ onLogin }: { onLogin: (u: User) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <div className="login">
      <div className="login-story">
        <Link to="/" className="brand">
          <AudioLines size={30} />
          <span>
            Аудиопротокол<small>СИСТЕМА УПРАВЛЕНИЯ СОВЕЩАНИЯМИ</small>
          </span>
        </Link>
        <div>
          <div className="eyebrow">ОТ ОБСУЖДЕНИЯ К ИСПОЛНЕНИЮ</div>
          <h1>
            Каждое решение.
            <br />
            Каждое поручение.
            <br />
            <em>В одном протоколе.</em>
          </h1>
          <p>
            Запись, расшифровка, согласование и контроль исполнения — в едином
            защищённом рабочем пространстве.
          </p>
          <div className="login-process">
            <span>
              01
              <br />
              Запись
            </span>
            <ChevronRight />
            <span>
              02
              <br />
              Протокол
            </span>
            <ChevronRight />
            <span>
              03
              <br />
              Исполнение
            </span>
          </div>
        </div>
        <small>
          Приватные записи · Подтверждённые источники · Контроль доступа
        </small>
      </div>
      <main className="login-form">
        <div className="eyebrow">РАБОЧЕЕ ПРОСТРАНСТВО</div>
        <h2>Вход в систему</h2>
        <p className="muted">Используйте учётную запись вашей организации.</p>
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            setError("");
            try {
              onLogin(
                await api<User>("/auth/login", "POST", { email, password }),
              );
            } catch (e) {
              setError((e as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          <label>
            Электронная почта
            <input
              type="email"
              autoComplete="username"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              placeholder="name@organization.kz"
            />
          </label>
          <label>
            Пароль
            <input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </label>
          <ErrorBox message={error} />
          <button className="primary" disabled={busy}>
            {busy ? "Вход…" : "Войти в рабочее пространство"}
            <ChevronRight size={18} />
          </button>
        </form>
        <div className="login-note">
          <ShieldCheck size={20} />
          <p>
            Доступ предоставляется администратором. Записи и протоколы доступны
            только участникам с разрешением.
          </p>
        </div>
      </main>
    </div>
  );
}
export default function App() {
  const auth = useApi<User>("/auth/me");
  const [logged, setLogged] = useState<User>();
  const [menu, setMenu] = useState(false);
  const [theme, setTheme] = useState(initialTheme);
  const user = logged || auth.data;
  const location = useLocation();
  if (auth.loading && !logged) return <Loading />;
  if (!user) return <Login onLogin={setLogged} />;
  const navigation = [
    ["/", "Обзор", LayoutDashboard],
    ["/meetings", "Совещания", CalendarDays],
    [
      "/tasks",
      user.role === "PARTICIPANT" ? "Мои поручения" : "Поручения",
      ListChecks,
    ],
    ["/history", "История", History],
  ] as const;
  return (
    <Auth.Provider value={user}>
      <div className="workspace">
        <aside className={"sidebar " + (menu ? "open" : "")}>
          <Link to="/" className="brand">
            <AudioLines size={28} />
            <span>
              Аудиопротокол<small>РАБОЧЕЕ ПРОСТРАНСТВО</small>
            </span>
          </Link>
          <div className="nav-caption">УПРАВЛЕНИЕ</div>
          <nav>
            {navigation.map(([path, label, Icon]) => (
              <NavLink
                key={path}
                to={path}
                end={path === "/"}
                onClick={() => setMenu(false)}
              >
                <Icon size={19} />
                {label}
              </NavLink>
            ))}
          </nav>
          {user.role === "ADMIN" && (
            <>
              <div className="nav-caption">АДМИНИСТРИРОВАНИЕ</div>
              <nav>
                <NavLink to="/users">
                  <Users size={19} />
                  Пользователи
                </NavLink>
                <NavLink to="/audit">
                  <ShieldCheck size={19} />
                  Журнал аудита
                </NavLink>
                <NavLink to="/settings">
                  <Settings size={19} />
                  Настройки
                </NavLink>
              </nav>
            </>
          )}
          <div className="sidebar-bottom">
            <div className="privacy">
              <ShieldCheck size={20} />
              <div>
                Защищённое пространство
                <small>Записи доступны по разрешению</small>
              </div>
            </div>
            <div className="profile">
              <span className="avatar">{user.full_name.slice(0, 1)}</span>
              <div>
                {user.full_name}
                <small>{labels[user.role]}</small>
              </div>
              <button
                aria-label="Выйти"
                className="icon-button"
                onClick={async () => {
                  await api("/auth/logout", "POST");
                  setLogged(undefined);
                  auth.reload();
                }}
              >
                <LogOut size={17} />
              </button>
            </div>
          </div>
        </aside>
        <div className="content">
          <header className="topbar">
            <button
              className="icon-button mobile-menu"
              aria-label="Открыть меню"
              onClick={() => setMenu(!menu)}
            >
              <Menu />
            </button>
            <div className="breadcrumb">
              Рабочее пространство <ChevronRight size={14} />
              <span>
                {location.pathname === "/"
                  ? "Обзор"
                  : location.pathname.startsWith("/meetings")
                    ? "Совещания"
                    : location.pathname === "/tasks"
                      ? "Поручения"
                      : location.pathname === "/history"
                        ? "История"
                        : "Администрирование"}
              </span>
            </div>
            <div className="topbar-right">
              <button
                className="icon-button"
                aria-label={theme === "dark" ? "Включить светлую тему" : "Включить тёмную тему"}
                title={theme === "dark" ? "Светлая тема" : "Тёмная тема"}
                onClick={() => {
                  const next = theme === "dark" ? "light" : "dark";
                  applyTheme(next);
                  setTheme(next);
                }}
              >
                {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
              </button>
              <span className="status-dot" />
              Система управления совещаниями
            </div>
          </header>
          <main className="main">
            <Routes>
              <Route path="/" element={<Dashboard />} />
              <Route path="/meetings" element={<Meetings />} />
              <Route path="/history" element={<Meetings history />} />
              <Route path="/meetings/new" element={<CreateMeeting />} />
              <Route path="/meetings/:id" element={<MeetingPage />} />
              <Route path="/tasks" element={<Tasks />} />
              <Route
                path="/users"
                element={
                  user.role === "ADMIN" ? <UsersPage /> : <Navigate to="/" />
                }
              />
              <Route
                path="/audit"
                element={
                  user.role === "ADMIN" ? <AuditPage /> : <Navigate to="/" />
                }
              />
              <Route
                path="/settings"
                element={
                  user.role === "ADMIN" ? <SettingsPage /> : <Navigate to="/" />
                }
              />
              <Route path="*" element={<Navigate to="/" />} />
            </Routes>
          </main>
          <footer className="footer">
            Аудиопротокол{" "}
            <span>Решения с источниками. Поручения под контролем.</span>
          </footer>
        </div>
      </div>
    </Auth.Provider>
  );
}
