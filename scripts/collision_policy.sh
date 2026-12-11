#!/bin/sh
# 当拍重合口径切换/查询的薄包装，全部逻辑在 harness.collision。
# 用法：
#   sh scripts/collision_policy.sh status
#   sh scripts/collision_policy.sh set kill     # 当拍掐灭（基数 127）
#   sh scripts/collision_policy.sh set keep     # 当拍仍有效（基数 128）
#   sh scripts/collision_policy.sh flip        # 翻转并冷启动持久化
#   sh scripts/collision_policy.sh policy-value
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
exec python3 -m harness.collision "$@"
