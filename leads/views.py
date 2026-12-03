import datetime
import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .cities import CITIES, KEYWORD_SUGGESTIONS
from .forms import (
    ContactLogForm,
    InstagramBulkAddForm,
    LeadForm,
    SaveFromGoogleForm,
    SearchForm,
)
from .models import (
    CLOSED_STATUSES,
    BusinessType,
    Channel,
    ContactLog,
    Lead,
    MessageTemplate,
    Source,
    Status,
)
from .services import google_places, phone, quota, web_enrich
from .services.quota import QuotaExceeded

logger = logging.getLogger(__name__)


def _safe_next(request, fallback: str) -> str:
    nxt = request.POST.get("next") or request.GET.get("next") or ""
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        return nxt
    return fallback


def _follow_up_date(days: int | None = None) -> datetime.date:
    if days is None:
        days = settings.DEFAULT_FOLLOW_UP_DAYS
    return timezone.localdate() + datetime.timedelta(days=days)


# --- Bugün ------------------------------------------------------------------


@login_required
def today(request):
    today_date = timezone.localdate()
    open_leads = Lead.objects.filter(do_not_contact=False).exclude(status__in=CLOSED_STATUSES)
    due = open_leads.filter(next_follow_up__lte=today_date).order_by("next_follow_up", "name")
    fresh = open_leads.filter(status=Status.NEW, next_follow_up__isnull=True).order_by("created_at")[:20]
    counts = dict(Lead.objects.values_list("status").annotate(n=Count("id")))
    funnel = [(label, counts.get(value, 0)) for value, label in Status.choices]
    return render(
        request,
        "leads/today.html",
        {"due": due, "fresh": fresh, "funnel": funnel, "total": sum(counts.values())},
    )


# --- Google arama -----------------------------------------------------------


@login_required
def search(request):
    form = SearchForm(request.GET or None)
    result = None
    saved: dict[str, Lead] = {}
    query = ""
    if form.is_valid():
        query = form.query()
        page_token = request.GET.get("page_token", "")
        try:
            result = google_places.search(query, page_token=page_token)
        except (google_places.PlacesError, QuotaExceeded) as exc:
            messages.error(request, str(exc))
        if result:
            ids = [p.place_id for p in result.places]
            saved = {l.google_place_id: l for l in Lead.objects.filter(google_place_id__in=ids)}

    next_params = None
    if result and result.next_page_token:
        params = request.GET.copy()
        params["page_token"] = result.next_page_token
        next_params = params.urlencode()

    rows = []
    if result:
        for place in result.places:
            rows.append({"place": place, "lead": saved.get(place.place_id)})

    return render(
        request,
        "leads/search.html",
        {
            "form": form,
            "rows": rows,
            "query": query,
            "searched": result is not None,
            "next_params": next_params,
            "keyword_suggestions": KEYWORD_SUGGESTIONS,
            "business_types": BusinessType.choices,
            "quota_used": quota.used_this_month(),
            "quota_limit": quota.limit(),
            "api_configured": bool(settings.GOOGLE_PLACES_API_KEY),
        },
    )


def _apply_enrichment(lead: Lead, website: str) -> list[str]:
    """Web sitesinden bulunanları adaya işler; kullanıcıya gösterilecek notları döner."""
    notes: list[str] = []
    result = web_enrich.enrich(website)
    igs = [u for u in result.instagram_usernames]
    free_igs = [u for u in igs if not Lead.objects.filter(instagram_username=u).exclude(pk=lead.pk).exists()]
    if not lead.instagram_username and len(free_igs) == 1:
        lead.instagram_username = free_igs[0]
        notes.append(f"Instagram bulundu: @{free_igs[0]}")
    elif igs:
        notes.append("Web sitesinde birden fazla/kayıtlı Instagram hesabı var: " + ", ".join("@" + u for u in igs))
    found_numbers = sorted(set(result.whatsapp_phones) | set(result.phones))
    if found_numbers:
        line = "Web sitesindeki numaralar: " + ", ".join(
            phone.format_display(n) + (" (WhatsApp)" if n in result.whatsapp_phones else "")
            for n in found_numbers
        )
        notes.append(line)
        if line not in lead.notes:
            lead.notes = (lead.notes + "\n" + line).strip()
    if not igs and not found_numbers:
        notes.append("Web sitesinde Instagram veya numara bulunamadı.")
    lead.save()
    return notes


