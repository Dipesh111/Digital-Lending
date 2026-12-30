import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router';
import { api, day, DOCS, rupees, save, STATUS, when, type Page, type StaffApplication } from '../api';
import { Alert, Chip, Field, formData, Loading, Pager, Title, useAction, useApp, useLoad, useSettled } from '../ui';

const system = (a: StaffApplication) => a.score === null ? 'Waiting for the score' : a.score_result === 'MANUAL' ? 'Low score, check by hand' : a.score_result === 'TOO_LOW' ? 'Score too low' : a.above_officer_limit ? 'Needs a manager' : 'All rules passed';

export function Queue() {
  const { user } = useApp();
  const [status, setStatus] = useState(user!.role === 'OFFICER' ? 'IN_REVIEW' : 'WITH_MANAGER');
  const [q, setQ] = useState('');
  const [page, setPage] = useState(0);
  const asked = useSettled(q);
  const { data, error } = useLoad(() => api<Page<StaffApplication>>(`/staff/applications?status=${status}&page=${page}&q=${encodeURIComponent(asked)}`), [status, page, asked]);
  return (
    <main className="wrap">
      <div className="row apart"><Title>Applications</Title>{user!.role === 'OFFICER' && <p>Your approval limit is <strong>₹5,00,000</strong></p>}</div>
      <div className="fields" style={{ maxWidth: 640 }}>
        <Field label="Show" name="status">{(p) => <select {...p} value={status} onChange={(e) => { setStatus(e.target.value); setPage(0); }}><option value="IN_REVIEW">With a loan officer</option><option value="WITH_MANAGER">With a manager</option><option value="SCORING">Waiting for a score</option><option value="DECIDED">Decided</option><option value="ALL">All</option></select>}</Field>
        <Field label="Find" name="find" hint="Name, email or application number.">{(p) => <input {...p} type="search" value={q} onChange={(e) => { setQ(e.target.value); setPage(0); }} />}</Field></div>
      {error && <Alert>{error}</Alert>}{!data && !error && <Loading />}
      {data && <p className="muted" role="status" data-testid="queue-count">{data.total === 0 ? 'No applications here.' : `${data.total} ${data.total === 1 ? 'application' : 'applications'}`}</p>}
      {data && data.items.length > 0 && <div className="tablebox"><table data-testid="queue"><thead><tr><th scope="col">Application</th><th scope="col">Customer</th><th scope="col" className="num">Amount</th><th scope="col" className="num">Score</th><th scope="col" className="num">EMI share</th><th scope="col">System check</th><th scope="col">Status</th></tr></thead>
        <tbody>{data.items.map((a) => <tr key={a.id}><th scope="row"><Link to={`/staff/${a.id}`} data-testid={`open-${a.reference}`}>{a.reference}</Link></th><td>{a.customer}</td><td className="num">{rupees(a.amount)}</td><td className="num">{a.score ?? '–'}</td><td className="num">{a.emi_share?.toFixed(1)}%</td><td>{system(a)}</td><td><Chip status={a.status} /></td></tr>)}</tbody></table></div>}
      {data && <Pager page={page} size={data.size} total={data.total} set={setPage} />}
    </main>
  );
}

