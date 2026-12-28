import { useEffect, useState } from 'react';
import { Alert, AppState, Linking } from 'react-native';
import { api } from '../api';
import { useAuth, useToast } from '../store';
import { Button, Card, Field, H2, P, Screen } from '../ui';
import { C } from '../theme';

function TelegramBox() {
  const toast = useToast();
  const [st, setSt] = useState(null);
  const load = () => api.get('/telegram/status/').then(setSt).catch(() => {});
  useEffect(() => { load(); const sub = AppState.addEventListener('change', (s) => { if (s === 'active') load(); }); return () => sub.remove(); }, []);
  if (!st || !st.configured) return null;
  const connect = async () => { try { const r = await api.post('/telegram/link-code/'); await Linking.openURL(r.url); } catch (e) { toast.error(e.message); } };
  const off = async () => { try { await api.post('/telegram/unlink/'); load(); } catch (e) { toast.error(e.message); } };
  return (
    <Card style={{ gap: 10 }}><H2>Telegram updates</H2>
      {st.linked
        ? (<><P>Connected{st.username ? ` as @${st.username}` : ''}. Your order updates arrive on Telegram.</P><Button title="Disconnect" variant="ghost" onPress={off} /></>)
        : (<><P muted>Get every order update on Telegram, with your pickup code. You can also send a file to the bot to order.</P><Button title="Connect Telegram" onPress={connect} /></>)}
    </Card>
  );
}

export default function Profile() {
  const { user, setUser, afterDelete } = useAuth();
  const toast = useToast();
  const [f, setF] = useState({ first_name: user.first_name || '', last_name: user.last_name || '', phone_number: user.phone_number || '', email: user.email || '' });
  const [pw, setPw] = useState({ old_password: '', new_password: '' });
  const [del, setDel] = useState(null);
  const [busy, setBusy] = useState('');
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const save = async () => { setBusy('save'); try { setUser(await api.patch('/auth/me/', f)); toast.success('Saved.'); } catch (e) { toast.error(e.message); } finally { setBusy(''); } };
  const change = async () => { setBusy('pw'); try { await api.post('/auth/change-password/', pw); setPw({ old_password: '', new_password: '' }); toast.success('Password changed.'); } catch (e) { toast.error(e.message); } finally { setBusy(''); } };
  const confirmDelete = () => Alert.alert('Delete your account?', 'Your sign-in and personal details are erased for good. This cannot be undone.', [
    { text: 'Keep my account', style: 'cancel' },
    { text: 'Delete', style: 'destructive', onPress: async () => { setBusy('del'); try { await api.post('/auth/delete-account/', { password: del }); await afterDelete(); } catch (e) { toast.error(e.message); } finally { setBusy(''); } } }]);
  return (
    <Screen>
      <TelegramBox />
      <Card style={{ gap: 10 }}><H2>Your details</H2>
        <Field label="First name" value={f.first_name} onChangeText={set('first_name')} autoCapitalize="words" />
        <Field label="Last name" value={f.last_name} onChangeText={set('last_name')} autoCapitalize="words" />
        <Field label="Phone number" value={f.phone_number} onChangeText={set('phone_number')} keyboardType="phone-pad" />
        <Field label="Email" value={f.email} onChangeText={set('email')} keyboardType="email-address" />
        <Button title="Save" onPress={save} loading={busy === 'save'} /></Card>
      <Card style={{ gap: 10 }}><H2>Change password</H2>
        <Field label="Current password" value={pw.old_password} onChangeText={(v) => setPw({ ...pw, old_password: v })} secureTextEntry />
        <Field label="New password" value={pw.new_password} onChangeText={(v) => setPw({ ...pw, new_password: v })} secureTextEntry hint="At least 8 characters." />
        <Button title="Change password" variant="ghost" onPress={change} loading={busy === 'pw'} disabled={!pw.old_password || !pw.new_password} /></Card>
      {!user.is_admin && !user.is_agent ? (
        <Card style={{ gap: 10 }}><H2>Delete my account</H2>
          <P muted>This erases your sign-in and personal details. Past orders stay as anonymous records. Enter your password to confirm.</P>
          <Field label="Password" value={del || ''} onChangeText={setDel} secureTextEntry />
          <Button title="Delete my account" variant="danger" onPress={confirmDelete} loading={busy === 'del'} disabled={!del} /></Card>) : null}
    </Screen>
  );
}
