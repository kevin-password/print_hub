import { useState } from 'react';
import { Badge, Button, Empty, ErrorBox, PageHead, Skeleton, Tabs } from '../components/ui';
import { api } from '../lib/api';
import { dateTime } from '../lib/format';
import { useFetch, useTitle } from '../lib/hooks';
import { useToast } from '../lib/store';

const KIND = { crash: 'Screen crash', promise: 'Background error', api: 'Server error' };

export default function AdminErrors() {
  useTitle('Errors from browsers');
  const toast = useToast();
  const [tab, setTab] = useState('open');
  const { data, loading, error, reload } = useFetch('/staff/client-errors/', { status: tab === 'all' ? 'all' : '' });
  const [openId, setOpenId] = useState(null);
  const act = async (id, action) => { try { await api.post(`/staff/client-errors/${id}/`, { action }); reload(); } catch (e) { toast.error(e.message); } };
  if (error) return <div className="wrap page"><ErrorBox error={error} retry={reload} /></div>;
  return (
    <div className="wrap page stack-lg">
      <PageHead title="Errors from browsers" sub="Problems people hit on their phones. The same problem on the same page is one line with a count." />
      <Tabs value={tab} onChange={setTab} tabs={[{ value: 'open', label: `Open${data ? ` (${data.open})` : ''}` }, { value: 'all', label: 'All' }]} />
      {loading && !data ? <Skeleton n={3} /> : data.results.length === 0 ? <Empty title="No errors">Nothing has been reported. That is good news.</Empty> : (
        <div className="stack">{data.results.map((e) => (
          <div key={e.id} className="panel stack">
            <div className="row between"><strong style={{ overflowWrap: 'anywhere' }}>{e.message}</strong><Badge kind={e.resolved ? 'ok' : 'warn'}>{e.resolved ? 'Resolved' : `${e.count} time${e.count === 1 ? '' : 's'}`}</Badge></div>
            <div className="muted small">{KIND[e.kind]} on <strong>{e.page || 'unknown page'}</strong>{e.source ? `, from ${e.source}` : ''}. Last seen {dateTime(e.last_seen)}{e.user ? ` by ${e.user}` : ''}.</div>
            <div className="row">
              <Button size="sm" variant="ghost" onClick={() => setOpenId(openId === e.id ? null : e.id)}>{openId === e.id ? 'Hide details' : 'Details'}</Button>
              {e.resolved ? <Button size="sm" variant="ghost" onClick={() => act(e.id, 'reopen')}>Reopen</Button> : <Button size="sm" variant="primary" onClick={() => act(e.id, 'resolve')}>Mark fixed</Button>}
              <Button size="sm" variant="ghost" onClick={() => act(e.id, 'delete')}>Delete</Button>
            </div>
            {openId === e.id && <pre className="small" style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', margin: 0 }}>{`Device: ${e.device}\nBuild: ${e.build}\nFirst seen: ${dateTime(e.first_seen)}\n\n${e.stack || 'No stack was recorded.'}`}</pre>}
          </div>))}</div>
      )}
    </div>
  );
}