export function Review() {
  const { id } = useParams();
  const { user } = useApp();
  const { data, error } = useLoad(() => api<StaffApplication>(`/staff/applications/${id}`), [id]);
  const [a, setA] = useState<StaffApplication>();
  const [reason, setReason] = useState('');
  const f = useAction();
  useEffect(() => setA(data), [data]);
  if (!a) return error ? <main className="wrap"><Alert>{error}</Alert><Link to="/staff">Go to applications</Link></main> : <Loading />;
  const decide = (decision: string) => f.run(async () => setA(await api<StaffApplication>(`/staff/applications/${id}/decision`, { method: 'POST', body: { decision, reason } })));
  const officer = user!.role === 'OFFICER';
  return (
    <main className="wrap mid">
      <div className="stack" style={{ gap: 8 }}><Link to="/staff">All applications</Link><Title>{`${a.customer}, ${a.reference}`}</Title><div className="row"><Chip status={a.status} testid="review-status" /><span data-testid="system-check">{system(a)}</span></div></div>
      <div className="split">
        <section className="main stack"><dl className="facts"><dt>Loan amount</dt><dd data-testid="review-amount">{rupees(a.amount)}</dd><dt>EMI</dt><dd>{rupees(a.emi)} for {a.months} months</dd><dt>All EMIs from income</dt><dd>{a.emi_share?.toFixed(1)}%</dd><dt>Credit score</dt><dd data-testid="review-score">{a.score ?? 'Waiting'}</dd><dt>Age</dt><dd>{a.age}</dd><dt>Monthly income</dt><dd>{rupees(a.monthly_income)}</dd><dt>EMIs already paid</dt><dd>{rupees(a.existing_emis)}</dd><dt>Email</dt><dd>{a.email}</dd><dt>Submitted</dt><dd>{when(a.submitted_at!)}</dd></dl>
          <h2>Documents</h2><div className="row">{a.documents.map((d) => <button key={d.id} className="btn" data-testid={`document-${d.kind}`} onClick={() => f.run(() => save(`/applications/${id}/documents/${d.id}`, d.filename))}>{DOCS[d.kind]}</button>)}</div></section>
        <section className="side card" aria-label="Decision">{a.your_turn ? <>
          <Field label="Reason or note" name="reason" error={f.fields.reason ? f.error : undefined} hint={a.score_result === 'MANUAL' ? 'Needed to approve or reject.' : 'Needed when you reject. The customer sees it.'}>{(p) => <textarea {...p} maxLength={500} value={reason} onChange={(e) => { setReason(e.target.value); f.clear('reason'); }} />}</Field>
          {f.error && f.code !== 'REASON_NEEDED' && <Alert testid="decision-error">{f.error}</Alert>}
          <div className="row"><button className="btn main-action" disabled={f.busy} data-testid="approve" onClick={() => decide('APPROVE')}>Approve loan</button><button className="btn red" disabled={f.busy} data-testid="reject" onClick={() => decide('REJECT')}>Reject loan</button>{officer && <button className="btn" disabled={f.busy} data-testid="send-to-manager" onClick={() => decide('SEND_TO_MANAGER')}>Send to manager</button>}</div></>
          : <><h2 data-testid="no-decision">{['APPROVED', 'REJECTED', 'ACCEPTED'].includes(a.status) ? 'Decided' : 'Not waiting for you'}</h2><p>{STATUS[a.status]}{a.decided_at && `, ${when(a.decided_at)}`}</p>{a.reason && <p>Note: {a.reason}</p>}{f.error && <Alert>{f.error}</Alert>}</>}</section>
      </div>
    </main>
  );
}

interface Summary { applications: number; by_status: Record<string, number>; disbursed: number; active_loans: number; collected: number; overdue_emis: number; overdue_amount: number; principal_left: number }
interface Batch { id: string; filename: string; status: string; total: number; loaded: number; rejected: number; created_at: string; errors?: { line: number; message: string }[] }
interface Entry { id: number; at: string; actor: string; action: string; subject: string }

