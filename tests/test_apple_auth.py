import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from playola import apple_auth
from playola.apple_auth import MAX_TTL_S, developer_token
from playola.config import Config


@pytest.fixture
def signed(tmp_path):
    """a Config backed by a throwaway P-256 key, plus that key's public PEM."""
    key = ec.generate_private_key(ec.SECP256R1())
    p8 = tmp_path / "AuthKey.p8"
    p8.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    public_pem = key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    cfg = Config(
        team_id="TEAM123456",
        key_id="KEY7890",
        private_key_path=p8,
        storefront="us",
        token_path=tmp_path / "token.json",
    )
    return cfg, public_pem


def test_token_verifies_with_expected_claims(signed):
    cfg, public_pem = signed
    token = developer_token(cfg, now=1_000_000)

    claims = jwt.decode(token, public_pem, algorithms=["ES256"], options={"verify_exp": False})
    assert claims["iss"] == "TEAM123456"
    assert claims["iat"] == 1_000_000
    assert claims["exp"] == 1_000_000 + apple_auth.DEFAULT_TTL_S


def test_header_carries_key_id_and_es256(signed):
    cfg, _ = signed
    token = developer_token(cfg, now=0)

    header = jwt.get_unverified_header(token)
    assert header["kid"] == "KEY7890"
    assert header["alg"] == "ES256"


def test_ttl_clamped_to_apple_ceiling(signed):
    cfg, public_pem = signed
    token = developer_token(cfg, ttl_s=MAX_TTL_S * 10, now=0)

    claims = jwt.decode(token, public_pem, algorithms=["ES256"], options={"verify_exp": False})
    assert claims["exp"] == MAX_TTL_S


def test_auth_page_embeds_developer_token(signed):
    cfg, _ = signed
    token = developer_token(cfg, now=0)
    page = apple_auth._auth_page(token)

    assert token in page
    assert apple_auth.MUSICKIT_JS in page
    assert "/callback?token=" in page
