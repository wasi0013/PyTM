"""
Currencies and amounts of money. Money is always a `Decimal`, never a float,
and is rounded halves up, the way a client's calculator would.
"""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

DEFAULT_CURRENCY = "USD"

# ISO 4217 codes in use. A typo like "EUE" is refused rather than put on an
# invoice.
CURRENCIES = frozenset("""
    AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND
    BOB BRL BSD BTN BWP BYN BZD CAD CDF CHF CLF CLP CNY COP CRC CUP CVE CZK
    DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GNF GTQ GYD
    HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW
    KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU
    MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR
    PLN PYG QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP
    STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX USD UYI UYU
    UYW UZS VES VND VUV WST XAF XCD XCG XOF XPF YER ZAR ZMW ZWG
    """.split())

# Digits after the decimal point, where it isn't 2.
DECIMALS = {
    **dict.fromkeys(
        "BIF CLP DJF GNF ISK JPY KMF KRW PYG RWF UGX UYI VND VUV XAF XOF XPF".split(),
        0,
    ),
    **dict.fromkeys("BHD IQD JOD KWD LYD OMR TND".split(), 3),
    **dict.fromkeys("CLF UYW".split(), 4),
}


def currency(code):
    """
    The currency code `code` stands for, in capitals. Raises ValueError for
    one that isn't a currency.
    """
    normalized = str(code).strip().upper()
    if normalized not in CURRENCIES:
        raise ValueError(
            f"'{code}' isn't a currency code. Use one like USD, EUR or GBP."
        )
    return normalized


def decimals(code):
    return DECIMALS.get(code, 2)


def amount(value):
    """
    `value` as a Decimal. Raises ValueError for anything that isn't a
    finite number.
    """
    try:
        result = Decimal(str(value).strip())
    except InvalidOperation:
        raise ValueError(f"'{value}' isn't a number.")
    if not result.is_finite():
        raise ValueError(f"'{value}' isn't a number.")
    return result


def rounded(value, code):
    """Rounded to the smallest unit of the currency, halves up."""
    return Decimal(value).quantize(
        Decimal(1).scaleb(-decimals(code)), rounding=ROUND_HALF_UP
    )


def formatted(value, code):
    """
    The number only, with thousands separators and the currency's decimals:
    `1,234.50` for USD, `1,235` for JPY.
    """
    return f"{rounded(value, code):,.{decimals(code)}f}"


def percent(value):
    """`19`, `7.5`: a percentage as it's written, without trailing zeros."""
    text = f"{Decimal(value).normalize():f}"
    return text
