import { useEffect, useState } from 'react';
import { Button } from './ui';
import { api } from '../lib/api';
import { useFetch } from '../lib/hooks';
import { useToast } from '../lib/store';

/** Joins the PrintHub Telegram bot with one tap. Clients get order updates and can order from the chat; staff get order and payment alerts.
 *  `compact` shows a small dismissible banner (used on the dashboard) and hides itself once connected. */
export default function TelegramCard({ compact = false }) {
  const toast = useToast();
  const [watching, setWatching] = useState(false);
  const { data, reload } = useFetch('/telegram/status/', undefined, { poll: watching ? 3000 : undefined });
  const [busy, setBusy] = useState('');
  const [url, setUrl] = useState('');
  const [hidden, setHidden] = useState(() => { try { return localStorage.getItem('ph_tg_nudge') === '1'; } catch { return false; } });

  useEffect(() => { if (watching && data?.linked) { setWatching(false); setUrl(''); toast.success('Telegram is connected.'); } }, [data?.linked, watching]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!watching) return undefined; const t = setTimeout(() => setWatching(false), 180000); return () => clearTimeout(t); }, [watching]);

  if (!data) return null;
  if (compact && (!data.configured || data.linked || hidden)) return null;
  const run = async (what, fn) => { setBusy(what); try { await fn(); } catch (e) { toast.error(e.message); } finally { setBusy(''); } };
  const link = () => run('link', async () => {
    const r = await api.post('/telegram/link-code/');
    setUrl(r.url); setWatching(true);
    try { window.open(r.url, '_blank', 'noopener'); } catch { /* the button below still works */ }
  });
  const off = () => run('off', async () => { await api.post('/telegram/unlink/'); toast.success('Telegram is disconnected.'); setUrl(''); reload(); });
  const test = () => run('test', async () => { const r = await api.post('/telegram/test/'); toast.success(r.detail); });
  const dismiss = () => { try { localStorage.setItem('ph_tg_nudge', '1'); } catch { /* ignore */ } setHidden(true); };

  const open = url && (
    <div className="stack" style={{ gap: '.4rem' }}>
      <a className="btn primary" href={url} target="_blank" rel="noopener noreferrer">Open Telegram and tap Start</a>
      <span className="muted small">{watching ? 'Waiting for you to tap Start in Telegram…' : 'If nothing happened, tap the button again.'}</span>
    </div>
  );
  const pitch = data.staff
    ? 'Get a Telegram message for every new paid order, with buttons to start printing and to get the file.'
    : 'Get every order update on Telegram: paid, printing, ready with your pickup code. You can even send a file to the bot to order.';

  if (compact) {
    return (
      <section className="panel stack">
        <div><strong>Get your updates on Telegram</strong><div className="muted small">{pitch}</div></div>
        {open || <div className="row"><Button variant="primary" size="sm" loading={busy === 'link'} onClick={link}>Connect Telegram</Button><Button variant="ghost" size="sm" onClick={dismiss}>Not now</Button></div>}
      </section>
    );
  }
  return (
    <section className="panel stack">
      <h2>Telegram</h2>
      {!data.configured ? <p className="muted" style={{ margin: 0 }}>Telegram is not switched on for this site yet.</p> : data.linked ? (
        <>
          <p style={{ margin: 0 }}>Connected{data.username ? ` as @${data.username}` : ''}. {data.staff ? 'New orders for your station and payments to check arrive on Telegram.' : 'Your order updates arrive on Telegram, and WhatsApp stays quiet.'}{data.muted ? ' Messages are paused: send /unmute to the bot.' : ''}</p>
          <div className="row"><Button variant="ghost" size="sm" loading={busy === 'test'} onClick={test}>Send a test</Button><Button variant="ghost" size="sm" loading={busy === 'off'} onClick={off}>Disconnect</Button></div>
        </>
      ) : (
        <>
          <p className="muted" style={{ margin: 0 }}>{pitch}</p>
          {open || <div className="row"><Button variant="primary" size="sm" loading={busy === 'link'} onClick={link}>Connect Telegram</Button></div>}
        </>
      )}
    </section>
  );
}
