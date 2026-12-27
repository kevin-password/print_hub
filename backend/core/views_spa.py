"""Serve the React single-page app.

Every non-API path falls through to ``index.html`` so client-side routes such as
/orders/12 or /admin/finance survive a browser refresh or a shared link.
"""
import re
from html import escape

from django.conf import settings
from django.http import HttpResponse, HttpResponseNotFound

DEFAULT = ('PrintHub - Kabale University printing',
           'Upload a document, pay with MTN or Airtel Money, and collect your prints at a campus station.')

# Link previews (WhatsApp, Facebook, X, Telegram...) read the HTML without running JavaScript,
# so each public page gets its own title and description here. Private pages share the default.
PAGES = {
    '': DEFAULT,
    'kabale': DEFAULT,
    'track': ('Track your print order - PrintHub', 'Enter your order number to see where your printing is, live.'),
    'share': ('Nearby share - PrintHub', 'Send files to a phone or laptop near you in seconds. No account needed.'),
    'live-board': ('Live print board - PrintHub', 'See which orders are printing and ready to collect right now.'),
    'documents/new': ('Document help - PrintHub', 'Need a CV, report or assignment typed and printed? Ask PrintHub.'),
    'privacy': ('Privacy policy - PrintHub', 'What PrintHub keeps about you, why, and how to delete your account.'),
    'auth/login': ('Sign in - PrintHub', 'Sign in to print, pay and track your orders.'),
    'auth/register': ('Create a PrintHub account', 'Join PrintHub to print at Kabale University stations and pay with mobile money.'),
}


def _meta(request):
    path = request.path.strip('/')
    title, desc = PAGES.get(path, DEFAULT)
    if path in ('cares', 'impact'):
        title, desc = 'PrintHub Cares - helping children in Kabale learn', 'Help pupils in Kabale District believe in their dreams. See what we raised and every shilling we spent.'
        try:
            from api import care
            from api.models import CareSettings
            st = CareSettings.load()
            title = f'{st.title} - PrintHub'
            desc = f'{st.tagline} UGX {int(care.raised()):,} raised so far.'
        except Exception:
            pass
    elif path.startswith('class/'):
        title, desc = 'Class print link - PrintHub', 'Add your copy to your class print order on PrintHub.'
    base = str(getattr(settings, 'SITE_URL', '') or '').rstrip('/')
    if not base.startswith('http') or 'localhost' in base:
        base = f'{request.scheme}://{request.get_host()}'
    return title, desc, base, f'{base}{request.path}'


def _inject(html, request):
    title, desc, base, url = _meta(request)
    t, d = escape(title, quote=True), escape(desc, quote=True)
    html = re.sub(r'<title>.*?</title>', f'<title>{t}</title>', html, count=1, flags=re.S)
    html = re.sub(r'<meta name="description"[^>]*>', f'<meta name="description" content="{d}" />', html, count=1)
    tags = (f'<meta property="og:type" content="website" />'
            f'<meta property="og:site_name" content="PrintHub" />'
            f'<meta property="og:title" content="{t}" />'
            f'<meta property="og:description" content="{d}" />'
            f'<meta property="og:url" content="{escape(url, quote=True)}" />'
            f'<meta property="og:image" content="{base}/icon-512.png" />'
            f'<meta property="og:image:width" content="512" /><meta property="og:image:height" content="512" />'
            f'<meta name="twitter:card" content="summary" />'
            f'<meta name="twitter:title" content="{t}" />'
            f'<meta name="twitter:description" content="{d}" />'
            f'<meta name="twitter:image" content="{base}/icon-512.png" />')
    return html.replace('</head>', tags + '</head>', 1)


def spa_index(request, *args, **kwargs):
    index = settings.FRONTEND_DIST / 'index.html'
    try:
        html = index.read_text(encoding='utf-8')
    except OSError:
        return HttpResponse(
            '<h1>PrintHub frontend is not built</h1>'
            '<p>Run <code>cd frontend &amp;&amp; npm install &amp;&amp; npm run build</code>, '
            'or start the dev server with <code>npm run dev</code> (http://localhost:5173).</p>'
            '<p>The previous server-rendered site is still available under <a href="/classic/">/classic/</a>.</p>',
            status=503,
        )
    try:
        html = _inject(html, request)
    except Exception:
        pass   # a preview problem must never break the page itself
    response = HttpResponse(html, content_type='text/html; charset=utf-8')
    response['Cache-Control'] = 'no-cache'   # hashed assets are cached forever, the shell never
    return response


def api_not_found(request, *args, **kwargs):
    from django.http import JsonResponse
    return JsonResponse({'detail': 'Not found.'}, status=404)


def health(request):
    return HttpResponse('ok', content_type='text/plain')
