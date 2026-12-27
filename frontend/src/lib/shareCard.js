// Draws a share picture in the browser and hands it to WhatsApp and other apps. No server needed.
function wrap(ctx, text, x, y, maxW, lineH) {
  const words = String(text).split(' ');
  let line = '';
  for (const w of words) {
    const test = line ? `${line} ${w}` : w;
    if (ctx.measureText(test).width > maxW && line) { ctx.fillText(line, x, y); line = w; y += lineH; } else line = test;
  }
  if (line) { ctx.fillText(line, x, y); y += lineH; }
  return y;
}

export function drawCard({ kicker, headline, body, footer }) {
  const c = document.createElement('canvas');
  c.width = 1080; c.height = 1080;
  const ctx = c.getContext('2d');
  const g = ctx.createLinearGradient(0, 0, 1080, 1080);
  g.addColorStop(0, '#fff4dc'); g.addColorStop(0.55, '#ffe3ef'); g.addColorStop(1, '#e3f0ff');
  ctx.fillStyle = g; ctx.fillRect(0, 0, 1080, 1080);
  ctx.fillStyle = '#ff6a00'; ctx.fillRect(0, 0, 1080, 18);
  ctx.textBaseline = 'alphabetic';
  ctx.fillStyle = '#13357a'; ctx.font = 'italic 800 64px system-ui, sans-serif'; ctx.fillText('Print', 80, 130);
  const w = ctx.measureText('Print').width;
  ctx.fillStyle = '#ff6a00'; ctx.font = '800 64px system-ui, sans-serif'; ctx.fillText('hub', 80 + w + 4, 130);
  ctx.fillStyle = '#de2a80'; ctx.font = '700 38px system-ui, sans-serif'; ctx.fillText(kicker || '', 80, 300);
  ctx.fillStyle = '#0f1d3a'; ctx.font = '800 92px system-ui, sans-serif';
  let y = wrap(ctx, headline, 80, 410, 920, 106);
  ctx.fillStyle = '#34425f'; ctx.font = '500 44px system-ui, sans-serif';
  wrap(ctx, body || '', 80, y + 20, 920, 60);
  ctx.fillStyle = '#13357a'; ctx.font = '700 40px system-ui, sans-serif'; ctx.fillText(footer || 'www.printhubug.com', 80, 1000);
  return c;
}

export async function shareCard(card, { text, url }) {
  const canvas = drawCard(card);
  const blob = await new Promise((r) => canvas.toBlob(r, 'image/png'));
  const file = new File([blob], 'printhub-share.png', { type: 'image/png' });
  const message = `${text} ${url}`;
  try {
    if (navigator.canShare && navigator.canShare({ files: [file] })) { await navigator.share({ files: [file], text: message }); return 'shared'; }
  } catch (e) { if (e && e.name === 'AbortError') return 'cancelled'; }
  // No file sharing on this browser: save the picture and open WhatsApp with the words and link.
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = 'printhub-share.png';
  document.body.appendChild(a); a.click(); a.remove();
  window.open(`https://wa.me/?text=${encodeURIComponent(message)}`, '_blank', 'noopener');
  return 'saved';
}
