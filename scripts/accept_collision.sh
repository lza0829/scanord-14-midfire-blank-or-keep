#!/bin/sh
# 当拍重合口径的对外验收一键复现（双翻转 + 冷启动 + 全合取）。
#
# 三轮持久化冷跑：kill（基数必须 127）-> keep（基数必须 128）-> kill（翻回），
# 每轮都全新执行 scripts/run_conj.sh（内含仿真/中途/肩宽/综合净室/双册/并跑/
# 当拍对拍/通关总评），并用 harness.collision verify-suite 核对通关总页报告、
# conj 标记、综合 SYNTH_PASS 与邻路隔离。随后再走环境变量通道验证优先级与互换。
# 用法：sh scripts/accept_collision.sh
set -eu
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/data/runs"
mkdir -p "$OUT"
cd "$ROOT"

# 本机容器若无系统 iverilog/yosys，复用用户态解压的工具链（/tmp 下的 Debian 包）；
# 在 Dockerfile.api 构建的正式镜像里工具在系统 PATH 上，此段自动 no-op。
if ! command -v iverilog >/dev/null 2>&1 && [ -x /tmp/iv/usr/bin/iverilog ]; then
    export PATH="/tmp/iv/usr/bin:/tmp/ys/usr/bin:$PATH"
    export LD_LIBRARY_PATH="/tmp/tcl/usr/lib/x86_64-linux-gnu:/tmp/ys/usr/lib/x86_64-linux-gnu:/tmp/iv/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi

for tool in python3 iverilog vvp yosys; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "ACCEPT_FAIL missing_tool=$tool（请在含 iverilog/yosys 的环境运行，或按 Dockerfile.api 构建）"
        exit 2
    fi
done

# 只保留“持久化文件”通道，验证冷启动沿用同一口径。
unset SCANORD_COLLISION_POLICY COLLISION_POLICY MIDRST_COLLISION_POLICY SCANORD_MID_COLLISION 2>/dev/null || true

run_round() {
    policy="$1"
    echo "===== ACCEPT ROUND persisted_cold policy=$policy ====="
    python3 -m harness.collision set "$policy"
    if ! sh scripts/run_conj.sh > "$OUT/accept_conj_${policy}.log" 2>&1; then
        tail -80 "$OUT/accept_conj_${policy}.log" || true
        echo "ACCEPT_FAIL conj_round=$policy"
        exit 1
    fi
    python3 -m harness.collision verify-suite --policy "$policy"
    python3 - <<PY
from harness import suite, collision
p = "$policy"
w = suite.window_view()
c = suite.coords_view()
v = collision.collision_view()
card = collision.ledger(p)
assert w["ok"], ("window_view not ok", w.get("summary"), w.get("lines"))
assert c["ok"], ("coords_view not ok", c.get("summary"), c.get("lines"))
assert v["ok"], ("collision_view not ok", v.get("summary"))
assert w["collision"]["card"]["cardinality"] == card["cardinality"] == v["card"]["cardinality"]
assert c["collision"]["card"]["cardinality"] == card["cardinality"]
assert card["blank_cardinality"] == 128
assert card["pulse_count"] == 1
print("ACCEPT_VIEWS_PASS policy=%s inwin=%d blank=%d included=%d" % (
    p, card["cardinality"], card["blank_cardinality"], card["beat_included"]))
PY
}

run_round kill
run_round keep
run_round kill

echo "===== ACCEPT ENV CHANNEL keep（环境变量优先，不经 setter） ====="
# 走 Python 对拍入口：它解析环境口径 -> 调 run_collision.sh 跑 RTL -> 重写 meta 并对拍。
SCANORD_COLLISION_POLICY=keep python3 -m harness.collision run > "$OUT/accept_env_keep.log" 2>&1
SCANORD_COLLISION_POLICY=keep python3 -m harness.collision verify --policy keep

echo "===== ACCEPT ENV CHANNEL kill ====="
SCANORD_COLLISION_POLICY=kill python3 -m harness.collision run > "$OUT/accept_env_kill.log" 2>&1
SCANORD_COLLISION_POLICY=kill python3 -m harness.collision verify --policy kill

# 收尾：工作区持久化口径回到验收首列 kill，保证任何无参冷启动仍得“掐灭=127”。
python3 -m harness.collision set kill >/dev/null
echo "ACCEPT_COLLISION_ALL_PASS kill_inwin=127 keep_inwin=128 blank=128 pulses=1 neighbor_isolated=1 synth_pass=1"
