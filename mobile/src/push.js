import { Platform } from 'react-native';
import * as Notifications from 'expo-notifications';
import Constants from 'expo-constants';
import { api } from './api';

Notifications.setNotificationHandler({ handleNotification: async () => ({ shouldShowAlert: true, shouldPlaySound: true, shouldSetBadge: false }) });

let registered = null;
/** Asks for permission, gets this phone's push token and tells the server. Safe to call on every sign-in. */
export async function registerForPush() {
  try {
    if (Platform.OS === 'android') {
      await Notifications.setNotificationChannelAsync('default', { name: 'Order updates', importance: Notifications.AndroidImportance.HIGH, lightColor: '#0b73d9' });
    }
    let { status } = await Notifications.getPermissionsAsync();
    if (status !== 'granted') ({ status } = await Notifications.requestPermissionsAsync());
    if (status !== 'granted') return null;
    const projectId = Constants.expoConfig?.extra?.eas?.projectId || Constants.easConfig?.projectId;
    const t = await Notifications.getExpoPushTokenAsync(projectId ? { projectId } : undefined);
    registered = t.data;
    await api.post('/notifications/expo-token/', { token: registered, platform: Platform.OS });
    return registered;
  } catch { return null; }      // push is a bonus: never block the app
}
export async function unregisterPush() {
  try { if (registered) await api.del('/notifications/expo-token/', { token: registered }); } catch { /* ignore */ }
  registered = null;
}
