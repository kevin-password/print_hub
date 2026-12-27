import { useState } from 'react';
import { Image, Linking, View } from 'react-native';
import { api } from '../api';
import { useAuth, useToast } from '../store';
import { Button, Card, Field, H1, P, Screen, Wordmark } from '../ui';
import { C } from '../theme';

export function Welcome({ navigation }) {
  return (
    <Screen>
      <View style={{ alignItems: 'center', gap: 10, paddingTop: 30 }}>
        <Image source={require('../../assets/logo-mark.png')} style={{ width: 110, height: 110 }} resizeMode="contain" />
        <Wordmark size={40} />
        <P muted style={{ textAlign: 'center' }}>Upload a document, pay with mobile money, and collect your prints at a campus station.</P>
      </View>
      <Button title="Sign in" onPress={() => navigation.navigate('Login')} />
      <Button title="Create an account" variant="ghost" onPress={() => navigation.navigate('Register')} />
      <Card style={{ gap: 4 }}>
        <Button title="Track an order" variant="ghost" small onPress={() => navigation.navigate('Track')} />
        <Button title="PrintHub Cares" variant="ghost" small onPress={() => navigation.navigate('Cares')} style={{ marginTop: 6 }} />
      </Card>
    </Screen>
  );
}

export function Login({ navigation }) {
  const { login } = useAuth();
  const toast = useToast();
  const [u, setU] = useState('');
  const [p, setP] = useState('');
  const [busy, setBusy] = useState(false);
  const go = async () => {
    if (!u.trim() || !p) return toast.error('Enter your username and password.');
    setBusy(true);
    try { await login(u.trim(), p); } catch (e) { toast.error(e.message); } finally { setBusy(false); }
  };
  return (
    <Screen>
      <H1>Welcome back</H1>
      <Field label="Username or email" value={u} onChangeText={setU} textContentType="username" autoComplete="username" />
      <Field label="Password" value={p} onChangeText={setP} secureTextEntry textContentType="password" autoComplete="password" />
      <Button title="Sign in" onPress={go} loading={busy} />
      <Button title="Forgot your password?" variant="ghost" small onPress={() => navigation.navigate('Forgot')} />
      <Button title="Create an account" variant="ghost" small onPress={() => navigation.navigate('Register')} />
    </Screen>
  );
}

export function Register({ navigation }) {
  const { register } = useAuth();
  const toast = useToast();
  const [f, setF] = useState({ first_name: '', username: '', email: '', phone_number: '', password: '', referral_code: '' });
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const go = async () => {
    setErr('');
    if (!f.username.trim() || !f.email.trim() || !f.password) return setErr('Username, email and password are required.');
    setBusy(true);
    try { await register({ ...f, username: f.username.trim(), email: f.email.trim() }); toast.success('Welcome to PrintHub!'); }
    catch (e) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <Screen>
      <H1>Create your account</H1>
      <Field label="First name" value={f.first_name} onChangeText={set('first_name')} autoCapitalize="words" />
      <Field label="Username" value={f.username} onChangeText={set('username')} />
      <Field label="Email" value={f.email} onChangeText={set('email')} keyboardType="email-address" />
      <Field label="Phone number" value={f.phone_number} onChangeText={set('phone_number')} keyboardType="phone-pad" hint="Used for order updates." />
      <Field label="Password" value={f.password} onChangeText={set('password')} secureTextEntry hint="At least 8 characters." />
      <Field label="Referral code (optional)" value={f.referral_code} onChangeText={set('referral_code')} autoCapitalize="characters" />
      {err ? <P style={{ color: C.red }}>{err}</P> : null}
      <Button title="Create account" onPress={go} loading={busy} />
      <Button title="I already have an account" variant="ghost" small onPress={() => navigation.navigate('Login')} />
    </Screen>
  );
}

export function Forgot({ navigation }) {
  const toast = useToast();
  const [email, setEmail] = useState('');
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const go = async () => {
    setBusy(true);
    try { await api.post('/auth/password-reset/', { email: email.trim() }); setDone(true); }
    catch (e) { toast.error(e.message); } finally { setBusy(false); }
  };
  return (
    <Screen>
      <H1>Reset your password</H1>
      {done ? (
        <Card tone="warm"><P>If that email has an account, a reset link is on its way. It can take a few minutes, and sometimes lands in spam.</P></Card>
      ) : (
        <>
          <Field label="Your email" value={email} onChangeText={setEmail} keyboardType="email-address" />
          <Button title="Send reset link" onPress={go} loading={busy} disabled={!email.trim()} />
        </>
      )}
      <Button title="Back to sign in" variant="ghost" small onPress={() => navigation.navigate('Login')} />
    </Screen>
  );
}
