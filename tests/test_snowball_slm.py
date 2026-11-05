import time
import unittest

from snowball_slm import (\n    analyze_snowball_slm, _classify_news_scopes,\n    format_snowball_slm_message, _format_important_news,\n)


class TestSnowballSlmMarketScopes(unittest.TestCase):
    def _article(self, title, summary=""):
        return {
            "id": str(abs(hash(title))),
            "source": "Reuters",
            "title": title,
            "summary": summary,
            "published": "test",
            "published_ts": time.time(),
        }

    def test_gold_dollar_and_treasury_news_does_not_vote_on_us_equities(self):
        article = self._article(
            "Gold hits a two-week high as dollar, Treasury yields ease after US midterm elections"
        )
        result = analyze_snowball_slm([article])
        markets = result["market_directions"]

        self.assertIn("GOLD", _classify_news_scopes(article["title"]))
        self.assertEqual(markets["GOLD"]["direction"], "BULLISH")
        self.assertEqual(markets["USD"]["direction"], "BEARISH")
        self.assertEqual(markets["TREASURY"]["direction"], "BULLISH")
        self.assertEqual(markets["US_EQUITY"]["direction"], "NEUTRAL")

    def test_korean_large_cap_weakness_is_kor_not_us_equity(self):
        article = self._article("삼성전자와 SK하이닉스 약세로 코스피 하락")
        result = analyze_snowball_slm([article])
        markets = result["market_directions"]
        scopes = _classify_news_scopes(article["title"])

        self.assertIn("KOR", scopes)
        self.assertNotIn("SOX", scopes)
        self.assertEqual(markets["KOR"]["direction"], "BEARISH")
        self.assertEqual(markets["US_EQUITY"]["direction"], "NEUTRAL")

    def test_explicit_sox_drop_is_bearish_for_sox_and_us_equity(self):
        article = self._article(
            "SOX falls 2.5% as semiconductor shares slide while Nasdaq futures weaken"
        )
        result = analyze_snowball_slm([article])
        markets = result["market_directions"]

        self.assertEqual(markets["SOX"]["direction"], "BEARISH")
        self.assertEqual(markets["US_EQUITY"]["direction"], "BEARISH")
        self.assertEqual(markets["GOLD"]["direction"], "NEUTRAL")

    def test_trade_policy_headline_is_macro_not_an_equity_direction_by_itself(self):
        article = self._article(
            "Democrats gain influence over trade agenda, but tariff repeals to hit Trump veto wall"
        )
        result = analyze_snowball_slm([article])
        markets = result["market_directions"]
        scopes = _classify_news_scopes(article["title"])

        self.assertIn("MACRO", scopes)
        self.assertNotIn("USA", scopes)
        self.assertEqual(markets["MACRO"]["direction"], "NEUTRAL")
        self.assertEqual(markets["US_EQUITY"]["direction"], "NEUTRAL")


    def test_neutral_direction_uses_yellow_circle_in_all_slm_reports(self):
        order = ("USA", "SOX", "KOR", "GOLD", "USD", "TREASURY", "OIL", "MACRO")
        markets = {
            key: {"direction": "NEUTRAL", "positive_points": 0, "negative_points": 0}
            for key in order
        }
        analysis = {
            "direction": "NEUTRAL",
            "analysis_time_kst": "2026-11-05 14:59:07",
            "market_directions": markets,
            "positive_points": 0,
            "negative_points": 0,
            "scored_articles": 0,
            "bullish_articles": 0,
            "bearish_articles": 0,
            "sources": "test",
        }

        summary = format_snowball_slm_message(analysis)
        important = _format_important_news([], analysis)

        self.assertIn("미국 주식 종합 🟡 NEUTRAL", summary)
        self.assertIn("미국 주식 종합 🟡 NEUTRAL", important)
        self.assertNotIn("⚪", summary)
        self.assertNotIn("⚪", important)

if __name__ == "__main__":
    unittest.main()
