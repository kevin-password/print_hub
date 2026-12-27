import { Alert, Linking, Pressable, View } from 'react-native';
import { useAuth } from '../store';
import { useFetch } from '../hooks';
import { Card, H1, P, Between, Screen } from '../ui';
import { C } from '../theme';
import { VERSION } from '../config';

function Item({ title, sub, onPress, badge }) {
  return (
    <Pressable onPress={onPress} style={{ paddingVertical: 14, borderBottomWidth: 1, borderBottomColor: C.rule }}>
      <Between><View style={{ flex: 1 }}><P style={{ color: C.ink, fontWeight: '700', fontSize: 16 }}>{title}</P>{sub ? <P muted small>{sub}</P> : null}</View>
        {badge ? <View style={{ backgroundColor: C.magenta, borderRadius: 11, minWidth: 22, paddingHorizontal: 6, height: 22, alignItems: 'center', justifyContent: 'center' }}><P style={{ color: '#fff', fontWeight: '800', fontSize: 12 }}>{badge}</P></View> : <P muted>›</P>}</Between>
    </Pressable>
  );
}

export default function More({ navigation }) {
  const { user, logout } = useAuth();
  const staff = user.is_admin || user.is_agent;
  const notes = useFetch('/notifications/summary/', undefined, { poll: 30000 });
  const out = () => Alert.alert('Sign out?', '', [{ text: 'Stay', style: 'cancel' }, { text: 'Sign out', onPress: logout }]);
  return (
    <Screen>
      <Card><H1>{user.full_name}</H1><P muted>{user.email}{user.phone_number ? ` · ${user.phone_number}` : ''}</P><P muted small>{staff ? (user.is_admin ? 'Administrator' : `Agent${user.station ? ` at ${user.station.name}` : ''}`) : 'Student account'}</P></Card>
      <Card style={{ paddingVertical: 4 }}>
        <Item title="Notifications" sub="Order and payment updates" badge={notes.data?.unread_count || ''} onPress={() => navigation.navigate('Notifications')} />
        <Item title="My profile" sub="Name, phone, password" onPress={() => navigation.navigate('Profile')} />
        {!staff ? <Item title="Invite friends" sub="Earn printing credit" onPress={() => navigation.navigate('Referrals')} /> : null}
        <Item title="Track an order" onPress={() => navigation.navigate('Track')} />
        <Item title="PrintHub Cares" sub="Helping children in Kabale learn" onPress={() => navigation.navigate('Cares')} />
        <Item title="Nearby share" sub="Send files to a device near you" onPress={() => Linking.openURL('https://www.printhubug.com/share')} />
        <Item title="Live print board" onPress={() => Linking.openURL('https://www.printhubug.com/live-board')} />
        <Item title="Privacy policy" onPress={() => Linking.openURL('https://www.printhubug.com/privacy')} />
        <Item title="Sign out" onPress={out} />
      </Card>
      <P muted small style={{ textAlign: 'center' }}>PrintHub app {VERSION}</P>
    </Screen>
  );
}
