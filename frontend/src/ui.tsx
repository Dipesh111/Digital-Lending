import { createContext, useCallback, useContext, useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { Link, NavLink, Navigate, Outlet, useLocation, useNavigate } from 'react-router';
import { api, ApiError, message, savedSession, saveSession, STATUS, type Config, type Role, type Session, type User } from './api';

interface App { user: User | null; config: Config; signIn: (s: Session) => void; signOut: () => void }
const AppContext = createContext<App>(null!);
export const useApp = () => useContext(AppContext);

export function AppProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(() => savedSession()?.user ?? null);
  const { data: config, error, reload } = useLoad(() => api<Config>('/config'), []);
  useEffect(() => {
    const out = () => { saveSession(null); setUser(null); };
    window.addEventListener('signed-out', out);
    return () => window.removeEventListener('signed-out', out);
  }, []);
  if (!config) return error ? <main className="wrap narrow"><Alert testid="app-error">{error}</Alert><button className="btn" onClick={reload}>Try again</button></main> : <Loading />;
  return (
    <AppContext.Provider value={{
      user, config,
      signIn: (s) => { saveSession(s); setUser(s.user); },
      signOut: () => { saveSession(null); setUser(null); },
    }}>{children}</AppContext.Provider>
  );
}

export const homeOf = (role: Role) => (role === 'CUSTOMER' ? '/my' : role === 'ADMIN' ? '/admin' : '/staff');

export function Layout() {
  const { user, config, signOut } = useApp();
  const go = useNavigate();
  return (
    <>
      <header className="wrap top">
        <Link to="/" className="logo" data-testid="nav-home">Digital Lending</Link>
        <nav aria-label="Main">
          {config.test_mode && <NavLink to="/test-tools" data-testid="nav-test-tools">Test tools</NavLink>}
          {user?.role === 'CUSTOMER' && <><NavLink to="/my" data-testid="nav-my">My loans</NavLink><NavLink to="/help" data-testid="nav-help">Help</NavLink></>}
          {(user?.role === 'OFFICER' || user?.role === 'MANAGER') && <NavLink to="/staff" data-testid="nav-staff">Applications</NavLink>}
          {user?.role === 'ADMIN' && <NavLink to="/admin" data-testid="nav-admin">Admin</NavLink>}
          {user && <span className="who" data-testid="nav-user">{user.full_name}</span>}
          {user ? <button className="btn" data-testid="nav-sign-out" onClick={() => { signOut(); go('/'); }}>Sign out</button>
            : <Link className="btn" to="/login" data-testid="nav-sign-in">Sign in</Link>}
        </nav>
      </header>
      <Outlet />
    </>
  );
}

export function Guard({ roles }: { roles: Role[] }) {
  const { user } = useApp();
  const at = useLocation();
  if (!user) return <Navigate to="/login" replace state={{ from: at.pathname }} />;
  if (!roles.includes(user.role)) return <main className="wrap narrow"><Title>You cannot open this page</Title><p data-testid="forbidden">Your account does not have access to it.</p><Link to={homeOf(user.role)}>Go to your start page</Link></main>;
  return <Outlet />;
}

export const Loading = () => <p className="wrap muted" role="status" data-testid="loading">Loading…</p>;

export function Alert({ children, testid = 'error', kind = 'bad' }: { children: ReactNode; testid?: string; kind?: 'bad' | 'good' | 'info' }) {
  return <p className={`alert ${kind}`} role={kind === 'bad' ? 'alert' : 'status'} data-testid={testid}>{children}</p>;
}

export function Title({ children }: { children: string }) {
  useEffect(() => { document.title = `${children} · Digital Lending`; }, [children]);
  return <h1 data-testid="page-title">{children}</h1>;
}

export const Chip = ({ status, testid }: { status: string; testid?: string }) => <span className={`chip ${status}`} data-testid={testid} data-status={status}>{STATUS[status] ?? status}</span>;

/** Loads data for a page and says what happened. An older, slower answer never replaces a newer one. */
export function useLoad<T>(load: () => Promise<T>, deps: unknown[]) {
  const [state, setState] = useState<{ data?: T; error?: string }>({});
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    let current = true;
    load().then((data) => current && setState({ data })).catch((e) => current && setState((s) => ({ data: s.data, error: message(e) })));
    return () => { current = false; };
  }, [...deps, turn]);
  return { ...state, reload: useCallback(() => setTurn((t) => t + 1), []) };
}

/** The value, once it has stopped changing for a moment. */
export function useSettled<T>(value: T, ms = 300): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => { const t = setTimeout(() => setSettled(value), ms); return () => clearTimeout(t); }, [JSON.stringify(value), ms]);
  return settled;
}

/** Runs one action at a time and keeps its error. */
export function useAction() {
  const [state, setState] = useState<{ busy: boolean; error: string; code: string; fields: Record<string, string> }>({ busy: false, error: '', code: '', fields: {} });
  const run = async (work: () => Promise<void>) => {
    setState({ busy: true, error: '', code: '', fields: {} });
    try {
      await work();
      setState({ busy: false, error: '', code: '', fields: {} });
    } catch (e) {
      setState({ busy: false, error: message(e), code: e instanceof ApiError ? e.code : '', fields: e instanceof ApiError ? e.fields : {} });
    }
  };
  /** Takes away one field's error as soon as the person changes that field. */
  const clear = (field: string) => setState((s) => { const { [field]: _, ...fields } = s.fields; return { ...s, fields }; });
  return { ...state, run, clear };
}

export const formData = (e: FormEvent<HTMLFormElement>) => { e.preventDefault(); return Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>; };

interface FieldProps { label: string; name: string; error?: string; hint?: string; children: (p: { id: string; name: string; 'data-testid': string; 'aria-invalid': boolean; 'aria-describedby': string }) => ReactNode }
export function Field({ label, name, error, hint, children }: FieldProps) {
  return (
    <div className={`field${error ? ' wrong' : ''}`}>
      <label htmlFor={name}>{label}</label>
      {children({ id: name, name, 'data-testid': `input-${name}`, 'aria-invalid': !!error, 'aria-describedby': `${name}-note` })}
      <span id={`${name}-note`} className="note" data-testid={error ? `error-${name}` : undefined}>{error ?? hint}</span>
    </div>
  );
}

export function Pager({ page, size, total, set }: { page: number; size: number; total: number; set: (n: number) => void }) {
  const pages = Math.ceil(total / size);
  if (pages < 2) return null;
  return <nav className="row" aria-label="Pages"><button className="btn" disabled={page === 0} onClick={() => set(page - 1)}>Previous</button><span>Page {page + 1} of {pages}</span><button className="btn" disabled={page + 1 >= pages} data-testid="page-next" onClick={() => set(page + 1)}>Next</button></nav>;
}
