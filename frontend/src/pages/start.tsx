import { useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router';
import { api, rupees, type Session } from '../api';
import { Alert, Field, formData, homeOf, Title, useAction, useApp, useLoad, useSettled } from '../ui';

export function Home() {
  const { config } = useApp();
  const [amount, setAmount] = useState(200_000);
  const [months, setMonths] = useState(24);
  const asked = useSettled({ amount, months }, 120);
  const { data, error } = useLoad(() => api<{ emi: number; interest: number; total: number }>(`/calculator?amount=${asked.amount}&months=${asked.months}`), [asked]);
  return (
    <main className="wrap">
      <div className="split" style={{ alignItems: 'center' }}>
        <div className="main stack" style={{ gap: 22 }}>
          <Title>Know your EMI before you apply</Title>
          <p style={{ fontSize: '1.15rem', maxWidth: '42ch' }} className="muted">Personal loans from ₹50,000 to ₹10,00,000 at 12% a year. See every rule we check before you share a document.</p>
          <dl className="facts" style={{ maxWidth: 460 }}><dt>Age</dt><dd>21 to 60</dd><dt>Monthly income</dt><dd>₹25,000 or more</dd><dt>All EMIs together</dt><dd>Up to 40% of income</dd></dl>
        </div>
        <section className="main panel" aria-label="EMI calculator" style={{ flexBasis: 420 }}>
          <div><span className="muted">You pay each month</span><div className="big" role="status" data-testid="calc-emi">{data ? rupees(data.emi) : '…'}</div>
            <p className="muted" data-testid="calc-interest">{data && `${rupees(data.interest)} interest, ${rupees(data.total)} in all`}</p></div>
          {error && <Alert>{error}</Alert>}
          <div className="card" style={{ color: 'var(--ink)' }}>
            <div><div className="row apart"><label htmlFor="amount"><b>Loan amount</b></label><b data-testid="calc-amount-value">{rupees(amount)}</b></div>
              <input id="amount" type="range" data-testid="calc-amount" min={config.min_amount} max={config.max_amount} step={10_000} value={amount} onChange={(e) => setAmount(+e.target.value)} /></div>
            <div><div className="row apart"><label htmlFor="months"><b>Repay over</b></label><b data-testid="calc-months-value">{months} months</b></div>
              <input id="months" type="range" data-testid="calc-months" min={config.min_months} max={config.max_months} step={6} value={months} onChange={(e) => setMonths(+e.target.value)} /></div>
            <Link className="btn lilac" to="/apply" state={{ amount, months }} data-testid="start-application">Start application</Link>
          </div>
        </section>
      </div>
    </main>
  );
}

const useFrom = () => (useLocation().state as { from?: string } | null)?.from;

export function Login() {
  const { user, config, signIn } = useApp();
  const from = useFrom();
  const go = useNavigate();
  const [email, setEmail] = useState('');
  const f = useAction();
  if (user) return <Navigate to={from ?? homeOf(user.role)} replace />;
  return (
    <main className="wrap narrow">
      <Title>Sign in</Title>
      {f.error && f.code !== 'VALIDATION_FAILED' && <Alert testid="login-error">{f.error}</Alert>}
      {f.code === 'NOT_VERIFIED' && <button className="btn" data-testid="go-verify" onClick={() => go('/verify', { state: { email, from } })}>Enter the code</button>}
      <form className="stack" noValidate onSubmit={(e) => { const body = formData(e); f.run(async () => signIn(await api<Session>('/auth/login', { method: 'POST', body }))); }}>
        <Field label="Email" name="email" error={f.fields.email}>{(p) => <input {...p} type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />}</Field>
        <Field label="Password" name="password" error={f.fields.password}>{(p) => <input {...p} type="password" autoComplete="current-password" />}</Field>
        <button className="btn main-action" disabled={f.busy} data-testid="login-submit">Sign in</button>
      </form>
      <p>New here? <Link to="/register" state={{ from }} data-testid="go-register">Create an account</Link></p>
      {config.test_mode && <Alert kind="info" testid="login-hint">Test copy. The README lists the sample accounts. Their password is SEED_PASSWORD in your .env file.</Alert>}
    </main>
  );
}

export function Register() {
  const { user } = useApp();
  const from = useFrom();
  const go = useNavigate();
  const f = useAction();
  if (user) return <Navigate to={homeOf(user.role)} replace />;
  return (
    <main className="wrap narrow">
      <Title>Create an account</Title>
      <form className="stack" noValidate onSubmit={(e) => { const body = formData(e); f.run(async () => { const r = await api<{ email: string }>('/auth/register', { method: 'POST', body }); go('/verify', { state: { email: r.email, from } }); }); }}>
        <Field label="Full name" name="full_name" error={f.fields.full_name}>{(p) => <input {...p} autoComplete="name" />}</Field>
        <Field label="Email" name="email" error={f.fields.email ?? (f.code === 'EMAIL_TAKEN' ? f.error : undefined)} hint="We send a code here.">{(p) => <input {...p} type="email" autoComplete="email" />}</Field>
        <Field label="Mobile number" name="phone" error={f.fields.phone} hint="10 digits, without +91.">{(p) => <input {...p} type="tel" autoComplete="tel-national" />}</Field>
        <Field label="Password" name="password" error={f.fields.password} hint="8 or more characters, with a letter and a number.">{(p) => <input {...p} type="password" autoComplete="new-password" />}</Field>
        {f.error && !['VALIDATION_FAILED', 'EMAIL_TAKEN'].includes(f.code) && <Alert testid="register-error">{f.error}</Alert>}
        <button className="btn main-action" disabled={f.busy} data-testid="register-submit">Create account</button>
      </form>
      <p>Already have an account? <Link to="/login" state={{ from }}>Sign in</Link></p>
    </main>
  );
}

export function Verify() {
  const { user, signIn } = useApp();
  const state = useLocation().state as { email?: string; from?: string } | null;
  const f = useAction();
  const [note, setNote] = useState('');
  if (user) return <Navigate to={state?.from ?? homeOf(user.role)} replace />;
  if (!state?.email) return <Navigate to="/login" replace />;
  const email = state.email;
  return (
    <main className="wrap narrow">
      <Title>Enter your code</Title>
      <p>We sent a 6-digit code to <strong data-testid="otp-email">{email}</strong>. It works for 5 minutes.</p>
      <form className="stack" noValidate onSubmit={(e) => { const { otp } = formData(e); setNote(''); f.run(async () => signIn(await api<Session>('/auth/otp/verify', { method: 'POST', body: { email, otp } }))); }}>
        <Field label="Code" name="otp" error={f.fields.otp ? 'Enter the 6 digits.' : f.error || undefined}>{(p) => <input {...p} inputMode="numeric" autoComplete="one-time-code" maxLength={6} />}</Field>
        <button className="btn main-action" disabled={f.busy} data-testid="otp-submit">Confirm</button>
      </form>
      {note && <Alert kind="good" testid="otp-note">{note}</Alert>}
      <button className="link" style={{ alignSelf: 'flex-start' }} data-testid="otp-resend" onClick={() => f.run(async () => { await api('/auth/otp/resend', { method: 'POST', body: { email } }); setNote('We sent a new code.'); })}>Send a new code</button>
    </main>
  );
}
