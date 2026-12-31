"""Authenticated field-level encryption at rest and independent secret derivation.

Uses stdlib HMAC-SHA256 + SHA-256 CTR (Encrypt-then-MAC) so record encryption
works out of the box with zero extra dependencies, while remaining backward
compatible with legacy plaintext database rows.
"""
import base64
import hashlib
import hmac
import os

PREFIX = 'enc:v1:'


def derive_key(secret: str, purpose: bytes) -> bytes:
    """Derive a domain-separated 32-byte key from the application secret."""
    return hmac.new(secret.encode('utf-8'), purpose, hashlib.sha256).digest()


def derive_setup_code(secret: str) -> str:
    """Derive an independent 16-char hex mentor setup code without exposing JWT secret bits."""
    return hmac.new(secret.encode('utf-8'), b'studyflow-mentor-setup-v1', hashlib.sha256).hexdigest()[:16]


def _keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hashlib.sha256(enc_key + nonce + counter.to_bytes(4, 'big')).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def encrypt_value(value, secret):
    """Encrypt a non-empty string with Encrypt-then-MAC; pass through empty values or public demo."""
    if not value or not secret:
        return value
    text = str(value)
    if text.startswith(PREFIX):
        return text
    enc_key = derive_key(secret, b'studyflow-record-enc-v1')
    mac_key = derive_key(secret, b'studyflow-record-mac-v1')
    nonce = os.urandom(16)
    plain = text.encode('utf-8')
    stream = _keystream(enc_key, nonce, len(plain))
    cipher = bytes(a ^ b for a, b in zip(plain, stream))
    tag = hmac.new(mac_key, nonce + cipher, hashlib.sha256).digest()[:16]
    return PREFIX + base64.urlsafe_b64encode(nonce + tag + cipher).decode('ascii')


def decrypt_value(value, secret):
    """Decrypt an enc:v1: value; gracefully pass through legacy plaintext values."""
    if not value or not isinstance(value, str) or not value.startswith(PREFIX):
        return value
    if not secret:
        return ''
    try:
        raw = base64.urlsafe_b64decode(value[len(PREFIX):].encode('ascii'))
        if len(raw) < 32:
            return ''
        nonce, tag, cipher = raw[:16], raw[16:32], raw[32:]
        enc_key = derive_key(secret, b'studyflow-record-enc-v1')
        mac_key = derive_key(secret, b'studyflow-record-mac-v1')
        expected = hmac.new(mac_key, nonce + cipher, hashlib.sha256).digest()[:16]
        if not hmac.compare_digest(tag, expected):
            return ''
        stream = _keystream(enc_key, nonce, len(cipher))
        return bytes(a ^ b for a, b in zip(cipher, stream)).decode('utf-8')
    except Exception:
        return ''
