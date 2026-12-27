import { Pressable, View } from 'react-native';
import { useConfig, useAuth } from '../store';
import { useFetch } from '../hooks';
import { Badge, Button, Card, Empty, ErrorBox, H1, H2, Loading, P, Row, Between, Screen, Stat } from '../ui';
import { C, ugx, when } from '../theme';

export function OrderRow({ o, onPress }) {
  return (
    <Card onPress={onPress} style={{ gap: 6 }}>
      <Between><P style={{ fontWeight: '700', color: C.ink, flex: 1 }} numberOfLines={1}>{o.file_name}</P><Badge status={o.status}>{o.status_display}</Badge></Between>
      <Between><P muted small>#{o.id} · {o.copies} cop{o.copies === 1 ? 'y' : 'ies'} · {when(o.created_at)}</P><P style={{ fontWeight: '800', color: C.ink }}>{ugx(o.total_price)}</P></Between>
    </Card>
  );
}

export default function Home({ navigation }) {
  const { user } = useAuth();
  const { config } = useConfig();
  const { data, loading, error, reload, refresh, refreshing } = useFetch('/dashboard/');
  const ann = config?.announcement;
  const paused = config?.system?.is_paused;
  return (
    <Screen onRefresh={refresh} refreshing={refreshing}>
      <View><P muted>Hello,</P><H1>{user?.first_name || user?.username}</H1></View>
      {paused ? <Card tone="warm"><P style={{ fontWeight: '700' }}>Printing is paused</P><P muted>{config.system.pause_reason || 'Please check back soon.'}</P></Card> : null}
      {ann ? <Card tone="warm"><P style={{ fontWeight: '700', color: C.ink }}>{ann.title}</P><P>{ann.message}</P></Card> : null}
      <Button title="Print something" variant="orange" onPress={() => navigation.navigate('PrintTab')} />
      {loading && !data ? <Loading /> : error && !data ? <ErrorBox error={error} retry={reload} /> : (
        <>
          <Row>
            <Stat value={data.stats.active_orders} label="In progress" color={C.blue} />
            <Stat value={data.stats.completed_orders} label="Collected" color={C.green} />
            <Stat value={ugx(data.stats.total_spent)} label="Spent" />
          </Row>
          {data.awaiting_payment.length > 0 && (
            <View style={{ gap: 8 }}>
              <H2>Waiting for payment</H2>
              {data.awaiting_payment.map((o) => <OrderRow key={o.id} o={o} onPress={() => navigation.navigate('Pay', { id: o.id })} />)}
            </View>)}
          {data.loyalty ? (
            <Card><Between><P style={{ fontWeight: '700', color: C.ink }}>Loyalty</P><P muted small>{data.loyalty.progress} of {data.loyalty.target} prints</P></Between>
              <View style={{ height: 8, borderRadius: 4, backgroundColor: C.rule, overflow: 'hidden' }}><View style={{ height: 8, width: `${Math.min(100, (data.loyalty.progress / data.loyalty.target) * 100)}%`, backgroundColor: C.orange }} /></View>
              {data.loyalty.available > 0 ? <P style={{ color: C.green, fontWeight: '700' }}>You have a free print waiting. Use it on your next order.</P> : null}</Card>) : null}
          <Between><H2>Recent orders</H2><Pressable onPress={() => navigation.navigate('OrdersTab')}><P style={{ color: C.blue, fontWeight: '700' }}>See all</P></Pressable></Between>
          {data.recent_orders.length === 0 ? <Empty title="No orders yet" text="Your prints will show up here." /> : data.recent_orders.map((o) => <OrderRow key={o.id} o={o} onPress={() => navigation.navigate('OrderDetail', { id: o.id })} />)}
        </>
      )}
    </Screen>
  );
}
