import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router';
import { api, day, DOCS, newKey, rupees, save, savedSession, when, type Application, type Check, type Kind, type Loan, type Payment } from '../api';
import { Alert, Chip, Field, formData, Loading, Title, useAction, useApp, useLoad, useSettled } from '../ui';

const OPEN = ['DRAFT', 'SCORING', 'IN_REVIEW', 'WITH_MANAGER', 'APPROVED'];

export function My() {
  const apps = useLoad(() => api<Application[]>('/applications'), []);
  const loans = useLoad(() => api<Loan[]>('/loans'), []);
  const open = apps.data?.find((a) => OPEN.includes(a.status));
  return (
    <main className="wrap mid">
      <div className="row apart"><Title>My loans</Title>{apps.data && !open && <Link className="btn main-action" to="/apply" data-testid="new-application">Apply for a loan</Link>}</div>
      {(apps.error || loans.error) && <Alert>{apps.error ?? loans.error}</Alert>}
      {!apps.data && !apps.error && <Loading />}
      {loans.data && loans.data.length > 0 && <section className="stack"><h2>Loans</h2><div className="tablebox"><table data-testid="loans"><thead><tr><th scope="col">Loan</th><th scope="col" className="num">Amount</th><th scope="col" className="num">Principal left</th><th scope="col">Next EMI</th><th scope="col">Status</th></tr></thead>
        <tbody>{loans.data.map((l) => <tr key={l.id}><th scope="row"><Link to={`/loans/${l.id}`} data-testid={`open-loan-${l.reference}`}>{l.reference}</Link></th><td className="num">{rupees(l.principal)}</td><td className="num">{rupees(l.principal_left)}</td><td>{l.next ? `${rupees(l.next.to_pay)} on ${day(l.next.due_on)}` : 'None'}</td><td><Chip status={l.next?.overdue ? 'OVERDUE' : l.status} /></td></tr>)}</tbody></table></div></section>}
      {apps.data && <section className="stack"><h2>Applications</h2>{apps.data.length === 0 ? <p className="muted" data-testid="no-applications">You have not applied for a loan yet.</p> :
        <div className="tablebox"><table data-testid="applications"><thead><tr><th scope="col">Application</th><th scope="col" className="num">Amount</th><th scope="col" className="num">EMI</th><th scope="col">Started</th><th scope="col">Status</th></tr></thead>
          <tbody>{apps.data.map((a) => <tr key={a.id}><th scope="row"><Link to={a.status === 'DRAFT' ? '/apply' : `/applications/${a.id}`} data-testid={`open-${a.reference}`}>{a.reference}</Link></th><td className="num">{rupees(a.amount)}</td><td className="num">{rupees(a.emi)}</td><td>{day(a.created_at)}</td><td><Chip status={a.status} /></td></tr>)}</tbody></table></div>}</section>}
    </main>
  );
}

type Details = Record<'date_of_birth' | 'monthly_income' | 'existing_emis' | 'amount' | 'months', string>;
const body = (d: Details) => ({ date_of_birth: d.date_of_birth || null, ...Object.fromEntries((['monthly_income', 'existing_emis', 'amount', 'months'] as const).map((k) => [k, d[k].trim() === '' ? null : d[k].trim()])) });

export function Apply() {
  const { data, error } = useLoad(() => api<Application[]>('/applications'), []);
  const wish = useLocation().state as { amount?: number; months?: number } | null;
  if (!data) return error ? <main className="wrap"><Alert>{error}</Alert></main> : <Loading />;
  const open = data.find((a) => OPEN.includes(a.status));
  if (open && open.status !== 'DRAFT') return <main className="wrap narrow"><Title>You have an open application</Title><p>You can apply again when it is finished.</p><Link className="btn main-action" to={`/applications/${open.id}`} data-testid="see-open">See {open.reference}</Link></main>;
  return <Form draft={open} wish={wish} />;
}

