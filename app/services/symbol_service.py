from typing import Any


SYMBOLS = [
    {"symbol": "NIFTY", "name": "Nifty 50 Index", "aliases": ["NIFTY50", "^NSEI"]},
    {"symbol": "SENSEX", "name": "BSE Sensex Index", "aliases": ["^BSESN"]},
    {"symbol": "BANKNIFTY", "name": "Nifty Bank Index", "aliases": ["^NSEBANK"]},
    {"symbol": "RELIANCE.NS", "name": "Reliance Industries", "aliases": ["RIL"]},
    {"symbol": "TCS.NS", "name": "Tata Consultancy Services", "aliases": ["TCS"]},
    {"symbol": "HDFCBANK.NS", "name": "HDFC Bank", "aliases": ["HDFC BANK"]},
    {"symbol": "ICICIBANK.NS", "name": "ICICI Bank", "aliases": ["ICICI"]},
    {"symbol": "INFY.NS", "name": "Infosys", "aliases": ["INFOSYS"]},
    {"symbol": "HINDUNILVR.NS", "name": "Hindustan Unilever", "aliases": ["HUL"]},
    {"symbol": "ITC.NS", "name": "ITC", "aliases": []},
    {"symbol": "SBIN.NS", "name": "State Bank of India", "aliases": ["SBI"]},
    {"symbol": "BHARTIARTL.NS", "name": "Bharti Airtel", "aliases": ["AIRTEL"]},
    {"symbol": "KOTAKBANK.NS", "name": "Kotak Mahindra Bank", "aliases": ["KOTAK"]},
    {"symbol": "LT.NS", "name": "Larsen and Toubro", "aliases": ["L&T"]},
    {"symbol": "AXISBANK.NS", "name": "Axis Bank", "aliases": []},
    {"symbol": "ASIANPAINT.NS", "name": "Asian Paints", "aliases": []},
    {"symbol": "MARUTI.NS", "name": "Maruti Suzuki India", "aliases": ["MARUTI SUZUKI"]},
    {"symbol": "SUNPHARMA.NS", "name": "Sun Pharmaceutical", "aliases": ["SUN PHARMA"]},
    {"symbol": "TITAN.NS", "name": "Titan Company", "aliases": []},
    {"symbol": "ULTRACEMCO.NS", "name": "UltraTech Cement", "aliases": ["ULTRATECH"]},
    {"symbol": "BAJFINANCE.NS", "name": "Bajaj Finance", "aliases": []},
    {"symbol": "BAJAJFINSV.NS", "name": "Bajaj Finserv", "aliases": []},
    {"symbol": "HCLTECH.NS", "name": "HCL Technologies", "aliases": ["HCL"]},
    {"symbol": "WIPRO.NS", "name": "Wipro", "aliases": []},
    {"symbol": "TECHM.NS", "name": "Tech Mahindra", "aliases": []},
    {"symbol": "NTPC.NS", "name": "NTPC", "aliases": []},
    {"symbol": "POWERGRID.NS", "name": "Power Grid Corporation", "aliases": ["POWERGRID"]},
    {"symbol": "ONGC.NS", "name": "Oil and Natural Gas Corporation", "aliases": ["ONGC"]},
    {"symbol": "COALINDIA.NS", "name": "Coal India", "aliases": []},
    {"symbol": "M&M.NS", "name": "Mahindra and Mahindra", "aliases": ["M&M", "MAHINDRA"]},
    {"symbol": "TATAMOTORS.NS", "name": "Tata Motors", "aliases": []},
    {"symbol": "TATASTEEL.NS", "name": "Tata Steel", "aliases": []},
    {"symbol": "JSWSTEEL.NS", "name": "JSW Steel", "aliases": []},
    {"symbol": "HINDALCO.NS", "name": "Hindalco Industries", "aliases": []},
    {"symbol": "ADANIENT.NS", "name": "Adani Enterprises", "aliases": []},
    {"symbol": "ADANIPORTS.NS", "name": "Adani Ports and SEZ", "aliases": ["ADANI PORTS"]},
    {"symbol": "APOLLOHOSP.NS", "name": "Apollo Hospitals Enterprise", "aliases": ["APOLLO"]},
    {"symbol": "CIPLA.NS", "name": "Cipla", "aliases": []},
    {"symbol": "DRREDDY.NS", "name": "Dr. Reddy's Laboratories", "aliases": ["DR REDDY"]},
    {"symbol": "DIVISLAB.NS", "name": "Divi's Laboratories", "aliases": ["DIVIS"]},
    {"symbol": "EICHERMOT.NS", "name": "Eicher Motors", "aliases": []},
    {"symbol": "HEROMOTOCO.NS", "name": "Hero MotoCorp", "aliases": ["HERO"]},
    {"symbol": "BAJAJ-AUTO.NS", "name": "Bajaj Auto", "aliases": []},
    {"symbol": "BRITANNIA.NS", "name": "Britannia Industries", "aliases": []},
    {"symbol": "NESTLEIND.NS", "name": "Nestle India", "aliases": ["NESTLE"]},
    {"symbol": "TATACONSUM.NS", "name": "Tata Consumer Products", "aliases": []},
    {"symbol": "GRASIM.NS", "name": "Grasim Industries", "aliases": []},
    {"symbol": "SBILIFE.NS", "name": "SBI Life Insurance", "aliases": ["SBI LIFE"]},
    {"symbol": "HDFCLIFE.NS", "name": "HDFC Life Insurance", "aliases": ["HDFC LIFE"]},
    {"symbol": "BPCL.NS", "name": "Bharat Petroleum", "aliases": ["BPCL"]},
    {"symbol": "IOC.NS", "name": "Indian Oil Corporation", "aliases": ["IOC"]},
    {"symbol": "INDUSINDBK.NS", "name": "IndusInd Bank", "aliases": []},
    {"symbol": "TATAPOWER.NS", "name": "Tata Power", "aliases": []},
    {"symbol": "VEDL.NS", "name": "Vedanta", "aliases": []},
    {"symbol": "DLF.NS", "name": "DLF", "aliases": []},
    {"symbol": "DMART.NS", "name": "Avenue Supermarts", "aliases": ["DMART"]},
    {"symbol": "ZOMATO.NS", "name": "Zomato", "aliases": []},
    {"symbol": "JIOFIN.NS", "name": "Jio Financial Services", "aliases": ["JIO FIN"]},
    {"symbol": "IRFC.NS", "name": "Indian Railway Finance Corporation", "aliases": ["IRFC"]},
    {"symbol": "LICI.NS", "name": "Life Insurance Corporation of India", "aliases": ["LIC"]},
]


