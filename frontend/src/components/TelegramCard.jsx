import { useState } from 'react';
import { Button } from './ui';
import { api } from '../lib/api';
import { useFetch } from '../lib/hooks';
import { useToast } from '../lib/store';

/** Lets an agent or admin connect their own Telegram so order and payment alerts reach them. */
export default function TelegramCard() {
  const toast = useToast();
  const { data, reload } = useFetch('/telegram/status/');
  const [busy, setBusy] = useState('');
  if (!data) return null;
  const run = async (what, fn) => { setBusy(what); try { await fn(); } catch (e) { toast.error(e.message); } finally { setBusy(''); } };
  const link = () => run('link', async () => { const r = await api.post('/telegram/link-code/'); window.open(r.url, '_blank', 'noopener'); toast.info('Telegram opened. Press Start there, then come back and press Refresh.'); });
  const off = () => run('off', async () => { await api.post('/telegram/unlink/'); toast.success('Telegram alerts are off.'); reload(); });
  const test = () => run('test', async () => { const r = await api.post('/telegram/test/'); toast.success(r.detail); });
  return (
    <section className="panel stack">
      <h2>Telegram alerts</h2>
      {!data.configured ? <p className="muted" style={{ margin: 0 }}>Telegram is not switched on for this site yet. An admin needs to add the bot first.</p> : data.linked ? (
        <>
          <p style={{ margin: 0 }}>Linked{data.username ? ` as @${data.username}` : ''}. New orders for your station and payments to check arrive on Telegram.</p>
          <div className="row"><Button variant="ghost" size="sm" loading={busy === 'test'} onClick={test}>Send a test</Button><Button variant="ghost" size="sm" loading={busy === 'off'} onClick={off}>Switch off</Button></div>
        </>
      ) : (
        <>
          <p className="muted" style={{ margin: 0 }}>Get a Telegram message for every new paid order, with a button to start printing.</p>
          <div className="row"><Button variant="primary" size="sm" loading={busy === 'link'} onClick={link}>Link Telegram</Button><Button variant="ghost" size="sm" onClick={reload}>Refresh</Button></div>
        </>
      )}
    </section>
  );
}
