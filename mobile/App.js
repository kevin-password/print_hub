import { useEffect, useState } from 'react';
import { Linking, Text, View } from 'react-native';
import NetInfo from '@react-native-community/netinfo';
import { StatusBar } from 'expo-status-bar';
import { SafeAreaProvider, useSafeAreaInsets } from 'react-native-safe-area-context';
import { api } from './src/api';
import { VERSION } from './src/config';
import Navigation from './src/navigation';
import { installReporting, reportError } from './src/report';
import { AppProviders } from './src/store';
import { C } from './src/theme';

installReporting();

const older = (a, b) => { const x = a.split('.').map(Number), y = b.split('.').map(Number); for (let i = 0; i < 3; i += 1) { if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) < (y[i] || 0); } return false; };

function Banners() {
  const inset = useSafeAreaInsets();
  const [offline, setOffline] = useState(false);
  const [update, setUpdate] = useState(null);
  useEffect(() => NetInfo.addEventListener((s) => setOffline(s.isConnected === false || s.isInternetReachable === false)), []);
  useEffect(() => { api.get('/app/version/').then((v) => { if (older(VERSION, v.latest)) setUpdate(v); }).catch(() => {}); }, []);
  if (!offline && !update) return null;
  return (
    <View style={{ backgroundColor: offline ? C.ink : C.orange, paddingTop: inset.top + 4, paddingBottom: 6, paddingHorizontal: 14 }}>
      {offline
        ? <Text style={{ color: '#fff', textAlign: 'center' }}>You are offline. You can still see your saved orders.</Text>
        : <Text onPress={() => Linking.openURL(update.url)} style={{ color: '#fff', textAlign: 'center', fontWeight: '700' }}>A new version of PrintHub is ready. Tap to update.</Text>}
    </View>
  );
}

export default function App() {
  useEffect(() => { /* keep reportError referenced so crashes in render still report via ErrorUtils */ void reportError; }, []);
  return (
    <SafeAreaProvider>
      <StatusBar style="dark" />
      <AppProviders>
        <Banners />
        <Navigation />
      </AppProviders>
    </SafeAreaProvider>
  );
}
