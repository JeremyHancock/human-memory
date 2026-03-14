"""Cryptographic utilities: RS256 key management and helpers."""

from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


def generate_rsa_keypair(
    private_key_path: str,
    public_key_path: str,
    key_size: int = 2048,
) -> None:
    """Generate an RS256 key pair and write PEM files.

    Only generates if the private key file does not already exist.
    """
    priv_path = Path(private_key_path)
    pub_path = Path(public_key_path)

    if priv_path.exists():
        return

    priv_path.parent.mkdir(parents=True, exist_ok=True)
    pub_path.parent.mkdir(parents=True, exist_ok=True)

    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=key_size,
    )

    priv_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    priv_path.write_bytes(priv_pem)

    public_key = private_key.public_key()
    pub_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    pub_path.write_bytes(pub_pem)


def load_private_key(path: str) -> rsa.RSAPrivateKey:
    """Load an RSA private key from a PEM file."""
    pem_data = Path(path).read_bytes()
    key = serialization.load_pem_private_key(pem_data, password=None)
    if not isinstance(key, rsa.RSAPrivateKey):
        raise TypeError(f"Expected RSA private key, got {type(key).__name__}")
    return key


def load_public_key(path: str) -> rsa.RSAPublicKey:
    """Load an RSA public key from a PEM file."""
    pem_data = Path(path).read_bytes()
    key = serialization.load_pem_public_key(pem_data)
    if not isinstance(key, rsa.RSAPublicKey):
        raise TypeError(f"Expected RSA public key, got {type(key).__name__}")
    return key
