import { Share } from 'react-native';
import * as Clipboard from 'expo-clipboard';
import { useToast } from '../store';
import { useFetch } from '../hooks';
import { Button, Card, ErrorBox, H1, H2, Loading, P, Row, Screen, Stat } from '../ui';
import { C, ugx } from '../theme';

export default function Referrals({ navigation }) {
  const toast = useToast();
  const { data, loading, error, reload, refresh, refreshing } = useFetch('/referrals/');
  const care = useFetch('/care/mine/');
  if (loading && !data) return <Screen><Loading /></Screen>;
  if (error && !data) return <Screen><ErrorBox error={error} retry={reload} /></Screen>;
  const b = data.bonus_stats;
  const share = () => Share.share({ message: `Print on campus with PrintHub. Join with my link and we both get a bonus: ${data.link}` });
  return (
    <Screen onRefresh={refresh} refreshing={refreshing}>
      <Card tone="warm"><H1>Invite friends, get printing credit</H1><P>You earn {ugx(data.amounts.referrer)} for every friend who joins. They get {ugx(data.amounts.referee)}.</P></Card>
      <Card style={{ gap: 10 }}><P muted>Your code</P><P style={{ fontSize: 28, fontWeight: '800', color: C.navy }}>{data.code}</P>
        <Row><Button title="Copy link" variant="ghost" small style={{ flex: 1 }} onPress={async () => { await Clipboard.setStringAsync(data.link); toast.success('Link copied.'); }} /><Button title="Share" small style={{ flex: 1 }} onPress={share} /></Row></Card>
      <Row><Stat value={data.stats.total_referrals} label="Friends" color={C.blue} /><Stat value={ugx(b.available)} label="Bonus available" color={C.green} /><Stat value={ugx(b.total_earned)} label="Earned" /></Row>
      {care.data ? <Card tone="warm"><P style={{ fontWeight: '800', color: C.ink }}>Your invites help children</P><P>When a friend you invited pays for their first print, PrintHub gives UGX 200 to the children in Kabale in your name. {care.data.invite_count > 0 ? `So far ${care.data.invite_count}.` : ''}</P><Button title="See the fund" variant="ghost" small onPress={() => navigation.navigate('Cares')} /></Card> : null}
      <H2>Friends</H2>
      {data.recent_referrals.length === 0 ? <P muted>Share your link to start earning.</P> : data.recent_referrals.map((r) => <Card key={r.id}><P style={{ fontWeight: '700', color: C.ink }}>{r.referee}</P><P muted small>{r.status_display}</P></Card>)}
    </Screen>
  );
}
