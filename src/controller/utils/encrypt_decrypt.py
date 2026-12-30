
import os
import binascii
import base64
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

AES_KEY = bytes.fromhex(os.environ["QR_CODE_SECRET"])
cipher = AESGCM(AES_KEY)

def encrypt_student_id(student_id):
    nonce = os.urandom(12)

    encrypted = cipher.encrypt(
        nonce,
        str(student_id).encode(),
        None
    )

    token = base64.urlsafe_b64encode(
        nonce + encrypted
    ).decode().rstrip("=")

    return token


def decrypt_student_id(token):
    try:
        token += "=" * (-len(token) % 4)

        data = base64.b64decode(
            token,
            altchars=b'-_',
            validate=True
        )

        if len(data) < 28:
            raise ValueError("Invalid token")

        nonce = data[:12]
        encrypted = data[12:]

        decrypted_id = cipher.decrypt(
            nonce,
            encrypted,
            None
        ).decode()

        student_id = int(decrypted_id)

        if student_id <= 0:
            raise ValueError("Invalid student ID")

        return student_id

    except (ValueError, TypeError, binascii.Error, InvalidTag,
            UnicodeDecodeError, OverflowError):
        return None

