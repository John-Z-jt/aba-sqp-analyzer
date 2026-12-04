"""多用户标识：优先 st.session_state，其次环境变量，兜底 default。

独立工具，精简自广告诊断助手项目；接口保持一致，便于日后接登录。
"""
from __future__ import annotations

import os
from contextvars import ContextVar
from pathlib import Path

_user_id_ctx: ContextVar[str | None] = ContextVar("aba_user_id", default=None)
DEFAULT_USER = "default"


def set_current_user_id(user_id: str) -> None:
    uid = str(user_id).strip() or DEFAULT_USER
    _user_id_ctx.set(uid)
    try:
        import streamlit as st

        st.session_state["aba_user_id"] = uid
    except Exception:
        pass


def get_current_user_id() -> str:
    ctx = _user_id_ctx.get()
    if ctx:
        return ctx
    try:
        import streamlit as st

        uid = (
            st.session_state.get("aba_user_id")
            or st.session_state.get("user_id")
            or st.session_state.get("username")
        )
        if uid:
            return str(uid).strip()
    except Exception:
        pass
    uid = os.environ.get("ABA_USER_ID", DEFAULT_USER)

    # Turso 云端：默认用户若不在 Secrets 配置的账号里，自动选第一个已配置账号，
    # 避免首次打开时因 "default" 无凭据而崩溃。延迟导入避免循环依赖。
    if uid == DEFAULT_USER:
        try:
            from db.turso_config import list_turso_users

            users = list_turso_users()
            if users and DEFAULT_USER not in users:
                return users[0]
        except Exception:
            pass
    return uid


def get_user_data_dir(user_id: str | None = None) -> Path:
    """data/{user_id}/，自动创建。"""
    root = Path(__file__).resolve().parent.parent / "data"
    path = root / (user_id or get_current_user_id())
    path.mkdir(parents=True, exist_ok=True)
    return path
