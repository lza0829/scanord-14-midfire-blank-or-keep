#!/bin/sh
# 当拍重合口径 RTL 对拍：解析当前口径（参数 > 环境变量 > 持久化文件 > 默认），
# 用同一 tb_collision 分别按 kill/keep 的 plusarg 跑窗内重合样本与消隐对照。
# 用法：sh scripts/run_collision.sh [kill|keep]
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

if [ -n "${1:-}" ]; then
    export SCANORD_COLLISION_POLICY="$1"
fi

POLICY="$(python3 -m harness.collision policy-value)"
case "$POLICY" in
    kill) KILL_MODE=1 ;;
    keep) KILL_MODE=0 ;;
    *)
        echo "COLLISION_FAIL unknown_policy=$POLICY"
        exit 1
        ;;
esac
echo "COLLISION_RUN policy=$POLICY kill_mode=$KILL_MODE"

RTL="rtl/h_beam.v rtl/v_beam.v rtl/active_window.v rtl/collision_gate.v rtl/sync_form.v rtl/mid_event.v rtl/frame_stamp.v rtl/porch_book.v rtl/front_class.v rtl/spill_guard.v rtl/origin_pick.v rtl/latch_audit.v rtl/scan_core.v"

iverilog -g2012 -I rtl -o "$OUT/tb_collision.vvp" $RTL tb/tb_collision.v
vvp "$OUT/tb_collision.vvp" \
    "+COLLISION_KILL=$KILL_MODE" \
    "+COLLISION_POLICY=$POLICY" \
    | tee "$OUT/collision.log"

grep -q "COLLISION_PASS" "$OUT/collision.log"
echo "COLLISION_SUITE_PASS policy=$POLICY" | tee -a "$OUT/collision.log"