function Form({ draft, wish }: { draft?: Application; wish: { amount?: number; months?: number } | null }) {
  const go = useNavigate();
  const [a, setA] = useState(draft);
  const [step, setStep] = useState(1);
  const [d, setD] = useState<Details>({
    date_of_birth: a?.date_of_birth ?? '', monthly_income: String(a?.monthly_income ?? ''), existing_emis: String(a?.existing_emis ?? '0'),
    amount: String(a?.amount ?? wish?.amount ?? 200_000), months: String(a?.months ?? wish?.months ?? 24),
  });
  const f = useAction();
  const asked = useSettled(d);
  const check = useLoad(() => api<Check>('/applications/check', { method: 'POST', body: body(asked) }).catch(() => null), [asked]).data;
  const share = check?.emi_share ?? null;
  const set = (k: keyof Details) => (e: { target: { value: string } }) => { setD({ ...d, [k]: e.target.value }); f.clear(k); };

  const next = () => f.run(async () => {
    setA(await api<Application>(a ? `/applications/${a.id}` : '/applications', { method: a ? 'PUT' : 'POST', body: body(d) }));
    setStep(2);
  });
  const upload = (kind: Kind, file: File) => f.run(async () => {
    const form = new FormData();
    form.append('kind', kind);
    form.append('file', file);
    setA(await api<Application>(`/applications/${a!.id}/documents`, { method: 'POST', body: form }));
  });
  const input = (label: string, k: keyof Details, hint: string, type = 'text') => (
    <Field label={label} name={k} error={f.fields[k]} hint={hint}>{(p) => <input {...p} type={type} inputMode={type === 'text' ? 'numeric' : undefined} value={d[k]} onChange={set(k)} />}</Field>);
  return (
    <main className="wrap mid">
      <div className="split">
        <section className="main stack" style={{ gap: 22 }}>
          <div><p className="muted" data-testid="step">Step {step} of 3{a && `, ${a.reference}`}</p><Title>{['About you and the loan', 'Add your documents', 'Check and submit'][step - 1]}</Title></div>
          {step === 1 && <form className="stack" noValidate onSubmit={(e) => { e.preventDefault(); next(); }}>
            <div className="fields">{input('Date of birth', 'date_of_birth', 'You must be 21 to 60.', 'date')}{input('Monthly income (₹)', 'monthly_income', '25,000 or more.')}{input('EMIs you already pay (₹)', 'existing_emis', 'To other lenders. 0 if none.')}{input('Loan amount (₹)', 'amount', '50,000 to 10,00,000.')}{input('Months to repay', 'months', '6 to 60.')}</div>
            {f.error && f.code !== 'VALIDATION_FAILED' && <Alert testid="apply-error">{f.error}</Alert>}
            <button className="btn main-action" disabled={f.busy} style={{ alignSelf: 'flex-start' }} data-testid="to-documents">Save and continue</button></form>}
          {step === 2 && a && <>
            <p className="muted">PDF, JPG or PNG, up to 5 MB each. Use sample files only, never real documents.</p>
            {(Object.keys(DOCS) as Kind[]).map((k) => {
              const doc = a.documents.find((x) => x.kind === k);
              return <div key={k} className="card" style={{ gap: 8 }}><div className="row apart"><label htmlFor={`file-${k}`}><b>{DOCS[k]}</b></label>{doc && <button className="link" disabled={f.busy} data-testid={`remove-${k}`} onClick={() => f.run(async () => setA(await api<Application>(`/applications/${a.id}/documents/${doc.id}`, { method: 'DELETE' })))}>Remove</button>}</div>
                {doc ? <span data-testid={`added-${k}`}>{doc.filename}, {Math.max(1, Math.round(doc.size / 1024))} KB</span>
                  : <input id={`file-${k}`} type="file" accept=".pdf,.jpg,.jpeg,.png" disabled={f.busy} data-testid={`file-${k}`} onChange={(e) => { const x = e.target.files?.[0]; if (x) upload(k, x); e.target.value = ''; }} />}</div>;
            })}
            {f.error && <Alert testid="document-error">{f.error}</Alert>}
            <div className="row"><button className="btn main-action" disabled={a.missing_documents.length > 0 || f.busy} data-testid="to-review" onClick={() => setStep(3)}>Review application</button><button className="btn" onClick={() => setStep(1)}>Back</button></div></>}
          {step === 3 && a && <>
            <dl className="card facts" style={{ display: 'grid', gap: 0 }}><dt>Loan amount</dt><dd data-testid="review-amount">{rupees(a.amount)}</dd><dt>Repay over</dt><dd>{a.months} months</dd><dt>Interest rate</dt><dd>12% a year</dd><dt>EMI</dt><dd data-testid="review-emi">{rupees(a.emi)}</dd><dt>Monthly income</dt><dd>{rupees(a.monthly_income)}</dd><dt>Documents</dt><dd>{a.documents.length} added</dd></dl>
            <p className="muted">A loan officer reviews every application. You can follow each step online.</p>
            {f.error && <Alert testid="submit-error">{f.error}</Alert>}
            <div className="row"><button className="btn main-action" disabled={f.busy} data-testid="submit-application" onClick={() => f.run(async () => { await api(`/applications/${a.id}/submit`, { method: 'POST' }); go(`/applications/${a.id}`, { replace: true }); })}>Submit application</button><button className="btn" onClick={() => setStep(2)}>Back</button></div></>}
        </section>
        <aside className="side panel" aria-label="Eligibility">
          <div><span className="muted">New EMI</span><div className="big less" data-testid="new-emi">{check ? rupees(check.emi) : '–'}</div></div>
          <div className="stack" style={{ gap: 8 }}><div className="row apart"><span>All EMIs from income</span><b data-testid="emi-share">{share === null ? 'Not known' : `${share.toFixed(1)}%`}</b></div>
            <div className="bar"><i className={share !== null && share > 40 ? 'over' : ''} style={{ width: `${Math.min(100, share ?? 0)}%` }} /><b /></div><small className="muted">The white mark is the 40% limit. A loan you already have with us is added when you submit.</small></div>
          <dl className="facts">{check?.checks.map((c) => [<dt key={c.rule}>{c.label}</dt>, <dd key={c.rule + 'r'} className={c.passed ? '' : 'bad'} data-testid={`rule-${c.rule}`}>{c.passed ? 'Pass' : 'Not met'}</dd>])}</dl>
          {!check && <p className="muted">Fill in the form to see how you do.</p>}
        </aside>
      </div>
    </main>
  );
}

