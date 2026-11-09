import time
import unittest

from snowball_slm import (
    analyze_snowball_slm, _classify_news_scopes, _naver_publication_key,
    _is_new_direction_alert,
    format_snowball_slm_message, _format_important_news,
    _score_news_importance, _score_story, _score_sox_impact,
    summarize_sox_macro_snapshot,
    resolve_sox_final_direction,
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
        # US_EQUITY remains a diagnostic-only compatibility bucket; the final SLM
        # direction and alert key must be sourced from SOX regardless of that bucket.
        self.assertEqual(result["primary_market"], "SOX")
        self.assertEqual(result["direction"], markets["SOX"]["direction"])
        self.assertEqual(result["alert_key"], "SOX:BEARISH")

    def test_generic_us_market_rally_does_not_make_sox_bullish(self):
        article = self._article(
            "S&P 500 and Nasdaq rally after election; chipmakers remain in focus"
        )
        result = analyze_snowball_slm([article])
        markets = result["market_directions"]

        self.assertIn("SOX", _classify_news_scopes(article["title"]))
        self.assertEqual(markets["US_EQUITY"]["direction"], "BULLISH")
        self.assertEqual(markets["SOX"]["direction"], "NEUTRAL")
        self.assertLessEqual(markets["SOX"]["positive_points"], 1.2)
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertEqual(result["alert_key"], "NO_DIRECTION")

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

        self.assertIn("SOX 반도체 향방 🟡 NEUTRAL", summary)
        self.assertIn("SOX 중요 뉴스", important)
        self.assertNotIn("미국 주식 종합", summary)
        self.assertNotIn("한국 주식:", summary)
        self.assertNotIn("금:", summary)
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

        self.assertIn("📰 [NAVER AI 브리핑 — SOX 관점]", message)
        self.assertIn("• SOX 영향: 🟡 NEUTRAL", message)
        self.assertIn("• 요약: 외국인 매도세로 지수가 하락했다.", message)
        self.assertNotIn("네이버 방향:", message)

    def test_identical_market_alert_key_is_not_sent_again_every_five_minutes(self):
        alert_key = "SOX:BEARISH"

        self.assertFalse(
            _is_new_direction_alert(alert_key, 90.0, 72.0, alert_key)
        )
        self.assertTrue(
            _is_new_direction_alert(
                "SOX:BULLISH",
                90.0,
                72.0,
                alert_key,
            )
        )
        self.assertFalse(
            _is_new_direction_alert("NO_DIRECTION", 99.0, 72.0, "")
        )
        self.assertFalse(
            _is_new_direction_alert("SOX:BEARISH", 65.0, 72.0, "")
        )

    def test_qualcomm_slump_is_a_bearish_sox_component_signal(self):
        article = self._article(
            "Qualcomm slumps as weak smartphone chip sales overshadow data-center momentum"
        )
        result = analyze_snowball_slm([article])
        sox = result["market_directions"]["SOX"]

        self.assertEqual(sox["direction"], "BEARISH")
        self.assertEqual(sox["evidence_level"], "DIRECT")
        self.assertGreaterEqual(sox["direct_negative_points"], 2.4)
        self.assertEqual(result["direction"], "BEARISH")

    def test_rates_and_dollar_are_secondary_sox_factors_not_separate_objectives(self):
        article = self._article(
            "Gold hits a two-week high as dollar and Treasury yields ease after US midterm elections"
        )
        result = analyze_snowball_slm([article])
        sox = result["market_directions"]["SOX"]

        self.assertEqual(result["primary_market"], "SOX")
        self.assertEqual(sox["evidence_level"], "MACRO_ONLY")
        self.assertIn("RATES", sox["macro_categories"])
        self.assertIn("USD", sox["macro_categories"])
        self.assertEqual(sox["direct_articles"], 0)

    def test_direct_sox_down_cannot_be_overridden_by_nasdaq_and_macro_rally(self):
        metrics = {
            "^SOX": {
                "daily_available": True, "daily_fresh": True,
                "daily_sentiment_direction": -1, "daily_raw_direction": -1,
                "daily_change_pct": -3.2, "daily_trade_date": "2026-11-05",
                "available": True, "fresh": True, "sentiment_direction": -1,
                "change_5m": -0.2, "change_15m": -0.6,
            },
            "NQ=F": {"daily_available": True, "daily_fresh": True, "daily_contribution": 2.2},
            "^VIX": {"daily_available": True, "daily_fresh": True, "daily_contribution": 1.6},
            "^TNX": {"daily_available": True, "daily_fresh": True, "daily_contribution": 0.55},
            "CL=F": {"daily_available": True, "daily_fresh": True, "daily_contribution": 0.25},
        }
        result = summarize_sox_macro_snapshot(metrics)

        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["regime"], "RISK_OFF")
        self.assertEqual(result["basis"], "DAILY")
        self.assertEqual(result["macro_alignment"], "OPPOSING")
        self.assertEqual(result["macro_supporting_count"], 0)
        self.assertEqual(result["macro_opposing_count"], 4)

    def test_sox_and_soxl_soxs_benchmark_proxy_divergence_is_flagged(self):
        metrics = {
            "^SOX": {
                "daily_available": True, "daily_fresh": True,
                "daily_sentiment_direction": 1, "daily_change_pct": 1.2,
            },
            "SOXX": {
                "daily_available": True, "daily_fresh": True,
                "daily_sentiment_direction": -1, "daily_change_pct": -1.8,
            },
        }
        result = summarize_sox_macro_snapshot(metrics)

        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["soxx_direction"], "BEARISH")
        self.assertTrue(result["soxx_divergence"])
        self.assertIn("불일치", result["execution_warning"])

    def test_soxx_is_never_used_as_phlx_sox_direction_fallback(self):
        metrics = {
            "^SOX": {"daily_available": False, "daily_fresh": False, "available": False, "fresh": False},
            "SOXX": {
                "daily_available": True, "daily_fresh": True,
                "daily_sentiment_direction": -1, "daily_change_pct": -1.4,
            },
        }
        result = summarize_sox_macro_snapshot(metrics)

        self.assertEqual(result["direction"], "INSUFFICIENT")
        self.assertEqual(result["basis"], "INSUFFICIENT")
        self.assertFalse(result["soxx_fallback_used"])
        self.assertEqual(result["soxx_direction"], "BEARISH")
        self.assertEqual(result["primary_source"], "PHLX SOX 직접 데이터 부족")

    def test_no_sox_quote_means_insufficient_even_when_nasdaq_is_bullish(self):
        metrics = {
            "NQ=F": {"daily_available": True, "daily_fresh": True, "daily_contribution": 2.2},
            "^VIX": {"daily_available": True, "daily_fresh": True, "daily_contribution": 1.6},
            "^TNX": {"daily_available": True, "daily_fresh": True, "daily_contribution": 0.55},
        }
        result = summarize_sox_macro_snapshot(metrics)

        self.assertEqual(result["direction"], "INSUFFICIENT")
        self.assertEqual(result["regime"], "INSUFFICIENT")
        self.assertEqual(result["macro_alignment"], "UPWARD_BACKDROP")

    def test_sox_daily_direction_stays_primary_during_intraday_rebound(self):
        metrics = {
            "^SOX": {
                "daily_available": True, "daily_fresh": True,
                "daily_sentiment_direction": -1,
                "available": True, "fresh": True, "sentiment_direction": 1,
                "change_5m": 0.15, "change_15m": 0.32,
            }
        }
        result = summarize_sox_macro_snapshot(metrics)

        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["sox_daily_direction"], "BEARISH")
        self.assertEqual(result["sox_intraday_direction"], "BULLISH")
        self.assertTrue(result["sox_intraday_conflict"])

    def test_sox_intraday_is_used_only_when_daily_sox_is_unavailable(self):
        metrics = {
            "^SOX": {
                "daily_available": False, "daily_fresh": False,
                "available": True, "fresh": True, "sentiment_direction": 1,
                "change_5m": 0.13, "change_15m": 0.28,
            },
            "NQ=F": {"daily_available": True, "daily_fresh": True, "daily_contribution": -2.2},
        }
        result = summarize_sox_macro_snapshot(metrics)

        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["basis"], "INTRADAY_FALLBACK")
        self.assertEqual(result["macro_alignment"], "OPPOSING")

    def test_live_sox_index_overrides_opposing_direct_news_but_warns(self):
        result = resolve_sox_final_direction(
            {
                "direction": "BEARISH", "basis": "DAILY",
                "sox_intraday_conflict": False, "soxx_divergence": False,
            },
            {"direction": "BULLISH", "evidence_level": "DIRECT", "confidence": 85},
            monitor_fresh=True,
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["confidence"], 58.0)
        self.assertTrue(any("직접 뉴스" in item for item in result["warnings"]))

    def test_sox_neutral_index_can_use_direct_semiconductor_news_as_early_bias(self):
        result = resolve_sox_final_direction(
            {"direction": "NEUTRAL", "basis": "DAILY_NEUTRAL"},
            {"direction": "BEARISH", "evidence_level": "DIRECT", "confidence": 88},
            monitor_fresh=True,
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["confidence"], 62.0)
        self.assertEqual(result["basis"], "NEUTRAL_WITH_DIRECT_NEWS")

    def test_sox_neutral_index_is_not_overridden_by_macro_only_news(self):
        result = resolve_sox_final_direction(
            {"direction": "NEUTRAL", "basis": "DAILY_NEUTRAL"},
            {"direction": "BULLISH", "evidence_level": "MACRO_ONLY", "confidence": 70},
            monitor_fresh=True,
        )
        self.assertEqual(result["direction"], "NEUTRAL")

    def test_missing_sox_index_can_use_direct_news_at_limited_confidence(self):
        result = resolve_sox_final_direction(
            {"direction": "INSUFFICIENT"},
            {"direction": "BEARISH", "evidence_level": "DIRECT", "confidence": 90},
            monitor_fresh=False,
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["confidence"], 62.0)
        self.assertEqual(result["basis"], "NEWS_DIRECT_FALLBACK")

    def test_local_bank_cyberattack_is_not_a_sox_important_news_item(self):
        article = self._article(
            "French bank Credit Mutuel Arkea says €100 million missing after cyberattack"
        )
        row = _score_story(article["title"], article["summary"])
        impact = _score_sox_impact(article, row)

        self.assertFalse(impact["relevant"])
        self.assertEqual(_score_news_importance(article, row), 0.0)

    def test_synthetic_sox_news_result_never_uses_us_equity_as_primary_direction(self):
        articles = [
            self._article(
                "S&P 500 futures rally as Nasdaq lags on chip weakness",
                "Semiconductor shares slide; Qualcomm and Nvidia fall.",
            )
        ]
        result = analyze_snowball_slm(articles)

        self.assertEqual(result["primary_market"], "SOX")
        self.assertEqual(result["direction"], result["market_directions"]["SOX"]["direction"])
        self.assertEqual(result["alert_key"], "SOX:BEARISH")
        self.assertEqual(result["positive_points"], result["market_directions"]["SOX"]["positive_points"])
        self.assertEqual(result["negative_points"], result["market_directions"]["SOX"]["negative_points"])
        self.assertEqual(result["reason"], result["market_directions"]["SOX"]["reason"])


    def test_nvidia_ceo_investigation_is_a_critical_direct_sox_risk(self):
        article = self._article(
            "Nvidia falls about 3% in after-hours and perpetual futures trade",
            "Nvidia shares fell in out-of-hours trading after the chipmaker said it was "
            "investigating whether CEO Jensen Huang had been targeted in a foreign "
            "intelligence effort. Prices were around $180.30, down about 3.4% from "
            "Friday's Nasdaq close of $186.64.",
        )
        article["published"] = "11-09 09:05 KST"

        impact = _score_sox_impact(article)
        result = analyze_snowball_slm([article])
        sox = result["market_directions"]["SOX"]
        message = format_snowball_slm_message(result)

        self.assertTrue(impact["critical_risk"])
        self.assertEqual(impact["tier"], "COMPONENT_EVENT_RISK")
        self.assertGreaterEqual(impact["direct_bear"], 4.2)
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(sox["critical_risk_articles"], 1)
        self.assertIn("NVIDIA 경영진", " ".join(sox["direct_reasons"]))
        self.assertIn("기사별 SOX 판정", message)
        self.assertIn("Nvidia falls about 3%", message)
        self.assertIn("11-09 09:05 KST", message)

    def test_fresh_nvidia_governance_risk_blocks_clean_bullish_news_conclusion(self):
        risk_article = self._article(
            "Nvidia falls after board probe into CEO Jensen Huang",
            "Nvidia is investigating whether CEO Jensen Huang was targeted by a "
            "foreign intelligence effort, putting leadership and national-security "
            "questions under scrutiny.",
        )
        bullish_articles = [
            self._article("Nvidia shares rally as AI data-center demand expands"),
            self._article("Nvidia stock surges on stronger AI-chip orders"),
            self._article("Nvidia shares jump as semiconductor demand rises"),
        ]

        result = analyze_snowball_slm([risk_article, *bullish_articles])
        sox = result["market_directions"]["SOX"]

        self.assertGreater(sox["direct_positive_points"], sox["direct_negative_points"])
        self.assertGreaterEqual(sox["critical_risk_bear_points"], 2.4)
        self.assertEqual(sox["critical_risk_articles"], 1)
        self.assertEqual(result["direction"], "MIXED")

if __name__ == "__main__":
    unittest.main()
