"""
auth.py
Admin auth + Member auth (phone-only OR phone+PIN).
bcrypt direct.
"""

from __future__ import annotations
from datetime import datetime
import bcrypt
import db


def _to_bcrypt_secret(password: str) -> bytes:
    pw = password.encode("utf-8")
    return pw[:72] if len(pw) > 72 else pw


def hash_password(password: str) -> str:
    secret = _to_bcrypt_secret(password)
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(secret, salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    secret = _to_bcrypt_secret(password)
    return bcrypt.checkpw(secret, password_hash.encode("utf-8"))


# -------- Admin --------

def admin_login(username: str, password: str) -> bool:
    row = db.fetch_one("SELECT * FROM admin_users WHERE username=?", (username,))
    if not row:
        return False
    return verify_password(password, row["password_hash"])


def change_admin_password(username: str, new_password: str) -> None:
    new_hash = hash_password(new_password)
    db.execute("UPDATE admin_users SET password_hash=? WHERE username=?", (new_hash, username))
    db.clear_force_password_change()


# -------- Members --------

def ensure_member_user(member_id: int, phone: str) -> None:
    row = db.fetch_one("SELECT id FROM member_users WHERE member_id=?", (member_id,))
    if row:
        return
    now = datetime.utcnow().isoformat(timespec="seconds")
    db.execute(
        """
        INSERT INTO member_users(member_id, phone, auth_mode, pin_hash, is_active, created_at)
        VALUES(?, ?, 'phone_only', NULL, 1, ?)
        """,
        (member_id, phone, now),
    )


def set_member_access(member_id: int, phone: str, is_active: bool) -> None:
    ensure_member_user(member_id, phone)
    db.execute("UPDATE member_users SET is_active=?, phone=? WHERE member_id=?",
               (1 if is_active else 0, phone, member_id))


def set_member_auth_mode(member_id: int, auth_mode: str) -> None:
    db.execute("UPDATE member_users SET auth_mode=? WHERE member_id=?", (auth_mode, member_id))


def reset_member_pin(member_id: int, new_pin: str) -> None:
    pin_hash = hash_password(new_pin)
    db.execute("UPDATE member_users SET pin_hash=?, auth_mode='pin' WHERE member_id=?",
               (pin_hash, member_id))


def get_member_user_by_phone(phone: str):
    return db.fetch_one(
        """
        SELECT mu.*, m.full_name, m.status, m.end_date
        FROM member_users mu
        JOIN members m ON m.id = mu.member_id
        WHERE mu.phone=? AND mu.is_active=1
        """,
        (phone,),
    )


def member_login_by_phone_only(phone: str) -> int | None:
    row = get_member_user_by_phone(phone)
    if not row:
        return None
    if row["auth_mode"] != "phone_only":
        return None
    return int(row["member_id"])


def member_login_by_pin(phone: str, pin: str) -> int | None:
    row = get_member_user_by_phone(phone)
    if not row:
        return None
    if row["auth_mode"] != "pin":
        return None
    if not row["pin_hash"]:
        return None
    return int(row["member_id"]) if verify_password(pin, row["pin_hash"]) else None
