import { useState } from 'react';
import { Linking, Pressable, View } from 'react-native';
import * as Clipboard from 'expo-clipboard';
import { api } from '../api';
import { useToast } from '../store';
import { useFetch } from '../hooks';
import { Button, Card, ErrorBox, Field, H2, Loading, P, Row, Between, Screen, Segmented, Toggle } from '../ui';
import { C, ugx } from '../theme';

export default function Pay({ route, navigation }) {
  const { id } = route.params;
  const toast = useToast();
  const order = useFetch(`/orders/${id}/`);
  const merchants = useFetch('/payments/merchants/');
  const wallet = useFetch('/wallet/');
  const [method, setMethod] = useState('mtn');
  const [phone, setPhone] = useState('');
  const [tx, setTx] = useState('');
  const [msg, setMsg] = useState('');
  const [give, setGive] = useState(0);
  const [busy, setBusy] = useState('');
  const [extracted, setExtracted] = useState(null);
  const [errors, setErrors] = useState({});
  const [formErr, setFormErr] = useState('');
  const o = order.data;
  if (order.loading || merchants.loading) return <Screen><Loading /></Screen>;
  if (order.error) return <Screen><ErrorBox error={order.error} retry={order.reload} /></Screen>;
  if (o.status !== 'pending') return <Screen><Card><P>This order is already {o.status_display.toLowerCase()}.</P><Button title="Back to the order" variant="ghost" onPress={() => navigation.replace('OrderDetail', { id })} /></Card></Screen>;

  const bal = wallet.data?.balance || 0;
  const m = merchants.data?.merchants?.find((x) => x.method === method);
  const copy = async (text) => { await Clipboard.setStringAsync(text); toast.success('Copied.'); };
  const paste = async () => { const t = await Clipboard.getStringAsync(); if (t) extract(t); else toast.info('Nothing copied yet.'); };
  const extract = async (text) => {
    setMsg(text);
    if (text.length < 12) return;
    try { const r = await api.post('/payments/extract-transaction/', { message: text, payment_method: method }); setExtracted(r); if (r.transaction_id && !tx) setTx(r.transaction_id); } catch { /* manual entry still works */ }
  };
  const mismatch = extracted?.amount && Math.round(extracted.amount) !== Math.round(o.total_price);

  const payWallet = async () => {
    setBusy('wallet');
    try { const r = await api.post(`/orders/${id}/pay-wallet/`, { roundup: give }); toast.success(r.detail); navigation.replace('OrderDetail', { id }); }
    catch (e) { toast.error(e.message); } finally { setBusy(''); }
  };
  const submit = async () => {
    setBusy('momo'); setErrors({}); setFormErr('');
    try {
      const r = await api.post(`/orders/${id}/pay/`, { payment_method: method, customer_phone: phone, transaction_id: tx, transaction_message: msg, save_method: true });
      toast.success(r.detail || 'Payment submitted.');
      navigation.replace('OrderDetail', { id });
    } catch (e) {
      if (e.status === 409 && e.data?.payment) { navigation.replace('OrderDetail', { id }); return; }
      setErrors(e.errors || {}); setFormErr(e.message);
    } finally { setBusy(''); }
  };

  return (
    <Screen>
      <Card><P muted>Order #{o.id}</P><Between><P style={{ color: C.ink, fontWeight: '700', flex: 1 }} numberOfLines={1}>{o.file_name}</P><H2 style={{ color: C.orange }}>{ugx(o.total_price)}</H2></Between></Card>

      {wallet.data ? (
        <Card style={{ gap: 10 }}>
          <Between><View><H2>Wallet {ugx(bal)}</H2><P muted small>Pay instantly from your balance.</P></View></Between>
          {bal >= o.total_price ? (
            <>
              {bal >= o.total_price + 200 ? (
                <View style={{ gap: 6 }}><P style={{ fontWeight: '700', color: C.ink }}>Round up for children (optional)</P>
                  <Row style={{ flexWrap: 'wrap' }}>{[0, 200, 500, 1000].filter((a) => a === 0 || bal >= o.total_price + a).map((a) => (
                    <Button key={a} small variant={give === a ? 'primary' : 'ghost'} title={a === 0 ? 'No' : ugx(a)} onPress={() => setGive(a)} />))}</Row></View>) : null}
              <Button title="Pay from wallet" onPress={payWallet} loading={busy === 'wallet'} />
            </>
          ) : <P muted>Your wallet needs {ugx(Math.ceil(o.total_price - bal))} more. Top up from the Wallet tab, or pay with mobile money below.</P>}
        </Card>) : null}

      <Card style={{ gap: 12 }}>
        <H2>Pay with mobile money</H2>
        <Segmented value={method} onChange={setMethod} options={[{ value: 'mtn', label: 'MTN' }, { value: 'airtel', label: 'Airtel' }]} />
        {m ? (
          <View style={{ gap: 6 }}>
            <P>1. Send exactly <P style={{ fontWeight: '800', color: C.ink }}>{ugx(o.total_price)}</P> to</P>
            <Pressable onPress={() => copy(m.phone)} style={{ backgroundColor: C.blueSoft, borderRadius: 12, padding: 14, alignItems: 'center' }}>
              <P style={{ fontSize: 28, fontWeight: '800', color: C.navy, letterSpacing: 1 }}>{m.phone}</P>
              <P muted small>Tap to copy · {m.name}</P>
            </Pressable>
            <P muted small>Check the name on your phone before you confirm.</P>
            <Button title={`Open ${method === 'mtn' ? 'MTN' : 'Airtel'} dialler`} variant="ghost" small onPress={() => Linking.openURL(`tel:${method === 'mtn' ? '*165%23' : '*185%23'}`)} />
          </View>
        ) : <P muted>{method.toUpperCase()} is not available right now. Try the other network.</P>}
        <P>2. Then tell us what you sent.</P>
        <Button title="Paste the confirmation SMS" variant="ghost" small onPress={paste} />
        <Field label="Confirmation SMS" value={msg} onChangeText={extract} multiline error={errors.transaction_message} />
        {mismatch ? <P style={{ color: C.red }} small>The SMS shows {ugx(extracted.amount)} but this order is {ugx(o.total_price)}.</P> : null}
        <Field label="Transaction ID" value={tx} onChangeText={(v) => setTx(v.toUpperCase())} autoCapitalize="characters" error={errors.transaction_id} />
        <Field label="The phone number you paid from" value={phone} onChangeText={setPhone} keyboardType="phone-pad" error={errors.customer_phone} />
        {formErr ? <P style={{ color: C.red }}>{formErr}</P> : null}
        <Button title="I have paid" onPress={submit} loading={busy === 'momo'} disabled={!m || !tx || !phone || !msg} />
      </Card>
    </Screen>
  );
}
