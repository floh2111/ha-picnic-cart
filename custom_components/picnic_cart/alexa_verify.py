"""Prüft, ob eine Anfrage wirklich von Alexa an genau diesen Skill kommt.

Regeln nach der Amazon-Dokumentation "Host a Custom Skill as a Web Service".
"""
import base64
import binascii
import posixpath
import warnings
from datetime import datetime, timezone
from urllib.parse import urlsplit

import certifi
import requests
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.x509.verification import PolicyBuilder, Store, VerificationError

CERT_DOMAIN = "echo-api.amazon.com"
MAX_AGE_SECONDS = 150
MAX_CERT_BYTES = 32768


class AlexaRejected(Exception):
    pass


def valid_cert_url(url):
    try:
        parts = urlsplit(url or "")
        port = parts.port
    except ValueError:
        return False
    path = posixpath.normpath(parts.path) if parts.path else ""
    return (parts.scheme.lower() == "https"
            and (parts.hostname or "").lower() == "s3.amazonaws.com"
            and port in (None, 443)
            and parts.username is None
            and path.startswith("/echo.api/"))


def check_request(payload, skill_id, now=None):
    """Billige Prüfungen: richtiger Skill und frischer Zeitstempel."""
    try:
        application = (payload.get("session") or {}).get("application") \
            or payload["context"]["System"]["application"]
        system = ((payload.get("context") or {}).get("System") or {}).get("application")
        ids = {application["applicationId"]}
        if system:
            ids.add(system["applicationId"])
        stamp = datetime.fromisoformat(payload["request"]["timestamp"].replace("Z", "+00:00"))
        age = ((now or datetime.now(timezone.utc)) - stamp).total_seconds()
    except (KeyError, TypeError, ValueError, AttributeError) as err:
        raise AlexaRejected("Anfrage unvollständig") from err
    if ids != {skill_id}:
        raise AlexaRejected("Fremder Skill")
    if abs(age) > MAX_AGE_SECONDS:
        raise AlexaRejected("Anfrage zu alt")


def _download(url):
    try:
        resp = requests.get(url, timeout=4, allow_redirects=False)
    except requests.RequestException as err:
        raise AlexaRejected("Zertifikat nicht abrufbar") from err
    if resp.status_code != 200 or len(resp.content) > MAX_CERT_BYTES:
        raise AlexaRejected("Zertifikat nicht abrufbar")
    return resp.content


def _trusted_roots():
    with open(certifi.where(), "rb") as handle, warnings.catch_warnings():
        # certifi enthält ein altes Wurzelzertifikat, das cryptography bemängelt
        warnings.filterwarnings("ignore", message=".*serial number.*")
        return x509.load_pem_x509_certificates(handle.read())


class Verifier:
    def __init__(self, download=_download, roots=None):
        self.download = download
        self.roots = roots
        self.cache = {}

    def _public_key(self, url, now):
        cached = self.cache.get(url)
        if cached and now < cached[1]:
            return cached[0]
        try:
            chain = x509.load_pem_x509_certificates(self.download(url))
            if self.roots is None:
                self.roots = _trusted_roots()
            verifier = (PolicyBuilder().store(Store(self.roots)).time(now)
                        .build_server_verifier(x509.DNSName(CERT_DOMAIN)))
            verifier.verify(chain[0], chain[1:])
        except (ValueError, IndexError, VerificationError) as err:
            raise AlexaRejected("Zertifikat ungültig") from err
        key = chain[0].public_key()
        if len(self.cache) > 8:
            self.cache.clear()
        self.cache[url] = (key, chain[0].not_valid_after_utc)
        return key

    def check_signature(self, cert_url, signature, body, now=None):
        if not valid_cert_url(cert_url) or not signature:
            raise AlexaRejected("Signatur-Header fehlen oder sind falsch")
        key = self._public_key(cert_url, now or datetime.now(timezone.utc))
        try:
            key.verify(base64.b64decode(signature, validate=True), body,
                       padding.PKCS1v15(), hashes.SHA256())
        except (InvalidSignature, binascii.Error, ValueError, TypeError) as err:
            raise AlexaRejected("Signatur ungültig") from err
