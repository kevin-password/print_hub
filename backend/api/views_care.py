"""PrintHub Cares: public Impact page, donations, sponsorship, volunteers, and the admin tools behind them."""
from datetime import date
from decimal import Decimal

import re

from django.db import transaction
from django.http import Http404, HttpResponse
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from finances.models import MerchantSettings
from . import care, wallet
from .audit import audit
from .models import CareDonation, CareSchool, CareSettings, CareSpend, CareUpdate, CareVolunteer
from .permissions import IsAdminRole
from .throttles import CareThrottle
from .utils import as_decimal, clean_text, money, normalize_ug_phone


def _bad(msg, code=400, **extra):
    return Response({'detail': msg, **extra}, status=code)


def _who(d):
    return 'Anonymous' if d.anonymous else (d.name or 'A friend')


def _school(s):
    got = s.donations.filter(status='confirmed').aggregate(t=Sum('amount'))['t'] or 0
    return {'id': s.id, 'name': s.name, 'place': s.place, 'pupils': s.pupils, 'needs': s.needs,
            'goal': money(s.goal), 'raised': money(got), 'active': s.active}


def _spend(x):
    return {'id': x.id, 'spent_on': x.spent_on, 'amount': money(x.amount), 'category': x.category,
            'category_label': dict(CareSpend.CATEGORIES).get(x.category, x.category), 'description': x.description,
            'school': x.school.name if x.school_id else '', 'school_id': x.school_id, 'receipt': x.receipt, 'has_photo': bool(x.receipt_photo)}


def _donation(d):
    return {'id': d.id, 'name': d.name, 'anonymous': d.anonymous, 'amount': money(d.amount), 'source': d.source,
            'method': d.method, 'phone': d.phone, 'transaction_id': d.transaction_id, 'message': d.transaction_message,
            'school': d.school.name if d.school_id else '', 'status': d.status, 'note': d.note, 'created_at': d.created_at,
            'user': d.user.username if d.user_id else ''}


def _totals():
    r, s = care.raised(), care.spent()
    return {'raised': money(r), 'spent': money(s), 'available': money(r - s),
            'supporters': CareDonation.objects.filter(status='confirmed').count()}


def _merchants():
    """The fund's own mobile-money numbers when set, otherwise the printing numbers."""
    st = CareSettings.load()
    own = {'mtn': (st.mtn_phone, st.mtn_name), 'airtel': (st.airtel_phone, st.airtel_name)}
    out = []
    for m in ('mtn', 'airtel'):
        phone, name = own[m]
        if phone:
            out.append({'method': m, 'phone': phone, 'name': name or st.title, 'fund': True})
            continue
        s = MerchantSettings.get_merchant(m)
        if s:
            out.append({'method': m, 'phone': s.merchant_phone, 'name': s.merchant_name, 'fund': False})
    return out


PHOTO_RE = re.compile(r'^data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$')


def _photo(value):
    """Accept a small image as a data URL (the browser shrinks it first). Returns (ok, text)."""
    value = (value or '').strip()
    if not value:
        return True, ''
    if len(value) > 450000 or not PHOTO_RE.match(value):
        return False, ''
    return True, value


def _update(u):
    return {'id': u.id, 'title': u.title, 'body': u.body, 'happened_on': u.happened_on,
            'school': u.school.name if u.school_id else '', 'school_id': u.school_id, 'has_photo': bool(u.photo)}


@api_view(['GET'])
@permission_classes([AllowAny])
def photo(request, kind, obj_id):
    """Serve a stored photo (timeline story or receipt) as a real image so it can be cached."""
    import base64
    model = (CareUpdate if kind == 'update' else CareSpend if kind == 'receipt' else None)
    row = model.objects.filter(pk=obj_id).first() if model else None
    data = (row.photo if kind == 'update' else row.receipt_photo) if row else ''
    if not data:
        raise Http404
    head, b64 = data.split(',', 1)
    resp = HttpResponse(base64.b64decode(b64), content_type=head[5:].split(';')[0])
    resp['Cache-Control'] = 'public, max-age=86400'
    return resp


