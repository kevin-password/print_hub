import { useEffect, useRef, useState } from 'react';
import { Alert, Image, Pressable, View } from 'react-native';
import * as DocumentPicker from 'expo-document-picker';
import * as ImagePicker from 'expo-image-picker';
import * as Print from 'expo-print';
import { api, ApiError } from '../api';
import { useConfig, useToast } from '../store';
import { Between, Button, Card, Empty, Field, H2, P, Row, Screen, Segmented, Stepper, Toggle } from '../ui';
import { C, ugx } from '../theme';

const IMG = /\.(png|jpe?g|webp|heic)$/i;
const mimeOf = (n, m) => m || (IMG.test(n) ? 'image/jpeg' : /\.pdf$/i.test(n) ? 'application/pdf' : 'application/octet-stream');

export default function PrintScreen({ navigation, route }) {
  const toast = useToast();
  const { config } = useConfig();
  const [files, setFiles] = useState([]);          // { uri, name, type, size, pages, warnings }
  const [kind, setKind] = useState('document');    // document | scanned | passport
  const [o, setO] = useState({ copies: 1, is_color: false, is_double_sided: false, binding: 'none', paper_size: 'A4', delivery_type: 'pickup', delivery_zone: null, station: null, notes: '', discount_code: '', use_referral_bonus: false });
  const [quote, setQuote] = useState(null);
  const [quoting, setQuoting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [reading, setReading] = useState(false);
  const set = (k) => (v) => setO((x) => ({ ...x, [k]: v }));

  const stations = config?.stations || [];
  const zones = config?.delivery_zones || [];
  useEffect(() => { if (!o.station && stations.length) setO((x) => ({ ...x, station: stations[0].id })); }, [stations.length]); // eslint-disable-line react-hooks/exhaustive-deps

  // files shared into the app from another app (Share > PrintHub)
  useEffect(() => { if (route?.params?.shared) { addFiles(route.params.shared); navigation.setParams({ shared: undefined }); } }, [route?.params?.shared]); // eslint-disable-line react-hooks/exhaustive-deps

  const pages = files.reduce((a, f) => a + (f.pages || 1), 0);
  const copies = kind === 'passport' ? Math.max(o.copies, 6) : o.copies;

  // live price, 400 ms after the last change
  const timer = useRef(null);
  useEffect(() => {
    if (!files.length) { setQuote(null); return undefined; }
    clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      setQuoting(true);
      try {
        setQuote(await api.post('/pricing/quote/', { order_type: kind, page_count: pages, file_count: files.length, copies, is_color: o.is_color, is_double_sided: o.is_double_sided,
          binding: o.binding, paper_size: o.paper_size, delivery_type: o.delivery_type, delivery_zone: o.delivery_zone, discount_code: o.discount_code, use_referral_bonus: o.use_referral_bonus }));
      } catch { setQuote(null); } finally { setQuoting(false); }
    }, 400);
    return () => clearTimeout(timer.current);
  }, [files, kind, pages, copies, o.is_color, o.is_double_sided, o.binding, o.paper_size, o.delivery_type, o.delivery_zone, o.discount_code, o.use_referral_bonus]);

  async function addFiles(picked, asKind) {
    setReading(true);
    const out = [];
    for (const p of picked) {
      const name = p.name || p.fileName || `file-${Date.now()}`;
      const f = { uri: p.uri, name, type: mimeOf(name, p.mimeType || p.type), size: p.size || p.fileSize || 0, pages: 1, warnings: [] };
      if (!IMG.test(name)) {   // ask the server how many pages the document has
        try {
          const form = new FormData();
          form.append('file', { uri: f.uri, name: f.name, type: f.type });
          const r = await api.upload('/orders/analyze-file/', form);
          f.pages = r.pages || 1; f.warnings = r.warnings || [];
        } catch (e) { toast.error(`${name}: ${e.message}`); continue; }
      }
      out.push(f);
    }
    setReading(false);
    if (out.length) { setFiles((x) => [...x, ...out]); if (asKind) setKind(asKind); }
  }

  const pickDocs = async () => {
    const r = await DocumentPicker.getDocumentAsync({ multiple: true, copyToCacheDirectory: true, type: ['application/pdf', 'application/msword', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'application/vnd.openxmlformats-officedocument.presentationml.presentation', 'text/plain', 'image/*'] });
    if (!r.canceled) { if (kind !== 'document') { setFiles([]); } await addFiles(r.assets, 'document'); }
  };
  const scan = async () => {
    const perm = await ImagePicker.requestCameraPermissionsAsync();
    if (!perm.granted) return toast.error('Allow the camera to scan.');
    const r = await ImagePicker.launchCameraAsync({ quality: 0.8 });
    if (!r.canceled) { if (kind !== 'scanned') setFiles([]); await addFiles(r.assets.map((a, i) => ({ ...a, name: `scan-${Date.now()}-${i}.jpg`, type: 'image/jpeg' })), 'scanned'); }
  };
  const passport = async () => {
    const r = await ImagePicker.launchImageLibraryAsync({ quality: 0.9, mediaTypes: ['images'] });
    if (!r.canceled) { setFiles([]); await addFiles(r.assets.map((a, i) => ({ ...a, name: a.fileName || `passport-${Date.now()}-${i}.jpg`, type: 'image/jpeg' })).slice(0, 1), 'passport'); }
  };
  const remove = (i) => setFiles((x) => x.filter((_, j) => j !== i));
  const scanToPdf = async () => {
    // combine the scanned pictures into one PDF so staff print a single tidy document
    try {
      const html = `<html><body style="margin:0">${files.map((f) => `<img src="${f.uri}" style="width:100%;page-break-after:always" />`).join('')}</body></html>`;
      const { uri } = await Print.printToFileAsync({ html });
      const form = new FormData();
      form.append('file', { uri, name: 'scan.pdf', type: 'application/pdf' });
      const r = await api.upload('/orders/analyze-file/', form);
      setFiles([{ uri, name: 'scan.pdf', type: 'application/pdf', size: 0, pages: r.pages || files.length, warnings: r.warnings || [] }]);
      setKind('document');
      toast.success('Scans combined into one PDF.');
    } catch (e) { toast.error(e.message || 'Could not make the PDF.'); }
  };

  const submit = async () => {
    if (!files.length) return toast.error('Choose a file first.');
    if (o.delivery_type === 'delivery' && !o.delivery_zone) return toast.error('Choose a delivery zone.');
    setBusy(true);
    try {
      const form = new FormData();
      files.forEach((f) => form.append('files', { uri: f.uri, name: f.name, type: f.type }));
      const add = (k, v) => v !== null && v !== undefined && v !== '' && form.append(k, String(v));
      add('order_type', kind); add('page_count', pages); add('copies', copies); add('is_color', o.is_color); add('is_double_sided', o.is_double_sided);
      add('binding', o.binding); add('paper_size', o.paper_size); add('delivery_type', o.delivery_type); add('delivery_zone', o.delivery_zone);
      add('station', o.station); add('notes', o.notes); add('discount_code', o.discount_code); add('use_referral_bonus', o.use_referral_bonus);
      const r = await api.upload('/orders/', form);
      setFiles([]); setQuote(null);
      toast.success(r.count > 1 ? `${r.count} orders created.` : 'Order created. Now pay for it.');
      if (r.count === 1) navigation.navigate('Pay', { id: r.orders[0].id }); else navigation.navigate('OrdersTab');
    } catch (e) {
      const m = e instanceof ApiError ? e.message : 'Could not place the order.';
      Alert.alert('Could not place the order', m);
    } finally { setBusy(false); }
  };

  return (
    <Screen>
      <Card style={{ gap: 10 }}>
        <H2>1. Your file</H2>
        <Button title="Choose documents or photos" onPress={pickDocs} loading={reading} />
        <Row><Button title="Scan with camera" variant="ghost" small onPress={scan} style={{ flex: 1 }} /><Button title="Passport photo" variant="ghost" small onPress={passport} style={{ flex: 1 }} /></Row>
        {files.length === 0 ? <P muted small>PDF, Word, PowerPoint, text and pictures, up to 10 MB each. You can also share a file to PrintHub from another app.</P> : null}
        {files.map((f, i) => (
          <View key={`${f.uri}${i}`} style={{ flexDirection: 'row', alignItems: 'center', gap: 10, borderTopWidth: 1, borderTopColor: C.rule, paddingTop: 8 }}>
            {IMG.test(f.name) ? <Image source={{ uri: f.uri }} style={{ width: 44, height: 44, borderRadius: 8 }} /> : <View style={{ width: 44, height: 44, borderRadius: 8, backgroundColor: C.blueSoft, alignItems: 'center', justifyContent: 'center' }}><P style={{ color: C.blue, fontWeight: '800' }}>{(f.name.split('.').pop() || '').slice(0, 4).toUpperCase()}</P></View>}
            <View style={{ flex: 1 }}><P numberOfLines={1} style={{ color: C.ink, fontWeight: '600' }}>{f.name}</P><P muted small>{f.pages} page{f.pages === 1 ? '' : 's'}{f.warnings?.length ? ` · ${f.warnings[0]}` : ''}</P></View>
            <Pressable onPress={() => remove(i)} hitSlop={10}><P style={{ color: C.red, fontWeight: '700' }}>Remove</P></Pressable>
          </View>))}
        {kind === 'scanned' && files.length > 1 ? <Button title="Combine scans into one PDF" variant="ghost" small onPress={scanToPdf} /> : null}
      </Card>

      {files.length > 0 && (
        <>
          <Card style={{ gap: 12 }}>
            <H2>2. Print options</H2>
            <Between><P>Copies{kind === 'passport' ? ' (at least 6)' : ''}</P><Stepper value={copies} onChange={set('copies')} min={kind === 'passport' ? 6 : 1} /></Between>
            {kind !== 'passport' && (
              <>
                <Segmented value={o.is_color} onChange={set('is_color')} options={[{ value: false, label: 'Black & white' }, { value: true, label: 'Colour' }]} />
                <Toggle label="Print on both sides" value={o.is_double_sided} onChange={set('is_double_sided')} />
                <Segmented value={o.binding} onChange={set('binding')} options={[{ value: 'none', label: 'No binding' }, { value: 'spiral', label: 'Spiral binding' }]} />
                <Segmented value={o.paper_size} onChange={set('paper_size')} options={(config?.choices?.paper_sizes || [{ value: 'A4', label: 'A4' }]).map((p) => ({ value: p.value, label: p.value }))} />
              </>)}
          </Card>

          <Card style={{ gap: 12 }}>
            <H2>3. Where to collect</H2>
            <Segmented value={o.delivery_type} onChange={set('delivery_type')} options={[{ value: 'pickup', label: 'Pick up' }, { value: 'delivery', label: 'Delivery' }]} />
            {o.delivery_type === 'pickup' ? (
              <View style={{ gap: 6 }}>{stations.map((s) => (
                <Pressable key={s.id} onPress={() => set('station')(s.id)} style={{ padding: 12, borderRadius: 12, borderWidth: 1.5, borderColor: o.station === s.id ? C.blue : C.rule, backgroundColor: o.station === s.id ? C.blueSoft : '#fff' }}>
                  <P style={{ color: C.ink, fontWeight: '700' }}>{s.name}</P>{s.location_description ? <P muted small>{s.location_description}</P> : null}</Pressable>))}</View>
            ) : (
              <View style={{ gap: 6 }}>{zones.length === 0 ? <P muted>No delivery zones are open right now.</P> : zones.map((z) => (
                <Pressable key={z.id} onPress={() => set('delivery_zone')(z.id)} style={{ padding: 12, borderRadius: 12, borderWidth: 1.5, borderColor: o.delivery_zone === z.id ? C.blue : C.rule, backgroundColor: o.delivery_zone === z.id ? C.blueSoft : '#fff' }}>
                  <Between><P style={{ color: C.ink, fontWeight: '700' }}>{z.name}</P><P>{ugx(z.delivery_fee)}</P></Between></Pressable>))}</View>)}
            <Field label="Note for the printer (optional)" value={o.notes} onChangeText={set('notes')} multiline autoCapitalize="sentences" />
            <Field label="Discount code (optional)" value={o.discount_code} onChangeText={(v) => set('discount_code')(v.toUpperCase())} autoCapitalize="characters" error={quote?.code_error || undefined} />
            <Toggle label="Use my referral bonus" value={o.use_referral_bonus} onChange={set('use_referral_bonus')} />
          </Card>

          <Card tone="warm" style={{ gap: 6 }}>
            <Between><H2>Total</H2><H2 style={{ color: C.orange }}>{quote ? ugx(quote.total) : quoting ? '…' : '--'}</H2></Between>
            {quote ? (
              <>
                <P muted small>{pages} page{pages === 1 ? '' : 's'} × {copies} cop{copies === 1 ? 'y' : 'ies'} · {ugx(quote.price_per_unit)} per {quote.unit_label}</P>
                {quote.binding_cost ? <P muted small>Binding {ugx(quote.binding_cost)}</P> : null}
                {quote.delivery_fee ? <P muted small>Delivery {ugx(quote.delivery_fee)}</P> : null}
                {quote.code_discount ? <P style={{ color: C.green }} small>Code saves {ugx(quote.code_discount)}</P> : null}
                {quote.referral_discount ? <P style={{ color: C.green }} small>Referral bonus saves {ugx(quote.referral_discount)}</P> : null}
              </>) : !quoting ? <P muted small>We could not work out the price. Check your connection.</P> : null}
          </Card>
          <Button title="Place order" onPress={submit} loading={busy} disabled={!quote} />
        </>
      )}
      {files.length === 0 && !reading ? <Empty title="Nothing selected yet" text="Pick a document above to see the price." /> : null}
    </Screen>
  );
}
