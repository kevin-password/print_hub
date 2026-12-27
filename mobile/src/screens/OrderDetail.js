import { useState } from 'react';
import { Alert, View } from 'react-native';
import QRCode from 'react-native-qrcode-svg';
import { api } from '../api';
import { useToast } from '../store';
import { useFetch } from '../hooks';
import { Badge, Between, Button, Card, ErrorBox, Field, H2, Loading, P, Row, Screen, Segmented, TimelineView } from '../ui';
import { C, dateTime, ugx } from '../theme';

const KINDS = [{ value: 'not_printed', label: 'Not printed' }, { value: 'wrong', label: 'Wrong print' }, { value: 'quality', label: 'Poor quality' }];

export default function OrderDetail({ route, navigation }) {
  const { id } = route.params;
  const toast = useToast();
  const { data: o, loading, error, reload, refresh, refreshing } = useFetch(`/orders/${id}/`, undefined, { poll: 20000 });
  const [busy, setBusy] = useState('');
  const [issue, setIssue] = useState(null);
  if (loading && !o) return <Screen><Loading /></Screen>;
  if (error && !o) return <Screen><ErrorBox error={error} retry={reload} /></Screen>;

  const run = async (what, fn, ok) => { setBusy(what); try { const r = await fn(); toast.success(ok || r?.detail || 'Done.'); return r; } catch (e) { toast.error(e.message); } finally { setBusy(''); } };
  const cancel = () => Alert.alert('Cancel this order?', 'You cannot undo this.', [{ text: 'Keep it', style: 'cancel' }, { text: 'Cancel order', style: 'destructive', onPress: async () => { await run('cancel', () => api.post(`/orders/${id}/cancel/`, {}), 'Order cancelled.'); reload(); } }]);
  const reorder = async () => { const r = await run('again', () => api.post(`/orders/${id}/reorder/`, {}), 'New order created.'); const nid = r?.order?.id || r?.orders?.[0]?.id; if (nid) navigation.replace('Pay', { id: nid }); };
  const send = async () => { const r = await run('issue', () => api.post(`/orders/${id}/issues/`, issue), 'Thank you. We will look into it.'); if (r) { setIssue(null); reload(); } };
  const pending = o.status === 'pending';
  const waiting = (o.payments || []).find((p) => p.status === 'pending');
  const canIssue = ['ready', 'collected'].includes(o.status);

  return (
    <Screen onRefresh={refresh} refreshing={refreshing}>
      <Card>
        <Between><P style={{ fontWeight: '800', color: C.ink, fontSize: 17, flex: 1 }} numberOfLines={2}>{o.file_name}</P><Badge status={o.status}>{o.status_display}</Badge></Between>
        <P muted small>Order #{o.id} · {dateTime(o.created_at)}</P>
        <P>{o.order_type_display} · {o.copies} cop{o.copies === 1 ? 'y' : 'ies'} · {o.page_count} page{o.page_count === 1 ? '' : 's'} · {o.is_color ? 'Colour' : 'Black & white'}{o.is_double_sided ? ' · 2-sided' : ''}</P>
        <P>{o.delivery_type === 'delivery' ? `Delivery to ${o.delivery_zone?.name || ''}` : `Collect at ${o.station?.name || 'the station'}`}</P>
        <Between><P muted>Total</P><P style={{ fontWeight: '800', color: C.ink, fontSize: 18 }}>{ugx(o.total_price)}</P></Between>
        {o.status === 'cancelled' && o.cancellation_reason ? <P style={{ color: C.red }}>Reason: {o.cancellation_reason}</P> : null}
      </Card>

      {pending ? (
        waiting
          ? <Card tone="warm"><P style={{ fontWeight: '700', color: C.ink }}>Payment waiting for approval</P><P muted>We are checking your payment. This usually takes a few minutes.</P></Card>
          : <Button title={`Pay ${ugx(o.total_price)}`} variant="orange" onPress={() => navigation.navigate('Pay', { id })} />
      ) : null}

      {o.pickup_qr && o.status !== 'collected' ? (
        <Card style={{ alignItems: 'center', gap: 10 }}>
          <H2>Pickup code</H2>
          <View style={{ padding: 12, backgroundColor: '#fff', borderRadius: 12 }}><QRCode value={o.pickup_qr} size={170} /></View>
          <P style={{ fontSize: 26, fontWeight: '800', letterSpacing: 4, color: C.ink }}>{o.pickup_code}</P>
          <P muted small style={{ textAlign: 'center' }}>Show this to the agent when you collect your prints.</P>
        </Card>) : null}

      <Card><H2>Progress</H2><TimelineView timeline={o.timeline} /></Card>

      {canIssue && !issue ? <Button title="Report a problem" variant="ghost" onPress={() => setIssue({ kind: 'not_printed', message: '' })} /> : null}
      {issue ? (
        <Card style={{ gap: 10 }}><H2>What went wrong?</H2>
          <Segmented value={issue.kind} onChange={(k) => setIssue({ ...issue, kind: k })} options={KINDS} />
          <Field label="Tell us more" value={issue.message} onChangeText={(m) => setIssue({ ...issue, message: m })} multiline autoCapitalize="sentences" />
          <Row><Button title="Send" onPress={send} loading={busy === 'issue'} style={{ flex: 1 }} /><Button title="Cancel" variant="ghost" onPress={() => setIssue(null)} style={{ flex: 1 }} /></Row></Card>) : null}

      <Row>
        {o.can_be_cancelled ? <Button title="Cancel order" variant="ghost" small onPress={cancel} loading={busy === 'cancel'} style={{ flex: 1 }} /> : null}
        {['collected', 'ready', 'cancelled'].includes(o.status) && o.has_file ? <Button title="Print again" variant="ghost" small onPress={reorder} loading={busy === 'again'} style={{ flex: 1 }} /> : null}
      </Row>
    </Screen>
  );
}
