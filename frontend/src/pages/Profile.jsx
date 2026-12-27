import TelegramCard from '../components/TelegramCard';
import { useEffect, useState } from 'react';
import { Button, ErrorBox, Field, PageHead, Skeleton } from '../components/ui';
import { api, tokenStore } from '../lib/api';
import { alertPermission, alertsSupported, disableAlerts, enableAlerts, hasPushSubscription, showSystemNotification } from '../lib/push';
import { useFetch, useForm, useTitle } from '../lib/hooks';
import { useAuth, useConfig, useToast } from '../lib/store';

function PushToggle() {
  const { config } = useConfig();
  const toast = useToast();
  const [perm, setPerm] = useState(alertPermission());
  const [push, setPush] = useState(false);
  useEffect(() => { hasPushSubscription().then(setPush); }, []);
  if (!alertsSupported()) return <p className="muted small">This browser cannot show notifications. You will still see them inside PrintHub and by email.</p>;
  const enable = async () => {
    try { const r = await enableAlerts(config); setPerm('granted'); setPush(r.push); toast.success(r.push ? 'Alerts are on, even when the site is closed.' : 'Alerts are on while PrintHub is open.'); }
    catch (e) { setPerm(alertPermission()); toast.error(e.message); }
  };
  const disable = async () => { await disableAlerts(); setPush(false); toast.success('Phone alerts are off for this device.'); };
  const test = () => showSystemNotification({ id: `test-${Date.now()}`, title: 'PrintHub alerts work', body: 'You will see order updates like this.', url: '/notifications' });
  if (perm === 'denied') return <p className="muted small">Notifications are blocked for this site. Allow them in your browser's site settings, then reload.</p>;
  return (
    <div className="stack">
      <p className="muted small" style={{ margin: 0 }}>{perm === 'granted' ? (push ? 'On, including when the site is closed.' : config?.vapid_public_key ? 'On while PrintHub is open.' : 'On while PrintHub is open. Closed-site alerts need push keys on the server.') : 'Off'}</p>
      <div className="row">
        {perm === 'granted' ? <><Button variant="ghost" onClick={test}>Send a test alert</Button>{push && <Button variant="ghost" onClick={disable}>Turn off</Button>}</> : <Button variant="primary" onClick={enable}>Turn on alerts</Button>}
      </div>
    </div>
  );
}

function WhatsAppToggle() {
  const toast = useToast();
  const { data, setData, error, reload } = useFetch('/notifications/whatsapp/');
  const [busy, setBusy] = useState('');
  const call = async (body, kind) => {
    setBusy(kind);
    try { const r = await api.post('/notifications/whatsapp/', body); if (r.configured !== undefined) setData(r); toast.success(body.test ? r.detail : body.enabled ? 'WhatsApp updates are on.' : 'WhatsApp updates are off.'); }
    catch (e) { toast.error(e.message); } finally { setBusy(''); }
  };
  if (error) return <ErrorBox error={error} retry={reload} />;
  if (!data) return <Skeleton />;
  if (!data.configured) return <p className="muted small">WhatsApp updates are not switched on for this site yet. You will still get in-app and email updates.</p>;
  return (
    <div className="stack">
      <p className="muted small" style={{ margin: 0 }}>{data.phone ? `Updates go to ${data.phone}. Change the number under your profile details.` : 'Add a phone number to your profile to use this.'}</p>
      {data.worker_online === false && <p className="small" style={{ margin: 0, color: 'var(--magenta)' }}>The WhatsApp sender is offline at the moment. Messages wait and are sent when it is back.</p>}
      <div className="row">
        {data.enabled ? <Button variant="ghost" loading={busy === 'off'} onClick={() => call({ enabled: false }, 'off')}>Turn off</Button> : <Button variant="primary" loading={busy === 'on'} disabled={!data.phone} onClick={() => call({ enabled: true }, 'on')}>Turn on</Button>}
        {data.enabled && <Button variant="ghost" loading={busy === 'test'} onClick={() => call({ test: true }, 'test')}>Send a test message</Button>}
      </div>
    </div>
  );
}

