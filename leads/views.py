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
    ManualLeadForm,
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
    ProductGroup,
    Source,
    Status,
)
from .services import google_places, phone, quota, scoring, web_enrich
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
    fresh = open_leads.filter(status=Status.NEW, next_follow_up__isnull=True).order_by(
        "-priority_score", "created_at"
    )[:20]
    counts = dict(Lead.objects.values_list("status").annotate(n=Count("id")))
    funnel = [(label, counts.get(value, 0)) for value, label in Status.choices]
    in_season = [g for g in ProductGroup.objects.filter(is_active=True) if g.is_contact_time(today_date.month)]
    return render(
        request,
        "leads/today.html",
        {
            "due": due,
            "fresh": fresh,
            "funnel": funnel,
            "total": sum(counts.values()),
            "in_season": in_season,
        },
    )


# --- Google arama -----------------------------------------------------------


@login_required
def search(request):
    form = SearchForm(request.GET or None)
    groups = list(ProductGroup.objects.filter(is_active=True))
    selected_group = None
    gid = request.GET.get("grup", "")
    if gid.isdigit():
        selected_group = next((g for g in groups if g.pk == int(gid)), None)
    if not request.GET.get("keyword"):
        # Sadece grup seçildiyse (henüz arama yok) form hatası gösterme.
        form = SearchForm(initial={"grup": selected_group.pk if selected_group else None})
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
            rows.append({
                "place": place,
                "lead": saved.get(place.place_id),
                "score": scoring.score_place(place, selected_group),
                "activity": scoring.activity_level(place.rating_count),
            })
        # En uygun firmalar üstte; Google'ın sırası eşitlikte korunur.
        rows.sort(key=lambda r: -r["score"].total)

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
            "groups": groups,
            "selected_group": selected_group,
        },
    )


def _apply_enrichment(lead: Lead, website: str) -> list[str]:
    """Web sitesinden bulunanları adaya işler; kullanıcıya gösterilecek notları döner."""
    notes: list[str] = []
    fit_words = lead.product_group.site_keyword_list() if lead.product_group else []
    result = web_enrich.enrich(website, fit_words=fit_words)
    if result.fit_keywords:
        lead.fit_keywords = ", ".join(result.fit_keywords)[:300]
        notes.append("Uyum kelimeleri: " + lead.fit_keywords)
    elif fit_words and result.pages_checked:
        notes.append("Web sitesinde ürün grubuyla ilgili kelime bulunamadı.")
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
        product_group=d.get("product_group"),
        activity_level=d.get("activity_level") or 0,
        google_mobile=bool(d.get("google_mobile")),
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
                    product_group=form.cleaned_data.get("product_group"),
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
                "product_group": form.cleaned_data.get("product_group"),
            }
        )
    group = None
    gid = request.GET.get("grup") or request.POST.get("product_group") or ""
    groups = list(ProductGroup.objects.filter(is_active=True))
    if gid.isdigit():
        group = next((g for g in groups if g.pk == int(gid)), None)
        if request.method == "GET" and group:
            form = InstagramBulkAddForm(initial={"product_group": group.pk})
    return render(
        request,
        "leads/instagram_add.html",
        {"form": form, "report": report, "groups": groups, "selected_group": group},
    )


# --- Elle firma ekleme ------------------------------------------------------


@login_required
def manual_add(request):
    form = ManualLeadForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        dupes = []
        if d["instagram_username"]:
            dupes += list(Lead.objects.filter(instagram_username=d["instagram_username"]))
        if d["phone"]:
            dupes += list(Lead.objects.filter(phone=d["phone"]))
        dupes += list(Lead.objects.filter(name__iexact=d["name"].strip(), city=d["city"]))
        if dupes and not request.POST.get("confirm"):
            unique = list({l.pk: l for l in dupes}.values())
            return render(request, "leads/manual_add.html", {"form": form, "dupes": unique})
        if d["instagram_username"] and Lead.objects.filter(instagram_username=d["instagram_username"]).exists():
            form.add_error("instagram_username", "Bu Instagram hesabı başka bir firmada kayıtlı.")
            return render(request, "leads/manual_add.html", {"form": form})
        lead = Lead.objects.create(
            name=d["name"].strip(),
            city=d["city"],
            business_type=d["business_type"],
            product_group=d.get("product_group"),
            phone=d["phone"],
            instagram_username=d["instagram_username"],
            notes=d["notes"],
            source=Source.MANUAL,
        )
        info = [f"{lead.name} eklendi."]
        if d["website"]:
            info += _apply_enrichment(lead, d["website"])
        messages.success(request, " ".join(info))
        return redirect("leads:detail", pk=lead.pk)
    return render(request, "leads/manual_add.html", {"form": form})


