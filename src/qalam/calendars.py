"""Offline JDN-based conversions between Gregorian, Islamic (Hijri), and Ethiopian calendars."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

CalendarName = Literal["gregorian", "hijri", "ethiopian"]

# 1 Muharram 1 AH (tabular civil epoch: 622-07-16 Julian / 622-07-19 Gregorian)
_HIJRI_EPOCH_JDN = 1948440
# 1 Meskerem 1 E.C. (8-08-29 Julian)
_ETHIOPIAN_EPOCH_JDN = 1724221

GREGORIAN_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

HIJRI_MONTHS = (
    "Muharram",
    "Safar",
    "Rabi' al-Awwal",
    "Rabi' al-Thani",
    "Jumada al-Ula",
    "Jumada al-Thani",
    "Rajab",
    "Sha'ban",
    "Ramadan",
    "Shawwal",
    "Dhu al-Qi'dah",
    "Dhu al-Hijjah",
)

ETHIOPIAN_MONTHS = (
    "Meskerem",
    "Tikimt",
    "Hidar",
    "Tahsas",
    "Tir",
    "Yekatit",
    "Megabit",
    "Miazia",
    "Ginbot",
    "Sene",
    "Hamle",
    "Nehase",
    "Pagume",
)


@dataclass(frozen=True)
class CalendarDate:
    """Structured date belonging to a specific calendar system."""

    calendar: CalendarName
    year: int
    month: int
    day: int
    month_name: str

    def isoformat(self) -> str:
        """Return zero-padded ``YYYY-MM-DD`` representation."""
        return f"{self.year:04d}-{self.month:02d}-{self.day:02d}"


def is_gregorian_leap(year: int) -> bool:
    """Return True if ``year`` is a Gregorian leap year."""
    return (year % 4 == 0 and year % 100 != 0) or (year % 400 == 0)


def is_hijri_leap(year: int) -> bool:
    """Return True if ``year`` is a leap year in the 30-year tabular Islamic cycle."""
    return ((14 + 11 * year) % 30) < 11


def is_ethiopian_leap(year: int) -> bool:
    """Return True if ``year`` is an Ethiopian leap year (Pagume has 6 days)."""
    return year % 4 == 3


def gregorian_to_jdn(year: int, month: int, day: int) -> int:
    """Convert a proleptic Gregorian date to Julian Day Number (JDN)."""
    if not (1 <= month <= 12):
        raise ValueError(f"Gregorian month out of range: {month}")
    days_in_month = (
        31,
        29 if is_gregorian_leap(year) else 28,
        31,
        30,
        31,
        30,
        31,
        31,
        30,
        31,
        30,
        31,
    )
    if not (1 <= day <= days_in_month[month - 1]):
        raise ValueError(f"Gregorian day out of range: {year}-{month:02d}-{day:02d}")

    a = (14 - month) // 12
    yy = year + 4800 - a
    mm = month + 12 * a - 3
    return day + (153 * mm + 2) // 5 + 365 * yy + yy // 4 - yy // 100 + yy // 400 - 32045


def jdn_to_gregorian(jdn: int) -> CalendarDate:
    """Convert a Julian Day Number (JDN) to a proleptic Gregorian ``CalendarDate``."""
    f = jdn + 1401 + (((4 * jdn + 274277) // 146097) * 3) // 4 - 38
    e = 4 * f + 3
    g = (e % 1461) // 4
    h = 5 * g + 2
    day = (h % 153) // 5 + 1
    month = (h // 153 + 2) % 12 + 1
    year = e // 1461 - 4716 + (12 + 2 - month) // 12
    return CalendarDate("gregorian", year, month, day, GREGORIAN_MONTHS[month - 1])


def _hijri_year_start_jdn(year: int) -> int:
    return _HIJRI_EPOCH_JDN + (year - 1) * 354 + (3 + 11 * year) // 30


def hijri_to_jdn(year: int, month: int, day: int) -> int:
    """Convert a tabular Islamic (civil Hijri) date to Julian Day Number."""
    if year < 1:
        raise ValueError(f"Hijri year must be >= 1, got {year}")
    if not (1 <= month <= 12):
        raise ValueError(f"Hijri month out of range: {month}")
    max_day = 30 if (month % 2 == 1 or (month == 12 and is_hijri_leap(year))) else 29
    if not (1 <= day <= max_day):
        raise ValueError(f"Hijri day out of range: {year}-{month:02d}-{day:02d}")
    return _hijri_year_start_jdn(year) + ((month - 1) * 59 + 1) // 2 + (day - 1)


def jdn_to_hijri(jdn: int) -> CalendarDate:
    """Convert a Julian Day Number (JDN) to a tabular Islamic (civil Hijri) ``CalendarDate``."""
    if jdn < _HIJRI_EPOCH_JDN:
        raise ValueError(f"JDN {jdn} precedes Hijri epoch ({_HIJRI_EPOCH_JDN}).")

    days = jdn - _HIJRI_EPOCH_JDN
    year = (30 * days + 10646) // 10631
    while year > 1 and _hijri_year_start_jdn(year) > jdn:
        year -= 1
    while _hijri_year_start_jdn(year + 1) <= jdn:
        year += 1

    first_of_year = _hijri_year_start_jdn(year)
    month = min(12, ((jdn - first_of_year) * 2 + 59) // 59)
    while month > 1 and first_of_year + ((month - 1) * 59 + 1) // 2 > jdn:
        month -= 1
    while month < 12 and first_of_year + (month * 59 + 1) // 2 <= jdn:
        month += 1

    first_of_month = first_of_year + ((month - 1) * 59 + 1) // 2
    day = jdn - first_of_month + 1
    return CalendarDate("hijri", year, month, day, HIJRI_MONTHS[month - 1])


def ethiopian_to_jdn(year: int, month: int, day: int) -> int:
    """Convert an Ethiopian (Ge'ez) date to Julian Day Number."""
    if year < 1:
        raise ValueError(f"Ethiopian year must be >= 1, got {year}")
    if not (1 <= month <= 13):
        raise ValueError(f"Ethiopian month out of range: {month}")
    max_day = (6 if is_ethiopian_leap(year) else 5) if month == 13 else 30
    if not (1 <= day <= max_day):
        raise ValueError(f"Ethiopian day out of range: {year}-{month:02d}-{day:02d}")
    return _ETHIOPIAN_EPOCH_JDN - 1 + 365 * (year - 1) + (year // 4) + 30 * (month - 1) + day


def jdn_to_ethiopian(jdn: int) -> CalendarDate:
    """Convert a Julian Day Number (JDN) to an Ethiopian (Ge'ez) ``CalendarDate``."""
    if jdn < _ETHIOPIAN_EPOCH_JDN:
        raise ValueError(f"JDN {jdn} precedes Ethiopian epoch ({_ETHIOPIAN_EPOCH_JDN}).")

    offset = _ETHIOPIAN_EPOCH_JDN - 365
    r = (jdn - offset) % 1461
    n = (r % 365) + 365 * (r // 1460)
    year = 4 * ((jdn - offset) // 1461) + (r // 365) - (r // 1460)
    month = n // 30 + 1
    day = n % 30 + 1
    return CalendarDate("ethiopian", year, month, day, ETHIOPIAN_MONTHS[month - 1])


def parse_ymd(date_str: str) -> tuple[int, int, int]:
    """Parse ``YYYY-MM-DD`` into ``(year, month, day)`` integers."""
    parts = date_str.strip().split("-")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        raise ValueError(f"Expected YYYY-MM-DD date string, got {date_str!r}")
    return int(parts[0]), int(parts[1]), int(parts[2])


def convert_date(date_str: str, source: CalendarName = "gregorian") -> dict[str, CalendarDate]:
    """Convert ``date_str`` (``YYYY-MM-DD``) from ``source`` into all supported calendars."""
    year, month, day = parse_ymd(date_str)
    if source == "gregorian":
        jdn = gregorian_to_jdn(year, month, day)
    elif source == "hijri":
        jdn = hijri_to_jdn(year, month, day)
    elif source == "ethiopian":
        jdn = ethiopian_to_jdn(year, month, day)
    else:
        raise ValueError(f"Unsupported calendar: {source!r}")

    return {
        "gregorian": jdn_to_gregorian(jdn),
        "hijri": jdn_to_hijri(jdn),
        "ethiopian": jdn_to_ethiopian(jdn),
    }
