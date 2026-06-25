"""
Script único: gera a CA raiz da CurtaStream.
Corre localmente: python scripts/generate_ca.py
Copiar os valores CA_CERT_PEM e CA_KEY_PEM para o .env (e para o Render).
"""
import base64
import datetime
from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa


def main():
    ca_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=4096,
    )

    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "AO"),
        x509.NameAttribute(NameOID.STATE_OR_PROVINCE_NAME, "Luanda"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "ISPTEC"),
        x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, "CurtaStream"),
        x509.NameAttribute(NameOID.COMMON_NAME, "CA-CurtaStream"),
    ])

    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.datetime.utcnow())
        .not_valid_after(datetime.datetime.utcnow() + datetime.timedelta(days=3650))
        .add_extension(
            x509.BasicConstraints(ca=True, path_length=None), critical=True
        )
        .add_extension(
            x509.KeyUsage(
                digital_signature=True, content_commitment=False,
                key_encipherment=False, data_encipherment=False,
                key_agreement=False, key_cert_sign=True,
                crl_sign=True, encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .sign(ca_key, hashes.SHA256())
    )

    cert_pem = ca_cert.public_bytes(serialization.Encoding.PEM)
    key_pem = ca_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    )

    cert_b64 = base64.b64encode(cert_pem).decode()
    key_b64 = base64.b64encode(key_pem).decode()

    print("=" * 60)
    print("Adicionar ao .env e ao Render (Environment Variables):")
    print("=" * 60)
    print(f"\nCA_CERT_PEM={cert_b64}\n")
    print(f"CA_KEY_PEM={key_b64}\n")
    print("CA_KEY_PASSWORD=")
    print("=" * 60)
    print("Ficheiros gerados localmente (para referência):")

    with open("ca.crt", "wb") as f:
        f.write(cert_pem)
    with open("ca.key", "wb") as f:
        f.write(key_pem)

    print("  ca.crt — certificado raiz (partilhar com clientes para importar)")
    print("  ca.key — chave privada (GUARDAR EM SEGURANÇA, não versionar)")
    print("\nCommon Name da CA: CA-CurtaStream")


if __name__ == "__main__":
    main()
