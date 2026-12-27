import { useState } from 'react';
import { api } from '../api';
import { useToast } from '../store';
import { Badge, Button, Card, Empty, Field, H1, P, Row, Screen, TimelineView } from '../ui';

export default function Track({ route }) {
  const toast = useToast();
  const [id, setId] = useState(route?.params?.id ? String(route.params.id) : '');
  const [busy, setBusy] = useState(false);
  const [orders, setOrders] = useState(null);
  const go = async () => {
    setBusy(true);
    try { const r = await api.get('/track/', { order_id: id.trim() }); setOrders(r.orders); }
    catch (e) { setOrders(null); toast.error(e.message); } finally { setBusy(false); }
  };
  return (
    <Screen>
      <H1>Track an order</H1>
      <Field label="Order number" value={id} onChangeText={setId} keyboardType="number-pad" />
      <Button title="Track" onPress={go} loading={busy} disabled={!id.trim()} />
      {orders && orders.length === 0 ? <Empty title="Nothing found" /> : null}
      {(orders || []).map((o) => (
        <Card key={o.id}>
          <Row style={{ justifyContent: 'space-between' }}><P style={{ fontWeight: '800' }}>Order #{o.id}</P><Badge status={o.status}>{o.status_display}</Badge></Row>
          <P muted small>{o.station ? `Station: ${o.station}` : ''}</P>
          <TimelineView timeline={o.timeline} />
        </Card>))}
    </Screen>
  );
}
