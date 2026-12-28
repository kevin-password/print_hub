import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Button, Check, ErrorBox, Field, Loading, PageHead, Segmented } from '../components/ui';
import { api } from '../lib/api';
import { ugx } from '../lib/format';
import { useFetch, useTitle } from '../lib/hooks';
import { useToast } from '../lib/store';
import { useT } from '../lib/i18n';
import { TopUpForm } from './Wallet';

// Sends a payment prompt to the customer's MTN phone and waits for the answer. Hidden until the server has MTN keys.
function MomoPrompt({ id, total, defaultPhone, onPaid }) {
  const cfg = useFetch('/momo/config/');
  const toast = useToast();
  const [phone, setPhone] = useState(defaultPhone || '');
  const [state, setState] = useState('idle');
  const [note, setNote] = useState('');
  const timer = useRef(null);
  useEffect(() => { if (defaultPhone && !phone) setPhone(defaultPhone); }, [defaultPhone]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => clearTimeout(timer.current), []);
  if (!cfg.data?.enabled) return null;
  const poll = (ref, left) => {
    timer.current = setTimeout(async () => {
      try {
        const r = await api.get(`/momo/${ref}/`);
        if (r.status === 'successful') { toast.success(r.detail); onPaid(); return; }
        if (r.status === 'failed') { setState('failed'); setNote(r.detail); return; }
      } catch { /* keep waiting */ }
      if (left > 0) poll(ref, left - 1); else { setState('failed'); setNote('We did not get your approval in time. If you approved, your order will update shortly.'); }
    }, 4000);
  };
  const send = async () => {
    setState('waiting'); setNote('');
    try { const r = await api.post(`/orders/${id}/pay-momo/`, { phone }); setNote(r.detail); poll(r.ref, 45); }
    catch (err) { setState('failed'); setNote(err.message); }
  };
  return (
    <section className="panel stack" style={{ marginBottom: '1rem' }}>
      <div><strong>Pay with an MTN prompt</strong> <span className="muted small">No copying. Your phone asks you to approve {ugx(total)}.</span></div>
      {cfg.data.sandbox && <div className="alert info">Test mode: no real money moves.</div>}
      <Field label="Your MTN number"><input value={phone} onChange={(e) => setPhone(e.target.value)} inputMode="tel" placeholder="0771234567" disabled={state === 'waiting'} /></Field>
      <div><Button variant="primary" loading={state === 'waiting'} disabled={!phone.trim()} onClick={send}>{state === 'waiting' ? 'Waiting for your approval' : 'Send prompt to my phone'}</Button></div>
      {note && <div className={`alert ${state === 'failed' ? 'error' : 'info'}`} role="status">{note}</div>}
    </section>
  );
}

