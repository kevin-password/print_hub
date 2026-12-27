import { useState } from 'react';
import { Badge, Button, ErrorBox, Field, PageHead, Skeleton, Stat, Tabs } from '../components/ui';
import { api } from '../lib/api';
import { dateOnly, dateTime, ugx } from '../lib/format';
import { useFetch, useForm, useTitle } from '../lib/hooks';
import { useToast } from '../lib/store';
import { shrinkPhoto } from '../lib/photo';

const today = () => new Date().toISOString().slice(0, 10);

function PhotoPick({ value, onChange, label = 'Photo (optional)' }) {
  const toast = useToast();
  const pick = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try { onChange(await shrinkPhoto(file)); } catch (err) { toast.error(err.message); }
  };
  return (
    <Field label={label}>
      <input type="file" accept="image/*" onChange={pick} />
      {value && <div className="row" style={{ marginTop: '.4rem' }}><img src={value} alt="Preview" style={{ maxWidth: '8rem', borderRadius: 8 }} /><Button type="button" size="sm" variant="ghost" onClick={() => onChange('')}>Remove</Button></div>}
    </Field>
  );
}

function useAct(reload) {
  const toast = useToast();
  return async (body, ok) => {
    try { const r = await api.post('/care/admin/act/', body); toast.success(ok || r.detail); reload(); return true; }
    catch (e) { toast.error(e.message); return e; }
  };
}

