"""Saudi IBAN validation (format + ISO 13616 mod-97) and audit masking.

Single shared implementation: every path that accepts a bank IBAN
(admin config, transfer accounts) must validate through here so a
single mistyped digit cannot silently redirect customer transfers.
"""
import re

_FORMAT = re.compile(r'SA\d{22}')


def normalize_iban(value):
    """Strip grouping spaces and uppercase; other characters are kept
    so validation can reject them instead of silently repairing input."""
    return re.sub(r'\s+', '', str(value or '')).upper()


def validate_saudi_iban(value):
    """Return the normalized IBAN or raise ValueError with an Arabic message."""
    iban = normalize_iban(value)
    if not _FORMAT.fullmatch(iban):
        raise ValueError('أدخل آيبان سعودي صحيح الصيغة: SA متبوعة بـ22 رقمًا')
    # ISO 13616: move country+check digits to the end, letters -> numbers.
    rearranged = iban[4:] + iban[:4]
    numeric = ''.join(str(int(ch, 36)) if ch.isalpha() else ch for ch in rearranged)
    if int(numeric) % 97 != 1:
        raise ValueError('رقم الآيبان غير صحيح؛ تحقق من إدخال جميع الأرقام بالترتيب الصحيح')
    return iban


def mask_reference(value):
    """Mask a bank/wallet reference for audit records: last 4 only."""
    text = normalize_iban(value)
    if not text:
        return ''
    return '****' + text[-4:] if len(text) >= 4 else '****'
