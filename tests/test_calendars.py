"""Unit tests for qalam.calendars."""

from __future__ import annotations

import unittest

from qalam.calendars import (
    convert_date,
    ethiopian_to_jdn,
    gregorian_to_jdn,
    hijri_to_jdn,
    is_ethiopian_leap,
    is_hijri_leap,
    jdn_to_ethiopian,
    jdn_to_gregorian,
    jdn_to_hijri,
)


class TestCalendars(unittest.TestCase):
    def test_known_reference_dates(self) -> None:
        # J2000 reference epoch
        self.assertEqual(gregorian_to_jdn(2000, 1, 1), 2451545)
        self.assertEqual(jdn_to_gregorian(2451545).isoformat(), "2000-01-01")

        # 1 Muharram 1 AH (tabular civil Hijri epoch)
        self.assertEqual(hijri_to_jdn(1, 1, 1), 1948440)
        self.assertEqual(jdn_to_hijri(1948440).isoformat(), "0001-01-01")
        self.assertEqual(jdn_to_gregorian(1948440).isoformat(), "0622-07-19")

        # Ethiopian New Year (Meskerem 1) anchors
        conv_2023 = convert_date("2023-09-12", source="gregorian")
        self.assertEqual(conv_2023["ethiopian"].isoformat(), "2016-01-01")
        self.assertEqual(conv_2023["ethiopian"].month_name, "Meskerem")

        conv_2024 = convert_date("2024-09-11", source="gregorian")
        self.assertEqual(conv_2024["ethiopian"].isoformat(), "2017-01-01")
        self.assertEqual(conv_2024["hijri"].isoformat(), "1446-03-07")
        self.assertEqual(conv_2024["hijri"].month_name, "Rabi' al-Awwal")

    def test_ethiopian_leap_year_pagume_6(self) -> None:
        self.assertTrue(is_ethiopian_leap(2015))
        self.assertFalse(is_ethiopian_leap(2016))
        jdn_pagume_6 = ethiopian_to_jdn(2015, 13, 6)
        self.assertEqual(jdn_to_ethiopian(jdn_pagume_6).isoformat(), "2015-13-06")
        self.assertEqual(jdn_to_ethiopian(jdn_pagume_6 + 1).isoformat(), "2016-01-01")
        with self.assertRaises(ValueError):
            ethiopian_to_jdn(2016, 13, 6)

    def test_hijri_leap_year_consistency(self) -> None:
        for year in range(1, 2000):
            length = hijri_to_jdn(year + 1, 1, 1) - hijri_to_jdn(year, 1, 1)
            self.assertEqual(length, 355 if is_hijri_leap(year) else 354)

    def test_round_trip_across_century(self) -> None:
        start_jdn = gregorian_to_jdn(1980, 1, 1)
        end_jdn = gregorian_to_jdn(2050, 12, 31)
        for jdn in range(start_jdn, end_jdn + 1, 17):
            g = jdn_to_gregorian(jdn)
            h = jdn_to_hijri(jdn)
            e = jdn_to_ethiopian(jdn)
            self.assertEqual(gregorian_to_jdn(g.year, g.month, g.day), jdn)
            self.assertEqual(hijri_to_jdn(h.year, h.month, h.day), jdn)
            self.assertEqual(ethiopian_to_jdn(e.year, e.month, e.day), jdn)

    def test_convert_from_all_sources(self) -> None:
        from_eth = convert_date("2017-01-01", source="ethiopian")
        from_hij = convert_date("1446-03-07", source="hijri")
        self.assertEqual(from_eth["gregorian"].isoformat(), "2024-09-11")
        self.assertEqual(from_hij["gregorian"].isoformat(), "2024-09-11")

    def test_invalid_inputs_raise_value_error(self) -> None:
        with self.assertRaises(ValueError):
            convert_date("2024/09/11")
        with self.assertRaises(ValueError):
            gregorian_to_jdn(2023, 2, 29)
        with self.assertRaises(ValueError):
            hijri_to_jdn(0, 1, 1)


if __name__ == "__main__":
    unittest.main()
