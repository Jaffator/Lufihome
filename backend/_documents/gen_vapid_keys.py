"""Print a new VAPID key pair for Web Push (issue #18), ready for .env.

Run once from the repo root: python backend/_documents/gen_vapid_keys.py
A new pair invalidates every device that allowed notifications: each must
allow them again (Edit account -> "Povolit notifikace na tomto zařízení").
"""
import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


key = ec.generate_private_key(ec.SECP256R1())
private = key.private_numbers().private_value.to_bytes(32, 'big')
public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
print(f'VAPID_PRIVATE_KEY={b64url(private)}')
print(f'VAPID_PUBLIC_KEY={b64url(public)}')
