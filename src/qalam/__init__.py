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
from .locale_audit import (
    ALL_PLURAL_CATEGORIES,
    ARABIC_PLURAL_FORMS,
    CLDR_PLURAL_FORMS,
    LocaleFinding,
    audit_locale_pair,
    check_plural_groups,
    flatten_messages,
    get_cldr_plural_forms,
    select_plural_category,
)
from .normalize import (
    convert_digits,
    detect_digit_styles,
    normalize_arabic,
    strip_bidi_controls,
    strip_diacritics,
    strip_tatweel,
)
from .script_qa import ScriptFinding, audit_ethiopic_text, audit_script_qa, audit_tifinagh_text

__version__ = "0.1.0"

__all__ = [
    "ALL_PLURAL_CATEGORIES",
    "ARABIC_PLURAL_FORMS",
    "CLDR_PLURAL_FORMS",
    "BidiFinding",
    "BidiReport",
    "CalendarDate",
    "LocaleFinding",
    "MarkupFinding",
    "ScriptFinding",
    "__version__",
    "audit_css",
    "audit_ethiopic_text",
    "audit_html_markup",
    "audit_locale_pair",
    "audit_script_qa",
    "audit_tifinagh_text",
    "check_bidi_safety",
    "check_plural_groups",
    "convert_date",
    "convert_digits",
    "detect_digit_styles",
    "ethiopian_to_jdn",
    "fix_css",
    "fix_html_markup",
    "flatten_messages",
    "get_cldr_plural_forms",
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
    "select_plural_category",
    "strip_bidi_controls",
    "strip_diacritics",
    "strip_tatweel",
]
