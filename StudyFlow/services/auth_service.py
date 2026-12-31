"""JWT token issuance and verification helpers."""
import datetime as dt
import jwt
from flask import request


def token(user, secret):
    return jwt.encode(
        {'sub': str(user['id']), 'exp': dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=8)},
        secret,
        algorithm='HS256',
    )


def authenticate(secret, db):
    try:
        t = request.headers.get('Authorization', '').removeprefix('Bearer ')
        uid = int(jwt.decode(t, secret, algorithms=['HS256'])['sub'])
        return db.execute('select * from users where id=?', (uid,)).fetchone()
    except (jwt.PyJWTError, ValueError, KeyError):
        return None