def _normalize(value: str) -> str:
    return "".join(character for character in value.upper() if character.isalnum())


def _score_symbol(item: dict[str, Any], query: str, normalized_query: str) -> int:
    symbol = str(item["symbol"])
    name = str(item["name"])
    aliases = [str(alias) for alias in item.get("aliases", [])]
    search_values = [symbol, name, *aliases]
    normalized_values = [_normalize(value) for value in search_values]

    if symbol.upper() == query.upper():
        return 100
    if any(value == normalized_query for value in normalized_values):
        return 90
    if _normalize(symbol).startswith(normalized_query):
        return 80
    if _normalize(name).startswith(normalized_query):
        return 70
    if any(value.startswith(normalized_query) for value in normalized_values):
        return 60
    if any(normalized_query in value for value in normalized_values):
        return 50

    return 0


def search_symbols(query: str = "", limit: int = 10) -> list[dict[str, str]]:
    trimmed_query = query.strip()
    normalized_query = _normalize(trimmed_query)

    if not normalized_query:
        return [
            {"symbol": item["symbol"], "name": item["name"]}
            for item in SYMBOLS[:limit]
        ]

    scored_matches = [
        (_score_symbol(item, trimmed_query, normalized_query), item)
        for item in SYMBOLS
    ]

    matches = [
        item
        for score, item in sorted(
            scored_matches,
            key=lambda match: (-match[0], str(match[1]["symbol"])),
        )
        if score > 0
    ]

    return [
        {"symbol": item["symbol"], "name": item["name"]}
        for item in matches[:limit]
    ]