export default function Pay() {
  const { id } = useParams();
  useTitle(`Pay for order ${id}`);
  const nav = useNavigate();
  const toast = useToast();
  const order = useFetch(`/orders/${id}/`);
  const merchants = useFetch('/payments/merchants/');
  const saved = useFetch('/payments/methods/');
  const wallet = useFetch('/wallet/');
  const { t } = useT();
  const [showTopUp, setShowTopUp] = useState(false);
  const [dept, setDept] = useState('');
  const [wbusy, setWbusy] = useState(false);
  const [method, setMethod] = useState('mtn');
  const [phone, setPhone] = useState('');
  const [tx, setTx] = useState('');
  const [msg, setMsg] = useState('');
  const [save, setSave] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState('');
  const [copied, setCopied] = useState(false);
  const [extracted, setExtracted] = useState(null);
  const [give, setGive] = useState(0);

  useEffect(() => {
    const d = saved.data?.find((m) => m.is_default) || saved.data?.[0];
    if (d && !phone) { setPhone(d.phone_number); setMethod(d.payment_type); }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [saved.data]);

  if (order.loading || merchants.loading) return <Loading />;
  if (order.error) return <div className="wrap page"><ErrorBox error={order.error} /></div>;
  const o = order.data;
  if (o.status !== 'pending') return <div className="wrap-narrow page"><div className="alert info">This order is already {o.status_display.toLowerCase()}.</div><p><Link to={`/orders/${id}`}>Back to the order</Link></p></div>;

  const m = merchants.data?.merchants.find((x) => x.method === method);
  const configured = merchants.data?.configured || {};

  const copy = async () => {
    try { await navigator.clipboard.writeText(m.phone); setCopied(true); setTimeout(() => setCopied(false), 2000); } catch { toast.info(`Number: ${m.phone}`); }
  };
  const extract = async (text) => {
    setMsg(text);
    if (text.length < 12) return;
    try {
      const r = await api.post('/payments/extract-transaction/', { message: text, payment_method: method });
      setExtracted(r);
      if (r.transaction_id && !tx) setTx(r.transaction_id);
    } catch { /* manual entry still works */ }
  };
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setErrors({}); setFormError('');
    try {
      const r = await api.post(`/orders/${id}/pay/`, { payment_method: method, customer_phone: phone, transaction_id: tx, transaction_message: msg, save_method: save }, { queue: 'Your payment details' });
      if (r.queued) { toast.success('Saved. Your payment details will be sent when you are back online.'); nav(`/orders/${id}`, { replace: true }); return; }
      toast.success('Payment submitted. An administrator will verify it shortly.');
      nav(`/payments/${r.payment.id}`, { replace: true });
    } catch (err) {
      if (err.status === 409 && err.data.payment) { nav(`/payments/${err.data.payment.id}`, { replace: true }); return; }
      setErrors(err.errors || {}); setFormError(err.message);
    } finally { setBusy(false); }
  };
  const bal = wallet.data?.balance || 0;
  const payWallet = async () => {
    setWbusy(true);
    try { const r = await api.post(`/orders/${id}/pay-wallet/`, { roundup: give }); toast.success(r.detail); nav(`/orders/${id}`, { replace: true }); }
    catch (err) { toast.error(err.message); if (err.status === 402) setShowTopUp(true); } finally { setWbusy(false); }
  };
  const requestInvoice = async () => {
    try { const r = await api.post(`/orders/${id}/invoice/`, { department: dept }); toast.success(r.detail); nav(`/orders/${id}`, { replace: true }); }
    catch (err) { toast.error(err.message); }
  };
  const mismatch = extracted?.amount && Math.round(extracted.amount) !== Math.round(o.total_price);

  return (
    <div className="wrap page">
      <PageHead title={`Pay for order ${o.id}`} sub={`${o.file_name}, ${ugx(o.total_price)}`} />
      <MomoPrompt id={id} total={o.total_price} defaultPhone={phone} onPaid={() => nav(`/orders/${id}`, { replace: true })} />
      {wallet.data && (
        <section className="panel stack" style={{ marginBottom: '1rem' }}>
          <div className="row between"><div><strong>Wallet {ugx(bal)}</strong><div className="muted small">Order total {ugx(o.total_price)}</div></div>
            {bal >= o.total_price
              ? <Button variant="primary" loading={wbusy} onClick={payWallet}>{t('pay.wallet')}</Button>
              : <Button variant="ghost" onClick={() => setShowTopUp(!showTopUp)}>Add {ugx(Math.ceil(o.total_price - bal))} to wallet</Button>}</div>
          {bal >= o.total_price + 200 && (
            <div className="care-roundup"><span><strong>Round up for children</strong> <span className="muted small">A little extra from your wallet helps pupils in Kabale. <Link to="/cares">Learn more</Link></span></span>
              <span className="row">{[0, 200, 500, 1000].filter((a) => a === 0 || bal >= o.total_price + a).map((a) => <button type="button" key={a} className={`btn sm ${give === a ? 'primary' : 'ghost'}`} onClick={() => setGive(a)}>{a === 0 ? 'No' : ugx(a)}</button>)}</span></div>
          )}
          {showTopUp && bal < o.total_price && <TopUpForm merchants={wallet.data.merchants} need={o.total_price - bal} onDone={() => wallet.reload()} />}
        </section>
      )}
      <details className="panel" style={{ marginBottom: '1rem' }}><summary><strong>Bill this to a department</strong></summary>
        <div className="stack" style={{ marginTop: '.7rem' }}><p className="muted small" style={{ margin: 0 }}>For lecturers and offices. An administrator approves it, printing starts, and the department pays later.</p>
          <Field label="Department"><input value={dept} onChange={(e) => setDept(e.target.value)} maxLength={120} /></Field>
          <div><Button variant="ghost" disabled={!dept.trim()} onClick={requestInvoice}>Ask for approval</Button></div></div></details>
      <div className="split">
        <form className="stack-lg" onSubmit={submit}>
          {formError && <div className="alert error" role="alert">{formError}</div>}
          {!configured.mtn && !configured.airtel && <div className="alert error">No payment method is set up yet. Please contact support.</div>}

          <section className="panel stack">
            <h2>1. Send the money</h2>
            <Segmented label="Pay with" value={method} onChange={setMethod} options={[{ value: 'mtn', label: 'MTN Mobile Money' }, { value: 'airtel', label: 'Airtel Money' }]} />
            {m ? (
              <div className="panel flat">
                <p style={{ margin: 0 }}>Send exactly <strong>{ugx(o.total_price)}</strong> to</p>
                <div className="row" style={{ margin: '.4rem 0' }}>
                  <span style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: '1.9rem', letterSpacing: '.02em' }}>{m.phone}</span>
                  <Button type="button" size="sm" variant="ghost" onClick={copy}>{copied ? 'Copied' : 'Copy number'}</Button>
                </div>
                <div className="muted">Registered name: <strong>{m.name}</strong>. Check the name on your phone before you confirm.</div>
              </div>
            ) : <div className="alert">{method.toUpperCase()} is not available right now. Try the other network.</div>}
          </section>

          <section className="panel stack">
            <h2>2. Tell us what you sent</h2>
            <Field label="Paste the confirmation SMS" error={errors.transaction_message} hint="We read the transaction ID from it. An administrator compares it with the merchant account.">
              <textarea value={msg} onChange={(e) => extract(e.target.value)} required />
            </Field>
            {mismatch && <div className="alert">The SMS shows {ugx(extracted.amount)} but the order total is {ugx(o.total_price)}. Check the amount before submitting.</div>}
            <div className="grid cols-2">
              <Field label="Transaction ID" error={errors.transaction_id}><input value={tx} onChange={(e) => setTx(e.target.value.toUpperCase())} required className="mono" /></Field>
              <Field label="Your phone number" error={errors.customer_phone} hint="The number you paid from.">
                <input value={phone} onChange={(e) => setPhone(e.target.value)} inputMode="tel" placeholder="0771234567" required list="saved-phones" />
              </Field>
            </div>
            <datalist id="saved-phones">{saved.data?.map((s) => <option key={s.id} value={s.phone_number} />)}</datalist>
            <Check checked={save} onChange={setSave}>Remember this number for next time</Check>
            <Button variant="primary" size="lg" loading={busy} type="submit" disabled={!m}>Submit payment</Button>
          </section>
        </form>

        <aside className="panel sticky">
          <h2>What happens next</h2>
          <ol style={{ paddingLeft: '1.2rem', margin: 0 }} className="stack">
            <li>An administrator checks your payment, usually within minutes.</li>
            <li>Once approved, your order moves to the printing queue and you get a notification.</li>
            <li>A payment that is not confirmed within {merchants.data?.expiry_minutes || 30} minutes expires and the order is cancelled.</li>
          </ol>
        </aside>
      </div>
    </div>
  );
}
