"""qalam: Zero-dependency RTL, BiDi, script normalization, i18n QA, and calendar toolkit."""

from .bidi import BidiFinding, BidiReport, check_bidi_safety, isolate_ltr_tokens, profile_scripts
from .calendars import (
    CalendarDate,
    convert_date,
    ethiopian_to_jdn,
    gregorian_to_jdn,
    hijri_to_jdn,
    is_ethiopian_leap,
    is_gregorian_leap,
    is_hijri_leap,
    jdn_to_ethiopian,
    jdn_to_gregorian,
    jdn_to_hijri,
)
from .css_audit import MarkupFinding, audit_css, audit_html_markup, fix_css, fix_html_markup
from .locale_audit import ARABIC_PLURAL_FORMS, LocaleFinding, audit_locale_pair, flatten_messages
from .normalize import (
    convert_digits,
    detect_digit_styles,
    normalize_arabic,
    strip_bidi_controls,
    strip_diacritics,
    strip_tatweel,
)

__version__ = "0.1.0"

__all__ = [
    "ARABIC_PLURAL_FORMS",
    "BidiFinding",
    "BidiReport",
    "CalendarDate",
    "LocaleFinding",
    "MarkupFinding",
    "__version__",
    "audit_css",
    "audit_html_markup",
    "audit_locale_pair",
    "check_bidi_safety",
    "convert_date",
    "convert_digits",
    "detect_digit_styles",
    "ethiopian_to_jdn",
    "fix_css",
    "fix_html_markup",
    "flatten_messages",
    "gregorian_to_jdn",
    "hijri_to_jdn",
    "is_ethiopian_leap",
    "is_gregorian_leap",
    "is_hijri_leap",
    "isolate_ltr_tokens",
    "jdn_to_ethiopian",
    "jdn_to_gregorian",
    "jdn_to_hijri",
    "normalize_arabic",
    "profile_scripts",
    "strip_bidi_controls",
    "strip_diacritics",
    "strip_tatweel",
]
