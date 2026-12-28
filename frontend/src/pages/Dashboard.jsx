import { Link } from 'react-router-dom';
import { useT } from '../lib/i18n';
import { Empty, ErrorBox, LinkButton, OrderTicket, PageHead, Skeleton, Stat } from '../components/ui';
import { useFetch, useTitle } from '../lib/hooks';
import { displayName, ugx } from '../lib/format';
import { useAuth } from '../lib/store';
import TelegramCard from '../components/TelegramCard';

export default function Dashboard() {
  useTitle('Dashboard');
  const { user } = useAuth();
  const { t } = useT();
  const { data, loading, error, reload } = useFetch('/dashboard/', null, { poll: 30000 });
  if (loading && !data) return <div className="wrap page"><Skeleton h="6rem" n={3} /></div>;
  if (error && !data) return <div className="wrap page"><ErrorBox error={error} retry={reload} /></div>;
  const s = data.stats;
  return (
    <div className="wrap page stack-lg">
      <PageHead title={`${t('hello')}, ${displayName(user)}`} sub={t('dash.sub')}>
        <LinkButton to="/upload" variant="primary">{t('dash.new')}</LinkButton>
      </PageHead>
      <TelegramCard compact />

      <div className="grid cols-4">
        <Stat value={s.total_orders} label={t('dash.placed')} tone="cyan" />
        <Stat value={s.active_orders} label={t('dash.progress')} tone="magenta" />
        <Stat value={s.completed_orders} label={t('dash.collected')} tone="green" />
        <Stat value={ugx(s.total_spent)} label={t('dash.spent')} tone="yellow" />
      </div>

      {data.loyalty && (
        <section className={`panel loyalty ${data.loyalty.available ? 'is-ready' : ''}`}>
          <div className="row between"><h2 style={{ margin: 0 }}>{data.loyalty.available ? 'You have a free print' : 'Free print rewards'}</h2>
            <span className="muted small">{data.loyalty.available ? `Worth up to ${ugx(data.loyalty.reward_cap)}` : `${data.loyalty.target - data.loyalty.progress} more to go`}</span></div>
          <div className="dots" role="img" aria-label={`${data.loyalty.progress} of ${data.loyalty.target} orders collected`}>
            {Array.from({ length: data.loyalty.target }).map((_, i) => <i key={i} className={i < data.loyalty.progress ? 'on' : ''} />)}
          </div>
          <p className="muted small" style={{ margin: 0 }}>{data.loyalty.available ? 'Tick "use my free print" on your next order.' : 'Every 10th collected order earns a free print.'}</p>
        </section>
      )}

      {data.awaiting_payment.length > 0 && (
        <section>
          <h2>{t('dash.awaiting')}</h2>
          <div className="tickets">
            {data.awaiting_payment.map((o) => (
              <OrderTicket key={o.id} order={o} to={`/orders/${o.id}`}>
                <Link className="btn primary sm" to={`/orders/${o.id}/pay`}>Pay {ugx(o.total_price)}</Link>
              </OrderTicket>
            ))}
          </div>
        </section>
      )}

      <section>
        <div className="panel-title"><h2>{t('dash.recent')}</h2><Link to="/orders">{t('dash.all')}</Link></div>
        {data.recent_orders.length === 0
          ? <Empty title="No orders yet" action={<LinkButton to="/upload" variant="primary">Place your first order</LinkButton>}>Upload a document and it will show up here.</Empty>
          : <div className="tickets">{data.recent_orders.map((o) => <OrderTicket key={o.id} order={o} to={`/orders/${o.id}`} />)}</div>}
      </section>

      {data.referral_balance > 0 && (
        <div className="panel flat row between">
          <div><strong>You have {ugx(data.referral_balance)} in referral bonuses.</strong><div className="muted small">Tick "use my referral bonus" when you place your next order.</div></div>
          <LinkButton to="/referrals" variant="ghost">View bonuses</LinkButton>
        </div>
      )}
    </div>
  );
}
