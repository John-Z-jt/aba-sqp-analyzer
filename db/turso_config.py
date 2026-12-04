"""Turso 配置读取：Streamlit Secrets / 环境变量，按 user_id 隔离。

与原广告诊断助手共用同一套 Secrets 结构（turso.databases / turso.tokens / turso.auth_token），
因此可以直接复用原项目已配置的 Turso 凭据，无需重新申请数据库。
"""
from __future__ import annotations

import os


def _to_plain_dict(value):
    if isinstance(value, dict):
        return {str(k): _to_plain_dict(v) for k, v in value.items()}
    if hasattr(value, "keys"):
        return {str(k): _to_plain_dict(value[k]) for k in value.keys()}
    return value


def _secrets_turso() -> dict | None:
    try:
        import streamlit as st

        turso = st.secrets.get("turso")
        if turso:
            return _to_plain_dict(turso)
    except Exception:
        pass
    return None


def turso_configured() -> bool:
    """是否已通过 Secrets / 环境变量启用 Turso。"""
    turso = _secrets_turso()
    if turso and turso.get("databases"):
        return True
    return bool(os.environ.get("TURSO_DATABASE_URL") and os.environ.get("TURSO_AUTH_TOKEN"))


def list_turso_users() -> list[str]:
    """返回 Secrets（或环境变量）里配置了数据库的用户 ID 列表。"""
    turso = _secrets_turso()
    if turso:
        databases = _to_plain_dict(turso.get("databases", {}))
        if databases:
            return [str(k) for k in databases.keys()]
    if os.environ.get("TURSO_DATABASE_URL"):
        return [os.environ.get("ABA_USER_ID", "default")]
    return []


def turso_http_base_url(url: str) -> str:
    """libsql://... → https://..."""
    url = str(url).strip().rstrip("/")
    if url.startswith("libsql://"):
        return "https://" + url[len("libsql://") :]
    if url.startswith("http://"):
        return "https://" + url[len("http://") :]
    if url.startswith("https://"):
        return url
    return "https://" + url


def get_turso_credentials(user_id: str | None = None) -> tuple[str, str] | None:
    """返回当前用户的 (database_url, auth_token)。未配置时返回 None。"""
    from auth.user_context import get_current_user_id

    if user_id is None:
        user_id = get_current_user_id()
    user_id = str(user_id).strip()

    turso = _secrets_turso()
    if turso:
        databases = _to_plain_dict(turso.get("databases", {}))
        tokens = _to_plain_dict(turso.get("tokens", {}))
        url = databases.get(user_id)
        token = tokens.get(user_id) or turso.get("auth_token")
        if url and token:
            return str(url).strip(), str(token).strip()

    url = os.environ.get("TURSO_DATABASE_URL")
    token = os.environ.get("TURSO_AUTH_TOKEN")
    if url and token:
        return url.strip(), token.strip()

    return None
