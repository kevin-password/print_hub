import { useEffect, useRef, useState } from 'react';
import { Alert, View } from 'react-native';
import { CameraView, useCameraPermissions } from 'expo-camera';
import { api } from '../api';
import { useToast } from '../store';
import { useFetch } from '../hooks';
import { Badge, Between, Button, Card, Empty, ErrorBox, Field, H2, Loading, P, Row, Screen, Segmented, Stat } from '../ui';
import { C, dateTime, ugx, when } from '../theme';

const NEXT = { paid: ['printing', 'Start printing'], printing: ['ready', 'Mark ready'], in_transit: ['ready', 'Mark ready'], ready: ['collected', 'Handed over'] };
const FILTERS = [{ value: 'paid', label: 'Paid' }, { value: 'printing', label: 'Printing' }, { value: 'ready', label: 'Ready' }, { value: '', label: 'All' }];

export function StaffOrders({ navigation }) {
  const toast = useToast();
  const [status, setStatus] = useState('paid');
  const { data, loading, error, reload, refresh, refreshing } = useFetch('/staff/orders/', { status }, { poll: 25000 });
  const [busy, setBusy] = useState(0);
  const move = async (o, to) => { setBusy(o.id); try { const r = await api.post(`/staff/orders/${o.id}/action/`, { action: 'update_status', status: to }); toast.success(r.detail || 'Updated.'); reload(); } catch (e) { toast.error(e.message); } finally { setBusy(0); } };
  return (
    <Screen onRefresh={refresh} refreshing={refreshing}>
      {data?.summary ? <Row><Stat value={data.summary.paid ?? 0} label="To print" color={C.blue} /><Stat value={data.summary.printing ?? 0} label="Printing" color={C.orange} /><Stat value={data.summary.ready ?? 0} label="Ready" color={C.green} /></Row> : null}
      <Segmented value={status} onChange={setStatus} options={FILTERS} />
      {loading && !data ? <Loading /> : error && !data ? <ErrorBox error={error} retry={reload} /> : data.results.length === 0 ? <Empty title="Nothing here" /> : data.results.map((o) => {
        const nx = NEXT[o.status];
        return (
          <Card key={o.id} style={{ gap: 6 }}>
            <Between><P style={{ fontWeight: '800', color: C.ink, flex: 1 }} numberOfLines={1}>#{o.id} · {o.file_name}</P><Badge status={o.status}>{o.status_display}</Badge></Between>
            <P muted small>{o.client?.full_name} · {o.client?.phone_number} · {when(o.created_at)}</P>
            <P>{o.copies} × {o.page_count} pages · {o.is_color ? 'Colour' : 'B&W'}{o.is_double_sided ? ' · 2-sided' : ''}{o.binding === 'spiral' ? ' · Spiral' : ''} · {o.paper_size}</P>
            <P muted small>{o.delivery_type === 'delivery' ? `Delivery: ${o.delivery_zone?.name}` : o.station?.name}{o.is_overdue ? ' · OVERDUE' : ''}</P>
            {o.notes ? <P small style={{ color: C.ink2 }}>{o.notes}</P> : null}
            <Row>
              {nx ? <Button title={nx[1]} small loading={busy === o.id} onPress={() => move(o, nx[0])} style={{ flex: 1 }} /> : null}
              <Button title="Details" variant="ghost" small onPress={() => navigation.navigate('OrderDetail', { id: o.id })} style={{ flex: 1 }} />
            </Row>
          </Card>);
      })}
    </Screen>
  );
}

