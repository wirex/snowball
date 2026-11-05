import time
import unittest

from snowball_slm import (
    analyze_snowball_slm, _classify_news_scopes, _naver_publication_key,
    _is_new_direction_alert,
    format_snowball_slm_message, _format_important_news,
)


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

    def test_chip_weakness_overrides_sp500_rally_for_sox_direction(self):
        article = self._article(
            "S&P 500 futures steady after midterm rally; Nasdaq lags on chip weakness",
            "Semiconductor and AI-infrastructure shares weakened. Qualcomm sank 9.6%, while Nvidia, Marvell and Intel also declined.",
        )
        result = analyze_snowball_slm([article])
        markets = result["market_directions"]
        scopes = _classify_news_scopes(article["title"] + " " + article["summary"])

        self.assertIn("USA", scopes)
        self.assertIn("SOX", scopes)
        self.assertEqual(markets["SOX"]["direction"], "BEARISH")
        self.assertGreaterEqual(markets["SOX"]["negative_points"], 4.0)
        self.assertEqual(markets["US_EQUITY"]["direction"], "BEARISH")

    def test_generic_us_market_rally_does_not_make_sox_bullish(self):
        article = self._article(
            "S&P 500 and Nasdaq rally after election; chipmakers remain in focus"
        )
        result = analyze_snowball_slm([article])
        markets = result["market_directions"]

        self.assertIn("SOX", _classify_news_scopes(article["title"]))
        self.assertEqual(markets["US_EQUITY"]["direction"], "BULLISH")
        self.assertEqual(markets["SOX"]["direction"], "NEUTRAL")
        self.assertEqual(markets["SOX"]["positive_points"], 0.0)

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

    def test_naver_hourly_publication_key_is_stable_and_requires_fresh_timestamp(self):
        meta = {
            "published_fresh": True,
            "published_date": "2026-11-05",
            "published_time": "15시 (분 미제공) KST",
            "direction": "BEARISH",
            "reason": "하락 근거 우세",
        }
        briefing = "📰 [네이버 AI 브리핑]\n• 제목: 시장 하락 경고\n• 네이버 발행일: 2026-11-05"
        first = _naver_publication_key(meta, briefing)
        second = _naver_publication_key(dict(meta), briefing)

        self.assertEqual(first, second)
        self.assertIn("2026-11-05|15시", first)
        self.assertEqual(_naver_publication_key({**meta, "published_fresh": False}, briefing), "")

    def test_naver_briefing_is_embedded_in_integrated_slm_report(self):
        analysis = {
            "direction": "NEUTRAL",
            "analysis_time_kst": "2026-11-05 15:00:00",
            "market_directions": {},
            "positive_points": 0,
            "negative_points": 0,
            "scored_articles": 1,
            "bullish_articles": 0,
            "bearish_articles": 0,
            "sources": "NAVER 1건",
        }
        briefing = (
            "📰 [네이버 AI 브리핑]\n"
            "• 제목: 코스피 약세 확대\n"
            "• 네이버 발행일: 2026-11-05\n"
            "• 네이버 발행 시간: 15시 (분 미제공) KST\n"
            "• 요약: 외국인 매도세로 지수가 하락했다."
        )
        meta = {"direction": "BEARISH", "reason": "하락 근거 우세"}
        message = format_snowball_slm_message(analysis, briefing, meta)

        self.assertIn("📰 [NAVER AI 브리핑 — 신규 발행]", message)
        self.assertIn("• 네이버 방향: 🔴 BEARISH", message)
        self.assertIn("• 요약: 외국인 매도세로 지수가 하락했다.", message)
        self.assertIn("• 네이버 분류 근거: 하락 근거 우세", message)

    def test_identical_market_alert_key_is_not_sent_again_every_five_minutes(self):
        alert_key = "USD:BEARISH|GOLD:BULLISH|TREASURY:BULLISH"

        self.assertFalse(
            _is_new_direction_alert(alert_key, 90.0, 72.0, alert_key)
        )
        self.assertTrue(
            _is_new_direction_alert(
                "USD:BEARISH|GOLD:BULLISH|TREASURY:BULLISH|KOR:BEARISH",
                90.0,
                72.0,
                alert_key,
            )
        )
        self.assertFalse(
            _is_new_direction_alert("NO_DIRECTION", 99.0, 72.0, "")
        )
        self.assertFalse(
            _is_new_direction_alert("USD:BEARISH", 65.0, 72.0, "")
        )

if __name__ == "__main__":
    unittest.main()
