import datetime
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from leads.models import Channel, ContactLog, Lead, Source, Status
from leads.services import google_places
from leads.services.web_enrich import EnrichmentResult


def place(pid="P1", name="Örnek Şal", phone="905321234567", website=""):
    return google_places.Place(place_id=pid, name=name, phone=phone, website=website, address="Bursa")


class LoggedInTestCase(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("ben", password="gizli-Sifre-123")
        self.client.force_login(self.user)


class AuthTests(TestCase):
    def test_pages_require_login(self):
        for name in ["leads:today", "leads:search", "leads:list", "leads:instagram_add"]:
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 302, name)
            self.assertIn("/giris/", resp["Location"])


@override_settings(GOOGLE_PLACES_API_KEY="k")
class SearchViewTests(LoggedInTestCase):
    @mock.patch("leads.views.google_places.search")
    def test_search_marks_saved_results(self, search):
        Lead.objects.create(name="Kayıtlı", source=Source.GOOGLE, google_place_id="P1")
        search.return_value = google_places.SearchResult(
            places=[place("P1"), place("P2", "Yeni Butik")], next_page_token="t2"
        )
        resp = self.client.get(reverse("leads:search"), {"keyword": "şal toptancısı", "city": "Bursa", "district": "Osmangazi"})
        self.assertEqual(resp.status_code, 200)
        search.assert_called_once_with("şal toptancısı Osmangazi Bursa", page_token="")
        self.assertContains(resp, "Yeni Butik")
        self.assertContains(resp, "Kayıtlı:")
        self.assertContains(resp, "page_token=t2")
        # Google verisi veritabanına yazılmaz
        self.assertEqual(Lead.objects.count(), 1)

    @mock.patch("leads.views.google_places.search", side_effect=google_places.PlacesError("Hata X"))
    def test_search_error_is_shown(self, _search):
        resp = self.client.get(reverse("leads:search"), {"keyword": "a", "city": "Bursa"})
        self.assertContains(resp, "Hata X")

    @mock.patch("leads.views.web_enrich.enrich")
    def test_save_from_google_stores_only_place_id_and_label(self, enrich):
        enrich.return_value = EnrichmentResult(instagram_usernames=["butik.ornek"], whatsapp_phones=["905551112233"])
        resp = self.client.post(
            reverse("leads:save_from_google"),
            {"place_id": "P9", "name": "Örnek Şal", "city": "Bursa", "keyword": "şal",
             "website": "https://ornek.com", "business_type": "WHOLESALER", "open": "1"},
        )
        lead = Lead.objects.get(google_place_id="P9")
        self.assertRedirects(resp, reverse("leads:detail", args=[lead.pk]), fetch_redirect_response=False)
        self.assertEqual(lead.instagram_username, "butik.ornek")
        self.assertEqual(lead.phone, "")  # web sitesinden bulunan numara notlara yazılır, doğrulanmış sayılmaz
        self.assertIn("0555 111 22 33", lead.notes)
        self.assertEqual(lead.business_type, "WHOLESALER")

    @mock.patch("leads.views.web_enrich.enrich")
    def test_save_twice_does_not_duplicate(self, enrich):
        data = {"place_id": "P9", "name": "Örnek"}
        self.client.post(reverse("leads:save_from_google"), data)
        self.client.post(reverse("leads:save_from_google"), data)
        self.assertEqual(Lead.objects.filter(google_place_id="P9").count(), 1)
        enrich.assert_not_called()  # web sitesi yoksa tarama yok

    def test_save_rejects_external_next(self):
        resp = self.client.post(
            reverse("leads:save_from_google"),
            {"place_id": "P8", "name": "X", "next": "https://evil.example/"},
        )
        self.assertEqual(resp["Location"], reverse("leads:search"))