export function Scan() {
  const toast = useToast();
  const [perm, ask] = useCameraPermissions();
  const [order, setOrder] = useState('');
  const [code, setCode] = useState('');
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const verify = async (body, collect) => {
    setBusy(true);
    try { const r = await api.post('/staff/orders/verify-pickup/', { ...body, collect }); setResult(r); if (r.collected) toast.success('Handed over.'); }
    catch (e) { setResult(null); Alert.alert('Check failed', e.message); } finally { setBusy(false); lock.current = false; }
  };
  const onScan = ({ data }) => { if (lock.current || !String(data).startsWith('PH1:')) return; lock.current = true; verify({ qr: data }, false); };
  const o = result?.order;
  return (
    <Screen>
      {!perm?.granted ? <Card><P>Allow the camera to scan pickup codes.</P><Button title="Allow camera" onPress={ask} /></Card> : (
        <View style={{ height: 260, borderRadius: 14, overflow: 'hidden', backgroundColor: '#000' }}>
          <CameraView style={{ flex: 1 }} facing="back" barcodeScannerSettings={{ barcodeTypes: ['qr'] }} onBarcodeScanned={onScan} />
        </View>)}
      <Card style={{ gap: 8 }}><H2>Or type the code</H2>
        <Field label="Order number" value={order} onChangeText={setOrder} keyboardType="number-pad" />
        <Field label="6-character code" value={code} onChangeText={(v) => setCode(v.toUpperCase())} autoCapitalize="characters" />
        <Button title="Check" variant="ghost" onPress={() => verify({ order_id: order, code }, false)} loading={busy} disabled={!order || !code} /></Card>
      {result ? (
        <Card tone="warm" style={{ gap: 6 }}>
          <H2>{result.collected ? 'Handed over' : 'Code is correct'}</H2>
          {o ? <><P style={{ fontWeight: '700', color: C.ink }}>#{o.id} · {o.file_name}</P><P>{o.copies} copies · {o.client?.full_name}</P><Badge status={o.status}>{o.status_display}</Badge></> : <P>{result.detail}</P>}
          {o?.status === 'ready' ? <Button title="Hand over now" onPress={() => verify(order && code ? { order_id: order, code } : { qr: `PH1:${o.id}:${code}` }, true)} loading={busy} /> : null}
        </Card>) : null}
    </Screen>
  );
}

export function StaffPayments() {
  const toast = useToast();
  const { data, loading, error, reload, refresh, refreshing } = useFetch('/staff/payments/', { status: 'pending', date: 'all' }, { poll: 25000 });
  const [busy, setBusy] = useState(0);
  const act = async (p, action, reason) => { setBusy(p.id); try { const r = await api.post(`/staff/payments/${p.id}/action/`, { action, reason }); toast.success(r.detail || 'Done.'); reload(); } catch (e) { toast.error(e.message); } finally { setBusy(0); } };
  const reject = (p) => Alert.alert('Reject this payment?', 'The client will be told it was not verified.', [{ text: 'Cancel', style: 'cancel' }, { text: 'Reject', style: 'destructive', onPress: () => act(p, 'reject', 'The payment could not be verified.') }]);
  const list = data?.results || [];
  return (
    <Screen onRefresh={refresh} refreshing={refreshing}>
      {loading && !data ? <Loading /> : error && !data ? <ErrorBox error={error} retry={reload} /> : list.length === 0 ? <Empty title="No payments waiting" text="Pull down to refresh." /> : list.map((p) => (
        <Card key={p.id} style={{ gap: 6 }}>
          <Between><P style={{ fontWeight: '800', color: C.ink }}>{ugx(p.amount)} · Order #{p.order_id}</P><Badge status={p.payment_method === 'mtn' ? 'paid' : 'cancelled'}>{p.payment_method_display}</Badge></Between>
          <P muted small>{p.user?.username} · {p.customer_phone} · {dateTime(p.created_at)}</P>
          <P small>Transaction {p.transaction_id}</P>
          {p.transaction_message ? <P small muted>{p.transaction_message}</P> : null}
          {p.sms_check ? <P small style={{ fontWeight: '700', color: p.sms_check.verdict === 'match' ? C.green : p.sms_check.verdict === 'mismatch' ? C.red : C.muted }}>{p.sms_check.verdict === 'match' ? 'SMS matches the payment' : p.sms_check.verdict === 'mismatch' ? 'SMS does not match. Check carefully.' : 'SMS unclear. Check by hand.'}</P> : null}
          <Row><Button title="Approve" small loading={busy === p.id} onPress={() => act(p, 'approve')} style={{ flex: 1 }} /><Button title="Reject" variant="ghost" small onPress={() => reject(p)} style={{ flex: 1 }} /></Row>
        </Card>))}
    </Screen>
  );
}
