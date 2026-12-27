import { useState } from 'react';
import { Button, ErrorBox, PageHead, Skeleton } from '../components/ui';
import TelegramCard from '../components/TelegramCard';
import { api } from '../lib/api';
import { useFetch, useTitle } from '../lib/hooks';
import { useToast } from '../lib/store';

export default function AdminTelegram() {
  useTitle('Telegram alerts');
  const toast = useToast();
  const { data, error, reload } = useFetch('/telegram/status/');
  const [code, setCode] = useState(null);       // { label, command }
  const [busy, setBusy] = useState('');
  if (error) return <div className="wrap page"><ErrorBox error={error} retry={reload} /></div>;
  if (!data) return <div className="wrap page"><Skeleton n={3} /></div>;
  const run = async (what, fn) => { setBusy(what); try { await fn(); } catch (e) { toast.error(e.message); } finally { setBusy(''); } };
  const connect = () => run('setup', async () => { const r = await api.post('/telegram/setup/'); toast.success(r.detail); reload(); });
  const getCode = (label, body) => run(label, async () => { const r = await api.post('/telegram/chat-code/', body); setCode({ label, command: r.command }); });
  const remove = (id) => run(`rm${id}`, async () => { await api.post('/telegram/chat-remove/', { id }); reload(); });
  return (
    <div className="wrap page stack-lg">
      <PageHead title="Telegram alerts" sub="Order, payment and problem alerts for your team, with buttons that work." />
      <TelegramCard />
      {!data.configured ? (
        <section className="panel stack"><h2>Switch it on</h2>
          <ol style={{ margin: 0, paddingLeft: '1.2rem' }}>
            <li>In Telegram, open <strong>@BotFather</strong>, send <code>/newbot</code>, and choose a name.</li>
            <li>It gives you a token. Add it on Render as <code>TELEGRAM_BOT_TOKEN</code>. Type it there yourself and never share it.</li>
            <li>Redeploy, then come back to this page.</li>
          </ol></section>
      ) : (
        <>
          <section className="panel stack"><h2>Connect the bot</h2>
            <p className="muted" style={{ margin: 0 }}>Bot: <strong>@{data.bot || '...'}</strong>. Press this once after adding the token, and again if you ever change the site address.</p>
            <div><Button variant="primary" loading={busy === 'setup'} onClick={connect}>Connect bot to the site</Button></div></section>
          <section className="panel stack"><h2>Station groups</h2>
            <p className="muted" style={{ margin: 0 }}>Make a Telegram group for a station, add the bot and the agents, then press Get code and send the command in that group. You must have linked your own Telegram above first.</p>
            {data.stations.map((s) => (
              <div key={s.id} className="row between"><span><strong>{s.name}</strong> <span className="muted small">{s.group ? `Group: ${s.group}` : 'No group yet'}</span></span>
                <span className="row">{s.chat_id ? <Button size="sm" variant="ghost" loading={busy === `rm${s.chat_id}`} onClick={() => remove(s.chat_id)}>Unlink</Button> : null}<Button size="sm" variant="ghost" loading={busy === s.name} onClick={() => getCode(s.name, { kind: 'station', station_id: s.id })}>Get code</Button></span></div>))}</section>
          <section className="panel stack"><h2>Admin group</h2>
            <p className="muted" style={{ margin: 0 }}>Payments to check and reported problems go here, and to each linked admin.</p>
            {data.admin_groups.map((g) => <div key={g.id} className="row between"><span>{g.title}</span><Button size="sm" variant="ghost" onClick={() => remove(g.id)}>Unlink</Button></div>)}
            <div><Button size="sm" variant="ghost" loading={busy === 'Admin group'} onClick={() => getCode('Admin group', { kind: 'admin' })}>Get code</Button></div></section>
          {code && <section className="panel stack" style={{ background: 'var(--amber, #fff4dc)' }}><h2>{code.label}</h2><p style={{ margin: 0 }}>Send this exact message in the group within 15 minutes:</p><p style={{ fontSize: '1.4rem', fontWeight: 800, margin: 0 }}>{code.command}</p></section>}
        </>
      )}
    </div>
  );
}
