"""Turso 凭据清洗。

CI secret 里偶尔会混入换行、空格或包裹引号。直接放进 `Authorization` 请求头时，
`urllib` 会抛 `ValueError: Invalid header value`，而日志又会把值脱敏成 `***`，
很难定位。这里统一清洗，并在遇到不可修复的字符时给出可操作的提示。

清洗规则：
- 去掉首尾空白、包裹引号；
- 去掉内部空白与控制字符（Turso 令牌本身不含这些字符）；
- 校验剩余字符都在 JWT / base64url 允许的可见 ASCII 范围内。

错误信息只展示非法字符本身，不打印令牌内容。
"""

import os

_TOKEN_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyz"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "0123456789-._~+/="
)


def clean_token(value):
    """返回可直接放进请求头的令牌；无法清洗时抛 ValueError。"""
    if not value:
        return ""
    token = value.strip().strip('"').strip("'")
    token = "".join(
        ch for ch in token
        if not (ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F)
    )
    if not token:
        return ""
    invalid = sorted({ch for ch in token if ch not in _TOKEN_CHARS})
    if invalid:
        shown = ", ".join(repr(ch) for ch in invalid[:5])
        raise ValueError(
            f"TURSO_TOKEN 含非法字符：{shown}。"
            "请重新写入 secret，不要带引号、换行或全角字符。"
        )
    return token


def token_from_env(env=None):
    """按脚本惯例读取 TURSO_TOKEN：环境变量优先，其次 .env。

    清洗失败时直接以 SystemExit 退出，避免 CI 里出现难读的 traceback。
    """
    env = env or {}
    raw = os.environ.get("TURSO_TOKEN") or env.get("TURSO_TOKEN") or ""
    try:
        return clean_token(raw)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