@login_required
@require_POST
def save_from_google(request):
    form = SaveFromGoogleForm(request.POST)
    back = _safe_next(request, reverse("leads:search"))
    if not form.is_valid():
        messages.error(request, "Kayıt bilgileri eksik.")
        return redirect(back)
    d = form.cleaned_data
    open_detail = request.POST.get("open") == "1"
    existing = Lead.objects.filter(google_place_id=d["place_id"]).first()
    if existing:
        messages.info(request, f"{existing.name} zaten kayıtlı ({existing.get_status_display()}).")
        return redirect("leads:detail", pk=existing.pk) if open_detail else redirect(back)
    lead = Lead.objects.create(
        name=d["name"],
        city=d.get("city", ""),
        source=Source.GOOGLE,
        search_keyword=d.get("keyword", ""),
        google_place_id=d["place_id"],
        business_type=d.get("business_type") or BusinessType.UNKNOWN,
    )
    info = [f"{lead.name} kaydedildi."]
    if d.get("website"):
        info += _apply_enrichment(lead, d["website"])
    messages.success(request, " ".join(info))
    return redirect("leads:detail", pk=lead.pk) if open_detail else redirect(back)


# --- Instagram (elle bulunan hesaplar) --------------------------------------


@login_required
def instagram_add(request):
    form = InstagramBulkAddForm(request.POST or None)
    report = None
    if request.method == "POST" and form.is_valid():
        valid, invalid = form.parsed()
        existing = {l.instagram_username: l for l in Lead.objects.filter(instagram_username__in=valid)}
        created = []
        for user in valid:
            if user in existing:
                continue
            created.append(
                Lead.objects.create(
                    name=user,
                    instagram_username=user,
                    source=Source.INSTAGRAM,
                    city=form.cleaned_data.get("city", ""),
                    business_type=form.cleaned_data["business_type"],
                    categories=form.cleaned_data.get("categories", ""),
                )
            )
        report = {"created": created, "existing": list(existing.values()), "invalid": invalid}
        if created:
            messages.success(request, f"{len(created)} yeni hesap eklendi.")
        form = InstagramBulkAddForm(
            initial={
                "city": form.cleaned_data.get("city", ""),
                "business_type": form.cleaned_data["business_type"],
                "categories": form.cleaned_data.get("categories", ""),
            }
        )
    return render(request, "leads/instagram_add.html", {"form": form, "report": report})


# --- Aday listesi ve detay ---------------------------------------------------


@login_required
def lead_list(request):
    qs = Lead.objects.all()
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    city = request.GET.get("city", "")
    source = request.GET.get("source", "")
    dnc = request.GET.get("dnc", "")
    if q:
        qs = qs.filter(
            Q(name__icontains=q) | Q(instagram_username__icontains=q) | Q(notes__icontains=q)
            | Q(categories__icontains=q)
        )
    if status:
        qs = qs.filter(status=status)
    if city:
        qs = qs.filter(city=city)
    if source:
        qs = qs.filter(source=source)
    if dnc == "1":
        qs = qs.filter(do_not_contact=True)
    elif dnc == "0":
        qs = qs.filter(do_not_contact=False)
    page = Paginator(qs, 50).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(
        request,
        "leads/lead_list.html",
        {
            "page": page,
            "q": q,
            "status": status,
            "city": city,
            "source": source,
            "dnc": dnc,
            "statuses": Status.choices,
            "sources": Source.choices,
            "cities": CITIES,
            "params": params.urlencode(),
        },
    )


@login_required
def lead_detail(request, pk: int):
    lead = get_object_or_404(Lead, pk=pk)
    live = None
    # Google bilgisi saklanmadığı için gerektiğinde canlı çekilir. Doğrulanmış
    # telefon kaydedildiyse gereksiz çağrı yapılmaz; ?google=1 ile yenilenebilir.
    want_google = lead.google_place_id and (not lead.phone or request.GET.get("google") == "1")
    if want_google:
        try:
            live = google_places.details(lead.google_place_id)
        except (google_places.PlacesError, QuotaExceeded) as exc:
            messages.warning(request, f"Google bilgisi alınamadı: {exc}")

    contact_phone = lead.phone or (live.phone if live else "")
    templates = list(MessageTemplate.objects.all())
    wa_messages, ig_messages = [], []
    for t in templates:
        text = t.render(lead)
        if t.channel == Channel.WHATSAPP:
            wa_messages.append({"t": t, "text": text, "url": phone.whatsapp_url(contact_phone, text)})
        elif t.channel == Channel.INSTAGRAM:
            ig_messages.append({"t": t, "text": text})

    return render(
        request,
        "leads/lead_detail.html",
        {
            "lead": lead,
            "live": live,
            "contact_phone": contact_phone,
            "contact_phone_display": phone.format_display(contact_phone),
            "contact_phone_is_mobile": phone.is_mobile(contact_phone),
            "tel_url": phone.tel_url(contact_phone),
            "wa_messages": wa_messages,
            "ig_messages": ig_messages,
            "edit_form": LeadForm(instance=lead),
            "contact_form": ContactLogForm(),
            "contacts": lead.contacts.all()[:50],
        },
    )


