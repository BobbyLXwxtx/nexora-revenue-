from __future__ import annotations

import base64
import os

import pytest
from cryptography.exceptions import InvalidTag

from integrations.crm.postgres import AesGcmFieldProtector, HmacRequestFingerprinter


def test_aes_gcm_protects_fields_with_distinct_nonces() -> None:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key = os.urandom(32)
    protector = AesGcmFieldProtector(key)
    first = protector.protect(field_name="caller_e164", plaintext="+14035550100")
    second = protector.protect(field_name="caller_e164", plaintext="+14035550100")
    assert first != second
    assert len(first) > 12
    assert AESGCM(key).decrypt(first[:12], first[12:], b"caller_e164") == b"+14035550100"
    with pytest.raises(InvalidTag):
        AESGCM(key).decrypt(first[:12], first[12:], b"enquiry_text")


def test_crypto_key_configuration_is_validated() -> None:
    with pytest.raises(ValueError, match="32_bytes"):
        AesGcmFieldProtector(b"short")
    encoded = base64.b64encode(b"k" * 32).decode()
    assert isinstance(AesGcmFieldProtector.from_base64(encoded), AesGcmFieldProtector)


def test_hmac_fingerprint_is_keyed_and_stable() -> None:
    fingerprinter = HmacRequestFingerprinter(b"f" * 32)
    value = b"synthetic request"
    assert fingerprinter.fingerprint(value=value) == fingerprinter.fingerprint(value=value)
    assert fingerprinter.fingerprint(value=value) != HmacRequestFingerprinter(
        b"g" * 32
    ).fingerprint(value=value)


def test_fingerprint_key_must_be_strong() -> None:
    with pytest.raises(ValueError, match="at_least_32"):
        HmacRequestFingerprinter(b"weak")
