export const C = {
  ink: '#0f1d3a', ink2: '#34425f', muted: '#6b7893', paper: '#f5f8fd', sheet: '#ffffff', rule: '#e2e8f3',
  blue: '#0b73d9', blueSoft: '#e3f0ff', navy: '#13357a', orange: '#ff6a00', magenta: '#de2a80', yellow: '#ffc61a',
  green: '#18a058', greenSoft: '#e0f5ea', red: '#d93a2f', redSoft: '#fbe0de', amber: '#fff4dc',
};
export const R = 14;
export const shadow = { shadowColor: '#13357a', shadowOpacity: 0.08, shadowRadius: 10, shadowOffset: { width: 0, height: 3 }, elevation: 2 };
export const ugx = (n) => `UGX ${Math.round(Number(n) || 0).toLocaleString('en-US')}`;
export const STATUS = {
  pending: { bg: C.amber, fg: '#8a5a00' }, paid: { bg: C.blueSoft, fg: C.blue }, printing: { bg: C.blueSoft, fg: C.blue },
  in_transit: { bg: C.blueSoft, fg: C.blue }, ready: { bg: C.greenSoft, fg: C.green }, collected: { bg: C.greenSoft, fg: C.green },
  cancelled: { bg: C.redSoft, fg: C.red }, approved: { bg: C.greenSoft, fg: C.green }, rejected: { bg: C.redSoft, fg: C.red },
  expired: { bg: C.redSoft, fg: C.red },
};
export function when(v) {
  if (!v) return '';
  const d = new Date(v);
  const diff = (Date.now() - d.getTime()) / 1000;
  if (diff < 60) return 'just now';
  if (diff < 3600) return `${Math.floor(diff / 60)} min ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} h ago`;
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}
export const dateTime = (v) => (v ? new Date(v).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '');
