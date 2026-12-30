import { useState } from 'react';
import { api, day, when } from '../api';
import { Alert, Field, formData, Title, useAction, useApp } from '../ui';

interface State { now: string; clock_ahead_minutes: number; bureau: { mode: string; score: number | null }; bugs: { id: string; level: string; on: boolean }[] }

export function TestTools() {
  const { config } = useApp();
  const [key, setKey] = useState('');
  const [state, setState] = useState<State>();
  const [done, setDone] = useState('');
  const f = useAction();
  if (!config.test_mode) return <main className="wrap narrow"><Title>Test tools</Title><p>These tools exist only in a test copy of the app.</p></main>;
  const call = (path: string, method: string, body: unknown, ok: string) => { setDone(''); return f.run(async () => { setState(await api<State>('/test' + path, { method, body, headers: { 'X-Test-Key': key } })); setDone(ok); }); };
  const on = state?.bugs.filter((b) => b.on).map((b) => b.id) ?? [];
  const bugs = (ids: string[], ok: string) => call('/bugs', 'PUT', { ids }, ok);
  return (
    <main className="wrap mid">
      <div className="stack"><Title>Test tools</Title><p style={{ maxWidth: '62ch' }}>Change how this test copy behaves. The bug list shows only numbers, so you can hunt without spoilers.</p></div>
      <form className="row" style={{ alignItems: 'flex-end' }} onSubmit={(e) => { e.preventDefault(); call('/state', 'GET', undefined, ''); }}><Field label="Test key" name="test_key" hint="TEST_KEY in your .env file.">{(p) => <input {...p} type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} />}</Field><button className="btn main-action" disabled={f.busy} style={{ marginBottom: 30 }} data-testid="open-tools">Open tools</button></form>
      {f.error && <Alert testid="tools-error">{f.error}</Alert>}{done && <Alert kind="good" testid="tools-ok">{done}</Alert>}
      {state && <>
        <div className="split">
          <section className="side card"><h2>Sample data</h2><p>Deletes everything, loads the sample data again, sets the clock right and turns every bug off.</p><button className="btn red" disabled={f.busy} data-testid="reset-data" onClick={() => call('/reset', 'POST', undefined, 'Sample data loaded.')}>Reset everything</button></section>
          <form className="side card" onSubmit={(e) => { const { days } = formData(e); call('/clock', 'POST', { minutes: Number(days) * 1440 }, 'Clock moved.'); }}><h2>Clock</h2><p>The app thinks it is <strong data-testid="app-clock">{day(state.now)}, {when(state.now).split(', ').pop()}</strong>.</p><Field label="Days forward" name="days" hint="1 to 365.">{(p) => <input {...p} type="number" min={1} max={365} defaultValue={1} />}</Field><button className="btn" disabled={f.busy} data-testid="move-clock">Move forward</button></form>
          <form className="side card" onSubmit={(e) => { const { mode, score } = formData(e); call('/bureau', 'PUT', { mode, score: score ? Number(score) : null }, 'Credit bureau changed.'); }}><h2>Credit bureau</h2><Field label="It is" name="mode">{(p) => <select {...p} defaultValue={state.bureau.mode}><option value="NORMAL">Working</option><option value="SLOW">Too slow</option><option value="DOWN">Down</option></select>}</Field><Field label="Score for everyone" name="score" hint="300 to 900. Empty for the usual scores.">{(p) => <input {...p} type="number" min={300} max={900} defaultValue={state.bureau.score ?? ''} />}</Field><button className="btn" disabled={f.busy} data-testid="set-bureau">Change</button></form>
        </div>
        <section className="card"><div className="row apart"><h2>Practice bugs</h2><span data-testid="bugs-on">{on.length} on</span></div>
          {['EASY', 'MEDIUM', 'HARD'].map((level) => { const list = state.bugs.filter((b) => b.level === level); return <fieldset key={level}><legend>{level.charAt(0) + level.slice(1).toLowerCase()}</legend><div className="row" style={{ gap: '4px 22px' }}>{list.map((b) => <label key={b.id} className="check"><input type="checkbox" checked={b.on} disabled={f.busy} data-testid={`bug-${b.id}`} onChange={() => bugs(b.on ? on.filter((i) => i !== b.id) : [...on, b.id], `${b.id} is ${b.on ? 'off' : 'on'}.`)} />{b.id}</label>)}<button className="link" disabled={f.busy} data-testid={`bugs-${level}`} onClick={() => bugs([...new Set([...on, ...list.map((b) => b.id)])], 'All of them are on.')}>Turn all on</button></div></fieldset>; })}
          <button className="btn" disabled={f.busy || !on.length} style={{ alignSelf: 'flex-start' }} data-testid="bugs-off" onClick={() => bugs([], 'Every bug is off.')}>Turn every bug off</button></section></>}
    </main>
  );
}