class InstagramAddTests(LoggedInTestCase):
    def test_bulk_add_reports_existing_and_invalid(self):
        Lead.objects.create(name="Eski", source=Source.INSTAGRAM, instagram_username="eski.butik")
        resp = self.client.post(
            reverse("leads:instagram_add"),
            {"usernames": "@Yeni.Butik\nhttps://instagram.com/eski.butik/\nhttps://instagram.com/p/xx\n@yeni.butik",
             "city": "İzmir", "business_type": "BOUTIQUE", "categories": "şal"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Lead.objects.filter(instagram_username="yeni.butik").count(), 1)
        self.assertEqual(Lead.objects.count(), 2)
        self.assertContains(resp, "Zaten kayıtlı")
        self.assertContains(resp, "instagram.com/p/xx")


class LeadFlowTests(LoggedInTestCase):
    def setUp(self):
        super().setUp()
        self.lead = Lead.objects.create(name="Butik A", source=Source.MANUAL, phone="0532 123 45 67",
                                        instagram_username="butik.a")

    def test_detail_without_place_id_makes_no_google_call(self):
        with mock.patch("leads.views.google_places.details") as details:
            resp = self.client.get(reverse("leads:detail", args=[self.lead.pk]))
        details.assert_not_called()
        self.assertContains(resp, "https://wa.me/905321234567?text=")
        self.assertContains(resp, "https://ig.me/m/butik.a")
        self.assertContains(resp, "Butik A")  # {firma} yer tutucusu dolduruldu

    def test_detail_fetches_google_when_no_verified_phone(self):
        lead = Lead.objects.create(name="G", source=Source.GOOGLE, google_place_id="PX")
        with mock.patch("leads.views.google_places.details", return_value=place("PX", phone="902125554433")) as d:
            resp = self.client.get(reverse("leads:detail", args=[lead.pk]))
        d.assert_called_once_with("PX")
        self.assertContains(resp, "sabit hat")
        self.assertContains(resp, "Bu numarayı doğruladım")

    def test_quick_contacted_sets_status_and_follow_up(self):
        self.client.post(reverse("leads:quick_contacted", args=[self.lead.pk]), {"channel": "WHATSAPP"})
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.status, Status.CONTACTED)
        self.assertEqual(self.lead.next_follow_up, timezone.localdate() + datetime.timedelta(days=3))
        self.assertEqual(ContactLog.objects.filter(lead=self.lead, channel=Channel.WHATSAPP).count(), 1)

    def test_do_not_contact_blocks_quick_contact_and_hides_buttons(self):
        self.client.post(reverse("leads:toggle_dnc", args=[self.lead.pk]))
        self.lead.refresh_from_db()
        self.assertTrue(self.lead.do_not_contact)
        self.client.post(reverse("leads:quick_contacted", args=[self.lead.pk]), {"channel": "WHATSAPP"})
        self.assertFalse(ContactLog.objects.exists())
        resp = self.client.get(reverse("leads:detail", args=[self.lead.pk]))
        self.assertNotContains(resp, "wa.me")
        # Bugün listesinde de görünmez
        self.lead.next_follow_up = timezone.localdate()
        self.lead.save()
        self.assertNotContains(self.client.get(reverse("leads:today")), "Butik A")

    def test_log_not_interested_with_opt_out(self):
        self.client.post(
            reverse("leads:log_contact", args=[self.lead.pk]),
            {"channel": "PHONE", "status_after": "NOT_INTERESTED", "note": "istemiyor", "opt_out": "1",
             "follow_up_days": "5"},
        )
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.status, Status.NOT_INTERESTED)
        self.assertTrue(self.lead.do_not_contact)
        self.assertIsNone(self.lead.next_follow_up)

    def test_today_lists_due_follow_ups(self):
        self.lead.next_follow_up = timezone.localdate() - datetime.timedelta(days=1)
        self.lead.status = Status.CONTACTED
        self.lead.save()
        resp = self.client.get(reverse("leads:today"))
        self.assertContains(resp, "Takip zamanı gelenler (1)")

    def test_edit_rejects_duplicate_instagram(self):
        Lead.objects.create(name="B", source=Source.MANUAL, instagram_username="butik.b")
        self.client.post(reverse("leads:edit", args=[self.lead.pk]), {
            "name": "Butik A", "business_type": "UNKNOWN", "instagram_username": "@butik.b", "status": "NEW",
        })
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.instagram_username, "butik.a")

    def test_save_phone(self):
        lead = Lead.objects.create(name="G", source=Source.GOOGLE, google_place_id="PY")
        self.client.post(reverse("leads:save_phone", args=[lead.pk]), {"phone": "905441112233"})
        lead.refresh_from_db()
        self.assertEqual(lead.phone, "905441112233")

    def test_list_filters(self):
        Lead.objects.create(name="Ankara Butik", source=Source.MANUAL, city="Ankara")
        resp = self.client.get(reverse("leads:list"), {"city": "Ankara"})
        self.assertContains(resp, "Ankara Butik")
        self.assertNotContains(resp, "Butik A<")
