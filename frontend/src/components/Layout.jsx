import { useEffect, useRef, useState } from 'react';
import { Link, NavLink, Navigate, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { api } from '../lib/api';
import { mapLink } from '../lib/links';
import { displayName, timeAgo } from '../lib/format';
import { alertPermission, alertsSupported, enableAlerts, showSystemNotification } from '../lib/push';
import { useAuth, useConfig, useToast } from '../lib/store';
import ChatWidget from './ChatWidget';
import ErrorBoundary from './ErrorBoundary';
import OfflineSync from './OfflineSync';
import { LangSwitch, useT } from '../lib/i18n';
import { Loading, Logo, Wordmark } from './ui';

export function RequireAuth({ roles, children }) {
  const { user, ready } = useAuth();
  const loc = useLocation();
  if (!ready) return <Loading />;
  if (!user) return <Navigate to={`/auth/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />;
  if (roles && !roles.some((r) => (r === 'admin' ? user.is_admin : r === 'agent' ? user.is_agent : r === 'client' ? true : user.role === r))) {
    return <div className="wrap page"><div className="alert error">You do not have access to this page.</div></div>;
  }
  return children;
}

function Banners() {
  const { config } = useConfig();
  const { pathname } = useLocation();
  if (!config) return null;
  const a = config.announcement;
  const showAnn = a && (pathname !== '/' || a.show_on_home);
  return (
    <>
      {config.system.is_paused && (
        <div className="banner system" role="status">Order timers are paused: {config.system.pause_reason || 'maintenance in progress'}.</div>
      )}
      {showAnn && <div className={`banner ${a.color}`} role="status"><strong>{a.title}: </strong>{a.message}</div>}
    </>
  );
}

function useClickAway(ref, fn) {
  useEffect(() => {
    const h = (e) => { if (ref.current && !ref.current.contains(e.target)) fn(); };
    document.addEventListener('mousedown', h);
    return () => document.removeEventListener('mousedown', h);
  }, [ref, fn]);
}

function AlertsPrompt() {
  const { config } = useConfig();
  const toast = useToast();
  const [hidden, setHidden] = useState(() => { try { return !!localStorage.getItem('ph_alerts_dismissed'); } catch { return false; } });
  const [busy, setBusy] = useState(false);
  if (hidden || !alertsSupported() || alertPermission() !== 'default') return null;
  const dismiss = () => { try { localStorage.setItem('ph_alerts_dismissed', '1'); } catch { /* ignore */ } setHidden(true); };
  const turnOn = async () => {
    setBusy(true);
    try { const r = await enableAlerts(config); toast.success(r.push ? 'Alerts are on. We will notify you even when the site is closed.' : 'Alerts are on while PrintHub is open in your browser.'); setHidden(true); }
    catch (e) { toast.error(e.message); dismiss(); } finally { setBusy(false); }
  };
  return (
    <div className="alerts-prompt"><div className="wrap row between">
      <span><strong>Get an alert when your order is ready.</strong> <span className="muted">We only send order updates.</span></span>
      <span className="row"><button className="btn primary sm" onClick={turnOn} disabled={busy}>Turn on alerts</button><button className="btn ghost sm" onClick={dismiss}>Not now</button></span>
    </div></div>
  );
}

function UserMenu() {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const [data, setData] = useState({ unread_count: 0, items: [] });
  const ref = useRef(null);
  const nav = useNavigate();
  const { t } = useT();
  const toast = useToast();
  const seen = useRef(null);
  useClickAway(ref, () => setOpen(false));
  const close = () => setOpen(false);
  const load = () => api.get('/notifications/summary/').then((d) => {
    setData(d);
    if (seen.current === null) { seen.current = new Set(d.items.map((n) => n.id)); return; } // first load: nothing is "new"
    d.items.filter((n) => !seen.current.has(n.id)).forEach((n) => {
      seen.current.add(n.id);
      if (alertPermission() === 'granted' && document.hidden) showSystemNotification({ id: n.id, title: n.title, body: n.message, url: mapLink(n.link) });
      else if (!document.hidden) toast.info(n.title);
    });
  }).catch(() => {});
  useEffect(() => {
    load();
    const id = setInterval(load, 20000);
    const onShow = () => { if (!document.hidden) load(); };
    document.addEventListener('visibilitychange', onShow);
    return () => { clearInterval(id); document.removeEventListener('visibilitychange', onShow); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const openItem = (n) => {
    close();
    api.post(`/notifications/${n.id}/read/`).then(load).catch(() => {});
    const to = mapLink(n.link);
    if (to) nav(to);
  };
  const readAll = () => api.post('/notifications/read-all/').then(load);
  const unread = data.unread_count;
  return (
    <div className="menu" ref={ref}>
      <button className="btn ghost" aria-label={`Account and notifications, ${unread} unread`} aria-expanded={open} onClick={() => { setOpen(!open); if (!open) load(); }}>
        <span className="avatar" aria-hidden="true">{displayName(user).slice(0, 1).toUpperCase()}</span>
        <span className="uname">{displayName(user)}</span>
        {unread > 0 && <span className="dot-badge">{unread > 9 ? '9+' : unread}</span>}
      </button>
      {open && (
        <div className="menu-pop">
          <div className="who"><strong>{user.full_name}</strong><div className="muted small">{user.email} ({user.role})</div></div>
          <div className="row between" style={{ padding: '.3rem .7rem' }}><strong className="small">{t('nav.notifications')}</strong>{unread > 0 && <button style={{ width: 'auto', padding: 0 }} className="small" onClick={readAll}>{t('nav.markread')}</button>}</div>
          {data.items.length === 0 && <div className="muted small" style={{ padding: '.3rem .7rem .6rem' }}>{t('nav.caughtup')}</div>}
          {data.items.slice(0, 4).map((n) => (
            <button key={n.id} onClick={() => openItem(n)}>
              <strong className="small">{n.title}</strong>
              <div className="muted small">{n.message}</div>
              <div className="faint small">{timeAgo(n.created_at)}</div>
            </button>
          ))}
          <Link to="/notifications" onClick={close}>{t('nav.allnotifs')}</Link>
          <div style={{ borderTop: '1px solid var(--rule)', margin: '.3rem 0' }} />
          <Link to="/dashboard" onClick={close}>{t('nav.dashboard')}</Link>
          <Link to="/orders" onClick={close}>{t('nav.orders')}</Link>
          <Link to="/wallet" onClick={close}>{t('nav.wallet')}</Link>
          <Link to="/share" onClick={close}>Nearby share</Link>
          <Link to="/payments" onClick={close}>{t('nav.payments')}</Link>
          <Link to="/documents" onClick={close}>{t('nav.documents')}</Link>
          <Link to="/referrals" onClick={close}>{t('nav.referrals')}</Link>
          <Link to="/profile" onClick={close}>{t('nav.profile')}</Link>
          <button className="signout-item" onClick={async () => { close(); await logout(); nav('/'); }}>{t('nav.signout')}</button>
        </div>
      )}
    </div>
  );
}

function links(user, t) {
  if (!user) return [['/', t('nav.home'), true], ['/share', 'Nearby share'], ['/track', t('nav.track')], ['/documents/new', t('nav.docs')], ['/cares', 'PrintHub Cares']];
  if (user.is_admin) return [['/admin', 'Orders', true], ['/admin/payments', t('nav.payments')], ['/admin/finance', 'Finance'], ['/queue', 'Print queue'], ['/cashup', 'Cash-up'], ['/issues', 'Problems'], ['/admin/documents', t('nav.documents')], ['/admin/email', 'Email everyone'], ['/admin/outbox', 'Outbox'], ['/admin/cares', 'Cares fund'], ['/admin/errors', 'Errors'], ['/admin/telegram', 'Telegram'], ['/admin/settings', 'Settings'], ['/share', 'Nearby share'], ['/live-board', 'Live board']];
  if (user.is_agent) return [['/agent', 'Station orders', true], ['/earnings', 'Earnings'], ['/queue', 'Print queue'], ['/cashup', 'Cash-up'], ['/issues', 'Problems'], ['/share', 'Nearby share'], ['/live-board', 'Live board']];
  return [['/dashboard', t('nav.dashboard')], ['/upload', t('nav.new')], ['/orders', t('nav.orders')], ['/wallet', t('nav.wallet')], ['/share', 'Nearby share'], ['/documents', t('nav.documents')], ['/cares', 'PrintHub Cares']];
}

function Nav() {
  const { user, ready, logout } = useAuth();
  const { t } = useT();
  const navigate = useNavigate();
  const signOut = async () => { await logout(); navigate('/'); };
  const [open, setOpen] = useState(false);
  const loc = useLocation();
  useEffect(() => setOpen(false), [loc.pathname]);
  return (
    <header className="nav">
      <div className="wrap nav-in">
        <Link to={user ? (user.is_admin ? '/admin' : user.is_agent ? '/agent' : '/dashboard') : '/'} className="brand" aria-label="PrintHub"><Logo /> <Wordmark /></Link>
        <nav className={`nav-links ${open ? 'open' : ''}`} aria-label="Main">
          {links(user, t).map(([to, label, end]) => <NavLink key={to} to={to} end={!!end}>{label}</NavLink>)}
          {!user && <NavLink className="only-m" to="/auth/register">Create account</NavLink>}
          {user && <button className="nav-signout-m" onClick={signOut}>{t('nav.signout')}</button>}
          <div className="only-m" style={{ padding: '.5rem .75rem' }}><LangSwitch /></div>
        </nav>
        <div className="nav-end">
          <span className="lang-desktop"><LangSwitch /></span>
          {ready && user && <UserMenu />}
          {ready && user && <button className="btn ghost sm signout" onClick={signOut}>{t('nav.signout')}</button>}
          {ready && !user && <><Link to="/auth/login" className="btn ghost sm">{t('nav.signin')}</Link><Link to="/auth/register" className="btn primary sm cta-create">{t('nav.create')}</Link></>}
          <button className="btn ghost icon burger" aria-label="Menu" aria-expanded={open} onClick={() => setOpen(!open)}>
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M3 6h18M3 12h18M3 18h18"/></svg>
          </button>
        </div>
      </div>
    </header>
  );
}

function Footer() {
  const { config } = useConfig();
  return (
    <footer className="foot">
      <div className="wrap row">
        <div><strong><Wordmark /></strong><div>Printing for Kabale University students.</div></div>
        <div className="row" style={{ gap: '1.25rem' }}>
          <Link to="/share">Nearby share</Link>
          <Link to="/cares">PrintHub Cares</Link>
          <Link to="/track">Track an order</Link>
          <Link to="/documents/new">Document help</Link>
          {config?.stations?.length ? <span>{config.stations.length} pickup stations</span> : null}
        </div>
      </div>
    </footer>
  );
}

export default function Layout() {
  const { pathname } = useLocation();
  const { user } = useAuth();
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);
  useEffect(() => {
    // Copy each column heading onto its cells so tables can collapse into cards on phones.
    const label = () => document.querySelectorAll('.table-wrap table').forEach((tb) => {
      const heads = Array.from(tb.querySelectorAll('thead th')).map((h) => h.textContent.trim());
      tb.querySelectorAll('tbody tr').forEach((tr) => Array.from(tr.children).forEach((td, i) => {
        if (heads[i] && td.getAttribute('data-label') !== heads[i]) td.setAttribute('data-label', heads[i]);
      }));
    });
    label();
    const mo = new MutationObserver(label);
    mo.observe(document.getElementById('main') || document.body, { childList: true, subtree: true });
    return () => mo.disconnect();
  }, []);
  return (
    <>
      <a href="#main" className="sr-only">Skip to content</a>
      <Banners />
      <Nav />
      {user && <OfflineSync />}
      {user && <AlertsPrompt />}
      <main id="main"><ErrorBoundary resetKey={pathname}><Outlet /></ErrorBoundary></main>
      <Footer />
      {user && <ChatWidget />}
    </>
  );
}
