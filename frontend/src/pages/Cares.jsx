import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Button, Check, ErrorBox, Field, Segmented, Skeleton } from '../components/ui';
import { api } from '../lib/api';
import { dateOnly, num, timeAgo, ugx } from '../lib/format';
import { useFetch, useForm, useTitle } from '../lib/hooks';
import { useAuth, useToast } from '../lib/store';
import { shareCard } from '../lib/shareCard';

const SITE = 'https://www.printhubug.com/cares';

function Bar({ value, goal }) {
  const pct = goal > 0 ? Math.min(100, Math.round((value / goal) * 100)) : 0;
  return <div className="care-bar" role="progressbar" aria-valuenow={pct} aria-valuemin="0" aria-valuemax="100"><span style={{ width: `${pct}%` }} /></div>;
}

function GiveForm({ merchants, schools, school, onDone }) {
  const toast = useToast();
  const { user } = useAuth();
  const f = useForm({ payment_method: 'mtn', amount: '', school_id: school?.id || '', name: '', anonymous: false, customer_phone: '', transaction_id: '', transaction_message: '' });
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState('');
  const method = f.values.payment_method;
  const m = merchants.find((x) => x.method === method);
  const go = async (e) => {
    e.preventDefault(); f.setErrors({}); setBusy(true);
    try {
      const r = await api.post('/care/donate/', { ...f.values, amount: Number(f.values.amount), school_id: f.values.school_id || undefined });
      setDone(r.detail); toast.success(r.detail); onDone?.();
    } catch (err) { f.setErrors(err.errors || {}); toast.error(err.message); } finally { setBusy(false); }
  };
  if (done) return (
    <div className="stack">
      <div className="alert ok" role="status">{done}</div>
      <div><Button variant="ghost" onClick={() => shareCard({ kicker: 'I gave to PrintHub Cares', headline: `I helped children in Kabale learn`, body: 'Join me. Every gift is listed with its receipt.' }, { text: 'I just gave to PrintHub Cares. Join me and help children in Kabale learn.', url: SITE })}>Share my good news</Button></div>
    </div>
  );
  return (
    <form className="stack" onSubmit={go}>
      <div className="row" style={{ flexWrap: 'wrap' }}>
        {[1000, 2000, 5000, 10000].map((a) => <Button key={a} type="button" size="sm" variant={Number(f.values.amount) === a ? 'primary' : 'ghost'} onClick={() => f.set('amount', a)}>{ugx(a)}</Button>)}
      </div>
      <Field label="Amount (UGX)" error={f.errors.amount}><input type="number" min="500" required {...f.bind('amount')} /></Field>
      <Field label="Give to">
        <select {...f.bind('school_id')}><option value="">Wherever it is needed most</option>{schools.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
      </Field>
      <Segmented label="Pay with" value={method} onChange={(v) => f.set('payment_method', v)}
        options={[{ value: 'mtn', label: 'MTN' }, { value: 'airtel', label: 'Airtel' }, ...(user ? [{ value: 'wallet', label: 'My wallet' }] : [])]} />
      {method !== 'wallet' && (
        <>
          {m ? <p className="muted" style={{ margin: 0 }}>Send the amount to <strong>{m.phone}</strong> ({m.name}){m.fund ? ', the fund\'s own account' : ''}. Then fill in the details below so we can confirm your gift.</p>
            : <p className="muted">This network is not set up yet. Try the other one.</p>}
          <Field label="Your phone number" error={f.errors.customer_phone}><input type="tel" required {...f.bind('customer_phone')} /></Field>
          <Field label="Transaction ID" error={f.errors.transaction_id}><input required {...f.bind('transaction_id')} /></Field>
          <Field label="Confirmation SMS (optional)"><textarea rows={2} {...f.bind('transaction_message')} /></Field>
        </>
      )}
      <Field label="Your name (shown on the supporters list)"><input maxLength={80} {...f.bind('name')} /></Field>
      <Check checked={f.values.anonymous} onChange={(v) => f.set('anonymous', v)}>Show my gift as Anonymous</Check>
      <Button variant="primary" type="submit" loading={busy}>Give to the children</Button>
    </form>
  );
}

function VolunteerForm() {
  const toast = useToast();
  const f = useForm({ name: '', phone: '', email: '', message: '' });
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const go = async (e) => {
    e.preventDefault(); f.setErrors({}); setBusy(true);
    try { const r = await api.post('/care/volunteer/', f.values); toast.success(r.detail); setDone(true); }
    catch (err) { f.setErrors(err.errors || {}); toast.error(err.message); } finally { setBusy(false); }
  };
  if (done) return <div className="alert ok" role="status">Thank you. We will contact you soon.</div>;
  return (
    <form className="stack" onSubmit={go}>
      <Field label="Your name" error={f.errors.name}><input required {...f.bind('name')} /></Field>
      <Field label="Phone number" error={f.errors.phone}><input type="tel" required {...f.bind('phone')} /></Field>
      <Field label="Email (optional)"><input type="email" {...f.bind('email')} /></Field>
      <Field label="How would you like to help?" hint="For example mentoring, reading clubs, computer lessons, or driving."><textarea rows={3} maxLength={300} {...f.bind('message')} /></Field>
      <Button variant="primary" type="submit" loading={busy}>Offer my time</Button>
    </form>
  );
}

export default function Cares() {
  const { data, error, loading, reload } = useFetch('/care/');
  useTitle(data?.settings?.title || 'PrintHub Cares');
  const [give, setGive] = useState(null);      // null | {school?}
  if (error) return <div className="wrap page"><ErrorBox error={error} retry={reload} /></div>;
  if (loading || !data) return <div className="wrap page"><Skeleton n={4} h="6rem" /></div>;
  const { settings: st, totals, schools, recent, spending, merchants, updates = [] } = data;
  const share = () => shareCard({ kicker: st.title, headline: `${ugx(totals.raised)} raised for children in Kabale`, body: `${num(st.learners_reached)} learners reached. Every shilling is listed with its receipt.` }, { text: `Help children in Kabale learn. ${st.title} has raised ${ugx(totals.raised)} so far.`, url: SITE });
  const open = (school) => { setGive({ school }); setTimeout(() => document.getElementById('give')?.scrollIntoView({ behavior: 'smooth' }), 50); };
  return (
    <div className="wrap page stack-lg">
      <section className="care-hero">
        <h1>{st.title}</h1>
        <p className="lead">{st.tagline}</p>
        <div className="row"><Button variant="primary" onClick={() => open(null)}>Give to the children</Button><a className="btn ghost" href="#volunteer">Volunteer with us</a><Button variant="ghost" onClick={share}>Share this</Button></div>
      </section>

      <section className="grid cols-4">
        <div className="stat"><div className="v">{ugx(totals.raised)}</div><div className="l">Raised so far</div></div>
        <div className="stat"><div className="v">{ugx(totals.spent)}</div><div className="l">Spent on children</div></div>
        <div className="stat"><div className="v">{num(st.learners_reached)}</div><div className="l">Learners reached</div></div>
        <div className="stat"><div className="v">{num(st.schools_reached)}</div><div className="l">Schools reached</div></div>
      </section>
      <p className="muted small" style={{ marginTop: '-1rem' }}>{ugx(totals.available)} is waiting to be spent. Every shilling we spend is listed below with its receipt.</p>

      {st.story && <section className="panel"><h2>Our story</h2><p style={{ whiteSpace: 'pre-line' }}>{st.story}</p></section>}

      <section className="stack">
        <h2>Schools you can support</h2>
        {schools.length === 0 ? <p className="muted">Schools will be listed here soon.</p> : (
          <div className="grid cols-3">
            {schools.map((s) => (
              <article key={s.id} className="panel stack">
                <div><strong>{s.name}</strong><div className="muted small">{[s.place, s.pupils ? `${num(s.pupils)} pupils` : ''].filter(Boolean).join(', ')}</div></div>
                {s.needs && <p style={{ margin: 0 }}>{s.needs}</p>}
                {s.goal > 0 && <><Bar value={s.raised} goal={s.goal} /><div className="muted small">{ugx(s.raised)} of {ugx(s.goal)}</div></>}
                <div><Button size="sm" variant="primary" onClick={() => open(s)}>Sponsor this school</Button></div>
              </article>
            ))}
          </div>
        )}
      </section>

      {updates.length > 0 && (
        <section className="stack">
          <h2>What we have been doing</h2>
          <ol className="care-timeline">{updates.map((u) => (
            <li key={u.id}>
              <div className="muted small">{dateOnly(u.happened_on)}{u.school ? `, ${u.school}` : ''}</div>
              <strong>{u.title}</strong>
              {u.body && <p style={{ margin: '.2rem 0 0', whiteSpace: 'pre-line' }}>{u.body}</p>}
              {u.has_photo && <img className="care-photo" loading="lazy" alt={u.title} src={`/api/v1/care/photo/update/${u.id}/`} />}
            </li>))}</ol>
        </section>
      )}

      {give && (
        <section id="give" className="panel stack" style={{ maxWidth: '34rem' }}>
          <h2>{give.school ? `Sponsor ${give.school.name}` : 'Give to the children'}</h2>
          <GiveForm key={give.school?.id || 'any'} merchants={merchants} schools={schools} school={give.school} onDone={reload} />
        </section>
      )}

      <div className="grid cols-2">
        <section className="panel stack">
          <h2>Latest supporters</h2>
          {recent.length === 0 ? <p className="muted">Be the first to give.</p> : (
            <ul className="care-list">{recent.map((r, i) => <li key={i}><span><strong>{r.who}</strong>{r.school ? ` for ${r.school}` : ''}</span><span>{ugx(r.amount)} <span className="muted small">{timeAgo(r.created_at)}</span></span></li>)}</ul>
          )}
          <p className="muted small" style={{ margin: 0 }}>Printing with PrintHub? Round up your order at checkout to give a little extra.</p>
        </section>
        <section className="panel stack">
          <h2>Where the money went</h2>
          {spending.length === 0 ? <p className="muted">Nothing spent yet. Spending appears here with its receipt.</p> : (
            <ul className="care-list">{spending.map((x) => <li key={x.id}><span><strong>{x.description}</strong><span className="muted small"> {dateOnly(x.spent_on)}{x.school ? `, ${x.school}` : ''}{x.receipt ? `, receipt ${x.receipt}` : ''}</span>{x.has_photo && <> <a className="small" href={`/api/v1/care/photo/receipt/${x.id}/`} target="_blank" rel="noopener">See receipt</a></>}</span><span>{ugx(x.amount)}</span></li>)}</ul>
          )}
        </section>
      </div>

      <section id="volunteer" className="panel stack" style={{ maxWidth: '34rem' }}>
        <h2>Volunteer with us</h2>
        <p className="muted" style={{ margin: 0 }}>Students, teachers and anyone who cares. We visit in groups, never alone, and we always ask the school first.</p>
        <VolunteerForm />
      </section>
      <p className="muted small">Children's photos are only shared with the permission of the school and parents. {st.contact_phone ? `Questions? Call ${st.contact_phone}.` : ''} <Link to="/">Back to printing</Link></p>
    </div>
  );
}
