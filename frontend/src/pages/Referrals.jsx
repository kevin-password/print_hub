import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Badge, Button, Empty, ErrorBox, PageHead, Skeleton, Stat } from '../components/ui';
import { dateOnly, ugx } from '../lib/format';
import { useFetch, useTitle } from '../lib/hooks';
import { useToast } from '../lib/store';
import { shareCard } from '../lib/shareCard';

export default function Referrals() {
  useTitle('Referrals');
  const toast = useToast();
  const { data, loading, error, reload } = useFetch('/referrals/');
  const [copied, setCopied] = useState('');
  const care = useFetch('/care/mine/');
  if (loading && !data) return <div className="wrap page"><Skeleton n={3} /></div>;
  if (error && !data) return <div className="wrap page"><ErrorBox error={error} retry={reload} /></div>;
  const copy = async (text, what) => { try { await navigator.clipboard.writeText(text); setCopied(what); setTimeout(() => setCopied(''), 2000); } catch { toast.info(text); } };
  const share = () => {
    const text = `Print on campus with PrintHub. Join with my link and we both get a bonus: ${data.link}`;
    if (navigator.share) navigator.share({ title: 'PrintHub', text, url: data.link }).catch(() => {});
    else window.open(`https://wa.me/?text=${encodeURIComponent(text)}`, '_blank', 'noopener');
  };
  const b = data.bonus_stats;
  const cardShare = () => shareCard({ kicker: 'Print smart, help a child', headline: 'Join PrintHub and we both win', body: 'Print on campus, pay with mobile money, and every friend you bring helps children in Kabale learn.' }, { text: 'Print on campus with PrintHub. Join with my link and we both get a bonus:', url: data.link });
  return (
    <div className="wrap page stack-lg">
      <PageHead title="Invite friends, get printing credit" sub={`You earn ${ugx(data.amounts.referrer)} for every friend who joins. They get ${ugx(data.amounts.referee)}.`} />
      <section className="panel stack">
        <div className="grid cols-2">
          <div><div className="label">Your code</div><div className="row"><span style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: '1.8rem' }}>{data.code}</span><Button size="sm" variant="ghost" onClick={() => copy(data.code, 'code')}>{copied === 'code' ? 'Copied' : 'Copy code'}</Button></div></div>
          <div><div className="label">Your link</div><div className="row"><input readOnly value={data.link} onFocus={(e) => e.target.select()} aria-label="Referral link" style={{ flex: 1 }} /><Button size="sm" variant="ghost" onClick={() => copy(data.link, 'link')}>{copied === 'link' ? 'Copied' : 'Copy'}</Button></div></div>
        </div>
        <div className="row"><Button variant="primary" onClick={share}>Share with friends</Button><Button variant="ghost" onClick={cardShare}>Share as a picture</Button></div>
      </section>
      {care.data && (
        <section className="panel care-roundup">
          <span><strong>Your invites help children.</strong> <span className="muted small">When a friend you invited pays for their first print, PrintHub gives UGX 200 to the children in Kabale in your name.</span><br />
            <span className="small">{care.data.invite_count > 0 ? `So far ${care.data.invite_count} friend${care.data.invite_count === 1 ? '' : 's'} printed, which is ${ugx(care.data.invites)} in your name.` : 'No friend has printed yet.'}{care.data.given > 0 ? ` You have also given ${ugx(care.data.given)} yourself.` : ''}</span></span>
          <Link className="btn ghost sm" to="/cares">See the fund</Link>
        </section>
      )}
      <div className="grid cols-4">
        <Stat value={data.stats.total_referrals} label="Friends referred" tone="cyan" />
        <Stat value={ugx(b.available)} label="Bonus available" tone="green" />
        <Stat value={ugx(b.total_used)} label="Bonus used" tone="yellow" />
        <Stat value={ugx(b.total_earned)} label="Earned in total" tone="magenta" />
      </div>
      <div className="grid cols-2">
        <section><h2>Friends</h2>
          {data.recent_referrals.length === 0 ? <Empty title="No referrals yet">Share your link to start earning.</Empty> : (
            <div className="table-wrap"><table><thead><tr><th>Friend</th><th>Joined</th><th>Status</th></tr></thead><tbody>{data.recent_referrals.map((r) => <tr key={r.id}><td>{r.referee}</td><td>{dateOnly(r.created_at)}</td><td><Badge status={r.status === 'completed' ? 'completed' : 'info'}>{r.status_display}</Badge></td></tr>)}</tbody></table></div>)}
        </section>
        <section><h2>Bonuses</h2>
          {data.recent_bonuses.length === 0 ? <Empty title="No bonuses yet" /> : (
            <div className="table-wrap"><table><thead><tr><th>For</th><th className="num">Amount</th><th>State</th></tr></thead><tbody>{data.recent_bonuses.map((x) => <tr key={x.id}><td>{x.description}<div className="faint small">Expires {dateOnly(x.expires_at)}</div></td><td className="num">{ugx(x.amount)}</td><td><Badge status={x.is_used ? 'paid' : x.is_valid ? 'info' : 'cancelled'}>{x.is_used ? 'Used' : x.is_valid ? 'Available' : 'Expired'}</Badge></td></tr>)}</tbody></table></div>)}
        </section>
      </div>
    </div>
  );
}
