#!/bin/sh
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/data/runs"
mkdir -p "$OUT"
cd "$ROOT"

# 本机容器无系统工具时的用户态工具链引导（正式 Docker 镜像内为 no-op）。
if ! command -v iverilog >/dev/null 2>&1 && [ -x /tmp/iv/usr/bin/iverilog ]; then
    export PATH="/tmp/iv/usr/bin:/tmp/ys/usr/bin:$PATH"
    export LD_LIBRARY_PATH="/tmp/tcl/usr/lib/x86_64-linux-gnu:/tmp/ys/usr/lib/x86_64-linux-gnu:/tmp/iv/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi

# 可选第一参数直接指定当拍口径：kill（当拍掐灭，基数127）| keep（当拍仍有效，基数128）。
# 不传时由 harness.collision 按 环境变量 > 持久化状态 > policies/mode.txt > 默认 解析，
# 因此冷启动重跑会沿用上次 flip/set 持久化的同一口径。
if [ -n "${1:-}" ]; then
    export SCANORD_COLLISION_POLICY="$1"
fi

sh scripts/run_sim.sh
sh scripts/run_mid.sh
sh scripts/run_porch.sh
sh scripts/run_synth.sh
sh scripts/run_dual.sh
sh scripts/run_batch.sh
sh scripts/run_collision.sh
python3 -c "from harness import suite; raise SystemExit(0 if suite.run_suite()['ok'] else 1)"

grep -q "SIM_SUITE_PASS" "$OUT/sim.log"
grep -q "XY_PASS" "$OUT/xy.log"
grep -q "MID_PASS" "$OUT/mid.log"
grep -q "PORCH_PASS" "$OUT/porch.log"
grep -q "SYNTH_PASS" "$OUT/synth.log"
grep -q "DUAL_PASS" "$OUT/dual.log"
grep -q "BATCH_PASS" "$OUT/batch.log"
grep -q "COLLISION_PASS" "$OUT/collision.log"
grep -q "COLLISION_SUITE_PASS" "$OUT/collision.log"

echo "ALL_CONJ_PASS"
