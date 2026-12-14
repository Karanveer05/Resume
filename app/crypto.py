"""Authenticated encryption at rest for resume data and key derivation helpers."""
import base64
import hashlib
import hmac
import secrets

from flask import current_app

_PREFIX = "enc:v1:"


def _master_key():
    """Derive a 256-bit master key from DATA_ENCRYPTION_KEY or SECRET_KEY."""
    raw = (
        current_app.config.get("DATA_ENCRYPTION_KEY")
        or current_app.config.get("SECRET_KEY")
        or ""
    )
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    return hmac.new(b"resume-builder:master-key:v1", raw, hashlib.sha256).digest()


def _derive_subkeys(master_key, nonce, aad_bytes):
    """HKDF-style subkey derivation for separate encryption and MAC keys."""
    prk = hmac.new(master_key, nonce, hashlib.sha256).digest()
    enc_key = hmac.new(prk, b"enc\x01" + aad_bytes, hashlib.sha256).digest()
    mac_key = hmac.new(prk, b"mac\x01" + aad_bytes, hashlib.sha256).digest()
    return enc_key, mac_key


def _ctr_xor(enc_key, nonce, data):
    """XOR `data` with an HMAC-SHA256 counter-mode keystream."""
    if not data:
        return b""
    n_blocks = (len(data) + 31) // 32
    keystream = b"".join(
        hmac.new(enc_key, nonce + i.to_bytes(8, "big"), hashlib.sha256).digest()
        for i in range(n_blocks)
    )[: len(data)]
    plain_int = int.from_bytes(data, "big")
    stream_int = int.from_bytes(keystream, "big")
    return (plain_int ^ stream_int).to_bytes(len(data), "big")


def encrypt_text(plaintext, aad=""):
    """Encrypt UTF-8 text with Encrypt-then-MAC (HMAC-SHA256 CTR + HMAC-SHA256 tag)."""
    nonce = secrets.token_bytes(16)
    aad_bytes = aad.encode("utf-8")
    enc_key, mac_key = _derive_subkeys(_master_key(), nonce, aad_bytes)
    ciphertext = _ctr_xor(enc_key, nonce, plaintext.encode("utf-8"))
    tag = hmac.new(mac_key, nonce + aad_bytes + ciphertext, hashlib.sha256).digest()
    blob = base64.urlsafe_b64encode(nonce + tag + ciphertext).decode("ascii")
    return _PREFIX + blob


def decrypt_text(token, aad=""):
    """Verify MAC and decrypt an `enc:v1:` payload. Raises ValueError on tamper/mismatch."""
    if not token or not token.startswith(_PREFIX):
        raise ValueError("Unsupported ciphertext format")
    try:
        raw = base64.urlsafe_b64decode(token[len(_PREFIX) :].encode("ascii"))
    except Exception as exc:
        raise ValueError("Malformed ciphertext") from exc
    if len(raw) < 48:  # 16-byte nonce + 32-byte HMAC tag
        raise ValueError("Truncated ciphertext")
    nonce, tag, ciphertext = raw[:16], raw[16:48], raw[48:]
    aad_bytes = aad.encode("utf-8")
    enc_key, mac_key = _derive_subkeys(_master_key(), nonce, aad_bytes)
    expected_tag = hmac.new(mac_key, nonce + aad_bytes + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError("Ciphertext authentication failed")
    return _ctr_xor(enc_key, nonce, ciphertext).decode("utf-8")


def is_encrypted(value):
    return isinstance(value, str) and value.startswith(_PREFIX)
