from datetime import datetime

import pytest

from billing import calculator as calc
from billing import (
    price_with_tax,
    apply_coupon,
    compute_total,
    booking_fee,
    compute_subtotal,
    convert_currency,
    loyalty_points_earned,
    compute_bulk_total,
)


def assert_money(actual, expected):
    assert actual == pytest.approx(expected, abs=1e-9)


class TestRoundingAndTax:
    def test_round_uses_half_up_not_bankers_rounding(self):
        assert calc._round(1.005) == 1.01
        assert calc._round(2.004) == 2.00

    def test_round_money_default_and_custom_decimals(self):
        assert calc.round_money(1.005) == 1.01
        assert calc.round_money(1.2345, 3) == 1.235
        assert calc.round_money(99.5, 0) == 100.0

    @pytest.mark.parametrize(
        "net, expected",
        [(0, 0.0), (10, 12.10), (19.99, 24.19)],
    )
    def test_price_with_tax(self, net, expected):
        assert_money(price_with_tax(net), expected)

    @pytest.mark.parametrize("negative", [-0.01, -1.0, -100])
    def test_price_with_tax_negative_raises(self, negative):
        with pytest.raises(ValueError, match="non"):
            price_with_tax(negative)

    def test_tax_breakdown_returns_net_and_tax(self):
        assert calc.tax_breakdown(100) == (100, 21.0)
        assert calc.tax_breakdown(19.99) == (19.99, 4.20)

    def test_dynamic_tax_lv_and_other_country_case_insensitive(self):
        assert calc.apply_dynamic_tax(100, "LV") == 121.0
        assert calc.apply_dynamic_tax(100, "lv") == 121.0
        assert calc.apply_dynamic_tax(100, "EE") == 120.0


class TestCouponsAndTotals:
    @pytest.mark.parametrize(
        "coupon, expected",
        [("SPORT10", 90.0), ("sport10", 90.0), ("NEWUSER5", 95.0), ("BLACKFRIDAY", 75.0)],
    )
    def test_apply_valid_coupon_case_insensitive(self, coupon, expected):
        assert_money(apply_coupon(100, coupon), expected)

    @pytest.mark.parametrize("coupon", [None, "", "UNKNOWN", " SPORT10 "])
    def test_apply_missing_or_invalid_coupon_does_not_discount(self, coupon):
        assert_money(apply_coupon(100, coupon), 100.0)

    @pytest.mark.parametrize("code", ["SPORT10", "sport10", "BLACKFRIDAY"])
    def test_validate_coupon_true_for_known_codes(self, code):
        assert calc.validate_coupon(code) is True

    @pytest.mark.parametrize("code", ["", "INVALID", " sport10 "])
    def test_validate_coupon_false_for_unknown_codes(self, code):
        assert calc.validate_coupon(code) is False

    def test_compute_subtotal_positive_quantity(self):
        assert_money(compute_subtotal(12.345, 3), 37.04)

    @pytest.mark.parametrize("qty", [0, -1])
    def test_compute_subtotal_non_positive_quantity_raises(self, qty):
        with pytest.raises(ValueError, match="positive"):
            compute_subtotal(10, qty)

    @pytest.mark.parametrize("qty, expected", [(0, 0.0), (1, 0.5), (3, 1.5)])
    def test_booking_fee(self, qty, expected):
        assert_money(booking_fee(qty), expected)

    def test_compute_total_without_coupon_pipeline(self):
        assert_money(compute_total(10, 2), 25.41)

    def test_compute_total_with_coupon_pipeline(self):
        assert_money(compute_total(10, 2, "SPORT10"), 22.87)

    def test_compute_total_rejects_invalid_quantity_via_subtotal(self):
        with pytest.raises(ValueError):
            compute_total(10, 0)


