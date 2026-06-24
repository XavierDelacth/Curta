"""
Serviço de emissão de certificados digitais X.509.
Usa a biblioteca 'cryptography' (já dependência de python-jose[cryptography]).
NÃO depende de: live_service, compression, encryption, security (JWT).
"""
import base64
import datetime
import uuid
from typing import Optional

from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12

from app.core.config import settings


_ca_key = None
_ca_cert = None


def _load_ca() -> tuple:
    """Carrega a CA a partir das variáveis de ambiente (base64 PEM)."""
    global _ca_key, _ca_cert

    if _ca_key is not None and _ca_cert is not None:
        return _ca_key, _ca_cert

    if not settings.CA_CERT_PEM or not settings.CA_KEY_PEM:
        raise RuntimeError(
            "CA não configurada. Definir CA_CERT_PEM e CA_KEY_PEM nas variáveis de ambiente."
        )

    cert_pem = base64.b64decode(settings.CA_CERT_PEM)
    key_pem = base64.b64decode(settings.CA_KEY_PEM)
    password = settings.CA_KEY_PASSWORD.encode() if settings.CA_KEY_PASSWORD else None

    _ca_cert = x509.load_pem_x509_certificate(cert_pem)
    _ca_key = serialization.load_pem_private_key(key_pem, password=password)

    return _ca_key, _ca_cert


def issue_user_certificate(
    user_name: str,
    user_email: str,
    validity_days: int = 365,
) -> tuple[bytes, x509.Certificate]:
    """
    Emite um certificado X.509 de cliente para o utilizador.

    Retorna:
        pfx_bytes: ficheiro PFX para download (sem password)
        cert: objeto Certificate (para guardar na BD)
    """
    ca_key, ca_cert = _load_ca()

    user_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    subject = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "AO"),
        x509.NameAttribute(NameOID.STATE_OR_PROVINCE_NAME, "Luanda"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "CurtaStream"),
        x509.NameAttribute(NameOID.COMMON_NAME, user_name),
        x509.NameAttribute(NameOID.EMAIL_ADDRESS, user_email),
    ])

    now = datetime.datetime.utcnow()

    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(ca_cert.subject)
        .public_key(user_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=validity_days))
        .add_extension(
            x509.BasicConstraints(ca=False, path_length=None), critical=True
        )
        .add_extension(
            x509.KeyUsage(
                digital_signature=True, content_commitment=True,
                key_encipherment=True, data_encipherment=False,
                key_agreement=False, key_cert_sign=False,
                crl_sign=False, encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.ExtendedKeyUsage([x509.ExtendedKeyUsageOID.CLIENT_AUTH]),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )

    pfx_bytes = pkcs12.serialize_key_and_certificates(
        name=user_name.encode("utf-8"),
        key=user_key,
        cert=cert,
        cas=[ca_cert],
        encryption_algorithm=serialization.NoEncryption(),
    )

    return pfx_bytes, cert


def get_cert_pem(cert: x509.Certificate) -> str:
    """Serializa o certificado X.509 para PEM string."""
    return cert.public_bytes(serialization.Encoding.PEM).decode("utf-8")


def get_ca_cert_pem() -> str:
    """Retorna o certificado da CA em PEM (para download público)."""
    _, ca_cert = _load_ca()
    return ca_cert.public_bytes(serialization.Encoding.PEM).decode("utf-8")
