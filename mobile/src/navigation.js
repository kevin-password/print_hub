import { useEffect, useRef } from 'react';
import { Text, View } from 'react-native';
import * as Notifications from 'expo-notifications';
import { NavigationContainer, createNavigationContainerRef, DefaultTheme } from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { createBottomTabNavigator } from '@react-navigation/bottom-tabs';
import { useAuth } from './store';
import { registerForPush } from './push';
import { Loading, Wordmark } from './ui';
import { C } from './theme';
import { Forgot, Login, Register, Welcome } from './screens/Auth';
import Track from './screens/Track';
import Home from './screens/Home';
import Orders from './screens/Orders';
import PrintScreen from './screens/Print';
import OrderDetail from './screens/OrderDetail';
import Pay from './screens/Pay';
import Wallet from './screens/Wallet';
import More from './screens/More';
import Profile from './screens/Profile';
import Notifications_ from './screens/Notifications';
import { routeForLink } from './screens/Notifications';
import Referrals from './screens/Referrals';
import Cares from './screens/Cares';
import { Scan, StaffOrders, StaffPayments } from './screens/Staff';

const Stack = createNativeStackNavigator();
const Tab = createBottomTabNavigator();
export const navRef = createNavigationContainerRef();

const theme = { ...DefaultTheme, colors: { ...DefaultTheme.colors, background: C.paper, primary: C.blue, card: '#fff', text: C.ink, border: C.rule } };
const header = { headerStyle: { backgroundColor: '#fff' }, headerTintColor: C.navy, headerTitleStyle: { fontWeight: '800' }, headerShadowVisible: false };

const icon = (glyph) => ({ focused }) => <Text style={{ fontSize: 20, opacity: focused ? 1 : 0.55 }}>{glyph}</Text>;
const tabOpts = { ...header, tabBarActiveTintColor: C.blue, tabBarInactiveTintColor: C.muted, tabBarLabelStyle: { fontWeight: '700', fontSize: 11 } };

function ClientTabs() {
  return (
    <Tab.Navigator screenOptions={tabOpts}>
      <Tab.Screen name="HomeTab" component={Home} options={{ title: 'Home', headerTitle: () => <Wordmark size={24} />, tabBarIcon: icon('🏠') }} />
      <Tab.Screen name="PrintTab" component={PrintScreen} options={{ title: 'Print', headerTitle: 'New print', tabBarIcon: icon('🖨️') }} />
      <Tab.Screen name="OrdersTab" component={Orders} options={{ title: 'Orders', headerTitle: 'My orders', tabBarIcon: icon('📄') }} />
      <Tab.Screen name="WalletTab" component={Wallet} options={{ title: 'Wallet', tabBarIcon: icon('👛') }} />
      <Tab.Screen name="MoreTab" component={More} options={{ title: 'More', headerTitle: 'Account', tabBarIcon: icon('☰') }} />
    </Tab.Navigator>
  );
}

function StaffTabs() {
  const { user } = useAuth();
  return (
    <Tab.Navigator screenOptions={tabOpts}>
      <Tab.Screen name="StaffOrdersTab" component={StaffOrders} options={{ title: 'Orders', headerTitle: 'Print queue', tabBarIcon: icon('🖨️') }} />
      <Tab.Screen name="ScanTab" component={Scan} options={{ title: 'Pickup', headerTitle: 'Check pickup code', tabBarIcon: icon('📷') }} />
      {user.is_admin ? <Tab.Screen name="PaymentsTab" component={StaffPayments} options={{ title: 'Payments', headerTitle: 'Payments to approve', tabBarIcon: icon('💳') }} /> : null}
      <Tab.Screen name="MoreTab" component={More} options={{ title: 'More', headerTitle: 'Account', tabBarIcon: icon('☰') }} />
    </Tab.Navigator>
  );
}

export default function Navigation() {
  const { user, ready } = useAuth();
  const handled = useRef(null);

  useEffect(() => { if (user) registerForPush(); }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // tapping a push notification opens the right screen
  useEffect(() => {
    const open = (resp) => {
      const id = resp?.notification?.request?.identifier;
      if (!resp || handled.current === id) return;
      handled.current = id;
      const r = routeForLink(resp.notification.request.content.data?.link);
      if (r && navRef.isReady()) navRef.navigate(...r);
    };
    Notifications.getLastNotificationResponseAsync().then(open).catch(() => {});
    const sub = Notifications.addNotificationResponseReceivedListener(open);
    return () => sub.remove();
  }, [user?.id]);

  if (!ready) return <View style={{ flex: 1, backgroundColor: C.paper, justifyContent: 'center' }}><Loading /></View>;
  const staff = user && (user.is_admin || user.is_agent);
  return (
    <NavigationContainer ref={navRef} theme={theme}>
      <Stack.Navigator screenOptions={header}>
        {!user ? (
          <>
            <Stack.Screen name="Welcome" component={Welcome} options={{ headerShown: false }} />
            <Stack.Screen name="Login" component={Login} options={{ title: 'Sign in' }} />
            <Stack.Screen name="Register" component={Register} options={{ title: 'Create account' }} />
            <Stack.Screen name="Forgot" component={Forgot} options={{ title: 'Reset password' }} />
          </>
        ) : (
          <>
            <Stack.Screen name="Main" component={staff ? StaffTabs : ClientTabs} options={{ headerShown: false }} />
            <Stack.Screen name="OrderDetail" component={OrderDetail} options={({ route }) => ({ title: `Order #${route.params.id}` })} />
            <Stack.Screen name="Pay" component={Pay} options={{ title: 'Pay for your order' }} />
            <Stack.Screen name="Notifications" component={Notifications_} options={{ title: 'Notifications' }} />
            <Stack.Screen name="Profile" component={Profile} options={{ title: 'My profile' }} />
            <Stack.Screen name="Referrals" component={Referrals} options={{ title: 'Invite friends' }} />
            <Stack.Screen name="StaffPayments" component={StaffPayments} options={{ title: 'Payments to approve' }} />
          </>
        )}
        <Stack.Screen name="Track" component={Track} options={{ title: 'Track an order' }} />
        <Stack.Screen name="Cares" component={Cares} options={{ title: 'PrintHub Cares' }} />
      </Stack.Navigator>
    </NavigationContainer>
  );
}
