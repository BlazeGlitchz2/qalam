"""Unit tests for qalam.normalize."""

from __future__ import annotations

import unittest

from qalam.normalize import (
    convert_digits,
    detect_digit_styles,
    normalize_arabic,
    strip_bidi_controls,
    strip_diacritics,
    strip_tatweel,
)


class TestNormalize(unittest.TestCase):
    def test_strip_diacritics_and_tatweel(self) -> None:
        self.assertEqual(strip_diacritics("مَرْحَبًا"), "مرحبا")
        self.assertEqual(strip_tatweel("كِتَـــابٌ"), "كِتَابٌ")
        self.assertEqual(normalize_arabic("كِتَـــابٌ"), "كتاب")

    def test_alef_yeh_kaf_normalization(self) -> None:
        self.assertEqual(normalize_arabic("أُفُقٌ إنسان آمن ٱسم"), "افق انسان امن اسم")
        self.assertEqual(normalize_arabic("مصطفى یوسف کتاب"), "مصطفي يوسف كتاب")

    def test_ta_marbuta_opt_in(self) -> None:
        self.assertEqual(normalize_arabic("مدرسة"), "مدرسة")
        self.assertEqual(normalize_arabic("مدرسة", unify_ta_marbuta=True), "مدرسه")

    def test_digit_conversions(self) -> None:
        self.assertEqual(convert_digits("١٢٣٤٥٦٧٨٩٠", "western"), "1234567890")
        self.assertEqual(convert_digits("۰۱۲۳۴۵۶۷۸۹", "western"), "0123456789")
        self.assertEqual(convert_digits("2026", "eastern"), "٢٠٢٦")
        self.assertEqual(convert_digits("٢٠٢٦", "extended"), "۲۰۲۶")
        self.assertEqual(convert_digits("abc 123", "keep"), "abc 123")
        with self.assertRaises(ValueError):
            convert_digits("123", "roman")  # type: ignore[arg-type]

    def test_detect_digit_styles(self) -> None:
        self.assertEqual(detect_digit_styles("no digits here"), set())
        self.assertEqual(detect_digit_styles("123 and ٤٥٦"), {"western", "eastern"})
        self.assertEqual(detect_digit_styles("1 ٢ ۳"), {"western", "eastern", "extended"})

    def test_strip_bidi_controls(self) -> None:
        raw = "\u202eabc\u202c\u2066xyz\u2069\u200f"
        self.assertEqual(strip_bidi_controls(raw), "abcxyz")

    def test_collapse_whitespace_and_digits(self) -> None:
        self.assertEqual(
            normalize_arabic(
                "  مَرْحَبًا   بِكُمْ\t٢٠٢٦  ",
                digits="western",
                collapse_whitespace=True,
            ),
            "مرحبا بكم 2026",
        )


if __name__ == "__main__":
    unittest.main()