# --- Aday listesi ve detay ---------------------------------------------------


@login_required
def lead_list(request):
    qs = Lead.objects.all()
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    city = request.GET.get("city", "")
    source = request.GET.get("source", "")
    dnc = request.GET.get("dnc", "")
    grup = request.GET.get("grup", "")
    order = request.GET.get("sirala", "")
    if order == "puan":
        qs = qs.order_by("-priority_score", "-updated_at")
    if grup.isdigit():
        qs = qs.filter(product_group_id=int(grup))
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
            "grup": grup,
            "order": order,
            "groups": ProductGroup.objects.all(),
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
    # Adayın ürün grubuna özel şablonlar önce, genel şablonlar sonra.
    templates = sorted(
        MessageTemplate.objects.filter(
            Q(product_group__isnull=True) | Q(product_group=lead.product_group_id)
        ).select_related("product_group"),
        key=lambda t: (t.product_group_id is None, not t.is_default, t.name),
    )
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
def quick_catalog_sent(request, pk: int):
    """'Katalog gönderdim' butonu: temas kaydı + durum 'Katalog gönderildi' + takip tarihi."""
    lead = get_object_or_404(Lead, pk=pk)
    if lead.do_not_contact:
        messages.error(request, "Bu firma 'Bir daha yazma' listesinde.")
        return redirect("leads:detail", pk=lead.pk)
    channel = request.POST.get("channel", Channel.WHATSAPP)
    if channel not in Channel.values:
        channel = Channel.OTHER
    # Sipariş/ilgilenmiyor durumundaki firmanın durumu geriye çekilmez.
    new_status = Status.CATALOG_SENT if lead.status not in CLOSED_STATUSES else ""
    ContactLog.objects.create(
        lead=lead, channel=channel, note="Katalog linki gönderildi: " + (lead.catalog_url or "-"),
        status_after=new_status,
    )
    if new_status:
        lead.status = new_status
        lead.next_follow_up = _follow_up_date()
    lead.save()
    messages.success(
        request,
        "Katalog gönderimi kaydedildi."
        + (f" Takip tarihi: {lead.next_follow_up:%d.%m.%Y}." if lead.next_follow_up else ""),
    )
    return redirect("leads:detail", pk=lead.pk)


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


# --- Rapor ------------------------------------------------------------------

# "Yanıt verdi" sayılan durumlar (yanıttan sonraki aşamalar dahil).
_REPLIED = {Status.REPLIED, Status.CATALOG_SENT, Status.ORDER}


def _funnel_rows(field: str, label_fn) -> list[dict]:
    rows: dict = {}
    for key, status, n in Lead.objects.values_list(field, "status").annotate(n=Count("id")):
        row = rows.setdefault(key, {"label": label_fn(key), "total": 0, "contacted": 0, "replied": 0, "order": 0, "not_interested": 0})
        row["total"] += n
        if status != Status.NEW:
            row["contacted"] += n
        if status in _REPLIED:
            row["replied"] += n
        if status == Status.ORDER:
            row["order"] += n
        if status == Status.NOT_INTERESTED:
            row["not_interested"] += n
    out = []
    for row in rows.values():
        c = row["contacted"]
        row["reply_rate"] = round(100 * row["replied"] / c) if c else None
        row["order_rate"] = round(100 * row["order"] / c) if c else None
        out.append(row)
    return sorted(out, key=lambda r: -r["total"])


@login_required
def report(request):
    group_names = dict(ProductGroup.objects.values_list("pk", "name"))
    type_names = dict(BusinessType.choices)
    source_names = dict(Source.choices)
    return render(
        request,
        "leads/report.html",
        {
            "by_group": _funnel_rows("product_group", lambda k: group_names.get(k, "Ürün grubu seçilmemiş")),
            "by_type": _funnel_rows("business_type", lambda k: type_names.get(k, k)),
            "by_source": _funnel_rows("source", lambda k: source_names.get(k, k)),
        },
    )
