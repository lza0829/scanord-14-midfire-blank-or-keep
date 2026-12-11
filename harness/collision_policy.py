# -*- coding: utf-8 -*-
"""兼容入口：当拍口径的策略解析/持久化 API 统一实现在 :mod:`harness.collision`。

外部验收或编排若按 ``harness.collision_policy`` 名称导入，可直接使用这里的别名；
单一事实源仍是 ``harness.collision``，不会出现两套口径状态。
"""

from harness.collision import (
    DEFAULT_POLICY,
    ENV_NAMES,
    KEEP,
    KILL,
    LABEL,
    POLICIES,
    flip_policy,
    ledger,
    normalize_policy,
    read_persisted_policy,
    resolve_policy,
    set_policy,
)

# 更直白的函数别名。
get_policy = resolve_policy
current_policy = resolve_policy
choose_policy = set_policy
toggle_policy = flip_policy

__all__ = [
    "KILL",
    "KEEP",
    "POLICIES",
    "LABEL",
    "ENV_NAMES",
    "DEFAULT_POLICY",
    "normalize_policy",
    "resolve_policy",
    "get_policy",
    "current_policy",
    "read_persisted_policy",
    "set_policy",
    "choose_policy",
    "flip_policy",
    "toggle_policy",
    "ledger",
]
