"""Safety guard for public/demo deployments.

The public repository defaults to DEMO_MODE=true. Local developers can set
DEMO_MODE=false in their private .env after configuring their own credentials.
"""

from __future__ import annotations

import os

_TRUE_VALUES = {"1", "true", "yes", "on", "y"}


def demo_mode_enabled() -> bool:
    return os.getenv("DEMO_MODE", "true").strip().lower() in _TRUE_VALUES


def ensure_paid_calls_allowed(action: str = "调用模型") -> None:
    if demo_mode_enabled():
        raise RuntimeError(
            "当前为公开演示模式（DEMO_MODE=true），已阻止可能产生费用的操作："
            f"{action}。如需在自己的本地环境运行，请复制 .env.example 为 .env，"
            "填写你自己的密钥，并将 DEMO_MODE=false。"
        )
