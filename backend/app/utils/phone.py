"""Phone number normalization and matching helpers."""

import re

COUNTRY_CODE = "94"
_SEPARATORS = re.compile(r"[\s().\-]+")
_VALID_PHONE = re.compile(r"\+?[0-9]{7,15}")


def normalize_phone(value: str) -> str:
    """Remove separators while preserving a leading zero or country code."""
    return _SEPARATORS.sub("", value)


def is_valid_phone(value: str) -> bool:
    """Return whether a normalized phone number has a plausible format."""
    return _VALID_PHONE.fullmatch(value) is not None


def equivalent_phones(value: str) -> set[str]:
    """Return local and international spellings of a full or partial phone number.

    For example ``0771234567``, ``+94771234567`` and ``94771234567`` are the same line.
    """
    phone = normalize_phone(value)
    if phone.startswith(f"+{COUNTRY_CODE}"):
        subscriber = phone[len(COUNTRY_CODE) + 1 :]
    elif phone.startswith(COUNTRY_CODE) and len(phone) == len(COUNTRY_CODE) + 9:
        subscriber = phone[len(COUNTRY_CODE) :]
    elif phone.startswith("0") and not phone.startswith("00"):
        subscriber = phone[1:]
    else:
        return {phone}
    return {f"0{subscriber}", f"+{COUNTRY_CODE}{subscriber}", f"{COUNTRY_CODE}{subscriber}"}