# ---------------------------------------------------------------- public

@api_view(['GET'])
@permission_classes([AllowAny])
def overview(request):
    st = CareSettings.load()
    recent = CareDonation.objects.filter(status='confirmed').select_related('school')[:8]
    return Response({
        'settings': {'title': st.title, 'tagline': st.tagline, 'story': st.story, 'learners_reached': st.learners_reached,
                     'schools_reached': st.schools_reached, 'contact_phone': st.contact_phone},
        'totals': _totals(),
        'schools': [_school(s) for s in CareSchool.objects.filter(active=True)],
        'recent': [{'who': _who(d), 'amount': money(d.amount), 'school': d.school.name if d.school_id else '',
                    'created_at': d.created_at} for d in recent],
        'spending': [_spend(x) for x in CareSpend.objects.select_related('school')[:10]],
        'updates': [_update(u) for u in CareUpdate.objects.select_related('school')[:12]],
        'merchants': _merchants(),
        'roundups': [200, 500, 1000],
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def mine(request):
    """What this signed-in person has given, and what their invites have pledged on their behalf."""
    qs = CareDonation.objects.filter(user=request.user)
    def tot(**kw):
        return money(qs.filter(**kw).aggregate(t=Sum('amount'))['t'] or 0)
    return Response({'given': tot(status='confirmed', source__in=['donate', 'roundup', 'sponsor']),
                     'invites': tot(source='referral'), 'invite_count': qs.filter(source='referral').count(),
                     'gifts': qs.filter(status='confirmed').count()})


@api_view(['POST'])
@permission_classes([AllowAny])
@throttle_classes([CareThrottle])
def donate(request):
    d = request.data
    amount = as_decimal(d.get('amount'))
    method = d.get('payment_method')
    school = None
    if d.get('school_id'):
        school = CareSchool.objects.filter(pk=d.get('school_id'), active=True).first()
        if not school:
            return _bad('That school was not found.', 404)
    errors = {}
    if amount is None or amount < 500 or amount > 5000000:
        errors['amount'] = 'Enter an amount between UGX 500 and UGX 5,000,000.'
    if method not in ('mtn', 'airtel', 'wallet'):
        errors['payment_method'] = 'Choose MTN, Airtel or your wallet.'
    user = request.user if request.user.is_authenticated else None
    name = clean_text(d.get('name'), 80) or (user and (user.first_name or user.username)) or ''
    anonymous = str(d.get('anonymous')).lower() in ('1', 'true', 'on', 'yes')
    source = 'sponsor' if school else 'donate'
    if method == 'wallet':
        if not user:
            return _bad('Sign in to give from your wallet.', 401)
        if errors:
            return _bad('Please correct the highlighted fields.', errors=errors)
        with transaction.atomic():
            from django.contrib.auth import get_user_model
            u = get_user_model().objects.select_for_update().get(pk=user.pk)
            bal = wallet.balance(u)
            if bal < amount:
                return _bad(f'Your wallet has UGX {int(bal):,}. Add money first or pay with mobile money.', 402)
            wallet.credit(u, -amount, 'care', '', 'Gift for children')
            don = CareDonation.objects.create(user=u, school=school, name=name, anonymous=anonymous, amount=amount,
                                              source=source, method='wallet', status='confirmed', decided_at=timezone.now())
        care.thank(don)
        return Response({'detail': 'Thank you! Your gift is in the fund.', 'donation': _donation(don)}, status=201)

    tx = clean_text(d.get('transaction_id'), 100).upper()
    msg = clean_text(d.get('transaction_message'), 2000)
    phone = clean_text(d.get('customer_phone'), 20)
    if not tx:
        errors['transaction_id'] = 'Enter the transaction ID from your confirmation SMS.'
    if not phone:
        errors['customer_phone'] = 'Enter your phone number.'
    if errors:
        return _bad('Please correct the highlighted fields.', errors=errors)
    if CareDonation.objects.filter(transaction_id=tx).exclude(status='rejected').exists():
        return _bad('That transaction ID has already been used.', errors={'transaction_id': 'Already used.'})
    don = CareDonation.objects.create(user=user, school=school, name=name, anonymous=anonymous, amount=amount, source=source,
                                      method=method, phone=normalize_ug_phone(phone), transaction_id=tx,
                                      transaction_message=msg, status='pending')
    return Response({'detail': 'Thank you! We will confirm your gift shortly and show it on the page.',
                     'donation': _donation(don)}, status=201)


@api_view(['POST'])
@permission_classes([AllowAny])
@throttle_classes([CareThrottle])
def volunteer(request):
    d = request.data
    name = clean_text(d.get('name'), 80)
    phone = clean_text(d.get('phone'), 20)
    errors = {}
    if not name:
        errors['name'] = 'Tell us your name.'
    if not phone:
        errors['phone'] = 'Enter a phone number we can reach you on.'
    if errors:
        return _bad('Please correct the highlighted fields.', errors=errors)
    CareVolunteer.objects.create(user=request.user if request.user.is_authenticated else None, name=name,
                                 phone=normalize_ug_phone(phone), email=clean_text(d.get('email'), 120),
                                 message=clean_text(d.get('message'), 300))
    return Response({'detail': 'Thank you for offering your time. We will contact you soon.'}, status=201)


# ---------------------------------------------------------------- admin

def _report(year):
    don = CareDonation.objects.filter(status='confirmed', created_at__year=year)
    sp = CareSpend.objects.filter(spent_on__year=year)
    months = {}
    for r in don.annotate(m=TruncMonth('created_at')).values('m').annotate(t=Sum('amount')):
        months.setdefault(r['m'].strftime('%Y-%m'), {'month': r['m'].strftime('%Y-%m'), 'raised': 0, 'spent': 0})['raised'] = money(r['t'])
    for r in sp.annotate(m=TruncMonth('spent_on')).values('m').annotate(t=Sum('amount')):
        months.setdefault(r['m'].strftime('%Y-%m'), {'month': r['m'].strftime('%Y-%m'), 'raised': 0, 'spent': 0})['spent'] = money(r['t'])
    cats = dict(CareSpend.CATEGORIES)
    return {
        'year': year,
        'raised': money(don.aggregate(t=Sum('amount'))['t'] or 0),
        'spent': money(sp.aggregate(t=Sum('amount'))['t'] or 0),
        'gifts': don.count(),
        'by_source': [{'source': r['source'], 'amount': money(r['t']), 'count': r['n']} for r in don.values('source').annotate(t=Sum('amount'), n=Count('id'))],
        'by_category': [{'category': cats.get(r['category'], r['category']), 'amount': money(r['t'])} for r in sp.values('category').annotate(t=Sum('amount'))],
        'by_school': [{'school': s.name, 'raised': money(s.donations.filter(status='confirmed', created_at__year=year).aggregate(t=Sum('amount'))['t'] or 0),
                       'spent': money(s.spends.filter(spent_on__year=year).aggregate(t=Sum('amount'))['t'] or 0)} for s in CareSchool.objects.all()],
        'months': sorted(months.values(), key=lambda m: m['month']),
        'without_receipt': sp.filter(receipt='').count(),
    }


@api_view(['GET'])
@permission_classes([IsAdminRole])
def admin_overview(request):
    st = CareSettings.load()
    try:
        year = int(request.query_params.get('year') or timezone.localdate().year)
    except ValueError:
        year = timezone.localdate().year
    return Response({
        'settings': {'title': st.title, 'tagline': st.tagline, 'story': st.story, 'learners_reached': st.learners_reached,
                     'schools_reached': st.schools_reached, 'contact_phone': st.contact_phone},
        'totals': _totals(),
        'pledged': [_donation(d) for d in CareDonation.objects.filter(status='pledged').select_related('school', 'user')],
        'updates': [_update(u) for u in CareUpdate.objects.select_related('school')[:40]],
        'fund_accounts': {'mtn_phone': st.mtn_phone, 'mtn_name': st.mtn_name, 'airtel_phone': st.airtel_phone, 'airtel_name': st.airtel_name},
        'pending': [_donation(d) for d in CareDonation.objects.filter(status='pending').select_related('school', 'user')],
        'donations': [_donation(d) for d in CareDonation.objects.exclude(status='pending').select_related('school', 'user')[:40]],
        'schools': [_school(s) for s in CareSchool.objects.all()],
        'spending': [_spend(x) for x in CareSpend.objects.select_related('school')[:60]],
        'volunteers': [{'id': v.id, 'name': v.name, 'phone': v.phone, 'email': v.email, 'message': v.message,
                        'status': v.status, 'created_at': v.created_at} for v in CareVolunteer.objects.all()[:60]],
        'categories': [{'value': k, 'label': v} for k, v in CareSpend.CATEGORIES],
        'report': _report(year),
    })


@api_view(['POST'])
@permission_classes([IsAdminRole])
def admin_act(request):
    d = request.data
    act = d.get('action')
    me = request.user

    if act in ('confirm', 'reject'):
        with transaction.atomic():
            don = CareDonation.objects.select_for_update().filter(pk=d.get('id'), status='pending').first()
            if not don:
                return _bad('That gift is not waiting for a decision.', 404)
            don.status = 'confirmed' if act == 'confirm' else 'rejected'
            don.note = clean_text(d.get('note'), 200)
            don.decided_at = timezone.now()
            don.save()
        audit(me, f'care_{act}', f'gift-{don.id}', f'UGX {int(don.amount):,}')
        if act == 'confirm':
            care.thank(don)
        return Response({'detail': 'Gift confirmed.' if act == 'confirm' else 'Gift rejected.'})

    if act == 'cash':      # a gift handed over in person
        amount = as_decimal(d.get('amount'))
        if amount is None or amount <= 0:
            return _bad('Enter the amount.', errors={'amount': 'Enter the amount.'})
        school = CareSchool.objects.filter(pk=d.get('school_id')).first() if d.get('school_id') else None
        CareDonation.objects.create(name=clean_text(d.get('name'), 80), amount=amount, school=school, method='cash',
                                    source='sponsor' if school else 'donate', status='confirmed', decided_at=timezone.now(),
                                    note=clean_text(d.get('note'), 200))
        audit(me, 'care_cash', '', f'UGX {int(amount):,}')
        return Response({'detail': 'Cash gift recorded.'}, status=201)

    if act == 'spend':
        amount = as_decimal(d.get('amount'))
        desc = clean_text(d.get('description'), 200)
        errors = {}
        if amount is None or amount <= 0:
            errors['amount'] = 'Enter the amount spent.'
        if not desc:
            errors['description'] = 'Say what it was spent on.'
        try:
            when = date.fromisoformat(str(d.get('spent_on') or timezone.localdate()))
        except ValueError:
            when = None
            errors['spent_on'] = 'Enter a valid date.'
        if errors:
            return _bad('Please correct the highlighted fields.', errors=errors)
        cat = d.get('category') if d.get('category') in dict(CareSpend.CATEGORIES) else 'other'
        school = CareSchool.objects.filter(pk=d.get('school_id')).first() if d.get('school_id') else None
        ok, pic = _photo(d.get('receipt_photo'))
        if not ok:
            return _bad('That photo is too big or not a picture. Try again.', errors={'receipt_photo': 'Choose a smaller picture.'})
        x = CareSpend.objects.create(spent_on=when, amount=amount, category=cat, description=desc, school=school,
                                     receipt=clean_text(d.get('receipt'), 200), receipt_photo=pic, recorded_by=me)
        audit(me, 'care_spend', f'spend-{x.id}', f'UGX {int(amount):,} {desc}')
        return Response({'detail': 'Spending recorded.'}, status=201)

    if act == 'delete_spend':
        CareSpend.objects.filter(pk=d.get('id')).delete()
        audit(me, 'care_spend_delete', f"spend-{d.get('id')}")
        return Response({'detail': 'Removed.'})

    if act == 'school':
        name = clean_text(d.get('name'), 120)
        if not name:
            return _bad('Enter the school name.', errors={'name': 'Enter the school name.'})
        fields = dict(name=name, place=clean_text(d.get('place'), 120), needs=clean_text(d.get('needs'), 300),
                      pupils=int(as_decimal(d.get('pupils'), 0) or 0), goal=as_decimal(d.get('goal'), 0) or 0,
                      active=str(d.get('active', True)).lower() not in ('0', 'false', 'no'))
        if d.get('id'):
            s = CareSchool.objects.filter(pk=d.get('id')).first()
            if not s:
                return _bad('School not found.', 404)
            for k, v in fields.items():
                setattr(s, k, v)
            s.save()
        else:
            CareSchool.objects.create(**fields)
        return Response({'detail': 'School saved.'}, status=201)

    if act == 'settings':
        st = CareSettings.load()
        st.title = clean_text(d.get('title'), 80) or st.title
        st.tagline = clean_text(d.get('tagline'), 200) or st.tagline
        st.story = clean_text(d.get('story'), 4000)
        st.learners_reached = int(as_decimal(d.get('learners_reached'), 0) or 0)
        st.schools_reached = int(as_decimal(d.get('schools_reached'), 0) or 0)
        st.contact_phone = clean_text(d.get('contact_phone'), 20)
        st.mtn_phone = clean_text(d.get('mtn_phone'), 20)
        st.mtn_name = clean_text(d.get('mtn_name'), 100)
        st.airtel_phone = clean_text(d.get('airtel_phone'), 20)
        st.airtel_name = clean_text(d.get('airtel_name'), 100)
        st.save()
        return Response({'detail': 'Page updated.'})

    if act == 'pledge_paid':     # PrintHub put the pledged money into the fund
        n = CareDonation.objects.filter(pk=d.get('id'), status='pledged').update(status='confirmed', decided_at=timezone.now())
        if not n:
            return _bad('That pledge was not found.', 404)
        audit(me, 'care_pledge_paid', f"gift-{d.get('id')}")
        return Response({'detail': 'Marked as paid into the fund.'})

    if act == 'delete_update':
        CareUpdate.objects.filter(pk=d.get('id')).delete()
        return Response({'detail': 'Removed.'})

    if act == 'update':
        title = clean_text(d.get('title'), 120)
        try:
            when = date.fromisoformat(str(d.get('happened_on') or timezone.localdate()))
        except ValueError:
            return _bad('Enter a valid date.', errors={'happened_on': 'Enter a valid date.'})
        if not title:
            return _bad('Give the story a title.', errors={'title': 'Give the story a title.'})
        ok, pic = _photo(d.get('photo'))
        if not ok:
            return _bad('That photo is too big or not a picture. Try again.', errors={'photo': 'Choose a smaller picture.'})
        school = CareSchool.objects.filter(pk=d.get('school_id')).first() if d.get('school_id') else None
        CareUpdate.objects.create(title=title, body=clean_text(d.get('body'), 2000), happened_on=when, school=school, photo=pic)
        return Response({'detail': 'Story published.'}, status=201)

    if act == 'volunteer':
        v = CareVolunteer.objects.filter(pk=d.get('id')).first()
        if not v or d.get('status') not in ('new', 'contacted', 'active', 'declined'):
            return _bad('Nothing to update.', 404)
        v.status = d.get('status')
        v.save(update_fields=['status'])
        return Response({'detail': 'Updated.'})

    return _bad('Unknown action.')
