from unittest import mock

import requests
from django.test import TestCase, override_settings

from leads.models import ApiUsage
from leads.services import google_places, quota


class FakeResp:
    def __init__(self, status=200, data=None):
        self.status_code = status
        self._data = data or {}
        self.ok = status < 400

    def json(self):
        return self._data


SAMPLE = {
    "places": [
        {
            "id": "ChIJ_test1",
            "displayName": {"text": "Örnek Şal Toptan", "languageCode": "tr"},
            "formattedAddress": "Merter, İstanbul",
            "nationalPhoneNumber": "0532 123 45 67",
            "internationalPhoneNumber": "+90 532 123 45 67",
            "websiteUri": "https://ornek.com/",
            "rating": 4.6,
            "userRatingCount": 31,
            "businessStatus": "OPERATIONAL",
            "googleMapsUri": "https://maps.google.com/?cid=1",
        },
        {"id": "ChIJ_test2", "displayName": {"text": "Telefonsuz Butik"}},
    ],
    "nextPageToken": "tok2",
}


@override_settings(GOOGLE_PLACES_API_KEY="test-key", GOOGLE_MONTHLY_CALL_LIMIT=2)
class GooglePlacesTests(TestCase):
    def test_search_parses_and_sends_expected_request(self):
        session = mock.Mock()
        session.post.return_value = FakeResp(200, SAMPLE)
        result = google_places.search("şal toptancısı Bursa", session=session)

        args, kwargs = session.post.call_args
        self.assertEqual(args[0], google_places.SEARCH_URL)
        self.assertEqual(kwargs["headers"]["X-Goog-Api-Key"], "test-key")
        self.assertIn("places.nationalPhoneNumber", kwargs["headers"]["X-Goog-FieldMask"])
        self.assertIn("nextPageToken", kwargs["headers"]["X-Goog-FieldMask"])
        self.assertEqual(kwargs["json"]["textQuery"], "şal toptancısı Bursa")
        self.assertNotIn("pageToken", kwargs["json"])

        self.assertEqual(result.next_page_token, "tok2")
        first = result.places[0]
        self.assertEqual(first.name, "Örnek Şal Toptan")
        self.assertEqual(first.phone, "905321234567")
        self.assertTrue(first.is_mobile)
        self.assertEqual(result.places[1].phone, "")

    def test_quota_blocks_after_limit(self):
        session = mock.Mock()
        session.post.return_value = FakeResp(200, SAMPLE)
        google_places.search("a", session=session)
        google_places.search("b", page_token="tok2", session=session)
        self.assertEqual(session.post.call_args.kwargs["json"]["pageToken"], "tok2")
        with self.assertRaises(quota.QuotaExceeded):
            google_places.search("c", session=session)
        self.assertEqual(session.post.call_count, 2)
        self.assertEqual(quota.used_this_month(), 2)

    def test_errors_become_friendly(self):
        session = mock.Mock()
        session.post.return_value = FakeResp(403, {"error": {"message": "API not enabled"}})
        with self.assertRaisesRegex(google_places.PlacesError, "anahtarı reddedildi"):
            google_places.search("x", session=session)
        session.post.return_value = FakeResp(429)
        with self.assertRaisesRegex(google_places.PlacesError, "sınır"):
            google_places.search("x", session=session)

    def test_connection_error(self):
        session = mock.Mock()
        session.post.side_effect = requests.ConnectionError("boom")
        with override_settings(GOOGLE_MONTHLY_CALL_LIMIT=10):
            with self.assertRaisesRegex(google_places.PlacesError, "bağlanılamadı"):
                google_places.search("x", session=session)

    @override_settings(GOOGLE_PLACES_API_KEY="")
    def test_not_configured_makes_no_call_and_uses_no_quota(self):
        session = mock.Mock()
        with self.assertRaises(google_places.NotConfigured):
            google_places.search("x", session=session)
        session.post.assert_not_called()
        self.assertFalse(ApiUsage.objects.exists())

    def test_details(self):
        session = mock.Mock()
        session.get.return_value = FakeResp(200, SAMPLE["places"][0])
        place = google_places.details("ChIJ_test1", session=session)
        self.assertTrue(session.get.call_args.args[0].endswith("/places/ChIJ_test1"))
        self.assertEqual(place.website, "https://ornek.com/")