@login_required
@require_POST
def lead_edit(request, pk: int):
    lead = get_object_or_404(Lead, pk=pk)
    form = LeadForm(request.POST, instance=lead)
    if form.is_valid():
        form.save()
        messages.success(request, "Kaydedildi.")
    else:
        errors = "; ".join(f"{form.fields[f].label if f in form.fields else f}: {', '.join(e)}" for f, e in form.errors.items())
        messages.error(request, f"Kaydedilemedi. {errors}")
    return redirect("leads:detail", pk=lead.pk)


@login_required
@require_POST
def quick_contacted(request, pk: int):
    """'Mesaj attım' butonu: temas kaydı + durum + takip tarihi."""
    lead = get_object_or_404(Lead, pk=pk)
    if lead.do_not_contact:
        messages.error(request, "Bu firma 'Bir daha yazma' listesinde.")
        return redirect("leads:detail", pk=lead.pk)
    channel = request.POST.get("channel", Channel.WHATSAPP)
    if channel not in Channel.values:
        channel = Channel.OTHER
    new_status = Status.CONTACTED if lead.status == Status.NEW else ""
    ContactLog.objects.create(
        lead=lead, channel=channel, note=request.POST.get("note", "")[:500], status_after=new_status
    )
    if new_status:
        lead.status = new_status
    lead.next_follow_up = _follow_up_date()
    lead.save()
    messages.success(
        request,
        f"Temas kaydedildi. Takip tarihi: {lead.next_follow_up:%d.%m.%Y}.",
    )
    return redirect(_safe_next(request, reverse("leads:detail", args=[lead.pk])))


@login_required
@require_POST
def log_contact(request, pk: int):
    lead = get_object_or_404(Lead, pk=pk)
    form = ContactLogForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Temas kaydedilemedi.")
        return redirect("leads:detail", pk=lead.pk)
    log = form.save(commit=False)
    log.lead = lead
    log.save()
    if log.status_after:
        lead.status = log.status_after
    days = form.cleaned_data.get("follow_up_days")
    if lead.status in CLOSED_STATUSES:
        lead.next_follow_up = None
    elif days is not None:
        lead.next_follow_up = _follow_up_date(days)
    if lead.status == Status.NOT_INTERESTED and request.POST.get("opt_out"):
        lead.do_not_contact = True
    lead.save()
    messages.success(request, "Temas kaydedildi.")
    return redirect("leads:detail", pk=lead.pk)


@login_required
@require_POST
def save_phone(request, pk: int):
    """Google'da görünen numarayı kullanıcı doğruladıktan sonra kaydeder."""
    lead = get_object_or_404(Lead, pk=pk)
    num = phone.normalize_tr_phone(request.POST.get("phone", ""))
    if not num:
        messages.error(request, "Numara geçersiz.")
    else:
        lead.phone = num
        lead.save()
        messages.success(request, f"Numara kaydedildi: {phone.format_display(num)}")
    return redirect("leads:detail", pk=lead.pk)


@login_required
@require_POST
def enrich_lead(request, pk: int):
    lead = get_object_or_404(Lead, pk=pk)
    website = request.POST.get("website", "").strip()
    if not website and lead.google_place_id:
        try:
            website = google_places.details(lead.google_place_id).website
        except (google_places.PlacesError, QuotaExceeded) as exc:
            messages.error(request, str(exc))
            return redirect("leads:detail", pk=lead.pk)
    if not website:
        messages.warning(request, "Bu firmanın web sitesi bilinmiyor.")
        return redirect("leads:detail", pk=lead.pk)
    for note in _apply_enrichment(lead, website):
        messages.info(request, note)
    return redirect("leads:detail", pk=lead.pk)


@login_required
@require_POST
def toggle_do_not_contact(request, pk: int):
    lead = get_object_or_404(Lead, pk=pk)
    lead.do_not_contact = not lead.do_not_contact
    if lead.do_not_contact:
        lead.next_follow_up = None
    lead.save()
    messages.info(
        request,
        "Bir daha yazılmayacak." if lead.do_not_contact else "'Bir daha yazma' işareti kaldırıldı.",
    )
    return redirect("leads:detail", pk=lead.pk)
