from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from leads.models import Lead, MessageTemplate, ProductGroup, Source, Status
from leads.services import google_places, web_enrich
from leads.services.web_enrich import EnrichmentResult


class KeywordMatchTests(SimpleTestCase):
    def test_turkish_case_insensitive_and_word_start(self):
        html = "<p>İSTANBUL'un en güzel MAYOLARI ve Haşema modelleri</p><script>x</script>"
        found = web_enrich.find_keywords(html, ["mayo", "haşema", "istanbul", "bikini", "ayo"])
        self.assertEqual(found, {"mayo", "haşema", "istanbul"})

    def test_no_words(self):
        self.assertEqual(web_enrich.find_keywords("<p>x</p>", []), set())


class ProductGroupModelTests(TestCase):
    def test_seeded_groups_exist(self):
        summer = ProductGroup.objects.get(season="SUMMER")
        self.assertIn("mayo mağazası", summer.keyword_list())
        self.assertIn({"city": "Muğla", "district": "Bodrum", "label": "Bodrum (Muğla)"}, summer.location_list())
        self.assertIn("haşema", summer.site_keyword_list())
        self.assertTrue(summer.is_contact_time(12))
        self.assertFalse(summer.is_contact_time(7))
        self.assertEqual(summer.contact_months_display(), "Aralık, Ocak, Şubat, Mart, Nisan")

    def test_location_without_district_and_bad_months(self):
        g = ProductGroup(name="x", target_locations="Ankara\n\n  ", contact_months="1, 13, a, 2")
        self.assertEqual(g.location_list(), [{"city": "Ankara", "district": "", "label": "Ankara"}])
        self.assertEqual(g.month_numbers(), [1, 2])

    @override_settings(BRAND_NAME="Luminos Butik", CATALOG_URL="https://k.example/katalog")
    def test_render_placeholders(self):
        summer = ProductGroup.objects.get(season="SUMMER")
        lead = Lead.objects.create(name="Plaj Butik", source=Source.MANUAL, product_group=summer)
        t = MessageTemplate.objects.get(product_group=summer, channel="WHATSAPP")
        text = t.render(lead)
        self.assertIn("Plaj Butik ekibine", text)
        self.assertIn("Luminos Butik olarak", text)
        self.assertIn("https://k.example/katalog", text)
        self.assertIn("Trendyol mağazamızda", text)
        self.assertNotIn("{", text)

    @override_settings(BRAND_NAME="Luminos Butik")
    def test_generic_template_updated_and_empty_placeholder_cleaned(self):
        t = MessageTemplate.objects.get(name="İlk mesaj", channel="WHATSAPP", product_group__isnull=True)
        lead = Lead.objects.create(name="A", source=Source.MANUAL)
        text = t.render(lead)
        self.assertIn("Luminos Butik olarak aksesuar", text)
        self.assertNotIn("  ", text)
        self.assertNotIn("{urun_ozet}", text)


class ProductGroupViewTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user("ben", password="gizli-Sifre-123")
        self.client.force_login(user)
        self.summer = ProductGroup.objects.get(season="SUMMER")
        self.winter = ProductGroup.objects.get(season="WINTER")

    def test_search_page_shows_group_chips_without_calling_google(self):
        with mock.patch("leads.views.google_places.search") as search:
            resp = self.client.get(reverse("leads:search"), {"grup": self.summer.pk})
        search.assert_not_called()
        self.assertContains(resp, 'data-fill-keyword="mayo mağazası"')
        self.assertContains(resp, 'data-fill-district="Bodrum"')
        self.assertNotContains(resp, "Arama kelimesi ve şehir gerekli")

    @override_settings(GOOGLE_PLACES_API_KEY="k")
    @mock.patch("leads.views.google_places.search")
    def test_search_keeps_group_for_saving(self, search):
        search.return_value = google_places.SearchResult(places=[google_places.Place(place_id="P1", name="Plaj")])
        resp = self.client.get(reverse("leads:search"), {"keyword": "mayo mağazası", "city": "Muğla",
                                                         "district": "Bodrum", "grup": self.summer.pk})
        search.assert_called_once_with("mayo mağazası Bodrum Muğla", page_token="")
        self.assertContains(resp, f'name="product_group" value="{self.summer.pk}"')

    @mock.patch("leads.views.web_enrich.enrich")
    def test_save_sets_group_and_fit_keywords(self, enrich):
        enrich.return_value = EnrichmentResult(fit_keywords=["haşema", "mayo"], pages_checked=["https://x"])
        self.client.post(reverse("leads:save_from_google"), {
            "place_id": "P5", "name": "Plaj Butik", "website": "https://x", "product_group": self.summer.pk,
        })
        lead = Lead.objects.get(google_place_id="P5")
        self.assertEqual(lead.product_group, self.summer)
        self.assertEqual(lead.fit_keywords, "haşema, mayo")
        self.assertIn("haşema", enrich.call_args.kwargs["fit_words"])

    def test_detail_shows_group_templates_only_for_its_group(self):
        lead = Lead.objects.create(name="Kış Butik", source=Source.MANUAL, phone="05321234567",
                                   product_group=self.winter)
        resp = self.client.get(reverse("leads:detail", args=[lead.pk]))
        self.assertContains(resp, "Kış ürünleri - ilk mesaj")
        self.assertNotContains(resp, "Yaz şapkası - ilk mesaj")
        self.assertContains(resp, "İlk mesaj")  # genel şablon da görünür

    def test_instagram_page_shows_hashtag_links(self):
        resp = self.client.get(reverse("leads:instagram_add"), {"grup": self.summer.pk})
        self.assertContains(resp, "https://www.instagram.com/explore/tags/has%C4%B1r%C5%9Fapka/")

    def test_instagram_bulk_add_with_group(self):
        self.client.post(reverse("leads:instagram_add"), {
            "usernames": "@plaj.butik", "business_type": "BOUTIQUE", "product_group": self.summer.pk,
        })
        self.assertEqual(Lead.objects.get(instagram_username="plaj.butik").product_group, self.summer)

    def test_manual_add_and_duplicate_warning(self):
        url = reverse("leads:manual_add")
        data = {"name": "Deniz Butik", "city": "Muğla", "business_type": "BOUTIQUE",
                "product_group": self.summer.pk, "phone": "0532 111 22 33", "instagram_username": "@deniz.butik"}
        resp = self.client.post(url, data)
        lead = Lead.objects.get(name="Deniz Butik")
        self.assertRedirects(resp, reverse("leads:detail", args=[lead.pk]), fetch_redirect_response=False)
        self.assertEqual(lead.phone, "905321112233")
        self.assertEqual(lead.source, Source.MANUAL)

        data2 = dict(data, instagram_username="", name="deniz butik")
        resp = self.client.post(url, data2)
        self.assertContains(resp, "Benzer kayıt var")
        self.assertEqual(Lead.objects.count(), 1)
        self.client.post(url, dict(data2, confirm="1"))
        self.assertEqual(Lead.objects.count(), 2)

    def test_manual_add_rejects_taken_instagram_even_with_confirm(self):
        Lead.objects.create(name="X", source=Source.MANUAL, instagram_username="alinmis")
        resp = self.client.post(reverse("leads:manual_add"), {
            "name": "Y", "business_type": "UNKNOWN", "instagram_username": "alinmis", "confirm": "1",
        })
        self.assertContains(resp, "başka bir firmada kayıtlı")
        self.assertEqual(Lead.objects.count(), 1)

    def test_report_rates(self):
        for status in [Status.NEW, Status.CONTACTED, Status.REPLIED, Status.ORDER]:
            Lead.objects.create(name=status, source=Source.MANUAL, status=status,
                                product_group=self.summer, business_type="BOUTIQUE")
        resp = self.client.get(reverse("leads:report"))
        row = next(r for r in resp.context["by_group"] if r["label"] == self.summer.name)
        self.assertEqual((row["total"], row["contacted"], row["replied"], row["order"]), (4, 3, 2, 1))
        self.assertEqual((row["reply_rate"], row["order_rate"]), (67, 33))

    def test_list_filter_by_group(self):
        Lead.objects.create(name="Yazcı", source=Source.MANUAL, product_group=self.summer)
        Lead.objects.create(name="Kışçı", source=Source.MANUAL, product_group=self.winter)
        resp = self.client.get(reverse("leads:list"), {"grup": str(self.summer.pk)})
        self.assertContains(resp, "Yazcı")
        self.assertNotContains(resp, "Kışçı")
