import { api } from '../api';
import { useFetch } from '../hooks';
import { Button, Card, Empty, ErrorBox, Loading, P, Between, Screen } from '../ui';
import { C, when } from '../theme';

export function routeForLink(link) {
  let m;
  if (!link) return null;
  if ((m = link.match(/\/orders\/(\d+)\/pay/))) return ['Pay', { id: +m[1] }];
  if ((m = link.match(/\/orders\/(\d+)/))) return ['OrderDetail', { id: +m[1] }];
  if ((m = link.match(/\/payments\/order\/(\d+)/))) return ['Pay', { id: +m[1] }];
  if (/referrals/.test(link)) return ['Referrals'];
  if (/cares/.test(link)) return ['Cares'];
  if (/admin\/payments/.test(link)) return ['StaffPayments'];
  return null;
}

export default function Notifications({ navigation }) {
  const { data, loading, error, reload, refresh, refreshing } = useFetch('/notifications/');
  if (loading && !data) return <Screen><Loading /></Screen>;
  if (error && !data) return <Screen><ErrorBox error={error} retry={reload} /></Screen>;
  const open = async (n) => { api.post(`/notifications/${n.id}/read/`).catch(() => {}); const r = routeForLink(n.link); if (r) navigation.navigate(...r); else reload(); };
  const all = async () => { try { await api.post('/notifications/read-all/'); reload(); } catch { /* ignore */ } };
  return (
    <Screen onRefresh={refresh} refreshing={refreshing}>
      {data.unread_count > 0 ? <Button title={`Mark all ${data.unread_count} as read`} variant="ghost" small onPress={all} /> : null}
      {data.results.length === 0 ? <Empty title="No notifications" text="Order and payment updates will show here." /> : data.results.map((n) => (
        <Card key={n.id} onPress={() => open(n)} style={[{ gap: 3 }, !n.is_read && { borderLeftWidth: 4, borderLeftColor: C.orange }]}>
          <Between><P style={{ fontWeight: n.is_read ? '600' : '800', color: C.ink, flex: 1 }}>{n.title}</P><P muted small>{when(n.created_at)}</P></Between>
          <P muted>{n.message}</P></Card>))}
    </Screen>
  );
}
