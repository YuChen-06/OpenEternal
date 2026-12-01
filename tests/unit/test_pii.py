from __future__ import annotations

from openeternal.core.security.pii import (
    PiiAction,
    PiiMode,
    PiiType,
    decide_pii_action,
    detect_from_many,
    detect_pii_types,
)


class TestDetectPiiTypes:
    """Tests for detect_pii_types."""

    def test_no_pii_returns_empty_set(self) -> None:
        result = detect_pii_types("Hello, this is a normal sentence.")
        assert result == set()

    def test_empty_string_returns_empty_set(self) -> None:
        result = detect_pii_types("")
        assert result == set()

    def test_whitespace_only_returns_empty_set(self) -> None:
        result = detect_pii_types("   \t\n  ")
        assert result == set()

    def test_detects_email(self) -> None:
        result = detect_pii_types("Contact me at user@example.com please")
        assert PiiType.EMAIL in result

    def test_detects_email_with_plus(self) -> None:
        result = detect_pii_types("Send to user+tag@gmail.com")
        assert PiiType.EMAIL in result

    def test_detects_chinese_phone_number(self) -> None:
        result = detect_pii_types("Call me at 13812345678")
        assert PiiType.PHONE in result

    def test_detects_phone_with_country_code(self) -> None:
        result = detect_pii_types("Phone: +8613912345678")
        assert PiiType.PHONE in result

    def test_detects_18_digit_id_card(self) -> None:
        # 18-digit ID: 11 digits region + 8 digits birthday + 2 digits sequence + 1 check
        result = detect_pii_types("ID: 110101199003076534")
        assert PiiType.ID_CARD in result

    def test_detects_18_digit_id_card_with_x(self) -> None:
        result = detect_pii_types("ID: 11010119900307653X")
        assert PiiType.ID_CARD in result

    def test_detects_15_digit_id_card(self) -> None:
        result = detect_pii_types("Old ID: 110101900307653")
        assert PiiType.ID_CARD in result

    def test_detects_valid_bank_card_via_luhn(self) -> None:
        # Valid Luhn number: 4532015112830366 (a known test Visa number)
        result = detect_pii_types("Card: 4532015112830366")
        assert PiiType.BANK_CARD in result

    def test_no_false_positive_on_invalid_bank_card(self) -> None:
        # 16 digits that fail Luhn check
        result = detect_pii_types("Card: 1234567890123456")
        assert PiiType.BANK_CARD not in result

    def test_detects_multiple_pii_types(self) -> None:
        result = detect_pii_types("Email user@test.com, phone 13900001111")
        assert PiiType.EMAIL in result
        assert PiiType.PHONE in result

    def test_phone_not_detected_in_short_number(self) -> None:
        result = detect_pii_types("Order #12345")
        assert PiiType.PHONE not in result

    def test_id_card_not_detected_in_short_digit_sequence(self) -> None:
        result = detect_pii_types("Version 1.2.3.4.5")
        assert PiiType.ID_CARD not in result


class TestDecidePiiAction:
    """Tests for decide_pii_action."""

    def test_empty_detected_returns_none(self) -> None:
        result = decide_pii_action(set(), mode=PiiMode.STRICT)
        assert result is None

    def test_strict_mode_blocks_id_card(self) -> None:
        result = decide_pii_action({PiiType.ID_CARD}, mode=PiiMode.STRICT)
        assert result is not None
        assert result.action == PiiAction.BLOCK

    def test_strict_mode_blocks_bank_card(self) -> None:
        result = decide_pii_action({PiiType.BANK_CARD}, mode=PiiMode.STRICT)
        assert result is not None
        assert result.action == PiiAction.BLOCK

    def test_strict_mode_pass_with_flag_for_email_only(self) -> None:
        result = decide_pii_action({PiiType.EMAIL}, mode=PiiMode.STRICT)
        assert result is not None
        assert result.action == PiiAction.PASS_WITH_FLAG

    def test_strict_mode_pass_with_flag_for_phone_only(self) -> None:
        result = decide_pii_action({PiiType.PHONE}, mode=PiiMode.STRICT)
        assert result is not None
        assert result.action == PiiAction.PASS_WITH_FLAG

    def test_relaxed_mode_passes_with_flag_for_id_card(self) -> None:
        result = decide_pii_action({PiiType.ID_CARD}, mode=PiiMode.RELAXED)
        assert result is not None
        assert result.action == PiiAction.PASS_WITH_FLAG

    def test_relaxed_mode_passes_with_flag_for_bank_card(self) -> None:
        result = decide_pii_action({PiiType.BANK_CARD}, mode=PiiMode.RELAXED)
        assert result is not None
        assert result.action == PiiAction.PASS_WITH_FLAG

    def test_decision_preserves_detected_types(self) -> None:
        detected = {PiiType.EMAIL, PiiType.PHONE}
        result = decide_pii_action(detected, mode=PiiMode.STRICT)
        assert result is not None
        assert result.detected_types == detected

    def test_strict_blocks_when_id_card_combined_with_email(self) -> None:
        result = decide_pii_action({PiiType.EMAIL, PiiType.ID_CARD}, mode=PiiMode.STRICT)
        assert result is not None
        assert result.action == PiiAction.BLOCK


class TestDetectFromMany:
    """Tests for detect_from_many."""

    def test_empty_iterable(self) -> None:
        result = detect_from_many([])
        assert result == set()

    def test_single_text_with_pii(self) -> None:
        result = detect_from_many(["Email: a@b.com"])
        assert PiiType.EMAIL in result

    def test_aggregates_across_texts(self) -> None:
        texts = ["Email: a@b.com", "Phone: 13800001111"]
        result = detect_from_many(texts)
        assert PiiType.EMAIL in result
        assert PiiType.PHONE in result

    def test_no_pii_across_texts(self) -> None:
        texts = ["Hello", "World", "No sensitive data"]
        result = detect_from_many(texts)
        assert result == set()

    def test_deduplicates_across_texts(self) -> None:
        texts = ["a@b.com", "c@d.com"]
        result = detect_from_many(texts)
        assert result == {PiiType.EMAIL}