export function Admin() {
  const s = useLoad(() => api<Summary>('/admin/summary'), []);
  const batches = useLoad(() => api<Batch[]>('/admin/imports'), []);
  const [open, setOpen] = useState<Batch>();
  const [q, setQ] = useState('');
  const [page, setPage] = useState(0);
  const asked = useSettled(q);
  const log = useLoad(() => api<Page<Entry>>(`/admin/audit?size=10&page=${page}&q=${encodeURIComponent(asked)}`), [asked, page]);
  const imp = useAction(), run = useAction(), staff = useAction();
  const [done, setDone] = useState('');
  const [added, setAdded] = useState('');
  const loading = batches.data?.some((b) => b.status === 'RUNNING');
  useEffect(() => { if (!loading) return; const t = setInterval(batches.reload, 1000); return () => clearInterval(t); }, [loading, batches.reload]);
  const d = s.data;
  return (
    <main className="wrap">
      <Title>Admin</Title>{s.error && <Alert>{s.error}</Alert>}
      {d && <dl className="stats" data-testid="summary"><div><dt>Applications</dt><dd data-testid="stat-applications">{d.applications}</dd></div><div><dt>Active loans</dt><dd data-testid="stat-active">{d.active_loans}</dd></div><div><dt>Money lent</dt><dd data-testid="stat-disbursed">{rupees(d.disbursed)}</dd></div><div><dt>Principal left</dt><dd>{rupees(d.principal_left)}</dd></div><div><dt>Collected</dt><dd data-testid="stat-collected">{rupees(d.collected)}</dd></div><div><dt>Overdue EMIs</dt><dd data-testid="stat-overdue">{d.overdue_emis}</dd></div><div><dt>Overdue amount</dt><dd>{rupees(d.overdue_amount)}</dd></div></dl>}
      <div className="split">
        <section className="side card"><h2>Nightly run</h2><p>Marks late EMIs, adds late fees, sends reminders and ends old offers. It runs by itself at 00:30.</p>{run.error && <Alert>{run.error}</Alert>}{done && <Alert kind="good" testid="nightly-result">{done}</Alert>}
          <button className="btn" disabled={run.busy} style={{ alignSelf: 'flex-start' }} data-testid="nightly-run" onClick={() => run.run(async () => { const r = await api<Record<string, number>>('/admin/nightly-run', { method: 'POST' }); setDone(`Marked overdue: ${r.overdue}. Late fees: ${r.late_fees}. Reminders: ${r.reminders}. Offers ended: ${r.offers_expired}.`); s.reload(); log.reload(); })}>Run it now</button></section>
        <form className="side card" noValidate onSubmit={(e) => { const body = formData(e), form = e.currentTarget; setAdded(''); staff.run(async () => { await api('/admin/staff', { method: 'POST', body }); form.reset(); setAdded(`${body.email} can sign in now.`); log.reload(); }); }}><h2>Add staff</h2><Field label="Full name" name="full_name" error={staff.fields.full_name}>{(p) => <input {...p} autoComplete="off" />}</Field><Field label="Email" name="email" error={staff.fields.email}>{(p) => <input {...p} type="email" autoComplete="off" />}</Field><Field label="First password" name="password" error={staff.fields.password}>{(p) => <input {...p} type="password" autoComplete="new-password" />}</Field><Field label="Role" name="role" error={staff.fields.role}>{(p) => <select {...p}><option value="OFFICER">Loan officer</option><option value="MANAGER">Manager</option><option value="ADMIN">Admin</option></select>}</Field>{staff.error && !Object.keys(staff.fields).length && <Alert testid="staff-error">{staff.error}</Alert>}{added && <Alert kind="good" testid="staff-ok">{added}</Alert>}<button className="btn" disabled={staff.busy} style={{ alignSelf: 'flex-start' }} data-testid="add-staff">Add staff</button></form>
      </div>
      <section className="stack"><h2>Load customers from a file</h2><p className="muted">CSV with the first line full_name,email,phone,date_of_birth,monthly_income. Up to 10,000 rows.</p>
        <div style={{ maxWidth: 460 }}><label className="sr" htmlFor="csv">CSV file</label><input id="csv" type="file" accept=".csv" disabled={imp.busy} data-testid="import-file" onChange={(e) => { const x = e.target.files?.[0]; e.target.value = ''; if (x) imp.run(async () => { const form = new FormData(); form.append('file', x); await api('/admin/imports', { method: 'POST', body: form }); setOpen(undefined); batches.reload(); }); }} /></div>
        {imp.error && <Alert testid="import-error">{imp.error}</Alert>}
        {batches.data && batches.data.length > 0 && <div className="tablebox"><table data-testid="imports"><thead><tr><th scope="col">File</th><th scope="col">When</th><th scope="col" className="num">Rows</th><th scope="col" className="num">Loaded</th><th scope="col" className="num">Refused</th><th scope="col">Status</th><th scope="col"><span className="sr">Errors</span></th></tr></thead><tbody>{batches.data.map((b) => <tr key={b.id}><th scope="row">{b.filename}</th><td>{when(b.created_at)}</td><td className="num">{b.total}</td><td className="num">{b.loaded}</td><td className="num">{b.rejected}</td><td><Chip status={b.status} /></td><td>{b.rejected > 0 && <button className="link" style={{ minHeight: 0 }} onClick={() => imp.run(async () => setOpen(await api<Batch>(`/admin/imports/${b.id}`)))}>See refused rows</button>}</td></tr>)}</tbody></table></div>}
        {open?.errors && <div className="card" data-testid="import-errors"><h3>Refused rows in {open.filename}</h3><ul style={{ margin: 0 }}>{open.errors.map((e) => <li key={e.line}>Line {e.line}: {e.message}</li>)}</ul>{open.rejected > open.errors.length && <p>Showing the first {open.errors.length} of {open.rejected}.</p>}</div>}</section>
      <section className="stack"><h2>Audit history</h2><div style={{ maxWidth: 420 }}><label className="sr" htmlFor="audit">Search the history</label><input id="audit" type="search" placeholder="Application, person or action" data-testid="audit-search" value={q} onChange={(e) => { setQ(e.target.value); setPage(0); }} /></div>
        {log.error && <Alert>{log.error}</Alert>}{log.data?.total === 0 && <p>Nothing matches.</p>}
        {log.data && log.data.items.length > 0 && <div className="tablebox"><table data-testid="audit"><thead><tr><th scope="col">When</th><th scope="col">Who</th><th scope="col">What</th><th scope="col">About</th></tr></thead><tbody>{log.data.items.map((e) => <tr key={e.id}><th scope="row">{day(e.at)}, {when(e.at).split(', ').pop()}</th><td>{e.actor}</td><td>{(e.action.charAt(0) + e.action.slice(1).toLowerCase()).replaceAll('_', ' ')}</td><td>{e.subject}</td></tr>)}</tbody></table></div>}
        {log.data && <Pager page={page} size={log.data.size} total={log.data.total} set={setPage} />}</section>
    </main>
  );
}