const HEAD: Record<string, [string, string]> = {
  SCORING: ['We are checking your credit score', 'This usually takes a few seconds. You do not need to do anything.'],
  IN_REVIEW: ['A loan officer is reviewing it', 'You do not need to do anything. We will email you when there is a decision.'],
  WITH_MANAGER: ['A manager is reviewing it', 'Loans above ₹5,00,000 need a second check. We will email you when there is a decision.'],
  REJECTED: ['We could not approve your loan', ''], WITHDRAWN: ['You withdrew this application', 'You can apply again whenever you like.'],
  OFFER_EXPIRED: ['This offer has expired', 'You can apply again whenever you like.'], ACCEPTED: ['Your loan has started', 'The money is on its way to your bank account.'],
};

export function ApplicationPage() {
  const { id } = useParams();
  const go = useNavigate();
  const { data: a, error, reload } = useLoad(() => api<Application>(`/applications/${id}`), [id]);
  const [asking, setAsking] = useState(false);
  const f = useAction();
  useEffect(() => {
    let socket: WebSocket | undefined, retry: ReturnType<typeof setTimeout>, closed = false;
    const open = () => {
      socket = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/applications/${id}`);
      socket.onopen = () => socket?.send(savedSession()?.token ?? '');
      // READY too: something may have changed while the connection was opening.
      socket.onmessage = reload;
      socket.onclose = (e) => { if (!closed && e.code !== 4401) retry = setTimeout(open, 3000); };
    };
    open();
    return () => { closed = true; clearTimeout(retry); socket?.close(); };
  }, [id, reload]);
  if (!a) return error ? <main className="wrap"><Alert testid="application-error">{error}</Alert><Link to="/my">Go to my loans</Link></main> : <Loading />;
  const approved = a.status === 'APPROVED';
  const [head, text] = approved ? ['Your loan is approved', `Accept the offer by ${when(a.offer_until!)}. We then send ${rupees(a.amount)} to your bank account.`]
    : a.status === 'DRAFT' ? ['Your draft is not finished', 'Finish it to send it to us.'] : HEAD[a.status];
  const at = { SCORING: 1, IN_REVIEW: 2, WITH_MANAGER: 2, APPROVED: 3, ACCEPTED: 4 }[a.status as string];
  const steps = [['Application received', a.submitted_at ? when(a.submitted_at) : ''], ['Credit score', 'From the credit bureau'], ['Decision', a.decided_at ? when(a.decided_at) : a.status === 'WITH_MANAGER' ? 'With a manager now' : 'By a loan officer'], ['Loan started', 'After you accept the offer']];
  return (
    <main className="wrap mid">
      <section className={approved || a.status === 'ACCEPTED' ? 'panel' : 'panel lilac'} role="status">
        <span data-testid="application-reference">Application {a.reference}</span><Title>{head}</Title><p style={{ fontSize: '1.12rem', maxWidth: '52ch' }}>{a.status === 'REJECTED' ? <>Reason: <span data-testid="reject-reason">{a.reason}</span></> : text}</p>
        <div className="row"><Chip status={a.status} testid="application-status" />
          {approved && <button className="btn lilac" disabled={f.busy} data-testid="accept-offer" onClick={() => f.run(async () => { const r = await api<Application>(`/applications/${id}/accept`, { method: 'POST' }); go(`/loans/${r.loan_id}`); })}>Accept loan offer</button>}
          {a.status === 'DRAFT' && <Link className="btn main-action" to="/apply">Finish application</Link>}
          {a.loan_id && <Link className="btn lilac" to={`/loans/${a.loan_id}`} data-testid="see-loan">See repayments</Link>}</div>
      </section>
      {f.error && <Alert testid="application-error">{f.error}</Alert>}
      <div className="split">
        {at !== undefined && <section className="main stack"><h2>Progress</h2><ol className="steps">{steps.map(([name, note], i) => <li key={name} className={i < at ? 'done' : i === at ? 'now' : ''}><div className="dot" aria-hidden="true" /><div><strong>{name}</strong><span className="muted">{note}</span></div></li>)}</ol></section>}
        <section className="side stack"><h2>Your request</h2><dl className="facts"><dt>Loan amount</dt><dd>{rupees(a.amount)}</dd><dt>EMI</dt><dd>{rupees(a.emi)} for {a.months} months</dd><dt>Interest rate</dt><dd>12% a year</dd><dt>Documents</dt><dd>{a.documents.length} added</dd></dl>
          {OPEN.includes(a.status) && (asking ? <div className="card"><p>Withdraw this application? This cannot be undone.</p><div className="row"><button className="btn red" disabled={f.busy} data-testid="confirm-withdraw" onClick={() => f.run(async () => { await api(`/applications/${id}/withdraw`, { method: 'POST' }); setAsking(false); reload(); })}>Withdraw</button><button className="btn" onClick={() => setAsking(false)}>Keep it</button></div></div>
            : <button className="link" style={{ alignSelf: 'flex-start' }} data-testid="withdraw" onClick={() => setAsking(true)}>Withdraw application</button>)}</section>
      </div>
    </main>
  );
}

export function LoanPage() {
  const { id } = useParams();
  const { config } = useApp();
  const { data: l, error, reload } = useLoad(() => api<Loan>(`/loans/${id}`), [id]);
  const [simulate, setSimulate] = useState('SUCCESS');
  const [quote, setQuote] = useState<{ principal: number; interest: number; interest_days: number; charge: number; total: number }>();
  const [ok, setOk] = useState('');
  const f = useAction();
  // One key for each attempt: a repeat of the same attempt can never charge twice.
  const key = useRef(newKey());
  if (!l) return error ? <main className="wrap"><Alert testid="loan-error">{error}</Alert><Link to="/my">Go to my loans</Link></main> : <Loading />;
  const pay = (what: 'payments' | 'closure') => { setOk(''); return f.run(async () => {
    const p = await api<Payment>(`/loans/${id}/${what}`, { method: 'POST', headers: { 'Idempotency-Key': key.current }, body: config.test_mode ? { simulate } : {} });
    key.current = newKey();
    if (p.status === 'FAILED') throw new Error('Payment declined. You were not charged. Try again.');
    setQuote(undefined);
    setOk(what === 'closure' ? `We received ${rupees(p.amount)}. Your loan is closed.` : `We received ${rupees(p.amount)} for EMI ${p.instalment_number}.`);
    reload();
  }); };
  const n = l.next;
  return (
    <main className="wrap mid">
      <Title>{`Loan ${l.reference}`}</Title>
      <div className="split" style={{ gap: 16, alignItems: 'stretch' }}>
        <section className="main panel" style={{ justifyContent: 'space-between' }}><div><span className="muted">Principal left</span><div className="big" data-testid="principal-left">{rupees(l.principal_left)}</div></div>
          <div className="stack" style={{ gap: 8 }}><div className="ticks" aria-hidden="true" style={{ gridTemplateColumns: `repeat(${Math.min(l.months, 30)}, minmax(0, 1fr))` }}>{l.instalments.map((i) => <i key={i.number} className={i.status === 'PAID' ? 'on' : ''} />)}</div><span data-testid="paid-count">{l.paid_count} of {l.months} EMIs paid</span></div></section>
        <section className="side panel lilac" style={{ justifyContent: 'space-between' }}>{n ? <>
          <div><h2 style={{ fontSize: '1.15rem' }}>{n.overdue ? 'Overdue since' : 'Next EMI,'} <span data-testid="next-due">{day(n.due_on)}</span></h2><div className="big less" data-testid="to-pay">{rupees(n.to_pay)}</div>
            <p>{n.late_fee > 0 ? <>Includes a <span data-testid="late-fee">{rupees(n.late_fee)}</span> late fee.</> : 'A ₹500 late fee applies from the 4th day after the due date.'}</p></div>
          {config.test_mode && <Field label="Test payment result" name="simulate">{(p) => <select {...p} value={simulate} onChange={(e) => setSimulate(e.target.value)}><option value="SUCCESS">Success</option><option value="DECLINED">Declined</option></select>}</Field>}
          <button className="btn dark" disabled={f.busy} data-testid="pay-emi" onClick={() => pay('payments')}>Pay {rupees(n.to_pay)}</button></>
          : <div><Chip status={l.status} testid="loan-status" /><h2 style={{ marginTop: 12 }}>Nothing left to pay</h2>{l.closed_on && <p>Closed on {day(l.closed_on)}</p>}</div>}</section>
      </div>
      {f.error && <Alert testid="loan-error">{f.error}</Alert>}{ok && <Alert kind="good" testid="loan-ok">{ok}</Alert>}
      {quote && <section className="card" aria-label="Close loan early" style={{ maxWidth: 560 }}><h2>Close this loan today?</h2><dl className="facts"><dt>Principal left</dt><dd>{rupees(quote.principal)}</dd><dt>Interest for {quote.interest_days} days</dt><dd>{rupees(quote.interest)}</dd><dt>2% closing charge</dt><dd>{rupees(quote.charge)}</dd><dt>To pay</dt><dd data-testid="closure-total">{rupees(quote.total)}</dd></dl>
        <div className="row"><button className="btn main-action" disabled={f.busy} data-testid="confirm-closure" onClick={() => pay('closure')}>Pay {rupees(quote.total)}</button><button className="btn" onClick={() => setQuote(undefined)}>Keep the loan</button></div></section>}
      <section className="stack"><div className="row apart"><h2>Repayment schedule</h2><div className="row">{n && !quote && <button className="btn" disabled={f.busy} data-testid="close-early" onClick={() => f.run(async () => setQuote(await api(`/loans/${id}/closure`)))}>Close loan early</button>}<button className="btn" disabled={f.busy} data-testid="statement" onClick={() => f.run(() => save(`/loans/${id}/statement`, `statement-${l.reference}.pdf`))}>Download statement</button></div></div>
        <div className="tablebox"><table data-testid="schedule"><thead><tr><th scope="col">No.</th><th scope="col">Due date</th><th scope="col" className="num">EMI</th><th scope="col" className="num">Interest</th><th scope="col" className="num">Principal</th><th scope="col" className="num">Balance after</th><th scope="col" className="num">Late fee</th><th scope="col">Status</th></tr></thead>
          <tbody>{l.instalments.map((i) => <tr key={i.number} className={i.number === n?.number ? 'next' : ''}><th scope="row">{i.number}</th><td style={{ whiteSpace: 'nowrap' }}>{day(i.due_on)}</td><td className="num">{rupees(i.emi)}</td><td className="num">{rupees(i.interest)}</td><td className="num">{rupees(i.principal)}</td><td className="num">{rupees(i.balance)}</td><td className="num">{rupees(i.late_fee)}</td><td><Chip status={i.status} /></td></tr>)}</tbody></table></div></section>
      {l.payments.length > 0 && <section className="stack"><h2>Payments</h2><div className="tablebox"><table data-testid="payments"><thead><tr><th scope="col">When</th><th scope="col">For</th><th scope="col" className="num">Amount</th><th scope="col">Result</th></tr></thead><tbody>{[...l.payments].reverse().map((p) => <tr key={p.id}><th scope="row">{when(p.created_at)}</th><td>{p.kind === 'EMI' ? `EMI ${p.instalment_number}` : 'Early closure'}</td><td className="num">{rupees(p.amount)}</td><td>{p.status === 'SUCCESS' ? 'Paid' : 'Declined'}</td></tr>)}</tbody></table></div></section>}
    </main>
  );
}

const SUGGESTED = ['What if I pay my EMI late?', 'When is my next EMI?', 'Which documents do I need?', 'Can I close my loan early?'];

export function HelpPage() {
  const [chat, setChat] = useState<{ q: string; a: string; source: string | null }[]>([]);
  const f = useAction();
  const ask = (question: string) => f.run(async () => { const r = await api<{ answer: string; source: string | null }>('/help', { method: 'POST', body: { question } }); setChat((c) => [...c, { q: question, a: r.answer, source: r.source }]); });
  return (
    <main className="wrap" style={{ maxWidth: 760 }}>
      <div><Title>Loan help</Title><p className="muted">Automatic answers from our loan rules and your own loan.</p></div>
      <div className="chat" aria-live="polite" data-testid="chat"><p>Hello. Ask me about your loan or our loan rules.</p>{chat.map((c, i) => [<p key={i} className="me">{c.q}</p>, <p key={i + 'a'}><span data-testid="answer">{c.a}</span>{c.source && <small>Source: {c.source}</small>}</p>])}</div>
      <div className="row">{SUGGESTED.map((q) => <button key={q} className="btn" disabled={f.busy} onClick={() => ask(q)}>{q}</button>)}</div>
      <form className="row" noValidate onSubmit={(e) => { const { question } = formData(e); e.currentTarget.reset(); if (question.trim()) ask(question); }}><label className="sr" htmlFor="question">Your question</label><input id="question" name="question" data-testid="question" maxLength={300} placeholder="Your question" style={{ flex: '1 1 260px', width: 'auto' }} /><button className="btn main-action" disabled={f.busy} data-testid="ask">Ask</button></form>
      {f.error && <Alert>{f.error}</Alert>}
    </main>
  );
}
