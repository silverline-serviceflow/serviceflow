"""Device serial number and IMEI normalization."""

import re


def normalize_serial(value: str) -> str:
    """Return one consistent spelling so the same identifier cannot be stored twice.

    Spaces and letter case are ignored. Hyphens are dropped only from all-digit values such as
    IMEIs, because they can be a meaningful part of other serial numbers.
    """
    serial = re.sub(r"\s+", "", value).upper()
    digits = serial.replace("-", "")
    return digits if digits.isdecimal() else serial