function Gifts({ d, act }) {
  const f = useForm({ amount: '', name: '', school_id: '' });
  return (
    <div className="stack-lg">
      {d.pledged.length > 0 && (
        <section className="stack">
          <h2>PrintHub pledges to pay in ({ugx(d.pledged.reduce((a, g) => a + g.amount, 0))})</h2>
          <p className="muted small" style={{ margin: 0 }}>Each time a referred friend pays for their first order, PrintHub pledges a small gift in the referrer's name. It counts as raised only after you put the money into the fund and press the button.</p>
          {d.pledged.map((g) => (
            <div key={g.id} className="panel row between"><span>{ugx(g.amount)} for {g.name}. <span className="muted small">{g.note}</span></span><Button size="sm" variant="primary" onClick={() => act({ action: 'pledge_paid', id: g.id })}>Paid into the fund</Button></div>))}
        </section>
      )}
      <section className="stack">
        <h2>Waiting for you to confirm</h2>
        {d.pending.length === 0 ? <p className="muted">Nothing waiting.</p> : d.pending.map((g) => (
          <div key={g.id} className="panel stack">
            <div className="row between"><strong>{ugx(g.amount)} from {g.name || 'a friend'}</strong><Badge kind="warn">{g.method.toUpperCase()}</Badge></div>
            <div className="muted small">Phone {g.phone}, transaction {g.transaction_id}{g.school ? `, for ${g.school}` : ''}. {dateTime(g.created_at)}</div>
            {g.message && <div className="small" style={{ overflowWrap: 'anywhere' }}>{g.message}</div>}
            <div className="row"><Button size="sm" variant="primary" onClick={() => act({ action: 'confirm', id: g.id })}>Confirm, money received</Button><Button size="sm" variant="ghost" onClick={() => act({ action: 'reject', id: g.id })}>Reject</Button></div>
          </div>
        ))}
      </section>
      <section className="panel stack" style={{ maxWidth: '32rem' }}>
        <h2>Record a cash gift</h2>
        <Field label="Amount (UGX)"><input type="number" min="1" {...f.bind('amount')} /></Field>
        <Field label="From"><input {...f.bind('name')} /></Field>
        <Field label="For"><select {...f.bind('school_id')}><option value="">Wherever needed</option>{d.schools.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
        <div><Button variant="primary" disabled={!f.values.amount} onClick={async () => { if (await act({ action: 'cash', ...f.values }) === true) f.setValues({ amount: '', name: '', school_id: '' }); }}>Save cash gift</Button></div>
      </section>
      <section className="stack"><h2>Recent gifts</h2>
        <div className="table-wrap"><table><thead><tr><th>When</th><th>From</th><th>Amount</th><th>How</th><th>Status</th></tr></thead>
          <tbody>{d.donations.map((g) => <tr key={g.id}><td data-label="When">{dateOnly(g.created_at)}</td><td data-label="From">{g.name || g.user || '-'}{g.school ? `, ${g.school}` : ''}</td><td data-label="Amount">{ugx(g.amount)}</td><td data-label="How">{g.source === 'roundup' ? 'Round up' : g.method}</td><td data-label="Status"><Badge kind={g.status === 'confirmed' ? 'ok' : 'bad'}>{g.status}</Badge></td></tr>)}</tbody></table></div>
      </section>
    </div>
  );
}

function Spending({ d, act }) {
  const f = useForm({ spent_on: today(), amount: '', category: 'books', description: '', school_id: '', receipt: '', receipt_photo: '' });
  const [errors, setErrors] = useState({});
  const save = async () => {
    const r = await act({ action: 'spend', ...f.values });
    if (r === true) { f.setValues({ ...f.values, amount: '', description: '', receipt: '', receipt_photo: '' }); setErrors({}); }
    else if (r?.errors) setErrors(r.errors);
  };
  return (
    <div className="stack-lg">
      <section className="panel stack" style={{ maxWidth: '32rem' }}>
        <h2>Record spending</h2>
        <Field label="Date" error={errors.spent_on}><input type="date" {...f.bind('spent_on')} /></Field>
        <Field label="Amount (UGX)" error={errors.amount}><input type="number" min="1" {...f.bind('amount')} /></Field>
        <Field label="What for" error={errors.description}><input maxLength={200} {...f.bind('description')} /></Field>
        <Field label="Type"><select {...f.bind('category')}>{d.categories.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}</select></Field>
        <Field label="School (optional)"><select {...f.bind('school_id')}><option value="">None</option>{d.schools.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
        <Field label="Receipt number or photo link" hint="Donors trust a fund more when every spend has a receipt. Keep the paper receipt safe."><input maxLength={200} {...f.bind('receipt')} /></Field>
        <PhotoPick label="Photo of the receipt (cover phone numbers and names first)" value={f.values.receipt_photo} onChange={(v) => f.set('receipt_photo', v)} />
        {errors.receipt_photo && <div className="alert error">{errors.receipt_photo}</div>}
        <div><Button variant="primary" onClick={save}>Save spending</Button></div>
      </section>
      <div className="table-wrap"><table><thead><tr><th>Date</th><th>What</th><th>Amount</th><th>Receipt</th><th /></tr></thead>
        <tbody>{d.spending.map((x) => <tr key={x.id}><td data-label="Date">{dateOnly(x.spent_on)}</td><td data-label="What">{x.description}<div className="muted small">{x.category_label}{x.school ? `, ${x.school}` : ''}</div></td><td data-label="Amount">{ugx(x.amount)}</td><td data-label="Receipt">{x.receipt || x.has_photo ? <>{x.receipt}{x.has_photo && <> <a href={`/api/v1/care/photo/receipt/${x.id}/`} target="_blank" rel="noopener">Photo</a></>}</> : <span className="bad">Missing</span>}</td><td><Button size="sm" variant="ghost" onClick={() => window.confirm('Remove this line?') && act({ action: 'delete_spend', id: x.id })}>Remove</Button></td></tr>)}</tbody></table></div>
    </div>
  );
}

function SchoolForm({ s, act, onClose }) {
  const f = useForm({ id: s?.id, name: s?.name || '', place: s?.place || '', pupils: s?.pupils || '', needs: s?.needs || '', goal: s?.goal || '', active: s ? s.active : true });
  return (
    <div className="panel stack">
      <Field label="School name"><input {...f.bind('name')} /></Field>
      <Field label="Village or town"><input {...f.bind('place')} /></Field>
      <Field label="Number of pupils"><input type="number" min="0" {...f.bind('pupils')} /></Field>
      <Field label="What it needs"><input maxLength={300} {...f.bind('needs')} /></Field>
      <Field label="Goal (UGX)"><input type="number" min="0" {...f.bind('goal')} /></Field>
      <label className="check"><input type="checkbox" checked={f.values.active} onChange={(e) => f.set('active', e.target.checked)} /><span>Show on the public page</span></label>
      <div className="row"><Button variant="primary" disabled={!f.values.name.trim()} onClick={async () => { if (await act({ action: 'school', ...f.values }, 'School saved.') === true) onClose(); }}>Save school</Button><Button variant="ghost" onClick={onClose}>Cancel</Button></div>
    </div>
  );
}

function Schools({ d, act }) {
  const [edit, setEdit] = useState(null);
  return (
    <div className="stack-lg">
      <div><Button variant="primary" onClick={() => setEdit({})}>Add a school</Button></div>
      {edit && <SchoolForm key={edit.id || 'new'} s={edit.id ? edit : null} act={act} onClose={() => setEdit(null)} />}
      <div className="grid cols-3">{d.schools.map((s) => (
        <div key={s.id} className="panel stack"><strong>{s.name}</strong>
          <div className="muted small">{s.place} {s.pupils ? `, ${s.pupils} pupils` : ''} {s.active ? '' : ', hidden'}</div>
          <div>{ugx(s.raised)} of {ugx(s.goal)}</div>
          <div><Button size="sm" variant="ghost" onClick={() => setEdit(s)}>Edit</Button></div></div>))}</div>
    </div>
  );
}

function Volunteers({ d, act }) {
  if (!d.volunteers.length) return <p className="muted">No volunteers yet.</p>;
  return (
    <div className="stack">{d.volunteers.map((v) => (
      <div key={v.id} className="panel stack"><div className="row between"><strong>{v.name}</strong><Badge kind={v.status === 'new' ? 'warn' : 'info'}>{v.status}</Badge></div>
        <div className="small">{v.phone}{v.email ? `, ${v.email}` : ''}</div>{v.message && <div className="muted small">{v.message}</div>}
        <div className="row">{['contacted', 'active', 'declined'].map((s) => <Button key={s} size="sm" variant="ghost" disabled={v.status === s} onClick={() => act({ action: 'volunteer', id: v.id, status: s })}>Mark {s}</Button>)}</div></div>))}</div>
  );
}

function Report({ d, year, setYear }) {
  const r = d.report;
  return (
    <div className="stack-lg report">
      <div className="row"><Field label="Year"><input type="number" value={year} onChange={(e) => setYear(e.target.value)} style={{ width: '7rem' }} /></Field><Button variant="ghost" onClick={() => window.print()}>Print or save as PDF</Button></div>
      <div className="grid cols-4"><Stat value={ugx(r.raised)} label={`Raised in ${r.year}`} /><Stat value={ugx(r.spent)} label="Spent" /><Stat value={r.gifts} label="Gifts" /><Stat value={r.without_receipt} label="Spends without a receipt" tone={r.without_receipt ? 'bad' : ''} /></div>
      <section className="panel"><h2>By month</h2>{r.months.length === 0 ? <p className="muted">No activity this year.</p> : <div className="table-wrap"><table><thead><tr><th>Month</th><th>Raised</th><th>Spent</th></tr></thead><tbody>{r.months.map((m) => <tr key={m.month}><td data-label="Month">{m.month}</td><td data-label="Raised">{ugx(m.raised)}</td><td data-label="Spent">{ugx(m.spent)}</td></tr>)}</tbody></table></div>}</section>
      <div className="grid cols-2">
        <section className="panel"><h2>Where it came from</h2><ul className="care-list">{r.by_source.map((x) => <li key={x.source}><span>{x.source} ({x.count})</span><span>{ugx(x.amount)}</span></li>)}</ul></section>
        <section className="panel"><h2>What it was spent on</h2><ul className="care-list">{r.by_category.map((x) => <li key={x.category}><span>{x.category}</span><span>{ugx(x.amount)}</span></li>)}</ul></section>
      </div>
      <section className="panel"><h2>By school</h2><ul className="care-list">{r.by_school.map((x) => <li key={x.school}><span>{x.school}</span><span>{ugx(x.raised)} in, {ugx(x.spent)} out</span></li>)}</ul></section>
    </div>
  );
}

function Stories({ d, act }) {
  const f = useForm({ title: '', body: '', happened_on: today(), school_id: '', photo: '' });
  return (
    <div className="stack-lg">
      <section className="panel stack" style={{ maxWidth: '32rem' }}>
        <h2>Add a story to the timeline</h2>
        <Field label="Title"><input maxLength={120} {...f.bind('title')} /></Field>
        <Field label="Date"><input type="date" {...f.bind('happened_on')} /></Field>
        <Field label="What happened"><textarea rows={4} maxLength={2000} {...f.bind('body')} /></Field>
        <Field label="School (optional)"><select {...f.bind('school_id')}><option value="">None</option>{d.schools.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
        <PhotoPick label="Photo (only with permission from the school and parents)" value={f.values.photo} onChange={(v) => f.set('photo', v)} />
        <div><Button variant="primary" disabled={!f.values.title.trim()} onClick={async () => { if (await act({ action: 'update', ...f.values }) === true) f.setValues({ title: '', body: '', happened_on: today(), school_id: '', photo: '' }); }}>Publish story</Button></div>
      </section>
      <div className="stack">{d.updates.map((u) => (
        <div key={u.id} className="panel row between"><span><strong>{u.title}</strong> <span className="muted small">{dateOnly(u.happened_on)}{u.school ? `, ${u.school}` : ''}{u.has_photo ? ', with photo' : ''}</span></span>
          <Button size="sm" variant="ghost" onClick={() => window.confirm('Remove this story?') && act({ action: 'delete_update', id: u.id })}>Remove</Button></div>))}</div>
    </div>
  );
}

function PageText({ d, act }) {
  const f = useForm({ ...d.settings, ...d.fund_accounts });
  return (
    <section className="panel stack" style={{ maxWidth: '36rem' }}>
      <h2>Public page text</h2>
      <Field label="Title"><input maxLength={80} {...f.bind('title')} /></Field>
      <Field label="Tagline"><input maxLength={200} {...f.bind('tagline')} /></Field>
      <Field label="Our story"><textarea rows={6} maxLength={4000} {...f.bind('story')} /></Field>
      <Field label="Learners reached"><input type="number" min="0" {...f.bind('learners_reached')} /></Field>
      <Field label="Schools reached"><input type="number" min="0" {...f.bind('schools_reached')} /></Field>
      <Field label="Contact phone"><input type="tel" {...f.bind('contact_phone')} /></Field>
      <h3 style={{ marginBottom: 0 }}>Separate fund accounts</h3>
      <p className="muted small" style={{ margin: 0 }}>Use mobile-money numbers that belong to the fund, not to the print shop. Leave empty to use the printing numbers.</p>
      <div className="grid cols-2">
        <Field label="MTN number"><input type="tel" {...f.bind('mtn_phone')} /></Field>
        <Field label="Name on MTN account"><input {...f.bind('mtn_name')} /></Field>
        <Field label="Airtel number"><input type="tel" {...f.bind('airtel_phone')} /></Field>
        <Field label="Name on Airtel account"><input {...f.bind('airtel_name')} /></Field>
      </div>
      <div><Button variant="primary" onClick={() => act({ action: 'settings', ...f.values }, 'Page updated.')}>Save page</Button></div>
    </section>
  );
}

export default function AdminCares() {
  useTitle('PrintHub Cares fund');
  const [year, setYear] = useState(new Date().getFullYear());
  const { data, error, loading, reload } = useFetch('/care/admin/', { year });
  const [tab, setTab] = useState('gifts');
  const act = useAct(reload);
  if (error) return <div className="wrap page"><ErrorBox error={error} retry={reload} /></div>;
  if (loading && !data) return <div className="wrap page"><Skeleton n={3} /></div>;
  const t = data.totals;
  return (
    <div className="wrap page stack-lg">
      <PageHead title="PrintHub Cares fund" sub="Gifts in, spending out, and the public page." />
      <div className="grid cols-4"><Stat value={ugx(t.raised)} label="Raised" /><Stat value={ugx(t.spent)} label="Spent" /><Stat value={ugx(t.available)} label="Available" /><Stat value={data.pending.length} label="Gifts to confirm" tone={data.pending.length ? 'warn' : ''} /></div>
      <Tabs value={tab} onChange={setTab} tabs={[{ value: 'gifts', label: 'Gifts' }, { value: 'spend', label: 'Spending' }, { value: 'schools', label: 'Schools' }, { value: 'stories', label: 'Timeline' }, { value: 'vols', label: 'Volunteers' }, { value: 'report', label: 'Report' }, { value: 'page', label: 'Page text' }]} />
      {tab === 'gifts' && <Gifts d={data} act={act} />}
      {tab === 'spend' && <Spending d={data} act={act} />}
      {tab === 'schools' && <Schools d={data} act={act} />}
      {tab === 'stories' && <Stories d={data} act={act} />}
      {tab === 'vols' && <Volunteers d={data} act={act} />}
      {tab === 'report' && <Report d={data} year={year} setYear={setYear} />}
      {tab === 'page' && <PageText d={data} act={act} />}
    </div>
  );
}
