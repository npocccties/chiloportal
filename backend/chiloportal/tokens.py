#
# Moodle のトークンの暗号化。鍵は環境変数 MOODLE_TOKEN_KEY（Fernet の鍵1つ）で、DB には暗号化したトークンだけを置く。
#
# 鍵を替えたら、保存してあるトークンは読めなくなるので、管理画面の「Moodle」でトークンを入れ直す。
#
import os

from cryptography.fernet import Fernet, InvalidToken

KEY_ENV = "MOODLE_TOKEN_KEY"


class TokenKeyMissing(Exception):
    """MOODLE_TOKEN_KEY が設定されていない、または鍵の形ではない。"""


class TokenUnreadable(Exception):
    """保存してあるトークンを今の鍵で読めない（鍵を替えた、なくしたなど）。"""


def get_fernet():
    key = os.environ.get(KEY_ENV, "").strip()
    if not key:
        raise TokenKeyMissing(f"環境変数 {KEY_ENV} が設定されていません。")
    try:
        return Fernet(key.encode())
    except ValueError:
        raise TokenKeyMissing(f"環境変数 {KEY_ENV} が鍵の形（Fernet の鍵）ではありません。")


def key_configured():
    try:
        get_fernet()
    except TokenKeyMissing:
        return False
    return True


def encrypt(token):
    return get_fernet().encrypt(token.encode()).decode()


def decrypt(encrypted):
    try:
        return get_fernet().decrypt(encrypted.encode()).decode()
    except InvalidToken:
        raise TokenUnreadable("保存してあるトークンを読めません。トークンを入れ直してください。")