function EmailToggle() {
  const toast = useToast();
  const { data, setData, loading } = useFetch('/email/prefs/');
  const [busy, setBusy] = useState(false);
  if (loading || !data) return <Skeleton h="2.5rem" />;
  const flip = async () => {
    setBusy(true);
    try { setData(await api.post('/email/prefs/', { announcements: !data.announcements })); toast.success(data.announcements ? 'Announcement emails are off.' : 'Announcement emails are on.'); }
    catch (err) { toast.error(err.message); } finally { setBusy(false); }
  };
  return (
    <div className="stack">
      <p className="muted small" style={{ margin: 0 }}>{data.email ? `Sent to ${data.email}.` : 'Add an email address to your profile details to get these.'}</p>
      <div><Button variant={data.announcements ? 'ghost' : 'primary'} loading={busy} onClick={flip}>{data.announcements ? 'Turn off' : 'Turn on'}</Button></div>
    </div>
  );
}

export default function Profile() {
  useTitle('Profile');
  const { user, setUser } = useAuth();
  const { config } = useConfig();
  const toast = useToast();
  const f = useForm({ first_name: user.first_name, last_name: user.last_name, email: user.email, phone_number: user.phone_number, station: user.station?.id || '' });
  const pw = useForm({ old_password: '', new_password: '' });
  const [busy, setBusy] = useState(false);
  const [pwBusy, setPwBusy] = useState(false);

  const save = async (e) => {
    e.preventDefault(); setBusy(true); f.setErrors({});
    try { const u = await api.patch('/auth/me/', f.values); setUser(u); toast.success('Profile updated.'); }
    catch (err) { f.setErrors({ [err.field || '_']: err.message }); toast.error(err.message); } finally { setBusy(false); }
  };
  const changePw = async (e) => {
    e.preventDefault(); setPwBusy(true);
    try { const r = await api.post('/auth/change-password/', pw.values); tokenStore.set(r.token); pw.setValues({ old_password: '', new_password: '' }); toast.success('Password changed.'); }
    catch (err) { toast.error(err.message); } finally { setPwBusy(false); }
  };

  return (
    <div className="wrap page">
      <PageHead title="Profile" sub={`Signed in as ${user.username} (${user.role})`} />
      <div className="grid cols-2">
        <form className="panel" onSubmit={save}>
          <h2>Your details</h2>
          <div className="grid cols-2">
            <Field label="First name"><input {...f.bind('first_name')} /></Field>
            <Field label="Last name"><input {...f.bind('last_name')} /></Field>
          </div>
          <Field label="Email" error={f.errors.email}><input type="email" {...f.bind('email')} /></Field>
          <Field label="Phone number" hint="Used for delivery and order updates."><input {...f.bind('phone_number')} inputMode="tel" /></Field>
          <Field label="Preferred station"><select {...f.bind('station')}><option value="">No preference</option>{config?.stations.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
          <Button variant="primary" loading={busy} type="submit">Save changes</Button>
        </form>
        <div className="stack-lg">
          <form className="panel" onSubmit={changePw}>
            <h2>Change password</h2>
            <Field label="Current password"><input type="password" {...pw.bind('old_password')} autoComplete="current-password" required /></Field>
            <Field label="New password" hint="At least 8 characters."><input type="password" {...pw.bind('new_password')} autoComplete="new-password" minLength={8} required /></Field>
            <Button loading={pwBusy} type="submit">Change password</Button>
          </form>
          <section className="panel stack"><h2>Alerts</h2><p className="muted">Get a phone alert when your order is ready, even with the site closed.</p><PushToggle /></section>
          <section className="panel stack"><h2>Announcement emails</h2><p className="muted">News from PrintHub, like new stations or opening times. Order and payment emails always arrive.</p><EmailToggle /></section>
          {(user.role === 'admin' || user.role === 'agent' || user.is_admin || user.is_agent) && <TelegramCard />}
          <section className="panel stack"><h2>WhatsApp updates</h2><p className="muted">Get order updates on WhatsApp: payment approved, ready to collect, delays.</p><WhatsAppToggle /></section>
        </div>
      </div>
    </div>
  );
}
