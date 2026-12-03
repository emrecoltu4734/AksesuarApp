from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from leads.models import ContactLog, Lead, MessageTemplate, ProductGroup, Source, Status
from leads.services import google_places, scoring
from leads.services.web_enrich import EnrichmentResult


def compute(**kw):
    base = dict(name="X", site_words=[], fit_keywords=[], has_mobile=False, has_landline=False,
                has_instagram=False, activity=0, business_type="UNKNOWN", from_group_search=False)
    base.update(kw)
    return scoring.compute(**base)


class ScoringRuleTests(SimpleTestCase):
    def test_best_case_is_100(self):
        s = compute(fit_keywords=["mayo", "plaj"], has_mobile=True, has_instagram=True,
                    activity=3, business_type="BOUTIQUE")
        self.assertEqual(s.total, 100)
        self.assertEqual(s.level, "Yüksek")
        self.assertEqual(len(s.reasons), 5)

    def test_name_match_is_turkish_aware(self):
        s = compute(name="DENİZ HAŞEMA BUTİK", site_words=["haşema"])
        self.assertIn("+20 firma adında 'haşema' geçiyor", s.reasons)

    def test_fit_keywords_beat_name(self):
        s = compute(name="Mayo Evi", site_words=["mayo"], fit_keywords=["mayo"])
        self.assertTrue(any(r.startswith("+25") for r in s.reasons))
        self.assertFalse(any("firma adında" in r for r in s.reasons))

    def test_closed_is_zero(self):
        s = compute(has_mobile=True, activity=3, closed=True)
        self.assertEqual(s.total, 0)
        self.assertEqual(s.level, "Düşük")

    def test_activity_levels(self):
        self.assertEqual([scoring.activity_level(n) for n in [None, 0, 1, 9, 10, 49, 50]], [0, 0, 1, 1, 2, 2, 3])

    def test_retail_preferred_over_wholesale(self):
        self.assertGreater(compute(business_type="RETAILER").total, compute(business_type="WHOLESALER").total)


class LeadScoreTests(TestCase):
    def test_score_saved_and_updates_on_change(self):
        lead = Lead.objects.create(name="A", source=Source.MANUAL)
        self.assertEqual(lead.priority_score, 5)  # sadece "tip bilinmiyor"
        lead.phone = "0532 123 45 67"
        lead.instagram_username = "a.butik"
        lead.business_type = "BOUTIQUE"
        lead.save()
        lead.refresh_from_db()
        self.assertEqual(lead.priority_score, 15 + 10 + 15)

    def test_update_fields_includes_score(self):
        lead = Lead.objects.create(name="A", source=Source.MANUAL)
        lead.instagram_username = "b.butik"
        lead.save(update_fields=["instagram_username"])
        lead.refresh_from_db()
        self.assertEqual(lead.priority_score, 15)


class ViewTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user("ben", password="gizli-Sifre-123"))
        self.summer = ProductGroup.objects.get(season="SUMMER")

    @override_settings(GOOGLE_PLACES_API_KEY="k")
    @mock.patch("leads.views.google_places.search")
    def test_search_sorted_by_score(self, search):
        weak = google_places.Place(place_id="W", name="Zayıf Ltd", rating_count=0)
        strong = google_places.Place(place_id="S", name="Plaj Butik", phone="905321234567", rating_count=80)
        search.return_value = google_places.SearchResult(places=[weak, strong])
        resp = self.client.get(reverse("leads:search"), {"keyword": "mayo", "city": "Muğla", "grup": self.summer.pk})
        rows = resp.context["rows"]
        self.assertEqual([r["place"].place_id for r in rows], ["S", "W"])
        self.assertContains(resp, "firma adında &#x27;plaj&#x27; geçiyor")
        self.assertContains(resp, 'name="activity_level" value="3"')
        self.assertContains(resp, 'name="google_mobile" value="1"')

    @mock.patch("leads.views.web_enrich.enrich")
    def test_save_stores_signals_and_score_includes_site_fit(self, enrich):
        enrich.return_value = EnrichmentResult(fit_keywords=["mayo", "plaj"], pages_checked=["https://x"])
        self.client.post(reverse("leads:save_from_google"), {
            "place_id": "P1", "name": "Deniz", "website": "https://x", "product_group": self.summer.pk,
            "business_type": "BOUTIQUE", "activity_level": "3", "google_mobile": "1",
        })
        lead = Lead.objects.get(google_place_id="P1")
        self.assertEqual((lead.activity_level, lead.google_mobile), (3, True))
        self.assertEqual(lead.priority_score, 40 + 15 + 20 + 15)

    def test_list_sort_by_score(self):
        Lead.objects.create(name="Düşük", source=Source.MANUAL)
        Lead.objects.create(name="Yüksek", source=Source.MANUAL, business_type="BOUTIQUE", phone="05321234567")
        resp = self.client.get(reverse("leads:list"), {"sirala": "puan"})
        names = [l.name for l in resp.context["page"]]
        self.assertEqual(names[0], "Yüksek")

    @override_settings(CATALOG_URL="https://genel.example/katalog")
    def test_group_catalog_url_overrides_default(self):
        self.summer.catalog_url = "https://yaz.example/katalog"
        self.summer.save()
        lead_summer = Lead.objects.create(name="Y", source=Source.MANUAL, product_group=self.summer)
        lead_plain = Lead.objects.create(name="Z", source=Source.MANUAL)
        t = MessageTemplate.objects.get(name="Katalog gönderimi", channel="WHATSAPP")
        self.assertIn("https://yaz.example/katalog", t.render(lead_summer))
        self.assertIn("https://genel.example/katalog", t.render(lead_plain))
        self.assertEqual(lead_summer.catalog_url, "https://yaz.example/katalog")

    @override_settings(CATALOG_URL="")
    def test_detail_warns_when_no_catalog(self):
        lead = Lead.objects.create(name="Y", source=Source.MANUAL, phone="05321234567")
        resp = self.client.get(reverse("leads:detail", args=[lead.pk]))
        self.assertContains(resp, "Katalog linki tanımlı değil")
        self.assertContains(resp, "katalog gönderdim")

    @override_settings(CATALOG_URL="https://k.example")
    def test_quick_catalog_sent(self):
        lead = Lead.objects.create(name="Y", source=Source.MANUAL, status=Status.REPLIED)
        self.client.post(reverse("leads:quick_catalog_sent", args=[lead.pk]), {"channel": "INSTAGRAM"})
        lead.refresh_from_db()
        self.assertEqual(lead.status, Status.CATALOG_SENT)
        self.assertIsNotNone(lead.next_follow_up)
        log = ContactLog.objects.get(lead=lead)
        self.assertEqual(log.channel, "INSTAGRAM")
        self.assertIn("https://k.example", log.note)

    def test_quick_catalog_sent_does_not_downgrade_order_or_bypass_dnc(self):
        order = Lead.objects.create(name="O", source=Source.MANUAL, status=Status.ORDER)
        self.client.post(reverse("leads:quick_catalog_sent", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.status, Status.ORDER)
        dnc = Lead.objects.create(name="D", source=Source.MANUAL, do_not_contact=True)
        self.client.post(reverse("leads:quick_catalog_sent", args=[dnc.pk]))
        self.assertFalse(ContactLog.objects.filter(lead=dnc).exists())
