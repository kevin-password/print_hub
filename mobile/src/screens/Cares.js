import { Image, Linking, Share, View } from 'react-native';
import { API, API_URL } from '../config';
import { useFetch } from '../hooks';
import { Button, Card, ErrorBox, H1, H2, Loading, P, Row, Between, Screen, Stat } from '../ui';
import { C, ugx, when } from '../theme';

export default function Cares() {
  const { data, loading, error, reload, refresh, refreshing } = useFetch('/care/');
  if (loading && !data) return <Screen><Loading /></Screen>;
  if (error && !data) return <Screen><ErrorBox error={error} retry={reload} /></Screen>;
  const { settings: st, totals, schools, spending, updates = [] } = data;
  const give = () => Linking.openURL(`${API_URL}/cares`);
  return (
    <Screen onRefresh={refresh} refreshing={refreshing}>
      <Card tone="warm"><H1>{st.title}</H1><P>{st.tagline}</P>
        <Row><Button title="Give on the website" onPress={give} style={{ flex: 1 }} /><Button title="Share" variant="ghost" onPress={() => Share.share({ message: `Help children in Kabale learn. ${st.title} has raised ${ugx(totals.raised)} so far: ${API_URL}/cares` })} style={{ flex: 1 }} /></Row></Card>
      <Row><Stat value={ugx(totals.raised)} label="Raised" color={C.orange} /><Stat value={ugx(totals.spent)} label="Spent" /></Row>
      <Row><Stat value={String(st.learners_reached)} label="Learners reached" /><Stat value={String(st.schools_reached)} label="Schools" /></Row>
      {st.story ? <Card><H2>Our story</H2><P>{st.story}</P></Card> : null}
      {schools.length ? <H2>Schools</H2> : null}
      {schools.map((s) => (
        <Card key={s.id}><P style={{ fontWeight: '800', color: C.ink }}>{s.name}</P><P muted small>{[s.place, s.pupils ? `${s.pupils} pupils` : ''].filter(Boolean).join(', ')}</P>{s.needs ? <P>{s.needs}</P> : null}
          {s.goal > 0 ? <><View style={{ height: 8, borderRadius: 4, backgroundColor: C.rule, overflow: 'hidden' }}><View style={{ height: 8, width: `${Math.min(100, (s.raised / s.goal) * 100)}%`, backgroundColor: C.magenta }} /></View><P muted small>{ugx(s.raised)} of {ugx(s.goal)}</P></> : null}</Card>))}
      {updates.length ? <H2>What we have been doing</H2> : null}
      {updates.map((u) => (
        <Card key={u.id}><P muted small>{when(u.happened_on)}{u.school ? ` · ${u.school}` : ''}</P><P style={{ fontWeight: '800', color: C.ink }}>{u.title}</P>{u.body ? <P>{u.body}</P> : null}
          {u.has_photo ? <Image source={{ uri: `${API}/care/photo/update/${u.id}/` }} style={{ width: '100%', height: 200, borderRadius: 12, backgroundColor: C.rule }} resizeMode="cover" /> : null}</Card>))}
      {spending.length ? <H2>Where the money went</H2> : null}
      {spending.map((x) => <Card key={x.id} style={{ gap: 2 }}><Between><P style={{ color: C.ink, fontWeight: '600', flex: 1 }}>{x.description}</P><P style={{ fontWeight: '800' }}>{ugx(x.amount)}</P></Between><P muted small>{x.receipt ? `Receipt ${x.receipt}` : ''}{x.school ? ` · ${x.school}` : ''}</P></Card>)}
    </Screen>
  );
}