class TestSplitPaymentsAndCurrency:
    @pytest.mark.parametrize("parts", [0, -3])
    def test_split_payment_invalid_parts(self, parts):
        with pytest.raises(ValueError, match="> 0"):
            calc.split_payment(100, parts)

    def test_split_payment_even_parts(self):
        assert calc.split_payment(100, 4) == [25.0, 25.0, 25.0, 25.0]

    def test_split_payment_adjusts_last_part_for_rounding_difference(self):
        parts = calc.split_payment(10, 3)
        assert parts == [3.33, 3.33, 3.34]
        assert round(sum(parts), 2) == 10.0

    @pytest.mark.parametrize(
        "currency, expected",
        [("EUR", 100.0), ("eur", 100.0), ("USD", 108.70), ("GBP", 86.96)],
    )
    def test_convert_currency_supported_case_insensitive(self, currency, expected):
        assert_money(convert_currency(100, currency), expected)

    def test_convert_currency_unsupported_raises_key_error(self):
        with pytest.raises(KeyError, match="Unsupported currency"):
            convert_currency(100, "JPY")


class TestDatesRefundsBulkAndLoyalty:
    def test_parse_iso_date_valid_value(self):
        result = calc.parse_iso_date("2026-05-31T12:30:00")
        assert result == datetime(2026, 5, 31, 12, 30)

    def test_parse_iso_date_invalid_value_raises(self):
        with pytest.raises(ValueError):
            calc.parse_iso_date("not-a-date")

    @pytest.mark.parametrize(
        "date_value, expected",
        [(datetime(2026, 5, 30), True), (datetime(2026, 5, 31), True), (datetime(2026, 6, 1), False)],
    )
    def test_is_weekend_rate(self, date_value, expected):
        assert calc.is_weekend_rate(date_value) is expected

    @pytest.mark.parametrize("percentage", [-0.01, 1.01])
    def test_compute_refund_invalid_percentage(self, percentage):
        with pytest.raises(ValueError, match="0..1"):
            calc.compute_refund(100, percentage)

    @pytest.mark.parametrize("percentage, expected", [(0, 0.0), (0.5, 50.0), (1, 100.0), (0.333, 33.30)])
    def test_compute_refund_valid_percentage(self, percentage, expected):
        assert_money(calc.compute_refund(100, percentage), expected)

    @pytest.mark.parametrize("qty, expected", [(1, 0.0), (9, 0.0), (10, 0.08), (19, 0.08), (20, 0.15), (25, 0.15)])
    def test_bulk_discount_boundaries(self, qty, expected):
        assert calc.bulk_discount(qty) == expected

    @pytest.mark.parametrize(
        "qty, expected",
        [
            (9, 108.90),
            (10, 111.32),
            (20, 205.70),
        ],
    )
    def test_compute_bulk_total_discount_boundaries(self, qty, expected):
        assert_money(compute_bulk_total(10, qty), expected)

    def test_compute_bulk_total_invalid_quantity(self):
        with pytest.raises(ValueError):
            compute_bulk_total(10, 0)

    @pytest.mark.parametrize("net, expected", [(0, 0), (49.9, 0), (50, 1), (1234, 24)])
    def test_loyalty_points_earned(self, net, expected):
        assert loyalty_points_earned(net) == expected

    @pytest.mark.parametrize("gross, points, expected", [(100, 0, 100), (100, 125, 98.75), (1, 200, 0.0)])
    def test_apply_loyalty_discount(self, gross, points, expected):
        assert_money(calc.apply_loyalty_discount(gross, points), expected)

    @pytest.mark.parametrize("price, cap, expected", [(100, 120, 100), (100, 80, 80), (100, 100, 100)])
    def test_cap_price(self, price, cap, expected):
        assert calc.cap_price(price, cap) == expected

    @pytest.mark.parametrize("tax_num", ["LV1234567890", "LV0000000000"])
    def test_validate_tax_number_true(self, tax_num):
        assert calc.validate_tax_number(tax_num) is True

    @pytest.mark.parametrize("tax_num", ["", "LV123", "EE1234567890", "lv1234567890", "LV12345678901"])
    def test_validate_tax_number_false(self, tax_num):
        assert calc.validate_tax_number(tax_num) is False
