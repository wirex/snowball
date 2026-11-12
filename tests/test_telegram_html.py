import unittest

from telegram_html import escape_telegram_html


class TestTelegramHtmlEscaping(unittest.TestCase):
    def test_escapes_ema_bearish_alignment(self):
        self.assertEqual(
            escape_telegram_html("EMA5 < EMA10 < EMA20"),
            "EMA5 &lt; EMA10 &lt; EMA20",
        )

    def test_escapes_greater_than_and_ampersand(self):
        self.assertEqual(
            escape_telegram_html("EMA5 > EMA20 & volume"),
            "EMA5 &gt; EMA20 &amp; volume",
        )

    def test_preserves_intentional_inline_tags(self):
        self.assertEqual(
            escape_telegram_html("<i>주의</i> <code>/auto on</code>"),
            "<i>주의</i> <code>/auto on</code>",
        )

    def test_preserves_existing_html_entities(self):
        self.assertEqual(
            escape_telegram_html("이미 안전한 &lt; 비교식 &amp;"),
            "이미 안전한 &lt; 비교식 &amp;",
        )

    def test_escapes_unknown_tag_like_text(self):
        self.assertEqual(
            escape_telegram_html("literal <unknown> label"),
            "literal &lt;unknown&gt; label",
        )


if __name__ == "__main__":
    unittest.main()
