# -*- coding: utf-8 -*-
"""SNOWBALL SLM: bilingual, rule-based financial-news context engine.

A lightweight scoring engine (not a neural LLM). It consumes Naver Korean
briefings and global RSS stories through callbacks injected by server.py.
Observation only: it never changes QUANT, trading permissions, or orders.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Sequence
from zoneinfo import ZoneInfo

SNOWBALL_SLM_VERSION = "11.09.11"
DEFAULT_POLL_SECONDS = 300
DEFAULT_ALERT_MIN_CONFIDENCE = 72.0
MAX_ARTICLES = 50

def _naver_publication_key(meta: Dict[str, Any], briefing: str) -> str:
    """Stable identity for one timestamped Naver hourly briefing."""
    if not isinstance(meta, dict) or not bool(meta.get("published_fresh")):
        return ""
    published_date = str(meta.get("published_date") or "").strip()
    published_time = str(meta.get("published_time") or "").strip()
    if not published_date or not published_time:
        return ""
    title_match = re.search(r"(?m)^•\s*제목:\s*(.+?)\s*$", str(briefing or ""))
    title = title_match.group(1).strip() if title_match else ""
    return "|".join((published_date, published_time, title))


# (weight, Korean explanation, context-aware regular expression)
BULL_KO = (
    (5, "코스피 지수 상방 견인", r"(?:코스피|코스닥|국내\s*증시|한국\s*증시).{0,45}(?:위로\s*)?(?:끌어올리|밀어올리|받쳐|상방\s*견인)|(?:위로\s*)?(?:끌어올리|밀어올리|받쳐|상방\s*견인).{0,45}(?:코스피|코스닥|국내\s*증시|한국\s*증시)"),
    (5, "주요 지수 급등·신고가", r"(?:코스피|코스닥|국내\s*증시|한국\s*증시|미국\s*증시|나스닥|다우|S\s*&?\s*P\s*500).{0,55}(?:급등|폭등|강한\s*상승|사상\s*최고|신고가)"),
    (4, "반도체·AI 업종 강세", r"(?:반도체|반도체주|AI\s*업종|기술주|빅테크|엔비디아|삼성전자|SK\s*하이닉스).{0,55}(?:강세|급등|상승세|강한\s*반등|매수세\s*유입|신고가)"),
    (4, "실적 서프라이즈·예상 상회", r"(?:실적|영업이익|순이익|매출|EPS).{0,35}(?:어닝\s*서프라이즈|예상치\s*상회|컨센서스\s*상회|시장\s*기대\s*상회|깜짝\s*실적)"),
    (4, "기업 전망·가이던스 상향", r"(?:가이던스|실적\s*전망|연간\s*전망|매출\s*전망|목표가).{0,30}(?:상향|높여|올려|상향\s*조정)"),
    (4, "반도체·AI 수요 개선", r"(?:반도체|칩|AI|엔비디아|메모리).{0,60}(?:수요\s*(?:급증|회복|개선)|주문\s*(?:급증|증가)|공급\s*부족)"),
    (3, "매수세·자금 유입", r"(?:기관|외국인|투자자|시장).{0,35}(?:순매수|매수세\s*유입|자금\s*유입|대규모\s*매수)"),
    (3, "매출·이익·마진 개선", r"(?:매출|영업이익|순이익|마진|수익성).{0,35}(?:증가|개선|확대|급증|회복|흑자\s*전환)"),
    (3, "주가 상승·저항 돌파", r"(?:주가|주식|지수|선물|증시|종목).{0,35}(?:저항선\s*돌파|고점\s*돌파|상승\s*전환|강한\s*반등|상승\s*가속)"),
    (3, "물가 둔화", r"(?:물가|인플레이션|소비자물가|CPI|PCE).{0,40}(?:둔화|하락|안정|예상치\s*하회)"),
    (3, "미국 국채 금리 하락", r"(?:국채|채권|10년물|10년\s*금리|금리).{0,35}(?:하락|급락|낮아지|안정)"),
    (3, "연준 완화·금리 인하 기대", r"(?:연준|Fed|FOMC|중앙은행).{0,45}(?:비둘기파|완화적|금리\s*인하|긴축\s*완화)"),
    (2, "위험 선호 회복", r"(?:투자심리|위험\s*선호|시장\s*심리|투심).{0,35}(?:개선|회복|강화)|위험\s*자산\s*선호"),
    (2, "VIX·공포지수 하락", r"(?:VIX|공포지수|변동성\s*지수).{0,35}(?:하락|급락|진정|안정)"),
    (2, "시장 반등·회복", r"(?:시장|증시|주가|지수|나스닥|코스피|반도체).{0,40}(?:반등|회복|낙폭\s*축소|상승\s*전환)"),
    (2, "수출·수주 증가", r"(?:수출|수주|신규\s*주문|주문량).{0,30}(?:증가|급증|확대|호조|개선)"),
    (2, "규제·불확실성 완화", r"(?:규제|관세|제재|수출\s*제한|불확실성).{0,40}(?:완화|철회|해제|축소|해소)"),
    (2, "신용·유동성 안정", r"(?:신용\s*위험|유동성|은행권|금융시장).{0,40}(?:안정|개선|회복)"),
)

BEAR_KO = (
    (6, "코스피 지수 하방 견인", r"(?:코스피|코스닥|국내\s*증시|한국\s*증시).{0,45}(?:아래로\s*)?(?:끌어내리|쓸어내리|짓누르|끌어\s*내리|하방\s*압박)|(?:아래로\s*)?(?:끌어내리|쓸어내리|짓누르|끌어\s*내리|하방\s*압박).{0,45}(?:코스피|코스닥|국내\s*증시|한국\s*증시)"),
    (6, "시장 폭락·패닉셀·투매", r"(?:코스피|코스닥|국내\s*증시|한국\s*증시|미국\s*증시|나스닥|다우|증시|시장).{0,55}(?:폭락|패닉셀|투매|붕괴|패닉\s*매도)"),
    # 11.05.23: Recognize common Korean index-close and foreign-flow language.
    (6, "주요 지수 급락·하락 마감", r"(?:코스피|코스닥|국내\s*증시|한국\s*증시|미국\s*증시|나스닥|다우|증시|시장|지수).{0,65}(?:[0-9]+(?:\.[0-9]+)?\s*%대?\s*(?:하락|급락)|하락\s*마감|급락\s*마감|약세\s*마감)"),
    (5, "반도체·AI 업종 급락", r"(?:반도체|반도체주|AI\s*업종|기술주|빅테크|엔비디아|삼성전자|SK\s*하이닉스).{0,55}(?:급락|폭락|매도세|약세|급격한\s*하락|투매)"),
    (5, "SOX·필라델피아 반도체 지수 하락", r"(?:\bSOX\b|필라델피아\s*(?:반도체\s*)?지수|반도체\s*지수).{0,60}(?:급락|폭락|하락|약세|밀리|내려|[-−]\s*\d+(?:\.\d+)?\s*%)"),
    (5, "실적 쇼크·예상 하회", r"(?:실적|영업이익|순이익|매출|EPS).{0,40}(?:실적\s*쇼크|어닝\s*쇼크|어닝\s*미스|예상치\s*하회|컨센서스\s*하회|실망스러운\s*실적)"),
    (4, "기업 전망·가이던스 하향", r"(?:가이던스|실적\s*전망|연간\s*전망|매출\s*전망|목표가).{0,35}(?:하향|낮춰|내려|하향\s*조정)"),
    (4, "수요·주문 급감", r"(?:수요|주문|판매량|출하량).{0,35}(?:급감|급락|붕괴|대폭\s*감소|위축)"),
    (4, "매출·이익·마진 악화", r"(?:매출|영업이익|순이익|마진|수익성).{0,35}(?:급감|급락|악화|감소|적자\s*전환|적자\s*확대)"),
    (4, "반도체 수출 규제·생산 차질", r"(?:반도체|칩|AI|엔비디아|메모리).{0,65}(?:수출\s*규제|수출\s*금지|제재|생산\s*중단|공급\s*차질|수요\s*둔화)"),
    (4, "경기침체·신용·금융위기 우려", r"(?:경기\s*침체|침체\s*우려|신용\s*위기|금융\s*위기|은행\s*위기|유동성\s*위기|디폴트)"),
    (3, "매도세·자금 이탈", r"(?:기관|외국인|투자자|자금|시장).{0,40}(?:대규모\s*매도|순매도|자금\s*이탈|자금\s*유출|매도세\s*확대)"),
    (4, "외국인·기관 매도 집중", r"(?:외국인|기관|투자자|시장|증시|주식|자금).{0,55}(?:매도\s*집중|매도가?\s*(?:쏟아지|집중되|이어지|확대되)|대량\s*매도|매도세가?\s*거세|순매도\s*확대)"),
    (5, "반도체 대형주 급락·붕괴", r"(?:반도체\s*(?:대형주|주요주|업종|주)|반도체|엔비디아|삼성전자|SK\s*하이닉스).{0,55}(?:무너지|급락|폭락|붕괴|5%대\s*하락|매도\s*집중)"),
    (4, "AI 데이터센터 규제 우려", r"(?:AI|인공지능).{0,45}(?:데이터\s*센터|인프라).{0,50}(?:규제\s*(?:우려|강화)|정책\s*불확실성|제한\s*우려)"),
    (3, "미국 국채 금리 급등", r"(?:국채|채권|10년물|10년\s*금리|금리).{0,40}(?:급등|급상승|폭등|상승|치솟)"),
    (3, "인플레이션 재상승", r"(?:물가|인플레이션|CPI|PCE).{0,45}(?:재상승|재가속|급등|예상치\s*상회|상승폭\s*확대)"),
    (3, "연준 긴축·매파 발언", r"(?:연준|Fed|FOMC|중앙은행).{0,45}(?:매파적|긴축|금리\s*인상|고금리\s*장기화)"),
    (3, "위험 회피·투자심리 악화", r"(?:투자심리|위험\s*선호|시장\s*심리|투심).{0,35}(?:악화|위축|급랭|불안\s*확산)|위험\s*회피|안전자산\s*선호"),
    (3, "VIX·공포지수 급등", r"(?:VIX|공포지수|변동성\s*지수).{0,35}(?:급등|폭등|상승|치솟)"),
    (3, "유가 급등·비용 압박", r"(?:유가|국제유가|WTI|브렌트유|원유).{0,40}(?:급등|폭등|치솟|상승)"),
    (3, "낙폭 확대·하락 가속", r"(?:낙폭|하락폭|손실폭).{0,25}(?:확대|키우|커지)|(?:하락|약세).{0,25}(?:가속|심화|확산)"),
    (3, "마진·수익성 압박", r"(?:마진|수익성|영업이익률|이익률).{0,35}(?:악화|하락|축소|압박)"),
    (2, "공장 폐쇄·파업·공급 차질", r"(?:공장|생산|공급망|물류|운송).{0,40}(?:폐쇄|중단|차질|파업|가동\s*중단)"),
    (2, "해고·구조조정", r"(?:대규모\s*)?(?:해고|감원|구조조정|정리해고)"),
    (2, "관세·수출 규제·제재 강화", r"(?:관세|수출\s*규제|제재|규제|수입\s*제한).{0,40}(?:강화|확대|부과|발효|금지)"),
    (2, "신용등급 강등·부도 위험", r"(?:신용등급|신용\s*평가|회사채|국채).{0,35}(?:강등|하향|부도\s*위험|디폴트\s*위험)"),
    (2, "상승분 반납·랠리 약화", r"(?:상승분|오름폭|랠리|상승세).{0,35}(?:반납|축소|소멸|약화)|차익\s*실현\s*매물"),
    (2, "지정학적 긴장·전쟁 위험", r"(?:전쟁|군사\s*충돌|지정학적\s*긴장|봉쇄|공습|확전).{0,45}(?:위험|우려|확대|고조|장기화)?"),
)

BULL_EN = (
    (5, "주요 지수 급등·신고가", r"\b(?:stocks?|equities|markets?|nasdaq|s\s*&\s*p\s*500|dow|wall street|futures)\b.{0,70}\b(?:soar|surge|skyrocket|rally|rallied|jump|record high|all-time high)\b"),
    (5, "주요 지수 강한 반등", r"\b(?:soar|surge|skyrocket|rally|rallied|jump|record high|all-time high)\b.{0,70}\b(?:stocks?|equities|markets?|nasdaq|s\s*&\s*p\s*500|dow|wall street|futures)\b"),
    (4, "반도체·기술주 강세", r"\b(?:semiconductors?|chips?|technology stocks?|tech stocks?|nvidia|nvda|amd|micron|mu|broadcom|avgo|tsmc)\b.{0,70}\b(?:rally|surge|soar|jump|gain|outperform|breakout|higher)\b"),
    (4, "실적 서프라이즈·예상 상회", r"\b(?:earnings|revenue|profits?|eps|sales)\b.{0,45}\b(?:beat estimates|beats estimates|beat expectations|beats expectations|earnings beat|earnings surprise|topped estimates|above expectations)\b"),
    (4, "기업 전망·가이던스 상향", r"\b(?:raises?|raised|lifts?|lifted|boosts?|boosted|upgrades?|upgraded)\b.{0,45}\b(?:guidance|outlook|forecast|price target|full-year target|rating)\b"),
    (4, "반도체·AI 수요 호조", r"\b(?:semiconductors?|chips?|ai infrastructure|nvidia|nvda|micron|memory chips?)\b.{0,75}\b(?:demand surges|surging demand|orders surge|strong demand|demand rebounds|supply shortage)\b"),
    (3, "매출·이익·마진 개선", r"\b(?:revenue|sales|earnings|profits?|margins?)\b.{0,45}\b(?:grow|growth|improve|improved|expand|expanded|rebound|recover|record)\b"),
    (3, "시장 매수세·자금 유입", r"\b(?:investors?|institutions?|funds?)\b.{0,45}\b(?:heavy buying|net buying|buying interest|strong inflows|accumulate)\b"),
    (3, "물가 둔화", r"\b(?:inflation|consumer prices?|cpi|pce|price pressures?)\b.{0,50}\b(?:cools?|cooled|eases?|eased|slows?|moderates?|below expectations|lower than expected)\b"),
    (3, "국채 금리 하락", r"\b(?:treasury|bond|10[- ]year|10yr)\b.{0,45}\b(?:yields?|rates?)\b.{0,35}\b(?:fall|fell|drop|dropped|decline|declined|ease|eased|lower)\b"),
    (3, "연준 완화·금리 인하 기대", r"\b(?:fed|federal reserve|fomc|central bank)\b.{0,55}\b(?:dovish|rate cuts?|cut rates?|easing|monetary easing|policy pivot)\b"),
    (3, "반도체 생산·공급 정상화", r"\b(?:semiconductor|chip|memory|foundry|supply chain)\b.{0,60}\b(?:production resumes|production ramps|supply normalizes|capacity expands|bottlenecks ease)\b"),
    (2, "위험 선호 회복", r"\b(?:risk appetite|risk sentiment|investor sentiment)\b.{0,45}\b(?:improves?|improved|rebounds?|recovers?|strengthens?|returns?)\b|\brisk[- ]on\b"),
    (2, "VIX·공포지수 하락", r"\b(?:vix|fear gauge|volatility index)\b.{0,45}\b(?:falls?|fell|drops?|dropped|slides?|slid|retreats?|eases?|declines?)\b"),
    (2, "숏커버링·공매도 청산", r"\b(?:short covering|short squeeze|short positions? unwind|bear positions? unwind)\b"),
    (2, "시장 반등·손실 회복", r"\b(?:markets?|stocks?|equities|nasdaq|s\s*&\s*p\s*500)\b.{0,45}\b(?:rebound|rebounded|recover|recovered|recoup|recouped)\b"),
    (2, "수출·주문 증가", r"\b(?:exports?|orders?|shipments?|bookings?)\b.{0,45}\b(?:rise|rose|increase|increased|surge|surged|stronger|improve)\b"),
    (2, "규제·불확실성 완화", r"\b(?:tariffs?|sanctions|export restrictions?|regulatory curbs?|uncertainty)\b.{0,45}\b(?:ease|eased|lifted|withdrawn|removed|scaled back|reduced)\b"),
    (2, "신용·유동성 안정", r"\b(?:credit stress|liquidity stress|banking system|financial markets?)\b.{0,45}\b(?:stabilizes?|stabilized|eases?|improves?|recovers?)\b"),
)

BEAR_EN = (
    (6, "시장 폭락·패닉셀", r"\b(?:stocks?|equities|markets?|nasdaq|s\s*&\s*p\s*500|dow|wall street|futures)\b.{0,70}\b(?:crash|collapse|panic selling|capitulation|plunge|massive selloff)\b"),
    (6, "주요 지수 폭락·투매", r"\b(?:crash|collapse|panic selling|capitulation|plunge|massive selloff)\b.{0,70}\b(?:stocks?|equities|markets?|nasdaq|s\s*&\s*p\s*500|dow|wall street|futures)\b"),
    (5, "반도체·기술주 급락", r"\b(?:semiconductors?|chips?|technology stocks?|tech stocks?|nvidia|nvda|amd|micron|mu|broadcom|avgo|tsmc)\b.{0,70}\b(?:selloff|sell-off|plunge|tumble|slump|underperform|slide|slid|drop|dropped|fall|fell)\b"),
    (5, "SOX·필라델피아 반도체 지수 하락", r"\b(?:sox|philadelphia semiconductor index|semiconductor index)\b.{0,65}\b(?:down|falls?|fell|drops?|dropped|slides?|slid|sinks?|sank|plunges?|plunged|lower|loss(?:es)?|declines?)\b|\b(?:down|falls?|fell|drops?|dropped|slides?|slid|sinks?|sank|plunges?|plunged|lower|loss(?:es)?|declines?)\b.{0,65}\b(?:sox|philadelphia semiconductor index|semiconductor index)\b"),
    (5, "실적 쇼크·예상 하회", r"\b(?:earnings|revenue|profits?|eps|sales)\b.{0,45}\b(?:miss(?:es|ed)? estimates?|miss(?:es|ed)? expectations?|earnings miss|earnings shock|profit warning|below expectations|fell short)\b"),
    (4, "기업 전망·가이던스 하향", r"\b(?:cuts?|cut|slashes?|slashed|lowers?|lowered|reduces?|reduced|downgrades?|downgraded)\b.{0,45}\b(?:guidance|outlook|forecast|price target|full-year target|rating)\b"),
    (4, "수요·주문 급감", r"\b(?:demand|orders?|bookings?|shipments?|sales)\b.{0,45}\b(?:collapse|collapsed|plunge|plunged|slump|slumped|sharply lower|weaken|weakened|fall sharply)\b"),
    (4, "매출·이익·마진 악화", r"\b(?:revenue|sales|earnings|profits?|margins?|cash flow)\b.{0,45}\b(?:fall|fell|drop|dropped|decline|declined|slump|slumped|contract|contracted|weakened)\b"),
    (4, "반도체 수출 규제·생산 차질", r"\b(?:semiconductor|chips?|ai infrastructure|nvidia|nvda|memory|foundry)\b.{0,70}\b(?:export ban|export curbs?|restrictions?|sanctions|production halt|supply disruption|demand slowdown)\b"),
    (4, "침체·신용·금융위기 우려", r"\b(?:recession fears?|recession risk|economic slowdown|growth scare|hard landing|credit crisis|credit stress|banking crisis|liquidity crisis|default risk)\b"),
    (3, "시장 매도·자금 유출", r"\b(?:investors?|institutions?|funds?|foreign investors?)\b.{0,50}\b(?:heavy selling|net selling|outflows?|capital flight|aggressive selling)\b"),
    (3, "국채 금리 급등", r"\b(?:treasury|bond|10[- ]year|10yr)\b.{0,45}\b(?:yields?|rates?)\b.{0,35}\b(?:jump|jumped|surge|surged|spike|spiked|rise|rose|climb|climbed|higher)\b"),
    (3, "인플레이션 재가속", r"\b(?:inflation|consumer prices?|cpi|pce|price pressures?)\b.{0,50}\b(?:hotter|sticky|accelerates?|accelerated|reaccelerates?|rises?|rose|jumps?|above expectations|higher than expected)\b"),
    (3, "연준 긴축·매파 발언", r"\b(?:fed|federal reserve|fomc|central bank)\b.{0,55}\b(?:hawkish|rate hikes?|higher for longer|tightening|monetary tightening)\b"),
    (3, "위험 회피·시장 불안", r"\b(?:risk appetite|risk sentiment|investor sentiment)\b.{0,45}\b(?:deteriorates?|deteriorated|weakens?|weakened|sours?|fades?)\b|\brisk[- ]off\b|\bflight to safety\b"),
    (3, "VIX·공포지수 급등", r"\b(?:vix|fear gauge|volatility index)\b.{0,45}\b(?:jumps?|surges?|spikes?|rises?|rose|climbs?|higher)\b"),
    (3, "유가 급등·인플레이션 부담", r"\b(?:crude|oil prices?|brent|wti)\b.{0,45}\b(?:spike|spiked|surge|surged|jump|jumped)\b"),
    (3, "상승분 반납·랠리 약화", r"\b(?:gains?|rally|rallies|advance)\b.{0,40}\b(?:fade|faded|evaporate|evaporated|erase|erased)\b|\b(?:give back|gave back)\b.{0,35}\b(?:gains?|rally|advance)\b"),
    (3, "마진·수익성 압박", r"\b(?:margin|margins|profitability|operating margin)\b.{0,40}\b(?:compression|compressed|pressure|pressured|shrank|deteriorated)\b"),
    (2, "공장 폐쇄·파업·공급 차질", r"\b(?:factory|plant|production|supply chain|logistics|shipping)\b.{0,45}\b(?:closure|closed|halted|shutdown|disruption|disrupted|strike|walkout)\b"),
    (2, "해고·대규모 구조조정", r"\b(?:mass layoffs?|layoffs?|job cuts?|workforce reductions?|restructuring)\b"),
    (2, "관세·수출 규제·제재 강화", r"\b(?:tariffs?|export restrictions?|sanctions|regulatory curbs?|import bans?)\b.{0,45}\b(?:increase|increased|expand|expanded|impose|imposed|tighten|tightened|ban|banned)\b"),
    (2, "신용등급 강등·디폴트", r"\b(?:credit rating|sovereign rating|bond rating|debt rating)\b.{0,40}\b(?:downgrade|downgraded|cut|cuts)\b|\bdefault risk\b|\bbankruptcy\b"),
    (2, "지정학적 긴장·전쟁 위험", r"\b(?:war|military conflict|geopolitical tensions?|blockade|airstrikes?|escalation)\b.{0,45}\b(?:risk|fears?|threat|worsen|escalate)?\b"),
    (2, "차익실현·상승 피로", r"\b(?:profit taking|profit-taking|overbought|rally fatigue|selling pressure)\b"),
)

SOX_INDEX_DOWN = re.compile(
    r"(?:\bSOX\b|philadelphia semiconductor index|semiconductor index).{0,85}\b(?:down|falls?|fell|drops?|dropped|slides?|slid|sinks?|sank|plunges?|plunged|lower|declines?|loss(?:es)?)\b"
    r"|\b(?:down|falls?|fell|drops?|dropped|slides?|slid|sinks?|sank|plunges?|plunged|lower|declines?|loss(?:es)?)\b.{0,85}(?:\bSOX\b|philadelphia semiconductor index|semiconductor index)"
    r"|(?:\bSOX\b|필라델피아\s*(?:반도체\s*)?지수|반도체\s*지수).{0,65}(?:하락|급락|폭락|약세|밀리|내려|[-−]\s*\d+(?:\.\d+)?\s*%)",
    re.IGNORECASE,
)
SOX_INDEX_UP = re.compile(
    r"(?:\bSOX\b|philadelphia semiconductor index|semiconductor index).{0,85}\b(?:up|rises?|rose|gains?|gained|advances?|advanced|rallies|rallied|surges?|surged|higher)\b"
    r"|\b(?:up|rises?|rose|gains?|gained|advances?|advanced|rallies|rallied|surges?|surged|higher)\b.{0,85}(?:\bSOX\b|philadelphia semiconductor index|semiconductor index)"
    r"|(?:\bSOX\b|필라델피아\s*(?:반도체\s*)?지수|반도체\s*지수).{0,65}(?:상승|급등|강세|반등|[+]\s*\d+(?:\.\d+)?\s*%)",
    re.IGNORECASE,
)
SOX_SECTOR_DOWN = re.compile(
    r"\b(?:chip|semiconductor)\s+weakness\b"
    r"|\b(?:semiconductor|chip)\w*\b.{0,70}\b(?:stocks?|shares?|makers?|sector|industry)\b.{0,40}\b(?:under pressure|weaken(?:s|ed|ing)?|slid|sliding|slump(?:s|ed)?|fell|fall|drop(?:s|ped)?|declin(?:e|es|ed)|sell[- ]?off|loss(?:es)?|down)\b"
    r"|\b(?:chip|semiconductor)\s+(?:stocks?|shares?|makers?)\b.{0,70}\b(?:extend(?:ed|s)? losses|remain(?:ed|s)? under pressure|keep sliding|slide|sliding|sell[- ]?off|weak)\b"
    r"|\b(?:weakness|under pressure|sell[- ]?off|sliding|slide|slump|losses)\b.{0,70}\b(?:chip|semiconductor|semis)\b"
    r"|(?:반도체|반도체주|반도체\s*업종|반도체\s*(?:대형주|주요주|주요\s*종목)|칩\s*관련주).{0,65}(?:약세|하락|급락|폭락|매도세|무너지|낙폭|밀리|내려)"
    r"|(?:약세|하락|급락|폭락|매도세|무너지|낙폭).{0,65}(?:반도체|반도체주|반도체\s*업종|반도체\s*(?:대형주|주요주|주요\s*종목)|칩\s*관련주)",
    re.IGNORECASE,
)
SOX_SECTOR_UP = re.compile(
    r"\b(?:semiconductor|chip)\w*\b.{0,70}\b(?:stocks?|shares?|makers?|sector|industry)\b.{0,40}\b(?:rall(?:y|ies|ied)|surge(?:s|d)?|soar(?:s|ed)?|gain(?:s|ed)?|rise(?:s|n)?|rebound(?:s|ed)?|recover(?:s|ed)?|outperform(?:s|ed)?|strong|higher|up)\b"
    r"|\b(?:chip|semiconductor)\s+(?:stocks?|shares?|makers?)\b.{0,70}\b(?:rall(?:y|ies|ied)|surge|jump|gain|rise|rebound|recover|higher|up)\b"
    r"|(?:반도체|반도체주|반도체\s*업종|칩\s*관련주).{0,65}(?:강세|상승|급등|반등|회복|매수세)"
    r"|(?:강세|상승|급등|반등|회복|매수세).{0,65}(?:반도체|반도체주|반도체\s*업종|칩\s*관련주)",
    re.IGNORECASE,
)
SOX_COMPONENT_DOWN = re.compile(
    r"\b(?:qualcomm|qcom|nvidia|nvda|amd|advanced micro devices|micron|mu|broadcom|avgo|marvell|mrvl|intel|tsmc|asml|arm|sandisk|amat|applied materials|lam research|klac|nxp|onsemi|analog devices)\b.{0,70}\b(?:slumps?|sank|sinks?|sliding|plunges?|plunged|tumbles?|tumbled|slides?|slid|drops?|dropped|falls?|fell|declines?|declined|lower|down|off)\b"
    r"|\b(?:slumps?|sank|sinks?|plunges?|plunged|tumbles?|tumbled|slides?|slid|drops?|dropped|falls?|fell|declines?|declined|lower|down|off)\b.{0,70}\b(?:qualcomm|qcom|nvidia|nvda|amd|micron|mu|broadcom|avgo|marvell|mrvl|intel|tsmc|asml|arm|sandisk|amat|klac|nxp|onsemi)\b"
    r"|(?:퀄컴|엔비디아|마이크론|브로드컴|마벨|인텔|TSMC|ASML|ARM|삼성전자|SK\s*하이닉스).{0,45}(?:하락|급락|폭락|약세|밀리|내려)"
    r"|(?:하락|급락|폭락|약세|밀리|내려).{0,45}(?:퀄컴|엔비디아|마이크론|브로드컴|마벨|인텔|TSMC|ASML|ARM)",
    re.IGNORECASE,
)
SOX_COMPONENT_UP = re.compile(
    r"\b(?:qualcomm|qcom|nvidia|nvda|amd|micron|mu|broadcom|avgo|marvell|mrvl|intel|tsmc|asml|arm|sandisk|amat|klac|nxp|onsemi|analog devices)\b.{0,70}\b(?:rall(?:y|ies|ied)|surge(?:s|d)?|soar(?:s|ed)?|jump(?:s|ed)?|gain(?:s|ed)?|rise(?:s|n)?|rebound(?:s|ed)?|recover(?:s|ed)?|outperform(?:s|ed)?|higher|up)\b"
    r"|\b(?:rall(?:y|ies|ied)|surge(?:s|d)?|soar(?:s|ed)?|jump(?:s|ed)?|gain(?:s|ed)?|rise(?:s|n)?|rebound(?:s|ed)?|recover(?:s|ed)?|outperform(?:s|ed)?|higher|up)\b.{0,70}\b(?:qualcomm|qcom|nvidia|nvda|amd|micron|mu|broadcom|avgo|marvell|mrvl|intel|tsmc|asml|arm)\b"
    r"|(?:퀄컴|엔비디아|마이크론|브로드컴|마벨|인텔|TSMC|ASML|ARM).{0,45}(?:상승|급등|강세|반등)"
    r"|(?:상승|급등|강세|반등).{0,45}(?:퀄컴|엔비디아|마이크론|브로드컴|마벨|인텔|TSMC|ASML|ARM)",
    re.IGNORECASE,
)
SOX_COMPONENT_EVENT_RISK = re.compile(
    r"\b(?:nvidia|nvda|amd|advanced micro devices|qualcomm|qcom|micron|mu|broadcom|avgo|marvell|mrvl|intel|tsmc|asml|arm|sandisk)\b.{0,180}\b(?:investigat\w*|probe\w*|scrutin\w*|foreign intelligence|espionage|spying|national security|indict\w*|antitrust|fraud|bribery|corruption|export ban|export curbs?|sanction\w*|lawsuit|criminal case)\b"
    r"|\b(?:investigat\w*|probe\w*|scrutin\w*|foreign intelligence|espionage|spying|national security|indict\w*|antitrust|fraud|bribery|corruption|export ban|export curbs?|sanction\w*|lawsuit|criminal case)\b.{0,180}\b(?:nvidia|nvda|amd|advanced micro devices|qualcomm|qcom|micron|mu|broadcom|avgo|marvell|mrvl|intel|tsmc|asml|arm|sandisk)\b"
    r"|(?:엔비디아|퀄컴|마이크론|브로드컴|마벨|인텔|TSMC|ASML|ARM).{0,100}(?:조사|수사|의혹|정보기관|간첩|스파이|국가안보|반독점|제재|수출\s*금지|규제\s*조사|경영진\s*리스크)"
    r"|(?:조사|수사|의혹|정보기관|간첩|스파이|국가안보|반독점|제재|수출\s*금지|규제\s*조사|경영진\s*리스크).{0,100}(?:엔비디아|퀄컴|마이크론|브로드컴|마벨|인텔|TSMC|ASML|ARM)",
    re.IGNORECASE,
)

# SOX-specific pressure affects the semiconductor bucket and US-equity risk priority.
SOX_DOWN = re.compile(
    r"(?:"
    r"\bSOX\b|philadelphia semiconductor index|semiconductor index"
    r").{0,85}\b(?:down|falls?|fell|drops?|dropped|slides?|slid|sinks?|sank|plunges?|plunged|lower|declines?|loss(?:es)?)\b"
    r"|(?:\bSOX\b|필라델피아\s*(?:반도체\s*)?지수|반도체\s*지수).{0,65}(?:하락|급락|폭락|약세|밀리|내려|[-−]\s*\d+(?:\.\d+)?\s*%)"
    r"|\b(?:chip|semiconductor)\s+weakness\b"
    r"|\b(?:semiconductor|chip)\w*\b.{0,70}\b(?:stocks?|shares?|makers?)\b.{0,40}\b(?:under pressure|weaken(?:s|ed|ing)?|slid|slump(?:s|ed)?|fell|drop(?:s|ped)?|declin(?:e|es|ed)|sell[- ]?off|loss(?:es)?|down)\b"
    r"|(?:반도체|반도체주|반도체\s*업종|칩\s*관련주).{0,65}(?:약세|하락|급락|폭락|매도세|무너지|낙폭|밀리|내려)",
    re.IGNORECASE,
)


SOX_AI_UP = re.compile(
    r"\b(?:ai|artificial intelligence|data cent(?:er|re)|hyperscalers?|cloud providers?)\b.{0,85}\b(?:capex|capital spending|investment|spending|orders?|demand)\b.{0,45}\b(?:rise|rises|rose|increase|increased|surge|surges|surged|strong|boost|boosted|expand|expanded|accelerate|accelerated)\b"
    r"|\b(?:semiconductor|chip|memory|hbm)\w*\b.{0,75}\b(?:demand|orders?|shipments?|sales)\b.{0,45}\b(?:rise|rises|rose|increase|increased|surge|surges|surged|strong|robust|accelerate|accelerated)\b"
    r"|(?:AI|인공지능|데이터\s*센터|하이퍼스케일러).{0,70}(?:투자|설비투자|CAPEX|자본지출|주문|수요).{0,40}(?:증가|확대|상향|급증|호조|강화)"
    r"|(?:반도체|칩|메모리|HBM).{0,60}(?:수요|주문|출하).{0,35}(?:증가|급증|회복|개선|확대)",
    re.IGNORECASE,
)
SOX_AI_DOWN = re.compile(
    r"\b(?:ai|artificial intelligence|data cent(?:er|re)|hyperscalers?|cloud providers?)\b.{0,85}\b(?:capex|capital spending|investment|spending|orders?|demand)\b.{0,45}\b(?:cut|cuts|cutting|reduce|reduces|reduced|lower|lowers|lowered|delay|delays|delayed|slow|slows|slowed|weaken|weakens|weakened|fall|falls|fell|drop|drops|dropped)\b"
    r"|\b(?:semiconductor|chip|memory|hbm)\w*\b.{0,75}\b(?:demand|orders?|shipments?|sales)\b.{0,45}\b(?:fall|falls|fell|drop|drops|dropped|decline|declines|declined|slump|slumps|slumped|weak|weaken|weakened|slow|slows|slowed)\b"
    r"|\b(?:semiconductor|chip|memory)\w*\b.{0,85}\b(?:export ban|export curb|export restriction|sanction|production halt|supply disruption|capacity cut)\b"
    r"|(?:AI|인공지능|데이터\s*센터|하이퍼스케일러).{0,70}(?:투자|설비투자|CAPEX|자본지출|주문|수요).{0,40}(?:감소|축소|하향|지연|둔화|취소|규제\s*우려)"
    r"|(?:반도체|칩|메모리|HBM).{0,60}(?:수요|주문|출하).{0,35}(?:감소|급감|둔화|위축|취소|하향)"
    r"|\b(?:ai|artificial intelligence|data cent(?:er|re)|ai infrastructure)\b.{0,70}\b(?:regulation|regulatory curbs?|restrictions?|limits?|bans?)\b.{0,35}\b(?:fear|fears|concern|concerns|tighten|tightens|tightening|restrict|restricts|restricted|limit|limits|limited|ban|bans|banned)\b"
    r"|(?:AI|인공지능|데이터\s*센터|AI\s*인프라).{0,70}(?:규제\s*(?:우려|강화|가능성)|제한\s*우려|정책\s*불확실성)",
    re.IGNORECASE,
)
SOX_KOREA_SEMI_DOWN = re.compile(
    r"(?:삼성전자|SK\s*하이닉스).{0,45}(?:하락|급락|약세|매도|하향)"
    r"|(?:하락|급락|약세|매도|하향).{0,45}(?:삼성전자|SK\s*하이닉스)",
    re.IGNORECASE,
)
SOX_KOREA_SEMI_UP = re.compile(
    r"(?:삼성전자|SK\s*하이닉스).{0,45}(?:상승|급등|강세|매수|상향)"
    r"|(?:상승|급등|강세|매수|상향).{0,45}(?:삼성전자|SK\s*하이닉스)",
    re.IGNORECASE,
)
SOX_MACRO_RULES = (
    ("RATES", 1.0, "미국 장기금리 하락은 성장주 밸류에이션에 우호적", r"\b(?:treasury|bond|10[- ]year|10yr)\b.{0,50}\b(?:yield|yields|rate|rates)\b.{0,35}\b(?:fall|falls|fell|drop|drops|dropped|ease|eases|eased|decline|declines|declined|lower|retreat|retreats|retreated)\b|(?:국채|미국채|채권|10년물).{0,35}(?:금리|수익률).{0,25}(?:하락|급락|낮아|내려)"),
    ("RATES", -1.0, "미국 장기금리 상승은 성장주 밸류에이션에 부담", r"\b(?:treasury|bond|10[- ]year|10yr)\b.{0,50}\b(?:yield|yields|rate|rates)\b.{0,35}\b(?:rise|rises|rose|jump|jumps|jumped|surge|surges|surged|spike|spikes|spiked|higher|climb|climbs|climbed)\b|(?:국채|미국채|채권|10년물).{0,35}(?:금리|수익률).{0,25}(?:상승|급등|치솟)"),
    ("USD", 0.45, "달러 약세는 미국 대형 기술주 실적 환산에 우호적", r"\b(?:u\.s\.\s*)?(?:dollar|greenback|dxy|dollar index)\b.{0,55}\b(?:ease|eases|eased|weaken|weakens|weakened|fall|falls|fell|slip|slips|slipped|decline|declines|declined|lower|soften|softens|softened)\b|(?:달러|달러화|달러\s*인덱스).{0,25}(?:약세|하락|약화)"),
    ("USD", -0.45, "달러 강세는 글로벌 반도체 매출 환산과 금융여건에 부담", r"\b(?:u\.s\.\s*)?(?:dollar|greenback|dxy|dollar index)\b.{0,55}\b(?:strengthen|strengthens|strengthened|firm|firms|firmed|rise|rises|rose|gain|gains|gained|surge|surges|surged|higher|advance|advances|advanced)\b|(?:달러|달러화|달러\s*인덱스).{0,25}(?:강세|상승|강화)"),
    ("VIX", 0.8, "변동성 하락은 반도체 위험선호에 우호적", r"\b(?:vix|fear gauge|volatility index)\b.{0,45}\b(?:fall|falls|fell|drop|drops|dropped|slide|slides|slid|retreat|retreats|retreated|ease|eases|eased|decline|declines|declined|lower)\b|(?:VIX|공포지수|변동성\s*지수).{0,25}(?:하락|진정|안정)"),
    ("VIX", -0.8, "변동성 상승은 반도체 위험선호에 부담", r"\b(?:vix|fear gauge|volatility index)\b.{0,45}\b(?:jump|jumps|jumped|surge|surges|surged|spike|spikes|spiked|rise|rises|rose|climb|climbs|climbed|higher)\b|(?:VIX|공포지수|변동성\s*지수).{0,25}(?:급등|상승|치솟)"),
    ("OIL", 0.25, "유가 하락은 물가·비용 압력을 일부 완화", r"\b(?:crude(?:\s*oil)?|wti|brent|oil prices?)\b.{0,55}\b(?:fall|falls|fell|drop|drops|dropped|slide|slides|slid|tumble|tumbles|tumbled|decline|declines|declined|lower)\b|(?:국제)?유가.{0,25}(?:하락|급락)"),
    ("OIL", -0.35, "유가 상승은 물가·금리 부담을 키울 수 있음", r"\b(?:crude(?:\s*oil)?|wti|brent|oil prices?)\b.{0,55}\b(?:rise|rises|rose|surge|surges|surged|jump|jumps|jumped|climb|climbs|climbed|higher)\b|(?:국제)?유가.{0,25}(?:상승|급등|폭등)"),
    ("FED_INFLATION", 0.9, "연준 완화·물가 둔화는 반도체 성장주에 우호적", r"\b(?:fed|federal reserve|fomc|central bank)\b.{0,55}\b(?:dovish|rate cuts?|cut rates?|easing|monetary easing|policy pivot)\b|\b(?:inflation|consumer prices?|cpi|pce|price pressures?)\b.{0,50}\b(?:cools?|cooled|eases?|eased|slows?|moderates?|below expectations|lower than expected)\b|(?:연준|FOMC).{0,45}(?:완화|비둘기파|금리\s*인하)|(?:물가|인플레이션|CPI|PCE).{0,40}(?:둔화|안정|예상치\s*하회)"),
    ("FED_INFLATION", -0.9, "매파적 통화정책·물가 재가속은 반도체에 부담", r"\b(?:fed|federal reserve|fomc|central bank)\b.{0,55}\b(?:hawkish|rate hikes?|higher for longer|tightening|monetary tightening)\b|\b(?:inflation|consumer prices?|cpi|pce|price pressures?)\b.{0,50}\b(?:hotter|sticky|accelerates?|accelerated|reaccelerates?|above expectations|higher than expected)\b|(?:연준|FOMC).{0,45}(?:매파|긴축|금리\s*인상)|(?:물가|인플레이션|CPI|PCE).{0,40}(?:재상승|재가속|예상치\s*상회|급등)"),
    ("NASDAQ", 0.8, "나스닥·기술주 강세는 반도체 수급에 우호적", r"\b(?:nasdaq|nasdaq futures?|nq futures?|technology stocks?|tech stocks?)\b.{0,55}\b(?:rally|rallies|rallied|rise|rises|rose|gain|gains|gained|surge|surges|surged|higher|advance|advances|advanced|outperform)\b|\b(?:nasdaq|nasdaq futures?|nq futures?)\b.{0,40}\b(?:up|positive)\b|(?:나스닥|기술주).{0,35}(?:상승|강세|급등|반등)"),
    ("NASDAQ", -0.8, "나스닥·기술주 약세는 반도체 수급에 부담", r"\b(?:nasdaq|nasdaq futures?|nq futures?|technology stocks?|tech stocks?)\b.{0,55}\b(?:lag|lags|lagged|fall|falls|fell|drop|drops|dropped|slide|slides|slid|sell[- ]?off|weaken|weakens|weakened|lower|underperform)\b|\b(?:nasdaq|nasdaq futures?|nq futures?)\b.{0,40}\b(?:down|negative)\b|(?:나스닥|기술주).{0,35}(?:하락|약세|급락)"),
    ("SP500", 0.3, "S&P 500 강세는 위험선호 보조 신호", r"\b(?:s\s*&\s*p\s*500|sp500|s&p futures?)\b.{0,55}\b(?:rally|rallies|rallied|rise|rises|rose|gain|gains|gained|surge|surges|surged|higher|advance|advances|advanced|up)\b"),
    ("SP500", -0.3, "S&P 500 약세는 위험선호 보조 부담", r"\b(?:s\s*&\s*p\s*500|sp500|s&p futures?)\b.{0,55}\b(?:fall|falls|fell|drop|drops|dropped|slide|slides|slid|sell[- ]?off|lower|down|decline|declines|declined)\b"),
)

NEG_EN = re.compile(
    r"\b(?:not|never|no longer|failed? to|fails? to|did not|does not|do not|is not|are not|was not|were not|unable to|without)\b(?:\s+\w+){0,3}\s*$",
    re.IGNORECASE,
)
NEG_KO_AFTER = re.compile(r"^\s*(?:하지\s*않|하지\s*못|않았|않고|않으며|않는|아니(?:다|고|었)|없(?:다|고|으며)|못했)")


def _negated(text: str, match: re.Match, lang: str) -> bool:
    prefix = text[max(0, match.start() - 75):match.start()]
    if lang == "en":
        return False if re.search(r"\bnot only\b", prefix, re.I) else bool(NEG_EN.search(prefix))
    return bool(NEG_KO_AFTER.search(text[match.end():match.end() + 35]))


def _score_story(title: str, summary: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "bull": 0.0, "bear": 0.0, "bull_ko": 0.0, "bear_ko": 0.0,
        "bull_en": 0.0, "bear_en": 0.0, "bull_reasons": [], "bear_reasons": [],
        "sox_down": False,
    }
    seen = set()
    groups = (("ko", "bull", BULL_KO), ("ko", "bear", BEAR_KO),
              ("en", "bull", BULL_EN), ("en", "bear", BEAR_EN))
    for segment, multiplier in ((str(title or ""), 1.45), (str(summary or ""), 0.85)):
        if not segment.strip():
            continue
        for lang, polarity, patterns in groups:
            for weight, label, pattern in patterns:
                key = (lang, polarity, label)
                if key in seen:
                    continue
                match = re.search(pattern, segment, re.I)
                if not match:
                    continue
                seen.add(key)
                actual = polarity
                points = float(weight) * multiplier
                if _negated(segment, match, lang):
                    actual = "bear" if polarity == "bull" else "bull"
                    points *= 0.55
                    label += "(부정문 보정)"
                out[actual] += points
                out[f"{actual}_{lang}"] += points
                out[f"{actual}_reasons"].append(label)
    combined = f"{title or ''}. {summary or ''}"
    if SOX_DOWN.search(combined):
        out["sox_down"] = True
        out["bear"] += 5.0
        out["bear_en" if re.search(r"[A-Za-z]", combined) else "bear_ko"] += 5.0
        out["bear_reasons"].append("SOX/필라델피아 반도체 지수 하락(우선 반영)")
    for key in ("bull", "bear", "bull_ko", "bear_ko", "bull_en", "bear_en"):
        out[key] = min(10.0, out[key])
    out["bull_reasons"] = list(dict.fromkeys(out["bull_reasons"]))[:8]
    out["bear_reasons"] = list(dict.fromkeys(out["bear_reasons"]))[:8]
    return out


def _recency(published_ts: Any, now_ts: float) -> float:
    try:
        age = max(0.0, now_ts - float(published_ts or now_ts))
    except (TypeError, ValueError):
        return 0.4
    if age <= 3 * 3600:
        return 1.0
    if age <= 6 * 3600:
        return 0.85
    if age <= 12 * 3600:
        return 0.65
    return 0.4


def _title_key(value: Any) -> str:
    return re.sub(r"[^\w가-힣]+", " ", str(value or "").lower()).strip()


def _classify_news_scopes(text: str, source: str = "") -> List[str]:
    """Identify the asset/market actually discussed; never infer US equities from gold alone."""
    value = str(text or "").lower()
    scopes = []
    patterns = {
        "KOR": r"(?:\bkospi\b|\bkosdaq\b|\bkrx\b|코스피|코스닥|한국\s*증시|국내\s*증시|코리아\s*주식|korean\s*(?:stocks?|equities)|삼성전자|samsung electronics|sk\s*하이닉스|sk\s*hynix|kodex\s*200)",
        "SOX": r"(?:\bsox\b|philadelphia semiconductor|semiconductor(?:s)?|chipmaker|chipmakers|chips?\b|nvidia|\bnvda\b|\bamd\b|micron|\bmu\b|broadcom|\bavgo\b|tsmc|asml|arm holdings|반도체|엔비디아|메모리\s*반도체)",
        "USA": r"(?:\bnasdaq\b|\bs\s*&\s*p\s*500\b|\bs&p\s*500\b|\bdow(?:\s*jones)?\b|wall street|u\.s\.\s*stocks?|us\s*stocks?|american\s*stocks?|u\.s\.\s*equities|us\s*equities|미국\s*증시|미국\s*주식|뉴욕\s*증시|나스닥|다우지수)",
        "GOLD": r"(?:\bgold\b|\bbullion\b|precious\s*metals?|xau(?:usd)?|금값|금\s*가격|금\s*선물|금\s*현물|금\s*시세)",
        "USD": r"(?:\bu\.s\.\s*dollar\b|\busd\b|\bdollar(?:\s*index)?\b|\bgreenback\b|\bdxy\b|달러|달러화|달러\s*인덱스)",
        "TREASURY": r"(?:\bu\.s\.\s*treasur(?:y|ies)\b|\btreasury\s*yields?\b|\btreasury\s*bonds?\b|\b10[- ]year\s*(?:yield|treasury|bond)?\b|\b10yr\b|\bbond\s*yields?\b|국채|미국채|미\s*국채|국채금리|채권\s*금리|10년물|10년\s*금리)",
        "OIL": r"(?:\bcrude(?:\s*oil)?\b|\bwti\b|\bbrent\b|\boil\s*prices?\b|원유|국제유가|유가|브렌트유)",
        "MACRO": r"(?:\bfederal reserve\b|\bfed\b|\bfomc\b|\bcpi\b|\bpce\b|\binflation\b|\bnonfarm payrolls?\b|\bunemployment\b|\bgdp\b|\btariffs?\b|\bsanctions\b|\bcentral banks?\b|\bmidterm elections?\b|\belection\b|\btrade agenda\b|\bgovernment shutdown\b|\brecession\b|연준|금리\s*정책|물가|인플레이션|고용지표|실업률|GDP|관세|무역정책|제재|중간선거|대선|총선|정부\s*셧다운|경기침체)",
    }
    for scope, pattern in patterns.items():
        if not re.search(pattern, value, re.I):
            continue
        if scope == "SOX" and "KOR" in scopes:
            explicit_sox_or_us_chip = re.search(
                r"(?:\bSOX\b|philadelphia semiconductor index|nvidia|\bnvda\b|\bamd\b|micron|\bmu\b|broadcom|\bavgo\b|tsmc|asml|arm holdings)",
                value,
                re.I,
            )
            if not explicit_sox_or_us_chip:
                continue
        scopes.append(scope)

    # Naver is a Korean-market briefing. Other asset mentions may add scopes,
    # but must not suppress the Korean equity scope.
    if (
        str(source or "").upper() == "NAVER"
        and re.search(r"(?:증시|주식|종목|시장|지수|코스피|코스닥|한국\\s*시장)", value)
        and "KOR" not in scopes
    ):
        scopes.append("KOR")

    return scopes or ["GENERAL"]


def _asset_move_score(scope: str, text: str, fallback: Dict[str, Any]) -> Dict[str, Any]:
    """Translate price/yield moves into the direction of the named asset itself."""
    value = str(text or "")
    if scope == "SOX":
        index_down = bool(SOX_INDEX_DOWN.search(value))
        index_up = bool(SOX_INDEX_UP.search(value))
        sector_down = bool(SOX_SECTOR_DOWN.search(value))
        sector_up = bool(SOX_SECTOR_UP.search(value))
        component_down = bool(SOX_COMPONENT_DOWN.search(value))
        component_up = bool(SOX_COMPONENT_UP.search(value))

        # An explicit SOX index move wins over individual component chatter.
        if index_down and not index_up:
            return {"bull": 0.0, "bear": 7.0, "reasons": ["필라델피아 반도체 지수 직접 하락"]}
        if index_up and not index_down:
            return {"bull": 7.0, "bear": 0.0, "reasons": ["필라델피아 반도체 지수 직접 상승"]}
        if sector_down and not sector_up:
            return {"bull": 0.0, "bear": 5.5, "reasons": ["반도체 업종 전반 약세/매도 압력"]}
        if sector_up and not sector_down:
            return {"bull": 5.0, "bear": 0.0, "reasons": ["반도체 업종 전반 강세"]}
        if component_down and not component_up:
            return {"bull": 0.0, "bear": 3.0, "reasons": ["반도체 주요 구성 종목 하락"]}
        if component_up and not component_down:
            return {"bull": 3.0, "bear": 0.0, "reasons": ["반도체 주요 구성 종목 상승"]}
        if (index_down or sector_down or component_down) and (index_up or sector_up or component_up):
            return {"bull": 2.5, "bear": 2.5, "reasons": ["반도체 업종 상승·하락 문맥 혼재"]}
        # Never borrow generic US-equity sentiment for the SOX bucket.
        return {"bull": 0.0, "bear": 0.0, "reasons": []}

    rules = {
        "GOLD": (
            (r"\b(?:gold|bullion|precious metals?)\b.{0,65}\b(?:hits? (?:a )?(?:two[- ]week|multi[- ]week|record|new|fresh)?\s*high|reaches? (?:a )?(?:record|new|fresh)?\s*high|rises?|rallies|surges?|gains?|climbs?|advances?)\b|(?:금값|금\s*가격|금\s*선물).{0,35}(?:상승|급등|강세|최고치|신고가)",
             r"\b(?:gold|bullion|precious metals?)\b.{0,55}\b(?:falls?|fell|drops?|dropped|slides?|slid|tumbles?|tumbled|sinks?|sank|loses?|lower)\b|(?:금값|금\s*가격|금\s*선물).{0,35}(?:하락|급락|약세|낙폭)"),
        ),
        "USD": (
            (r"\b(?:u\.s\.\s*)?(?:dollar|greenback|dxy|dollar index)\b.{0,55}\b(?:strengthens?|strengthened|firms?|firmed|rises?|rose|gains?|gained|surges?|surged|advances?|higher)\b|달러(?:화)?가?\s*(?:강세|상승|강화)",
             r"\b(?:u\.s\.\s*)?(?:dollar|greenback|dxy|dollar index)\b.{0,55}\b(?:eases?|eased|weakens?|weakened|falls?|fell|slips?|slipped|declines?|declined|softens?|softened|lower)\b|달러(?:화)?가?\s*(?:약세|하락|약화)"),
        ),
        "TREASURY": (
            (r"\b(?:treasury|bond)\s*yields?\b.{0,50}\b(?:fall|falls|fell|drop|drops|dropped|ease|eases|eased|decline|declines|declined|retreat|retreats|retreated|lower)\b|(?:국채|미국채|채권)\s*금리.{0,25}(?:하락|급락)|\b(?:treasury|bond)\s*prices?\b.{0,35}\b(?:rise|rises|rose|gain|gains|gained|advance|advances)\b",
             r"\b(?:treasury|bond)\s*yields?\b.{0,50}\b(?:rise|rises|rose|surge|surges|surged|jump|jumps|jumped|spike|spikes|spiked|climb|climbs|climbed|higher)\b|(?:국채|미국채|채권)\s*금리.{0,25}(?:상승|급등)|\b(?:treasury|bond)\s*prices?\b.{0,35}\b(?:fall|falls|fell|drop|drops|dropped|decline|declines)\b"),
        ),
        "OIL": (
            (r"\b(?:crude(?:\s*oil)?|wti|brent|oil prices?)\b.{0,55}\b(?:rises?|rose|surges?|surged|jumps?|jumped|climbs?|climbed|gains?|gained|higher)\b|(?:국제)?유가.{0,25}(?:상승|급등|폭등)",
             r"\b(?:crude(?:\s*oil)?|wti|brent|oil prices?)\b.{0,55}\b(?:falls?|fell|drops?|dropped|slides?|slid|tumbles?|tumbled|declines?|declined|lower)\b|(?:국제)?유가.{0,25}(?:하락|급락|폭락)"),
        ),
    }
    pair = rules.get(scope)
    if pair:
        # Each asset rule is stored as a two-pattern pair; unwrap the single
        # tuple layer used by the declarative table above.
        if len(pair) == 1 and isinstance(pair[0], tuple):
            pair = pair[0]
        bull_match = re.search(pair[0], value, re.I)
        bear_match = re.search(pair[1], value, re.I)
        if bull_match and not bear_match:
            return {"bull": 4.0, "bear": 0.0, "reasons": [f"{scope} 가격/가치 상승"]}
        if bear_match and not bull_match:
            return {"bull": 0.0, "bear": 4.0, "reasons": [f"{scope} 가격/가치 하락"]}
        if bull_match and bear_match:
            return {"bull": 3.0, "bear": 3.0, "reasons": [f"{scope} 상승·하락 문맥 혼재"]}
        if scope in ("USD", "TREASURY", "OIL"):
            return {"bull": 0.0, "bear": 0.0, "reasons": []}

    return {
        "bull": float(fallback.get("bull") or 0.0),
        "bear": float(fallback.get("bear") or 0.0),
        "reasons": list(fallback.get("bull_reasons") or []) + list(fallback.get("bear_reasons") or []),
    }


def _score_sox_impact(article: Dict[str, Any], fallback: Dict[str, Any] = None) -> Dict[str, Any]:
    """Score each item only for its likely influence on the Philadelphia Semiconductor Index."""
    title = str((article or {}).get("title") or "")
    summary = str((article or {}).get("summary") or "")
    value = f"{title}. {summary}"
    fallback = fallback if isinstance(fallback, dict) else {}
    result = {
        "relevant": False, "direct": False, "tier": "NONE",
        "bull": 0.0, "bear": 0.0,
        "direct_bull": 0.0, "direct_bear": 0.0,
        "macro_bull": 0.0, "macro_bear": 0.0,
        "macro_categories": [], "direct_reasons": [],
        "macro_reasons": [], "reasons": [],
        "critical_risk": False, "critical_risk_bear": 0.0,
    }

    index_down = bool(SOX_INDEX_DOWN.search(value))
    index_up = bool(SOX_INDEX_UP.search(value))
    sector_down = bool(SOX_SECTOR_DOWN.search(value))
    sector_up = bool(SOX_SECTOR_UP.search(value))
    ai_down = bool(SOX_AI_DOWN.search(value))
    ai_up = bool(SOX_AI_UP.search(value))
    component_down = bool(SOX_COMPONENT_DOWN.search(value))
    component_up = bool(SOX_COMPONENT_UP.search(value))
    component_event_risk = bool(SOX_COMPONENT_EVENT_RISK.search(value))
    korea_down = bool(SOX_KOREA_SEMI_DOWN.search(value))
    korea_up = bool(SOX_KOREA_SEMI_UP.search(value))

    # A material constituent governance / legal / national-security event is a
    # direct SOX risk even when the headline does not describe a share-price move.
    # NVIDIA receives a higher weight because of its outsized SOX concentration.
    if component_event_risk:
        names = sorted(set(re.findall(
            r"\b(?:nvidia|nvda|amd|advanced micro devices|qualcomm|qcom|micron|mu|broadcom|avgo|marvell|mrvl|intel|tsmc|asml|arm|sandisk)\b",
            value, flags=re.I,
        )))
        nvidia_risk = bool(re.search(r"\b(?:nvidia|nvda)\b|엔비디아", value, re.I))
        risk_weight = 4.2 if nvidia_risk else 3.4
        result.update(
            direct=True, tier="COMPONENT_EVENT_RISK",
            direct_bear=risk_weight, critical_risk=True,
            critical_risk_bear=risk_weight,
        )
        if nvidia_risk:
            result["direct_reasons"].append("NVIDIA 경영진·정보보안·조사 리스크")
        else:
            result["direct_reasons"].append(
                "반도체 주요 기업 규제·법률·경영 리스크"
                + (f" ({', '.join(x.upper() for x in names[:4])})" if names else "")
            )
    # Primary direct signal: index > sector > AI demand/policy > index constituents.
    elif index_down and not index_up:
        result.update(direct=True, tier="SOX_INDEX", direct_bear=7.0)
        result["direct_reasons"].append("필라델피아 반도체 지수 직접 하락")
    elif index_up and not index_down:
        result.update(direct=True, tier="SOX_INDEX", direct_bull=7.0)
        result["direct_reasons"].append("필라델피아 반도체 지수 직접 상승")
    elif sector_down and not sector_up:
        result.update(direct=True, tier="SECTOR", direct_bear=5.5)
        result["direct_reasons"].append("반도체 업종 전반 약세·매도 압력")
    elif sector_up and not sector_down:
        result.update(direct=True, tier="SECTOR", direct_bull=5.0)
        result["direct_reasons"].append("반도체 업종 전반 강세")
    elif ai_down and not ai_up:
        result.update(direct=True, tier="AI_DEMAND_POLICY", direct_bear=4.0)
        result["direct_reasons"].append("AI 데이터센터·반도체 수요/투자/정책 악화")
    elif ai_up and not ai_down:
        result.update(direct=True, tier="AI_DEMAND_POLICY", direct_bull=4.0)
        result["direct_reasons"].append("AI 데이터센터·반도체 수요/투자 개선")
    elif component_down and not component_up:
        names = sorted(set(re.findall(
            r"\b(?:qualcomm|qcom|nvidia|nvda|amd|micron|mu|broadcom|avgo|marvell|mrvl|intel|tsmc|asml|arm|sandisk|amat|klac|nxp|onsemi|analog devices)\b",
            value, flags=re.I,
        )))
        weight = 3.4 if len(names) >= 2 else 2.6
        result.update(direct=True, tier="COMPONENTS", direct_bear=weight)
        result["direct_reasons"].append(
            "반도체 주요 구성종목 하락" + (f" ({', '.join(x.upper() for x in names[:4])})" if names else "")
        )
    elif component_up and not component_down:
        names = sorted(set(re.findall(
            r"\b(?:qualcomm|qcom|nvidia|nvda|amd|micron|mu|broadcom|avgo|marvell|mrvl|intel|tsmc|asml|arm|sandisk|amat|klac|nxp|onsemi|analog devices)\b",
            value, flags=re.I,
        )))
        weight = 3.4 if len(names) >= 2 else 2.6
        result.update(direct=True, tier="COMPONENTS", direct_bull=weight)
        result["direct_reasons"].append(
            "반도체 주요 구성종목 상승" + (f" ({', '.join(x.upper() for x in names[:4])})" if names else "")
        )
    elif korea_down and not korea_up:
        result.update(direct=True, tier="GLOBAL_SEMI_ECOSYSTEM", direct_bear=1.6)
        result["direct_reasons"].append("한국 메모리·반도체 대형주 약세 — SOX 보조 선행 신호")
    elif korea_up and not korea_down:
        result.update(direct=True, tier="GLOBAL_SEMI_ECOSYSTEM", direct_bull=1.6)
        result["direct_reasons"].append("한국 메모리·반도체 대형주 강세 — SOX 보조 선행 신호")
    elif (index_down or sector_down or ai_down or component_down or korea_down) and (index_up or sector_up or ai_up or component_up or korea_up):
        result.update(direct=True, tier="DIRECT_MIXED", direct_bull=2.5, direct_bear=2.5)
        result["direct_reasons"].append("반도체 지수·업종·기업의 상승·하락 신호 혼재")

    # Macro factors are secondary. One story can add at most one vote per factor.
    macro_by_category = {}
    for category, weight, reason, pattern in SOX_MACRO_RULES:
        if re.search(pattern, value, flags=re.I):
            previous = macro_by_category.get(category)
            if previous is None or abs(float(weight)) > abs(float(previous[0])):
                macro_by_category[category] = (float(weight), reason)

    macro_bull = min(2.2, sum(weight for weight, _ in macro_by_category.values() if weight > 0))
    macro_bear = min(2.2, sum(-weight for weight, _ in macro_by_category.values() if weight < 0))
    result["macro_bull"] = round(macro_bull, 2)
    result["macro_bear"] = round(macro_bear, 2)
    result["macro_categories"] = sorted(macro_by_category)
    result["macro_reasons"] = [reason for _, reason in macro_by_category.values()]
    result["bull"] = round(float(result["direct_bull"]) + macro_bull, 2)
    result["bear"] = round(float(result["direct_bear"]) + macro_bear, 2)
    result["relevant"] = bool(result["direct"] or macro_by_category)
    result["reasons"] = list(dict.fromkeys(
        result["direct_reasons"] + result["macro_reasons"]
    ))[:8]
    return result



def summarize_sox_macro_snapshot(metrics: Dict[str, Any]) -> Dict[str, Any]:
    """Use PHLX SOX as the requested index; compare SOXX as the SOXL/SOXS benchmark proxy."""
    metrics = metrics if isinstance(metrics, dict) else {}
    sox = metrics.get("^SOX") if isinstance(metrics.get("^SOX"), dict) else {}
    soxx = metrics.get("SOXX") if isinstance(metrics.get("SOXX"), dict) else {}

    def _read_direction(item: Dict[str, Any]) -> Dict[str, Any]:
        daily_fresh = bool(item.get("daily_available") and item.get("daily_fresh"))
        intraday_fresh = bool(item.get("available") and item.get("fresh"))
        try:
            daily_sign = int(item.get("daily_sentiment_direction") or 0) if daily_fresh else 0
        except (TypeError, ValueError):
            daily_sign = 0
        try:
            intraday_sign = int(item.get("sentiment_direction") or 0) if intraday_fresh else 0
        except (TypeError, ValueError):
            intraday_sign = 0
        if daily_fresh and daily_sign:
            direction, basis = ("BULLISH" if daily_sign > 0 else "BEARISH"), "DAILY"
        elif intraday_fresh and intraday_sign:
            direction = "BULLISH" if intraday_sign > 0 else "BEARISH"
            basis = "DAILY_NEUTRAL_INTRADAY" if daily_fresh else "INTRADAY_FALLBACK"
        elif daily_fresh:
            direction, basis = "NEUTRAL", "DAILY_NEUTRAL"
        elif intraday_fresh:
            direction, basis = "NEUTRAL", "INTRADAY_MIXED"
        else:
            direction, basis = "INSUFFICIENT", "INSUFFICIENT"
        return {
            "direction": direction,
            "basis": basis,
            "daily_fresh": daily_fresh,
            "intraday_fresh": intraday_fresh,
            "daily_sign": daily_sign,
            "intraday_sign": intraday_sign,
            "intraday_conflict": bool(daily_sign and intraday_sign and daily_sign != intraday_sign),
        }

    sox_read = _read_direction(sox)
    soxx_read = _read_direction(soxx)
    direction = sox_read["direction"]
    basis = sox_read["basis"]
    primary_source = (
        "Yahoo ^SOX — PHLX Semiconductor Index"
        if direction != "INSUFFICIENT"
        else "PHLX SOX 직접 데이터 부족"
    )
    # SOXX is the SOXL/SOXS benchmark proxy, not PHLX SOX.
    # Never let SOXX replace the requested ^SOX direction when PHLX data is missing.
    soxx_fallback_used = False

    soxx_divergence = bool(
        sox_read["direction"] in ("BULLISH", "BEARISH")
        and soxx_read["direction"] in ("BULLISH", "BEARISH")
        and sox_read["direction"] != soxx_read["direction"]
    )

    macro_symbols = ("NQ=F", "^VIX", "^TNX", "CL=F")
    macro_score = 0.0
    macro_fresh_count = 0
    macro_supporting = 0
    macro_opposing = 0
    macro_neutral = 0
    macro_details = []
    for symbol in macro_symbols:
        item = metrics.get(symbol)
        if not isinstance(item, dict):
            continue
        contribution = None
        source_basis = ""
        if item.get("daily_available") and item.get("daily_fresh"):
            try:
                contribution = float(item.get("daily_contribution") or 0.0)
                source_basis = "DAILY"
            except (TypeError, ValueError):
                contribution = None
        elif item.get("available") and item.get("fresh"):
            try:
                contribution = float(item.get("contribution") or 0.0)
                source_basis = "INTRADAY"
            except (TypeError, ValueError):
                contribution = None
        if contribution is None:
            continue

        macro_fresh_count += 1
        macro_score += contribution
        if direction == "BULLISH":
            aligned, opposed = contribution > 1e-8, contribution < -1e-8
        elif direction == "BEARISH":
            aligned, opposed = contribution < -1e-8, contribution > 1e-8
        else:
            aligned = opposed = False
        if aligned:
            macro_supporting += 1
            stance = "SOX 우호"
        elif opposed:
            macro_opposing += 1
            stance = "SOX 부담"
        else:
            macro_neutral += 1
            stance = "중립"
        macro_details.append({
            "symbol": symbol,
            "contribution": round(contribution, 2),
            "basis": source_basis,
            "stance": stance,
        })

    if direction in ("BULLISH", "BEARISH"):
        if macro_supporting > macro_opposing:
            macro_alignment = "SUPPORTIVE"
        elif macro_opposing > macro_supporting:
            macro_alignment = "OPPOSING"
        elif macro_fresh_count:
            macro_alignment = "MIXED"
        else:
            macro_alignment = "NO_DATA"
    elif macro_fresh_count:
        macro_alignment = "UPWARD_BACKDROP" if macro_score > 0.05 else (
            "DOWNWARD_BACKDROP" if macro_score < -0.05 else "MIXED_BACKDROP"
        )
    else:
        macro_alignment = "NO_DATA"

    # A divergence is a material warning for SOXL/SOXS, whose benchmark is ICESEMIT.
    execution_warning = (
        "PHLX SOX와 SOXX(ICESEMIT 대리) 방향 불일치"
        if soxx_divergence
        else "SOX/ICESEMIT 대리 방향 일치"
        if sox_read["direction"] in ("BULLISH", "BEARISH")
        and soxx_read["direction"] == sox_read["direction"]
        else "기초지수 대조 데이터 부족"
    )

    return {
        "direction": direction,
        "regime": {
            "BULLISH": "RISK_ON",
            "BEARISH": "RISK_OFF",
            "NEUTRAL": "MIXED",
            "INSUFFICIENT": "INSUFFICIENT",
        }.get(direction, "INSUFFICIENT"),
        "basis": basis,
        "primary_source": primary_source,
        "sox_daily_direction": (
            "BULLISH" if sox_read["daily_sign"] > 0 else
            "BEARISH" if sox_read["daily_sign"] < 0 else
            "NEUTRAL" if sox_read["daily_fresh"] else "UNAVAILABLE"
        ),
        "sox_intraday_direction": (
            "BULLISH" if sox_read["intraday_sign"] > 0 else
            "BEARISH" if sox_read["intraday_sign"] < 0 else
            "NEUTRAL" if sox_read["intraday_fresh"] else "UNAVAILABLE"
        ),
        "sox_daily_fresh": sox_read["daily_fresh"],
        "sox_intraday_fresh": sox_read["intraday_fresh"],
        "sox_intraday_conflict": sox_read["intraday_conflict"],
        "sox_daily_change_pct": sox.get("daily_change_pct") if sox_read["daily_fresh"] else None,
        "sox_intraday_change_5m": sox.get("change_5m") if sox_read["intraday_fresh"] else None,
        "sox_intraday_change_15m": sox.get("change_15m") if sox_read["intraday_fresh"] else None,
        "sox_daily_trade_date": sox.get("daily_trade_date"),
        "soxx_direction": soxx_read["direction"],
        "soxx_daily_change_pct": soxx.get("daily_change_pct") if soxx_read["daily_fresh"] else None,
        "soxx_intraday_change_15m": soxx.get("change_15m") if soxx_read["intraday_fresh"] else None,
        "soxx_daily_fresh": soxx_read["daily_fresh"],
        "soxx_intraday_fresh": soxx_read["intraday_fresh"],
        "soxx_fallback_used": soxx_fallback_used,
        "soxx_divergence": soxx_divergence,
        "execution_warning": execution_warning,
        "macro_score": round(macro_score, 2),
        "macro_alignment": macro_alignment,
        "macro_fresh_count": macro_fresh_count,
        "macro_supporting_count": macro_supporting,
        "macro_opposing_count": macro_opposing,
        "macro_neutral_count": macro_neutral,
        "macro_details": macro_details,
        "total_count": len(metrics),
        "metrics": metrics,
        "captured_at_kst": datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M:%S"),
    }


def resolve_sox_final_direction(
    monitor_snapshot: Dict[str, Any] = None,
    sox_news: Dict[str, Any] = None,
    monitor_fresh: bool = False,
) -> Dict[str, Any]:
    """Resolve USA forecast from direct PHLX SOX first, with SOX-specific news as early context."""
    monitor = monitor_snapshot if isinstance(monitor_snapshot, dict) else {}
    news = sox_news if isinstance(sox_news, dict) else {}
    monitor_direction = str(monitor.get("direction") or "INSUFFICIENT").upper().strip()
    news_direction = str(news.get("direction") or "NEUTRAL").upper().strip()
    evidence_level = str(news.get("evidence_level") or "MIXED_OR_INSUFFICIENT").upper().strip()
    news_confidence = float(news.get("confidence") or 50.0)
    soxx_divergence = bool(monitor.get("soxx_divergence"))

    if monitor_fresh and monitor_direction in ("BULLISH", "BEARISH"):
        direction = monitor_direction
        basis = str(monitor.get("basis") or "UNKNOWN")
        source = f"실시간 PHLX SOX 직접 지수 ({basis})"
        confidence = 80.0 if basis == "DAILY" else 70.0
        opposing_news = bool(
            evidence_level == "DIRECT"
            and news_direction in ("BULLISH", "BEARISH")
            and news_direction != direction
        )
        warnings = []
        if opposing_news:
            confidence = min(confidence, 58.0)
            warnings.append(f"SOX 직접 뉴스는 {news_direction}로 실시간 지수 방향과 반대")
        if soxx_divergence:
            confidence = min(confidence, 60.0)
            warnings.append("SOXX 기초지수 대리 방향이 PHLX SOX와 불일치")
        if bool(monitor.get("sox_intraday_conflict")):
            warnings.append("SOX 일간과 단기 완료봉 방향 불일치 — 일간 추세 우선")
        return {
            "direction": direction,
            "confidence": confidence,
            "source": source,
            "reason": (
                f"SOX 직접 지수 방향 {direction} — {source}"
                + (f" | {'; '.join(warnings)}" if warnings else "")
            ),
            "warnings": warnings,
            "basis": basis,
        }

    if monitor_fresh and monitor_direction == "NEUTRAL":
        if evidence_level == "DIRECT" and news_direction in ("BULLISH", "BEARISH"):
            direction = news_direction
            confidence = min(62.0, news_confidence)
            source = "PHLX SOX 중립 구간 — SOX 직접 반도체 뉴스 선행 신호"
            warning = "실시간 지수 변화폭은 중립 기준 — 뉴스 기반 예비 방향"
            return {
                "direction": direction,
                "confidence": confidence,
                "source": source,
                "reason": f"SOX 예비 방향 {direction} — {source}",
                "warnings": [warning],
                "basis": "NEUTRAL_WITH_DIRECT_NEWS",
            }
        return {
            "direction": "NEUTRAL",
            "confidence": 50.0,
            "source": "PHLX SOX 직접 지수 중립",
            "reason": "SOX 직접 지수는 중립 구간이며 이를 뒤집을 강한 반도체 직접 뉴스도 부족",
            "warnings": [],
            "basis": "DAILY_NEUTRAL",
        }

    # When direct ^SOX quotes are unavailable, allow SOX-specific news only as a
    # lower-confidence forecast. Macro-only articles are weaker than direct chip evidence.
    if news_direction in ("BULLISH", "BEARISH") and evidence_level == "DIRECT":
        confidence = min(62.0, news_confidence)
        return {
            "direction": news_direction,
            "confidence": confidence,
            "source": "SOX 직접 뉴스 — 실시간 PHLX SOX 데이터 없음",
            "reason": f"SOX 뉴스 예비 방향 {news_direction} — 실시간 ^SOX 직접 데이터 수신 시 우선",
            "warnings": ["PHLX SOX 실시간 데이터 부족 — 직접 뉴스 기반 예비 방향"],
            "basis": "NEWS_DIRECT_FALLBACK",
        }
    if news_direction in ("BULLISH", "BEARISH") and evidence_level == "MACRO_ONLY":
        confidence = min(52.0, news_confidence)
        return {
            "direction": news_direction,
            "confidence": confidence,
            "source": "SOX 거시 보조 뉴스만 존재 — 매우 낮은 확신의 참고 방향",
            "reason": f"SOX 거시 배경은 {news_direction}이나 직접 반도체 근거 및 PHLX 지수 데이터 부족",
            "warnings": ["거시 요인만으로 제시한 낮은 확신 참고 방향"],
            "basis": "NEWS_MACRO_ONLY",
        }
    return {
        "direction": "NEUTRAL",
        "confidence": 50.0,
        "source": "실시간 PHLX SOX 및 SOX 직접 뉴스 근거 부족",
        "reason": "SOX 방향 판단 보류 — 나스닥·VIX·금리·유가만으로 반도체 방향을 추정하지 않음",
        "warnings": ["PHLX SOX 직접 데이터/반도체 직접 뉴스 부족"],
        "basis": "INSUFFICIENT",
    }


def _summarize_market_bucket(bucket: Dict[str, Any], scope: str) -> Dict[str, Any]:
    bull = float(bucket.get("bull") or 0.0)
    bear = float(bucket.get("bear") or 0.0)
    gap = bull - bear
    bull_n = int(bucket.get("bull_n") or 0)
    bear_n = int(bucket.get("bear_n") or 0)

    if scope == "SOX":
        direct_bull = float(bucket.get("direct_bull") or 0.0)
        direct_bear = float(bucket.get("direct_bear") or 0.0)
        macro_bull = float(bucket.get("macro_bull") or 0.0)
        macro_bear = float(bucket.get("macro_bear") or 0.0)
        direct_gap = direct_bull - direct_bear
        macro_gap = macro_bull - macro_bear
        macro_categories = sorted(set(bucket.get("macro_categories") or []))
        direct_count = int(bucket.get("direct_articles") or 0)

        critical_risk_bear = float(bucket.get("critical_risk_bear") or 0.0)
        critical_risk_articles = int(bucket.get("critical_risk_articles") or 0)

        # A fresh material constituent risk blocks a clean bullish news call.
        # With contrary positive semiconductor articles, report MIXED until the
        # risk is no longer fresh or direct market evidence resolves the conflict.
        if critical_risk_bear >= 2.4 and direct_bull >= 2.4:
            direction, decision = "MIXED", "최근 핵심 반도체 기업 중대 악재 감지 — 상승 판정 보류"
        # Direct index/sector/semiconductor evidence otherwise outranks macro context.
        elif direct_bull >= 2.4 and direct_bear >= 2.4:
            if direct_gap >= 1.5:
                direction, decision = "BULLISH", "직접 반도체 상승 근거 우세"
            elif direct_gap <= -1.5:
                direction, decision = "BEARISH", "직접 반도체 하락 근거 우세"
            else:
                direction, decision = "MIXED", "직접 반도체 상승·하락 근거 혼재"
        elif direct_bull >= 2.4:
            direction, decision = "BULLISH", "SOX 직접 상승 근거 우세"
        elif direct_bear >= 2.4:
            direction, decision = "BEARISH", "SOX 직접 하락 근거 우세"
        elif len(macro_categories) >= 2 and macro_gap >= 1.2:
            direction, decision = "BULLISH", "SOX 우호적 거시 요인 복수 확인 — 직접 반도체 근거 부족"
        elif len(macro_categories) >= 2 and macro_gap <= -1.2:
            direction, decision = "BEARISH", "SOX 비우호적 거시 요인 복수 확인 — 직접 반도체 근거 부족"
        else:
            direction, decision = "NEUTRAL", "SOX 직접 근거 또는 일치하는 거시 요인이 부족"

        if direction in ("BULLISH", "BEARISH") and direct_count:
            confidence = min(92.0, 56.0 + abs(direct_gap) * 2.5 + min(direct_count, 5) * 2.0)
            evidence_level = "DIRECT"
        elif direction in ("BULLISH", "BEARISH"):
            confidence = min(72.0, 48.0 + abs(macro_gap) * 4.0 + min(len(macro_categories), 5) * 2.0)
            evidence_level = "MACRO_ONLY"
        else:
            confidence = 50.0
            evidence_level = "MIXED_OR_INSUFFICIENT"

        reasons = list(dict.fromkeys(
            (bucket.get("direct_reasons") or []) + (bucket.get("macro_reasons") or [])
        ))[:8]
        return {
            "direction": direction,
            "confidence": round(confidence, 1),
            "positive_points": round(bull, 2),
            "negative_points": round(bear, 2),
            "gap": round(gap, 2),
            "bullish_articles": bull_n,
            "bearish_articles": bear_n,
            "article_count": int(bucket.get("article_count") or 0),
            "sox_bearish_articles": int(bucket.get("sox_n") or 0),
            "direct_positive_points": round(direct_bull, 2),
            "direct_negative_points": round(direct_bear, 2),
            "macro_positive_points": round(macro_bull, 2),
            "macro_negative_points": round(macro_bear, 2),
            "direct_articles": direct_count,
            "critical_risk_bear_points": round(critical_risk_bear, 2),
            "critical_risk_articles": critical_risk_articles,
            "macro_articles": int(bucket.get("macro_articles") or 0),
            "macro_categories": macro_categories,
            "evidence_level": evidence_level,
            "reasons": reasons,
            "direct_reasons": list(dict.fromkeys(bucket.get("direct_reasons") or []))[:6],
            "macro_reasons": list(dict.fromkeys(bucket.get("macro_reasons") or []))[:6],
            "reason": f"{decision} | 직접 상승 +{direct_bull:.1f}/하락 -{direct_bear:.1f} | 거시 상승 +{macro_bull:.1f}/하락 -{macro_bear:.1f}",
        }

    sox_priority = scope == "US_EQUITY" and int(bucket.get("sox_n") or 0) > 0
    if sox_priority and bear >= 4.0:
        direction = "BEARISH"
        decision = "SOX 반도체지수 하락 우선 반영"
        dominant = max(1, bear_n)
    elif bull >= 4.0 and gap >= 2.0 and bull_n >= 1:
        direction = "BULLISH"
        decision = "상승 문맥 우세"
        dominant = bull_n
    elif bear >= 4.0 and gap <= -2.0 and bear_n >= 1:
        direction = "BEARISH"
        decision = "하락 문맥 우세"
        dominant = bear_n
    elif bull >= 3.0 and bear >= 3.0 and abs(gap) < 2.0:
        direction = "MIXED"
        decision = "상승·하락 문맥 혼재"
        dominant = max(bull_n, bear_n)
    else:
        direction = "NEUTRAL"
        decision = "방향 근거 부족 또는 중립"
        dominant = max(bull_n, bear_n)

    confidence = min(95.0, 50.0 + abs(gap) * 3.0 + min(dominant, 5) * 2.0) if direction in ("BULLISH", "BEARISH") else 50.0
    return {
        "direction": direction,
        "confidence": round(confidence, 1),
        "positive_points": round(bull, 2),
        "negative_points": round(bear, 2),
        "gap": round(gap, 2),
        "bullish_articles": bull_n,
        "bearish_articles": bear_n,
        "article_count": int(bucket.get("article_count") or 0),
        "sox_bearish_articles": int(bucket.get("sox_n") or 0),
        "reasons": list(dict.fromkeys(bucket.get("reasons") or []))[:5],
        "reason": f"{decision} | 상승 +{bull:.1f} / 하락 -{bear:.1f}",
    }


def analyze_snowball_slm(
    articles: Sequence[Dict[str, Any]],
    naver_briefing: str = "",
    naver_fresh: bool = False,
) -> Dict[str, Any]:
    """Analyze all news through one primary objective: SOX direction."""
    now = time.time()
    items: List[Dict[str, Any]] = []
    if naver_briefing and naver_fresh:
        naver_title_match = re.search(r"(?m)^•\s*제목:\s*(.+?)\s*$", str(naver_briefing))
        items.append({
            "id": "NAVER:" + str(int(now // 300)),
            "source": "NAVER",
            "title": naver_title_match.group(1).strip() if naver_title_match else "네이버 시장 브리핑",
            "summary": str(naver_briefing),
            "published": "최근 발행 브리핑",
            "published_ts": now,
        })

    for article in list(articles or [])[:MAX_ARTICLES]:
        if isinstance(article, dict):
            items.append(article)

    buckets: Dict[str, Dict[str, Any]] = {
        key: {
            "bull": 0.0, "bear": 0.0, "bull_n": 0, "bear_n": 0,
            "article_count": 0, "sox_n": 0, "reasons": [],
            "direct_bull": 0.0, "direct_bear": 0.0,
            "macro_bull": 0.0, "macro_bear": 0.0,
            "direct_articles": 0, "macro_articles": 0,
            "critical_risk_bear": 0.0, "critical_risk_articles": 0,
            "critical_risk_reasons": [],
            "macro_categories": [], "direct_reasons": [], "macro_reasons": [],
        }
        for key in ("USA", "SOX", "US_EQUITY", "KOR", "GOLD", "USD", "TREASURY", "OIL", "MACRO")
    }

    used_titles = set()
    stories: List[Dict[str, Any]] = []
    sources: Dict[str, int] = {}
    total_bull_ko = total_bear_ko = total_bull_en = total_bear_en = 0.0
    scored_articles = 0
    sox_direct_article_count = 0
    sox_macro_article_count = 0

    for article in items:
        title = str(article.get("title") or "").strip()
        summary = str(article.get("summary") or "").strip()
        if not title and not summary:
            continue
        title_key = _title_key(title)
        if title_key and title_key in used_titles:
            continue
        if title_key:
            used_titles.add(title_key)

        row = _score_story(title, summary)
        text_value = f"{title}. {summary}"
        source = str(article.get("source") or "GLOBAL RSS")[:30]
        published_ts = article.get("published_ts")
        recency = _recency(published_ts, now)
        scopes = _classify_news_scopes(text_value, source=str(article.get("source") or ""))
        sox_impact = _score_sox_impact(article, fallback=row)

        # Other buckets remain diagnostic only. None can become the final direction.
        for scope in scopes:
            if scope in ("GENERAL", "SOX"):
                continue
            impact = _asset_move_score(scope, text_value, row)
            target = buckets[scope]
            target["article_count"] += 1
            target["bull"] += impact["bull"] * recency
            target["bear"] += impact["bear"] * recency
            if impact["bull"] > impact["bear"] and impact["bull"] >= 1.5:
                target["bull_n"] += 1
            elif impact["bear"] > impact["bull"] and impact["bear"] >= 1.5:
                target["bear_n"] += 1
            target["reasons"].extend(impact.get("reasons") or [])

        # Legacy US_EQUITY stays only for diagnostic compatibility.
        if "USA" in scopes or "SOX" in scopes:
            target = buckets["US_EQUITY"]
            target["article_count"] += 1
            target["bull"] += float(row.get("bull") or 0.0) * recency
            target["bear"] += float(row.get("bear") or 0.0) * recency
            if row["bull"] > row["bear"] and row["bull"] >= 1.5:
                target["bull_n"] += 1
            elif row["bear"] > row["bull"] and row["bear"] >= 1.5:
                target["bear_n"] += 1
            target["reasons"].extend(
                (row.get("bull_reasons") or []) if row["bull"] > row["bear"]
                else (row.get("bear_reasons") or [])
            )
            if "SOX" in scopes and row.get("sox_down") and recency >= 0.4:
                target["sox_n"] += 1

        if not sox_impact.get("relevant"):
            continue

        target = buckets["SOX"]
        direct_bull = float(sox_impact.get("direct_bull") or 0.0) * recency
        direct_bear = float(sox_impact.get("direct_bear") or 0.0) * recency
        macro_bull = float(sox_impact.get("macro_bull") or 0.0) * recency
        macro_bear = float(sox_impact.get("macro_bear") or 0.0) * recency
        article_bull = float(sox_impact.get("bull") or 0.0) * recency
        article_bear = float(sox_impact.get("bear") or 0.0) * recency
        critical_risk_bear = float(sox_impact.get("critical_risk_bear") or 0.0) * recency

        target["article_count"] += 1
        target["bull"] += article_bull
        target["bear"] += article_bear
        target["direct_bull"] += direct_bull
        target["direct_bear"] += direct_bear
        target["macro_bull"] += macro_bull
        target["macro_bear"] += macro_bear
        target["critical_risk_bear"] += critical_risk_bear
        if sox_impact.get("critical_risk"):
            target["critical_risk_articles"] += 1
            target["critical_risk_reasons"].extend(sox_impact.get("direct_reasons") or [])

        if sox_impact.get("direct"):
            target["direct_articles"] += 1
            sox_direct_article_count += 1
            target["direct_reasons"].extend(sox_impact.get("direct_reasons") or [])
            if direct_bear > direct_bull:
                target["sox_n"] += 1
        if sox_impact.get("macro_categories"):
            target["macro_articles"] += 1
            sox_macro_article_count += 1
            target["macro_categories"].extend(sox_impact.get("macro_categories") or [])
            target["macro_reasons"].extend(sox_impact.get("macro_reasons") or [])

        target["reasons"].extend(sox_impact.get("reasons") or [])
        if article_bull > article_bear and article_bull >= 0.5:
            target["bull_n"] += 1
        elif article_bear > article_bull and article_bear >= 0.5:
            target["bear_n"] += 1

        scored_articles += 1
        sources[source] = sources.get(source, 0) + 1
        total_bull_ko += float(row.get("bull_ko") or 0.0) * recency
        total_bear_ko += float(row.get("bear_ko") or 0.0) * recency
        total_bull_en += float(row.get("bull_en") or 0.0) * recency
        total_bear_en += float(row.get("bear_en") or 0.0) * recency

        stories.append({
            "id": str(article.get("id") or title_key),
            "source": source,
            "title": title,
            "summary": summary[:600],
            "published": str(article.get("published") or "시각 미확인"),
            "published_ts": float(published_ts or now),
            "scopes": scopes,
            "sox_relevant": True,
            "sox_tier": str(sox_impact.get("tier") or "MACRO"),
            "sox_direct": bool(sox_impact.get("direct")),
            "critical_risk": bool(sox_impact.get("critical_risk")),
            "critical_risk_bear": round(critical_risk_bear, 2),
            "sox_bull": round(article_bull, 2),
            "sox_bear": round(article_bear, 2),
            "sox_direct_bull": round(direct_bull, 2),
            "sox_direct_bear": round(direct_bear, 2),
            "sox_macro_bull": round(macro_bull, 2),
            "sox_macro_bear": round(macro_bear, 2),
            "sox_reasons": list(sox_impact.get("reasons") or [])[:8],
            "bull": round(float(row.get("bull") or 0.0) * recency, 2),
            "bear": round(float(row.get("bear") or 0.0) * recency, 2),
            "bull_reasons": list(row.get("bull_reasons") or []),
            "bear_reasons": list(row.get("bear_reasons") or []),
        })

    buckets["SOX"]["macro_categories"] = sorted(set(buckets["SOX"]["macro_categories"]))
    market_directions = {
        key: _summarize_market_bucket(value, key)
        for key, value in buckets.items()
    }

    sox = market_directions["SOX"]
    direction = str(sox.get("direction") or "NEUTRAL")
    confidence = float(sox.get("confidence") or 50.0)
    alert_key = f"SOX:{direction}" if direction in ("BULLISH", "BEARISH") else "NO_DIRECTION"
    alert_confidence = confidence
    reasons = list(sox.get("reasons") or [])
    return {
        "engine": "SNOWBALL_SLM",
        "version": SNOWBALL_SLM_VERSION,
        "primary_market": "SOX",
        "direction": direction,
        "confidence": round(confidence, 1),
        "alert_confidence": round(alert_confidence, 1),
        "positive_points": sox["positive_points"],
        "negative_points": sox["negative_points"],
        "gap": sox["gap"],
        "positive_ko": round(total_bull_ko, 2),
        "negative_ko": round(total_bear_ko, 2),
        "positive_en": round(total_bull_en, 2),
        "negative_en": round(total_bear_en, 2),
        "bullish_articles": sox["bullish_articles"],
        "bearish_articles": sox["bearish_articles"],
        "scored_articles": scored_articles,
        "sox_direct_articles": sox_direct_article_count,
        "sox_macro_articles": sox_macro_article_count,
        "sox_bearish_articles": sox["sox_bearish_articles"],
        "sox_critical_risk_articles": sox.get("critical_risk_articles", 0),
        "sox_critical_risk_bear_points": sox.get("critical_risk_bear_points", 0.0),
        "sox_evidence_level": sox.get("evidence_level", "MIXED_OR_INSUFFICIENT"),
        "market_directions": market_directions,
        "alert_key": alert_key,
        "sources": ", ".join(f"{k} {v}건" for k, v in sorted(sources.items())) or "SOX 관련 뉴스 근거 없음",
        "stories": stories,
        "reasons": reasons[:8],
        "reason": str(sox.get("reason") or "SOX 방향 근거 부족"),
        "analysis_time_kst": datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M:%S"),
    }


def _market_label(scope: str) -> str:
    return {
        "USA": "미국 주식",
        "SOX": "SOX 반도체",
        "US_EQUITY": "미국 주식 종합",
        "KOR": "한국 주식",
        "GOLD": "금",
        "USD": "달러",
        "TREASURY": "미국 국채",
        "OIL": "원유",
        "MACRO": "거시경제",
    }.get(scope, scope)


def _is_new_direction_alert(
    alert_key: str,
    alert_confidence: float,
    min_alert_confidence: float,
    last_alert_key: str,
) -> bool:
    """Only alert when the primary SOX direction changes with sufficient confidence."""
    key = str(alert_key or "").strip()
    previous = str(last_alert_key or "").strip()
    try:
        confidence = float(alert_confidence or 0.0)
        minimum = float(min_alert_confidence or 0.0)
    except (TypeError, ValueError):
        return False
    return bool(
        key.startswith("SOX:")
        and key != "SOX:NEUTRAL"
        and key != "NO_DIRECTION"
        and key != previous
        and confidence >= minimum
    )


def _sox_impact_direction(impact: Dict[str, Any]) -> str:
    direct_bull = float(impact.get("direct_bull") or 0.0)
    direct_bear = float(impact.get("direct_bear") or 0.0)
    macro_bull = float(impact.get("macro_bull") or 0.0)
    macro_bear = float(impact.get("macro_bear") or 0.0)
    if bool(impact.get("direct")):
        direct_gap = direct_bull - direct_bear
        if direct_bull >= 2.4 and direct_bear >= 2.4:
            if direct_gap >= 1.5:
                return "BULLISH"
            if direct_gap <= -1.5:
                return "BEARISH"
            return "MIXED"
        if direct_bull >= 2.4:
            return "BULLISH"
        if direct_bear >= 2.4:
            return "BEARISH"
    macro_gap = macro_bull - macro_bear
    if len(set(impact.get("macro_categories") or [])) >= 2:
        if macro_gap >= 1.2:
            return "BULLISH"
        if macro_gap <= -1.2:
            return "BEARISH"
    return "NEUTRAL"


def _article_market_impacts(article: Dict[str, Any]) -> List[str]:
    row = _score_story(str(article.get("title") or ""), str(article.get("summary") or ""))
    impact = _score_sox_impact(article, fallback=row)
    if not impact.get("relevant"):
        return []
    direction = _sox_impact_direction(impact)
    score = float(impact.get("bull") or 0.0) - float(impact.get("bear") or 0.0)
    tier = "직접 반도체 근거" if impact.get("direct") else "거시 보조 근거"
    return [f"SOX {direction} ({tier}, 순기여 {score:+.2f})"]


def format_snowball_slm_message(
    a: Dict[str, Any],
    naver_briefing: str = "",
    naver_meta: Dict[str, Any] = None,
) -> str:
    icons = {"BULLISH": "🟢", "BEARISH": "🔴", "MIXED": "🟡", "NEUTRAL": "🟡"}
    sox = (a.get("market_directions") or {}).get("SOX") or {}
    direction = str(a.get("direction") or sox.get("direction") or "NEUTRAL").upper()
    lines = [
        f"🧠 [SNOWBALL SLM] SOX 반도체 향방 {icons.get(direction, '🟡')} {direction}",
        f"• 분석 시각: {a.get('analysis_time_kst', '-')} KST",
        "• 엔진: SOX 단일 목표 / 직접 반도체 근거 우선 + 거시 변수 보조 반영",
        f"• SOX 최종 점수: 상승 +{float(sox.get('positive_points') or a.get('positive_points') or 0):.1f} / 하락 -{float(sox.get('negative_points') or a.get('negative_points') or 0):.1f}",
        f"• 확신도: {float(a.get('confidence') or sox.get('confidence') or 50):.1f}% (점수 기반)",
        f"• 분석 기사: SOX 관련 {int(a.get('scored_articles') or 0)}건 "
        f"(직접 반도체 {int(a.get('sox_direct_articles') or 0)}건 / 거시 보조 {int(a.get('sox_macro_articles') or 0)}건)",
        f"• 직접 반도체 점수: 상승 +{float(sox.get('direct_positive_points') or 0):.1f} / 하락 -{float(sox.get('direct_negative_points') or 0):.1f}",
        f"• 거시 보조 점수: 상승 +{float(sox.get('macro_positive_points') or 0):.1f} / 하락 -{float(sox.get('macro_negative_points') or 0):.1f}",
    ]
    direct_reasons = sox.get("direct_reasons") or []
    macro_reasons = sox.get("macro_reasons") or []
    if direct_reasons:
        lines.append("• SOX 직접 근거:")
        for item in direct_reasons[:4]:
            lines.append(f"  - {item}")
    if macro_reasons:
        lines.append("• SOX 거시 영향:")
        for item in macro_reasons[:5]:
            lines.append(f"  - {item}")

    critical_count = int(sox.get("critical_risk_articles") or a.get("sox_critical_risk_articles") or 0)
    critical_points = float(sox.get("critical_risk_bear_points") or a.get("sox_critical_risk_bear_points") or 0.0)
    if critical_count:
        lines.append(f"• 중대 반도체 기업 악재: {critical_count}건 | 반영 하락 점수 -{critical_points:.1f}")

    stories = list(a.get("stories") or [])
    stories.sort(
        key=lambda row: (
            bool(row.get("critical_risk")),
            abs(float(row.get("sox_direct_bull") or 0.0) - float(row.get("sox_direct_bear") or 0.0)),
            float(row.get("published_ts") or 0.0),
        ),
        reverse=True,
    )
    if stories:
        lines.append("• 기사별 SOX 판정 (최대 4건):")
        for story in stories[:4]:
            direct_bull = float(story.get("sox_direct_bull") or 0.0)
            direct_bear = float(story.get("sox_direct_bear") or 0.0)
            macro_bull = float(story.get("sox_macro_bull") or 0.0)
            macro_bear = float(story.get("sox_macro_bear") or 0.0)
            if bool(story.get("critical_risk")) or direct_bear > direct_bull:
                story_direction = "BEARISH"
            elif direct_bull > direct_bear:
                story_direction = "BULLISH"
            else:
                story_direction = "NEUTRAL"
            category = (
                "중대 기업 악재" if story.get("critical_risk")
                else "직접 반도체" if story.get("sox_direct")
                else "거시 보조"
            )
            lines.append(
                f"  - {icons.get(story_direction, '🟡')} [{story.get('source') or '뉴스'}] "
                f"{story.get('published') or '시각 미확인'} | {str(story.get('title') or '')[:125]}"
            )
            lines.append(
                f"    {category}: 직접 +{direct_bull:.1f}/-{direct_bear:.1f} "
                f"| 거시 +{macro_bull:.1f}/-{macro_bear:.1f}"
            )

    lines.append(f"• 뉴스 출처: {a.get('sources') or 'SOX 관련 뉴스 근거 없음'}")

    if str(naver_briefing or "").strip():
        naver_title_match = re.search(r"(?m)^•\s*제목:\s*(.+?)\s*$", str(naver_briefing))
        naver_title = naver_title_match.group(1).strip() if naver_title_match else "네이버 시장 브리핑"
        naver_impact = _score_sox_impact({
            "title": naver_title,
            "summary": str(naver_briefing),
            "source": "NAVER",
        })
        naver_direction = _sox_impact_direction(naver_impact)
        lines.extend([
            "",
            "📰 [NAVER AI 브리핑 — SOX 관점]",
            f"• SOX 영향: {icons.get(naver_direction, '🟡')} {naver_direction}",
        ])
        if naver_impact.get("direct_reasons"):
            lines.append(f"• 직접 영향: {', '.join(naver_impact['direct_reasons'][:3])}")
        if naver_impact.get("macro_reasons"):
            lines.append(f"• 거시 영향: {', '.join(naver_impact['macro_reasons'][:3])}")
        for briefing_line in str(naver_briefing).splitlines():
            briefing_line = briefing_line.strip()
            if not briefing_line:
                continue
            if briefing_line.startswith("📰 [네이버 AI 브리핑]"):
                continue
            if briefing_line.startswith("• 네이버 방향:") or briefing_line.startswith("• 네이버 분류 근거:"):
                continue
            lines.append(briefing_line)

    lines.append("• 해석 원칙: 나스닥·금리·달러·VIX·유가는 SOX를 움직이는 보조 요인으로만 반영합니다.")
    lines.append("• S&P 500 등 미국 전체 시장의 상승만으로 SOX를 상승 판정하지 않습니다.")
    lines.append("• 안전 규칙: 관찰 전용이며 QUANT·자동매매·주문·손절에는 영향을 주지 않습니다.")
    return "\n".join(lines)[:3900]


def _score_news_importance(article: Dict[str, Any], row: Dict[str, Any] = None) -> float:
    """Rank only stories with a traceable SOX impact; suppress unrelated business incidents."""
    row = row if isinstance(row, dict) else _score_story(
        str(article.get("title") or ""), str(article.get("summary") or "")
    )
    impact = _score_sox_impact(article, fallback=row)
    if not impact.get("relevant"):
        return 0.0
    direct = bool(impact.get("direct"))
    direct_weight = {
        "SOX_INDEX": 7.0,
        "SECTOR": 6.0,
        "COMPONENT_EVENT_RISK": 5.8,
        "AI_DEMAND_POLICY": 5.0,
        "COMPONENTS": 4.0,
        "GLOBAL_SEMI_ECOSYSTEM": 2.8,
        "DIRECT_MIXED": 3.0,
    }.get(str(impact.get("tier") or ""), 0.0)
    macro_weight = min(
        4.0,
        sum(abs(float(x[1])) for x in SOX_MACRO_RULES if x[0] in set(impact.get("macro_categories") or []))
    )
    score = direct_weight + (macro_weight if not direct else min(1.5, macro_weight * 0.35))
    return round(min(10.0, score), 1)


def _format_important_news(articles: Sequence[Dict[str, Any]], analysis: Dict[str, Any]) -> str:
    icons = {"BULLISH": "🟢", "BEARISH": "🔴", "MIXED": "🟡", "NEUTRAL": "🟡"}
    sox = (analysis.get("market_directions") or {}).get("SOX") or {}
    direction = str(analysis.get("direction") or "NEUTRAL").upper()
    lines = [
        f"📰 [SNOWBALL SLM SOX 중요 뉴스] {icons.get(direction, '🟡')} {direction}",
        f"• SOX 최종 점수: 상승 +{float(sox.get('positive_points') or 0):.1f} / 하락 -{float(sox.get('negative_points') or 0):.1f}",
    ]
    emitted = 0
    for article in list(articles or [])[:5]:
        row = _score_story(str(article.get("title") or ""), str(article.get("summary") or ""))
        impact = _score_sox_impact(article, fallback=row)
        if not impact.get("relevant"):
            continue
        article_direction = _sox_impact_direction(impact)
        icon = icons.get(article_direction, "🟡")
        tier_label = "직접 반도체 신호" if impact.get("direct") else "SOX 거시 보조 신호"
        score = float(impact.get("bull") or 0.0) - float(impact.get("bear") or 0.0)
        lines.append("")
        lines.append(f"[{str(article.get('source') or '해외 뉴스')}] {str(article.get('title') or '')[:220]}")
        lines.append(f"• SOX 관점: {icon} {article_direction} | {tier_label} | 기여도 {score:+.2f}")
        for reason in (impact.get("direct_reasons") or [])[:2]:
            lines.append(f"• 직접 근거: {reason}")
        for reason in (impact.get("macro_reasons") or [])[:2]:
            lines.append(f"• 거시 근거: {reason}")
        if article.get("published"):
            lines.append(f"• 발행: {article.get('published')}")
        emitted += 1
        if emitted >= 3:
            break
    if emitted == 0:
        lines.append("• 현재 수집된 새 기사 중 SOX에 연결할 만한 중요 근거가 없습니다.")
    lines.append("• 무관한 기업 사고·지역 은행 뉴스는 SOX 영향이 확인되지 않으면 제외합니다.")
    lines.append("• QUANT·자동매매·주문에는 영향을 주지 않는 관찰 전용입니다.")
    return "\n".join(lines)[:3500]


def _load_state(path: str, logger: Callable[[str], Any]) -> Dict[str, Any]:
    state = {"direction": "", "last_alert_direction": "", "last_alert_key": "", "pending_message": "", "pending_direction": "", "pending_alert_key": "", "seen_news_ids": [], "pending_important_message": "", "pending_important_ids": [], "last_naver_publication_key": "", "pending_naver_update_message": "", "pending_naver_publication_key": "", "pending_naver_direction_alert": "", "pending_naver_alert_key": ""}
    try:
        with open(path, "r", encoding="utf-8") as f:
            saved = json.load(f)
        if isinstance(saved, dict):
            state.update(saved)
    except FileNotFoundError:
        pass
    except Exception as exc:
        logger(f"⚠️ [SNOWBALL SLM] state load failed: {type(exc).__name__}: {exc}")
    if not isinstance(state.get("seen_news_ids"), list):
        state["seen_news_ids"] = []
    if not isinstance(state.get("pending_important_ids"), list):
        state["pending_important_ids"] = []
    return state


def _save_state(path: str, state: Dict[str, Any], logger: Callable[[str], Any]) -> None:
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception as exc:
        logger(f"⚠️ [SNOWBALL SLM] state save failed: {type(exc).__name__}: {exc}")


def run_snowball_slm_thread(
    fetch_articles: Callable[..., Sequence[Dict[str, Any]]],
    fetch_naver_briefing: Callable[..., str],
    classify_naver_briefing: Callable[[str], Dict[str, Any]],
    send_telegram: Callable[[str], Any],
    logger: Callable[[str], Any],
    state_path: str,
    poll_seconds: int = DEFAULT_POLL_SECONDS,
    min_alert_confidence: float = DEFAULT_ALERT_MIN_CONFIDENCE,
    on_analysis: Callable[..., Any] = None,
) -> None:
    """Dedicated SLM polling thread. Network, Telegram and logging are injected."""
    poll_seconds = max(60, int(poll_seconds or DEFAULT_POLL_SECONDS))
    state = _load_state(state_path, logger)
    logger(f"🧠 [SNOWBALL SLM] started | version={SNOWBALL_SLM_VERSION} | poll={poll_seconds}s | KO+EN weighted context | observation-only")

    while True:
        try:
            pending_important = str(state.get("pending_important_message") or "").strip()
            if pending_important:
                try:
                    sent_important = bool(send_telegram(pending_important))
                except Exception as exc:
                    sent_important = False
                    logger(f"⚠️ [SNOWBALL SLM] pending important-news retry error: {type(exc).__name__}: {exc}")
                if sent_important:
                    saved_ids = list(state.get("seen_news_ids") or [])
                    for item_id in state.get("pending_important_ids") or []:
                        item_id = str(item_id or "")
                        if item_id and item_id not in saved_ids:
                            saved_ids.append(item_id)
                    state["seen_news_ids"] = saved_ids[-400:]
                    state["pending_important_message"] = ""
                    state["pending_important_ids"] = []
                    _save_state(state_path, state, logger)
                else:
                    time.sleep(poll_seconds)
                    continue

            pending = str(state.get("pending_message") or "").strip()
            if pending:
                try:
                    delivered = bool(send_telegram(pending))
                except Exception as exc:
                    delivered = False
                    logger(f"⚠️ [SNOWBALL SLM] pending Telegram retry error: {type(exc).__name__}: {exc}")
                if delivered:
                    state["last_alert_direction"] = str(state.get("pending_direction") or "").upper()
                    pending_alert_key = str(state.get("pending_alert_key") or "").strip()
                    if pending_alert_key:
                        state["last_alert_key"] = pending_alert_key
                    state["pending_message"] = ""
                    state["pending_direction"] = ""
                    state["pending_alert_key"] = ""
                    _save_state(state_path, state, logger)
                else:
                    time.sleep(poll_seconds)
                    continue

            pending_naver = str(state.get("pending_naver_update_message") or "").strip()
            if pending_naver:
                try:
                    delivered_naver = bool(send_telegram(pending_naver))
                except Exception as exc:
                    delivered_naver = False
                    logger(f"⚠️ [SNOWBALL SLM] pending Naver-update retry error: {type(exc).__name__}: {exc}")
                if delivered_naver:
                    pending_key = str(state.get("pending_naver_publication_key") or "").strip()
                    if pending_key:
                        state["last_naver_publication_key"] = pending_key
                    pending_direction = str(state.get("pending_naver_direction_alert") or "").upper()
                    if pending_direction in ("BULLISH", "BEARISH", "NEUTRAL"):
                        state["last_alert_direction"] = pending_direction
                        state["last_alert_ts"] = time.time()
                    pending_alert_key = str(state.get("pending_naver_alert_key") or "").strip()
                    if pending_alert_key:
                        state["last_alert_key"] = pending_alert_key
                    state["pending_naver_update_message"] = ""
                    state["pending_naver_publication_key"] = ""
                    state["pending_naver_direction_alert"] = ""
                    state["pending_naver_alert_key"] = ""
                    _save_state(state_path, state, logger)
                    logger(f"📨 [SNOWBALL SLM] pending hourly Naver briefing delivered | key={pending_key}")
                else:
                    time.sleep(poll_seconds)
                    continue

            articles = fetch_articles(max_age_hours=18, max_items=MAX_ARTICLES) or []
            naver_text, naver_fresh, naver_meta = "", False, {}
            try:
                naver_text = fetch_naver_briefing(max_chars=2000) or ""
                if naver_text:
                    naver_meta = classify_naver_briefing(naver_text) or {}
                    naver_fresh = bool(naver_meta.get("published_fresh"))
            except Exception as exc:
                logger(f"⚠️ [SNOWBALL SLM] Naver collection failed: {type(exc).__name__}: {str(exc)[:180]}")
                naver_text, naver_fresh, naver_meta = "", False, {}

            naver_publication_key = _naver_publication_key(naver_meta, naver_text) if naver_fresh else ""
            naver_update_due = bool(
                naver_publication_key
                and naver_publication_key != str(state.get("last_naver_publication_key") or "")
            )

            analysis = analyze_snowball_slm(
                list(articles or [])[:MAX_ARTICLES],
                naver_briefing=naver_text if naver_fresh else "",
                naver_fresh=naver_fresh,
            )
            if callable(on_analysis):
                try:
                    on_analysis(analysis)
                except Exception as callback_exc:
                    logger(
                        f"⚠️ [SNOWBALL SLM] analysis-cache callback failed: "
                        f"{type(callback_exc).__name__}: {str(callback_exc)[:180]}"
                    )
            direction = str(analysis.get("direction") or "NEUTRAL").upper()
            confidence = float(analysis.get("confidence") or 0)
            alert_confidence = float(analysis.get("alert_confidence") or confidence)
            alert_key = str(analysis.get("alert_key") or "NO_DIRECTION")

            # The same SLM analysis thread also owns important-headline notifications.
            seen_news_ids = set(str(x) for x in (state.get("seen_news_ids") or []) if x)
            fresh_news = [
                a for a in list(articles or [])
                if isinstance(a, dict) and str(a.get("id") or "")
                and str(a.get("id")) not in seen_news_ids
            ]
            ranked_important = []
            for article in fresh_news:
                article_row = _score_story(str(article.get("title") or ""), str(article.get("summary") or ""))
                importance = _score_news_importance(article, article_row)
                if importance >= 3.0:
                    ranked_important.append((importance, float(article.get("published_ts") or 0), article))
            ranked_important.sort(key=lambda x: (x[0], x[1]), reverse=True)
            selected_important = [x[2] for x in ranked_important[:3]]
            fresh_ids = [str(a.get("id") or "") for a in fresh_news if a.get("id")]
            if selected_important:
                important_message = _format_important_news(selected_important, analysis)
                try:
                    sent_important = bool(send_telegram(important_message))
                except Exception as exc:
                    sent_important = False
                    logger(f"⚠️ [SNOWBALL SLM] important-news Telegram error: {type(exc).__name__}: {str(exc)[:180]}")
                if sent_important:
                    seen_news_ids.update(fresh_ids)
                    state["seen_news_ids"] = list(seen_news_ids)[-400:]
                    logger(f"📰 [SNOWBALL SLM] important-news alert sent | count={len(selected_important)}")
                else:
                    state["pending_important_message"] = important_message
                    state["pending_important_ids"] = fresh_ids
                    logger(f"⚠️ [SNOWBALL SLM] important-news alert pending | count={len(selected_important)}")
            else:
                seen_news_ids.update(fresh_ids)
                state["seen_news_ids"] = list(seen_news_ids)[-400:]
            state["direction"] = direction
            state["confidence"] = confidence
            state["last_analysis_ts"] = time.time()
            state["last_analysis"] = {
                k: analysis.get(k) for k in (
                    "direction", "confidence", "positive_points", "negative_points",
                    "positive_ko", "negative_ko", "positive_en", "negative_en",
                    "bullish_articles", "bearish_articles", "reason", "analysis_time_kst",
                    "market_directions", "alert_key",
                )
            }
            market_log = " | ".join(
                f"{key}={value.get('direction')}"
                for key, value in (analysis.get("market_directions") or {}).items()
            )
            logger(
                f"🧠 [SNOWBALL SLM] analysis | USA_EQUITY={direction} "
                f"| confidence={confidence:.1f}% | {market_log} "
                f"| articles={analysis['scored_articles']} | {analysis['reason']}"
            )

            # A newly published Naver hour produces one integrated SLM + Naver report.
            # A directional-change alert is folded into that same message when both occur together.
            last_alert_key = str(state.get("last_alert_key") or "").strip()
            # Migrate legacy state once: old versions stored only the USA direction,
            # not the composite market alert key. Baseline the current key to avoid
            # replaying the same old alert after restart/upgrade.
            if not last_alert_key and str(state.get("last_alert_direction") or "").strip():
                last_alert_key = alert_key if alert_key != "NO_DIRECTION" else ""
                if last_alert_key:
                    state["last_alert_key"] = last_alert_key
                    logger(
                        f"🛡️ [SNOWBALL SLM] legacy alert state migrated | "
                        f"baseline={last_alert_key}"
                    )
            direction_alert_due = _is_new_direction_alert(
                alert_key,
                alert_confidence,
                min_alert_confidence,
                last_alert_key,
            )
            if naver_update_due:
                message = format_snowball_slm_message(
                    analysis,
                    naver_briefing=naver_text,
                    naver_meta=naver_meta,
                )
                try:
                    delivered = bool(send_telegram(message))
                except Exception as exc:
                    delivered = False
                    logger(f"⚠️ [SNOWBALL SLM] hourly Naver/SLM Telegram error: {type(exc).__name__}: {str(exc)[:180]}")
                if delivered:
                    state["last_naver_publication_key"] = naver_publication_key
                    state["last_naver_publication_ts"] = time.time()
                    if direction_alert_due:
                        state["last_alert_direction"] = direction
                        state["last_alert_key"] = alert_key
                        state["last_alert_ts"] = time.time()
                    logger(
                        f"📨 [SNOWBALL SLM] new Naver briefing report sent | "
                        f"published={naver_meta.get('published_date')} {naver_meta.get('published_time')} "
                        f"| direction={direction}"
                    )
                else:
                    state["pending_naver_update_message"] = message
                    state["pending_naver_publication_key"] = naver_publication_key
                    state["pending_naver_direction_alert"] = direction if direction_alert_due else ""
                    state["pending_naver_alert_key"] = alert_key if direction_alert_due else ""
                    logger(
                        f"⚠️ [SNOWBALL SLM] new Naver briefing report pending | "
                        f"published={naver_meta.get('published_date')} {naver_meta.get('published_time')}"
                    )
            elif direction_alert_due:
                message = format_snowball_slm_message(analysis)
                try:
                    delivered = bool(send_telegram(message))
                except Exception as exc:
                    delivered = False
                    logger(f"⚠️ [SNOWBALL SLM] Telegram send error: {type(exc).__name__}: {str(exc)[:180]}")
                if delivered:
                    state["last_alert_direction"] = direction
                    state["last_alert_key"] = alert_key
                    state["last_alert_ts"] = time.time()
                    logger(f"📨 [SNOWBALL SLM] Telegram alert sent | direction={direction} confidence={confidence:.1f}%")
                else:
                    state["pending_message"] = message
                    state["pending_direction"] = direction
                    state["pending_alert_key"] = alert_key
                    logger(f"⚠️ [SNOWBALL SLM] Telegram alert pending | direction={direction}")
            _save_state(state_path, state, logger)
        except Exception as exc:
            logger(f"⚠️ [SNOWBALL SLM] loop error: {type(exc).__name__}: {str(exc)[:240]}")
        time.sleep(poll_seconds)
