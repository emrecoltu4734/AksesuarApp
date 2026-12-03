from django.test import SimpleTestCase

from leads.services import instagram, phone


class PhoneTests(SimpleTestCase):
    def test_formats(self):
        for raw in ["0532 123 45 67", "+90 (532) 123-45-67", "5321234567", "0090 532 123 4567"]:
            self.assertEqual(phone.normalize_tr_phone(raw), "905321234567", raw)

    def test_landline_and_mobile(self):
        self.assertTrue(phone.is_mobile("905321234567"))
        self.assertFalse(phone.is_mobile(phone.normalize_tr_phone("0212 555 44 33")))

    def test_invalid_returns_empty(self):
        for raw in ["", None, "123", "abc", "00 000 000 00 00", "+1 415 555 1234"]:
            self.assertEqual(phone.normalize_tr_phone(raw), "", raw)

    def test_display_and_links(self):
        self.assertEqual(phone.format_display("905321234567"), "0532 123 45 67")
        url = phone.whatsapp_url("905321234567", "Merhaba & selam")
        self.assertEqual(url, "https://wa.me/905321234567?text=Merhaba%20%26%20selam")
        self.assertEqual(phone.whatsapp_url(""), "")


class InstagramTests(SimpleTestCase):
    def test_normalize(self):
        cases = {
            "@Butik.Ayse": "butik.ayse",
            "butik_ayse": "butik_ayse",
            "https://www.instagram.com/butik.ayse/": "butik.ayse",
            "instagram.com/butik.ayse?igsh=abc": "butik.ayse",
            "https://instagram.com/p/ABC123/": "",
            "https://instagram.com/explore/tags/sal/": "",
            "https://evil.com/instagram.com/x": "",
            "bad name": "",
            ".dot": "",
            "a..b": "",
        }
        for raw, expected in cases.items():
            self.assertEqual(instagram.normalize_username(raw), expected, raw)

    def test_links(self):
        self.assertEqual(instagram.dm_url("abc"), "https://ig.me/m/abc")
        self.assertEqual(instagram.profile_url(""), "")
