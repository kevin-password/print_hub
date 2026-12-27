import { useState } from 'react';
import { Pressable, View } from 'react-native';
import * as Clipboard from 'expo-clipboard';
import { api } from '../api';
import { useToast } from '../store';
import { useFetch } from '../hooks';
import { Between, Button, Card, Empty, ErrorBox, Field, H1, H2, Loading, P, Screen, Segmented } from '../ui';
import { C, dateTime, ugx } from '../theme';

const KIND = { topup: 'Top-up', spend: 'Order payment', refund: 'Refund', adjust: 'Adjustment', care: 'Gift for children' };

export default function Wallet() {
  const toast = useToast();
  const { data, loading, error, reload, refresh, refreshing } = useFetch('/wallet/');
  const [show, setShow] = useState(false);
  const [f, setF] = useState({ payment_method: 'mtn', amount: '', customer_phone: '', transaction_id: '', transaction_message: '' });
  const [errs, setErrs] = useState({});
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  if (loading && !data) return <Screen><Loading /></Screen>;
  if (error && !data) return <Screen><ErrorBox error={error} retry={reload} /></Screen>;
  const m = data.merchants.find((x) => x.method === f.payment_method);
  const go = async () => {
    setBusy(true); setErrs({});
    try { const r = await api.post('/wallet/topup/', { ...f, amount: Number(f.amount) }); toast.success(r.detail); setShow(false); setF({ ...f, amount: '', transaction_id: '', transaction_message: '' }); reload(); }
    catch (e) { setErrs(e.errors || {}); toast.error(e.message); } finally { setBusy(false); }
  };
  const paste = async () => { const t = await Clipboard.getStringAsync(); if (t) set('transaction_message')(t); };
  return (
    <Screen onRefresh={refresh} refreshing={refreshing}>
      <Card tone="warm"><P muted>Wallet balance</P><H1>{ugx(data.balance)}</H1><P muted small>Money you keep here pays for your orders. Extra is never lost.</P></Card>
      {data.pending_topups.length ? <Card><P style={{ fontWeight: '700', color: C.ink }}>Waiting for approval</P>{data.pending_topups.map((t) => <P key={t.id} muted>{ugx(t.amount)} · {t.payment_method.toUpperCase()}</P>)}</Card> : null}
      {!show ? <Button title="Add money" onPress={() => setShow(true)} /> : (
        <Card style={{ gap: 10 }}>
          <H2>Add money</H2>
          <Segmented value={f.payment_method} onChange={set('payment_method')} options={[{ value: 'mtn', label: 'MTN' }, { value: 'airtel', label: 'Airtel' }]} />
          <Field label="Amount (UGX)" value={f.amount} onChangeText={set('amount')} keyboardType="number-pad" error={errs.amount} />
          {m ? <P muted>Send the amount to <P style={{ fontWeight: '800', color: C.ink }}>{m.phone}</P> ({m.name}), then paste the confirmation SMS.</P> : <P muted>This network is not set up yet.</P>}
          <Field label="Your phone number" value={f.customer_phone} onChangeText={set('customer_phone')} keyboardType="phone-pad" error={errs.customer_phone} />
          <Button title="Paste the confirmation SMS" variant="ghost" small onPress={paste} />
          <Field label="Confirmation SMS" value={f.transaction_message} onChangeText={set('transaction_message')} multiline error={errs.transaction_message} />
          <Field label="Transaction ID" value={f.transaction_id} onChangeText={(v) => set('transaction_id')(v.toUpperCase())} autoCapitalize="characters" error={errs.transaction_id} />
          <Button title="Add to wallet" onPress={go} loading={busy} />
          <Button title="Cancel" variant="ghost" small onPress={() => setShow(false)} />
        </Card>)}
      <H2>History</H2>
      {data.history.length === 0 ? <Empty title="Nothing yet" /> : data.history.map((h) => (
        <Card key={h.id} style={{ gap: 2 }}><Between><P style={{ color: C.ink, fontWeight: '600' }}>{KIND[h.kind] || h.kind}{h.note ? ` · ${h.note}` : ''}</P><P style={{ fontWeight: '800', color: h.amount < 0 ? C.red : C.green }}>{h.amount < 0 ? '-' : '+'}{ugx(Math.abs(h.amount))}</P></Between><P muted small>{dateTime(h.created_at)}</P></Card>))}
    </Screen>
  );
}
