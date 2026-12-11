# -*- coding: utf-8 -*-
"""当拍重合口径（same-beat collision policy）的单一事实源。

业务裁定（本次对外验收唯一考核点）：清场脉冲碰巧落在有效窗口内部的某一拍时，
重合那一拍的有效标记如何裁定——

* ``kill``（当拍掐灭）：重合拍 ``de`` 必须置无效，坐标校尺不计入该拍，
  窗内碰撞样本的有效集合基数 = 名义有效拍数 - 1（128 -> 127）。
* ``keep``（当拍仍有效）：重合拍保持有效，坐标校尺计入该拍，
  基数 = 名义有效拍数（128）。

脉冲落在消隐区内的对照样本（h_wrap 行前肩拍）与口径无关，两种口径下基数恒为
名义值 128；清场脉冲次数在两种口径下都恒为 1，口径只改变“重合拍是否入集”。

口径解析优先级（任一处翻转，全链路同步）：

1. 环境变量 ``SCANORD_COLLISION_POLICY``（及若干别名）；
2. 冷启动持久化状态 ``data/runs/collision_policy.json``（``set/flip`` 写入）；
3. 纯文本状态 ``data/runs/collision_policy.txt``（兼容外部写入）；
4. 随仓策略基线 ``policies/collision_same_beat/mode.txt``；
5. 内置默认 ``kill``（当拍掐灭，验收首列口径）。

本模块只做无共享可变状态的读取与计算；``set_policy`` 是唯一的持久化写入口，
因此双线程邻路探测（:mod:`harness.dual_slot`）不会被本路串改。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from harness import timing_table

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"

# 测试/外部编排可通过环境变量重定向状态文件位置（默认落在 runs 元数据目录）。
STATE_JSON = Path(os.environ.get("SCANORD_COLLISION_STATE_JSON", RUNS / "collision_policy.json"))
STATE_TXT = Path(os.environ.get("SCANORD_COLLISION_STATE_TXT", RUNS / "collision_policy.txt"))
MODE_FILE = Path(
    os.environ.get(
        "SCANORD_COLLISION_MODE_FILE",
        ROOT / "policies" / "collision_same_beat" / "mode.txt",
    )
)

KILL = "kill"  # 当拍掐灭
KEEP = "keep"  # 当拍仍有效
POLICIES = (KILL, KEEP)

LABEL = {
    KILL: "当拍掐灭",
    KEEP: "当拍仍有效",
}
# 翻转后重合拍的入集结论（供页面/报告统一措辞）。
BEAT_VERDICT = {
    KILL: "重合拍置无效并剔除出有效集合",
    KEEP: "重合拍保持有效并计入有效集合",
}
INCLUDED = {KILL: 0, KEEP: 1}

ENV_NAMES = (
    "SCANORD_COLLISION_POLICY",
    "COLLISION_POLICY",
    "MIDRST_COLLISION_POLICY",
    "SCANORD_MID_COLLISION",
)

DEFAULT_POLICY = KILL

# 与 rtl/timing_params.vh、data/fixtures/compact_base/timing_book.txt 同源的紧凑时序。
TIMING = {
    "h_sync": 4,
    "h_back": 3,
    "h_active": 16,
    "h_front": 2,
    "h_total": 25,
    "v_sync": 2,
    "v_back": 2,
    "v_active": 8,
    "v_front": 1,
    "v_total": 13,
}
NOMINAL_CARDINALITY = TIMING["h_active"] * TIMING["v_active"]  # 16 * 8 = 128

INWIN_FIXTURE = "midrst_collision_inwin"
BLANK_FIXTURE = "midrst_collision_blank"

# 样本重合拍：零基窗内坐标 (pix_x=5, pix_y=3) -> 总线计数 h=7+5=12, v=4+3=7。
COLLISION_BEAT = {
    "pix_x": 5,
    "pix_y": 3,
    "h_count": TIMING["h_sync"] + TIMING["h_back"] + 5,
    "v_count": TIMING["v_sync"] + TIMING["v_back"] + 3,
}
# 消隐对照拍：行末 h_wrap（h_count=24，属 h_front 前肩），同一条有效场线 v=7。
BLANK_BEAT = {
    "h_count": TIMING["h_total"] - 1,
    "v_count": COLLISION_BEAT["v_count"],
    "where": "h_wrap/行前肩消隐",
}

# 各种外部写法 -> 规范口径。
_ALIASES: dict[str, str] = {}
for _tok in (
    "kill",
    "cut",
    "extinguish",
    "wipe",
    "drop",
    "exclude",
    "off",
    "0",
    "kill_same_beat",
    "same_beat_kill",
    "当拍掐灭",
    "掐灭",
    "当拍掐",
    "掐灭当拍",
    "重合掐灭",
):
    _ALIASES[_tok.lower()] = KILL
for _tok in (
    "keep",
    "retain",
    "hold",
    "valid",
    "include",
    "stay",
    "on",
    "1",
    "keep_same_beat",
    "same_beat_keep",
    "当拍仍有效",
    "仍有效",
    "当拍有效",
    "保持有效",
    "重合仍有效",
):
    _ALIASES[_tok.lower()] = KEEP


def normalize_policy(value: Any) -> str | None:
    """把任意常见口径写法归一到 ``kill``/``keep``；无法识别返回 None。"""
    if value is None:
        return None
    text = str(value).strip().lower()
    if not text:
        return None
    if text in POLICIES:
        return text
    if text in _ALIASES:
        return _ALIASES[text]
    # 容忍 "policy=kill"、"mode: 当拍掐灭"、句子里夹带关键词。
    for token, canon in _ALIASES.items():
        if token in text:
            return canon
    return None


def _read_text_file(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _policy_from_kv_text(text: str) -> str | None:
    """从 ``policy=kill`` / 首行裸 token / 中文说明里提取口径。"""
    if not text.strip():
        return None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            key, _, val = line.partition("=")
            if key.strip().lower() in ("policy", "mode", "collision", "collision_policy", "口径"):
                found = normalize_policy(val)
                if found:
                    return found
        found = normalize_policy(line)
        if found:
            return found
    return normalize_policy(text)


def read_persisted_policy() -> str | None:
    """读取冷启动持久化口径（JSON 优先，其次纯文本，最后随仓 mode.txt）。"""
    raw = _read_text_file(STATE_JSON)
    if raw:
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                found = normalize_policy(data.get("policy") or data.get("mode"))
                if found:
                    return found
        except json.JSONDecodeError:
            found = _policy_from_kv_text(raw)
            if found:
                return found
    found = _policy_from_kv_text(_read_text_file(STATE_TXT))
    if found:
        return found
    found = _policy_from_kv_text(_read_text_file(MODE_FILE))
    if found:
        return found
    return None


def resolve_policy() -> str:
    """当前运行口径：环境变量 > 持久化状态 > 随仓基线 > 默认。每次调用都重新读盘。"""
    for name in ENV_NAMES:
        val = os.environ.get(name)
        if val:
            found = normalize_policy(val)
            if found:
                return found
    persisted = read_persisted_policy()
    if persisted:
        return persisted
    return DEFAULT_POLICY


def policy_value() -> str:
    """供 shell/``python -m`` 使用的单行规范值。"""
    return resolve_policy()


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def set_policy(policy: Any, *, source: str = "cli") -> dict[str, Any]:
    """唯一持久化写入口：同时落 JSON 状态、纯文本状态与随仓 mode.txt（三处一致）。"""
    canon = normalize_policy(policy)
    if canon not in POLICIES:
        raise ValueError(f"unknown collision policy: {policy!r} (expected kill|keep)")
    RUNS.mkdir(parents=True, exist_ok=True)
    import datetime

    stamp = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    _atomic_write(
        STATE_JSON,
        json.dumps(
            {
                "policy": canon,
                "label": LABEL[canon],
                "source": source,
                "updated_at": stamp,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
    )
    _atomic_write(STATE_TXT, f"policy={canon}\n")
    # 随仓策略桩目录保留同一机器可读口径与人类可读分叉说明。
    MODE_FILE.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(
        MODE_FILE,
        "# 当拍重合口径（collision same-beat policy）\n"
        "# kill=当拍掐灭（重合拍不计入有效集合，基数=127）\n"
        "# keep=当拍仍有效（重合拍计入有效集合，基数=128）\n"
        f"policy={canon}\n",
    )
    return ledger(canon)


def flip_policy(*, source: str = "flip") -> dict[str, Any]:
    current = resolve_policy()
    nxt = KEEP if current == KILL else KILL
    return set_policy(nxt, source=source)


def _book_case(name: str) -> dict[str, Any]:
    """从夹具 timing_book 读取样本声明（缺失时回落到同源常量）。"""
    book = timing_table.read_book(name)
    out: dict[str, Any] = {}
    for key in (
        "collision",
        "collision_pix_x",
        "collision_pix_y",
        "collision_h_count",
        "collision_v_count",
        "clear_pulses",
        "nominal_cardinality",
        "kill_cardinality",
        "keep_cardinality",
    ):
        if key in book:
            out[key] = book[key]
    return out


def ledger(policy: Any = None) -> dict[str, Any]:
    """计算某口径下两份样本的有效集合基数（Python 坐标校尺侧的独立账本）。"""
    p = resolve_policy() if policy is None else normalize_policy(policy)
    if p not in POLICIES:
        p = DEFAULT_POLICY

    inwin_book = _book_case(INWIN_FIXTURE)
    blank_book = _book_case(BLANK_FIXTURE)

    nominal = int(inwin_book.get("nominal_cardinality") or NOMINAL_CARDINALITY)
    kill_n = int(inwin_book.get("kill_cardinality") or (nominal - 1))
    keep_n = int(inwin_book.get("keep_cardinality") or nominal)
    inwin_count = kill_n if p == KILL else keep_n
    blank_count = nominal  # 消隐对照两口径同值

    return {
        "policy": p,
        "label": LABEL[p],
        "verdict": BEAT_VERDICT[p],
        "beat_included": INCLUDED[p],
        "nominal_cardinality": nominal,
        "pulse_count": 1,
        "collision_beat": dict(COLLISION_BEAT),
        "blank_beat": dict(BLANK_BEAT),
        "inwin_fixture": INWIN_FIXTURE,
        "blank_fixture": BLANK_FIXTURE,
        "inwin": {
            "raw_active": nominal,
            "pulses": 1,
            "beat_included": INCLUDED[p],
            "cardinality": inwin_count,
            "delta_vs_nominal": inwin_count - nominal,
        },
        "blank": {
            "raw_active": nominal,
            "pulses": 1,
            "beat_included": 0,
            "cardinality": blank_count,
            "delta_vs_nominal": 0,
        },
        # 通关总页“有效集合基数”取窗内碰撞样本在当前口径下的基数。
        "cardinality": inwin_count,
        "blank_cardinality": blank_count,
        "book_inwin": inwin_book,
        "book_blank": blank_book,
    }


# ---------------------------------------------------------------------------
# RTL 对拍日志解析与运行
# ---------------------------------------------------------------------------

_CASE_RE = re.compile(r"COLLISION_CASE\s+(?P<rest>.*)")
_SUMMARY_RE = re.compile(r"COLLISION_SUMMARY\s+(?P<rest>.*)")


def _parse_kv(rest: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for tok in rest.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = v
    return out


def parse_collision_log(log: str) -> dict[str, Any]:
    """解析 tb_collision.v 的结构化输出。"""
    cases: dict[str, dict[str, str]] = {}
    summary: dict[str, str] = {}
    passed = "COLLISION_PASS" in log
    failed = "COLLISION_FAIL" in log
    for line in log.splitlines():
        m = _CASE_RE.search(line)
        if m:
            kv = _parse_kv(m.group("rest"))
            if kv.get("case"):
                cases[kv["case"]] = kv
            continue
        m = _SUMMARY_RE.search(line)
        if m:
            summary = _parse_kv(m.group("rest"))
    return {"cases": cases, "summary": summary, "passed": passed, "failed": failed}


def neighbor_isolation() -> int:
    """邻路隔离核对：双册 meta 的 isolated=1 且两个私有 probe 各引用各的拍数。

    返回 1=隔离成立，0=发现串改，-1=双册产物尚不存在（单独跑 collision 时允许）。
    """
    dual_meta = RUNS / "dual_meta.txt"
    if not dual_meta.exists():
        return -1
    text = _read_text_file(dual_meta)
    if "isolated=1" not in text:
        return 0
    alpha = re.search(r"alpha_active=(\d+)", text)
    beta = re.search(r"beta_active=(\d+)", text)
    a_probe = _read_text_file(RUNS / "slot_a" / "probe.txt")
    b_probe = _read_text_file(RUNS / "slot_b" / "probe.txt")
    if not alpha or not beta or not a_probe or not b_probe:
        return 0
    ap, bp = alpha.group(1), beta.group(1)
    ok = (
        f"active_pixels={ap}" in a_probe
        and f"active_pixels={bp}" in b_probe
        and f"active_pixels={bp}" not in a_probe
        and f"active_pixels={ap}" not in b_probe
    )
    return 1 if ok else 0


def run_collision() -> dict[str, Any]:
    """运行当拍口径 RTL 探针，并把 RTL 实测与 Python 校尺账本对拍后落盘 meta。"""
    RUNS.mkdir(parents=True, exist_ok=True)
    policy = resolve_policy()
    env = os.environ.copy()
    # 让子脚本/Verilog plusarg 与本模块解析到同一口径（环境变量为最高优先级通道）。
    env["SCANORD_COLLISION_POLICY"] = policy
    proc = subprocess.run(
        ["sh", str(ROOT / "scripts" / "run_collision.sh")],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=240,
        env=env,
    )
    log_path = RUNS / "collision.log"
    log = _read_text_file(log_path)
    if not log:
        log = ((proc.stdout or "") + "\n" + (proc.stderr or ""))
        log_path.write_text(log, encoding="utf-8")

    parsed = parse_collision_log(log)
    card = ledger(policy)
    ci = parsed["cases"].get("inwin", {})
    cb = parsed["cases"].get("blank", {})

    rtl_inwin = int(ci.get("delivered", -1)) if ci.get("delivered", "").lstrip("-").isdigit() else None
    rtl_blank = int(cb.get("delivered", -1)) if cb.get("delivered", "").lstrip("-").isdigit() else None
    rtl_pulses_in = int(ci.get("pulses", -1)) if ci.get("pulses", "").isdigit() else None
    rtl_pulses_blank = int(cb.get("pulses", -1)) if cb.get("pulses", "").isdigit() else None
    rtl_policy = normalize_policy(ci.get("policy")) or normalize_policy(parsed["summary"].get("policy"))

    agreement = (
        proc.returncode == 0
        and parsed["passed"]
        and not parsed["failed"]
        and rtl_policy == policy
        and rtl_inwin == card["inwin"]["cardinality"]
        and rtl_blank == card["blank_cardinality"]
        and rtl_pulses_in == card["pulse_count"]
        and rtl_pulses_blank == card["pulse_count"]
    )
    isolation = neighbor_isolation()
    ok = bool(agreement and isolation != 0)

    meta_lines = [
        f"policy={policy}",
        f"policy_label={LABEL[policy]}",
        f"verdict={card['verdict']}",
        f"collision_beat=pix({COLLISION_BEAT['pix_x']},{COLLISION_BEAT['pix_y']})"
        f"_h{COLLISION_BEAT['h_count']}_v{COLLISION_BEAT['v_count']}",
        f"pulse_count={card['pulse_count']}",
        f"inwin_fixture={INWIN_FIXTURE}",
        f"inwin_raw={card['nominal_cardinality']}",
        f"inwin_beat_included={card['beat_included']}",
        f"inwin_cardinality={card['inwin']['cardinality']}",
        f"blank_fixture={BLANK_FIXTURE}",
        f"blank_beat=h{BLANK_BEAT['h_count']}_v{BLANK_BEAT['v_count']}",
        f"blank_raw={card['nominal_cardinality']}",
        f"blank_cardinality={card['blank_cardinality']}",
        f"rtl_policy={rtl_policy or 'unknown'}",
        f"rtl_inwin_count={rtl_inwin if rtl_inwin is not None else 'NA'}",
        f"rtl_blank_count={rtl_blank if rtl_blank is not None else 'NA'}",
        f"rtl_pulses_in={rtl_pulses_in if rtl_pulses_in is not None else 'NA'}",
        f"rtl_pulses_blank={rtl_pulses_blank if rtl_pulses_blank is not None else 'NA'}",
        f"agreement={1 if agreement else 0}",
        f"neighbor_isolated={isolation}",
        f"collision_ok={1 if ok else 0}",
    ]
    (RUNS / "collision_meta.txt").write_text("\n".join(meta_lines) + "\n", encoding="utf-8")
    card.update(
        {
            "rtl": {
                "passed": parsed["passed"],
                "failed": parsed["failed"],
                "inwin_count": rtl_inwin,
                "blank_count": rtl_blank,
                "pulses_inwin": rtl_pulses_in,
                "pulses_blank": rtl_pulses_blank,
                "policy": rtl_policy,
            },
            "agreement": bool(agreement),
            "neighbor_isolation": isolation,
            "ok": ok,
        }
    )
    return card


def _meta_kv() -> dict[str, str]:
    out: dict[str, str] = {}
    for line in _read_text_file(RUNS / "collision_meta.txt").splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def collision_view() -> dict[str, Any]:
    """供 /api/window、/api/coords、/api/suite 与页面共用的观测视图。

    裁定口径永远以 ``resolve_policy()`` 的当前解析结果为准（环境变量 > 持久化
    JSON/TXT > 随仓 mode.txt > 默认）。因此 ``set/flip`` 之后、重跑 RTL 之前，
    页面上的计入/剔除结论与基数也必须立即同步互换，不能被上一次运行留下的
    meta 旧口径钉住。

    最近一次 RTL 对拍 meta 只作为“硬件实测证据”附加：仅当 meta 记录的 policy
    与当前口径一致时才采信 agreement/collision_ok；口径刚翻转而尚未重跑时，
    视图明确标注证据陈旧、顶层 ``ok=False``（提示需要 run），但 lines/table/
    card 全部按当前口径的独立账本给出——这正是“两处独立判定随同一口径同步”。
    """
    current = resolve_policy()
    card = ledger(current)
    meta = _meta_kv()
    meta_policy = normalize_policy(meta.get("policy")) if meta else None
    meta_fresh = bool(meta) and meta_policy == current

    rtl_evidence = {
        "inwin_count": _maybe_int(meta.get("rtl_inwin_count")) if meta else None,
        "blank_count": _maybe_int(meta.get("rtl_blank_count")) if meta else None,
        "pulses_inwin": _maybe_int(meta.get("rtl_pulses_in")) if meta else None,
        "pulses_blank": _maybe_int(meta.get("rtl_pulses_blank")) if meta else None,
        "policy": meta.get("rtl_policy", "unknown") if meta else "none",
        "meta_policy": meta_policy,
        "fresh": meta_fresh,
    }
    card["rtl"] = rtl_evidence
    card["meta_policy"] = meta_policy
    card["meta_fresh"] = meta_fresh
    card["neighbor_isolation"] = int(meta.get("neighbor_isolated", -1)) if meta else -1

    if meta_fresh:
        card["agreement"] = meta.get("agreement") == "1"
        card["ok"] = meta.get("collision_ok") == "1" and card["agreement"]
        evidence_line = (
            f"对拍状态：RTL 实测窗内={rtl_evidence['inwin_count']}、"
            f"消隐={rtl_evidence['blank_count']}，"
            f"校尺账本={card['cardinality']}/{card['blank_cardinality']}，"
            f"一致={'是' if card['agreement'] else '否'}。"
        )
    elif meta:
        # 旧 meta 属于另一侧口径：它的 RTL 数字仍是真的，但不能冒充当前裁定。
        card["agreement"] = False
        card["ok"] = False
        evidence_line = (
            f"对拍状态：最近一次 RTL 产物属于旧口径 policy={meta_policy or '?'}，"
            f"当前口径={current} 尚未重跑；旧实测窗内={rtl_evidence['inwin_count']}、"
            f"消隐={rtl_evidence['blank_count']} 仅作历史证据。"
            f"当前账本裁定基数={card['cardinality']}/{card['blank_cardinality']}，"
            f"请执行 python3 -m harness.collision run 或页面“跑当拍对拍”刷新硬件对拍。"
        )
    else:
        card["agreement"] = False
        card["ok"] = False
        evidence_line = (
            "对拍状态：尚无 RTL 对拍产物；当前为纯坐标校尺账本口径，"
            "请执行 python3 -m harness.collision run。"
        )

    p = card["policy"]
    b = COLLISION_BEAT
    lines = [
        f"当前当拍口径：{LABEL[p]}（policy={p}）；{card['verdict']}。",
        f"窗内重合样本 {INWIN_FIXTURE}：清场脉冲 {card['pulse_count']} 次，"
        f"名义窗内拍 {card['nominal_cardinality']}，重合拍 pix({b['pix_x']},{b['pix_y']}) "
        f"{'计入' if card['beat_included'] else '剔除'}，有效集合基数={card['cardinality']}。",
        f"消隐对照样本 {BLANK_FIXTURE}：脉冲落在 {BLANK_BEAT['where']}（h={BLANK_BEAT['h_count']}），"
        f"两口径有效集合同值，基数={card['blank_cardinality']}。",
        evidence_line,
        "翻转口径：python3 -m harness.collision flip（冷进程重读持久化，基数同步互换）。",
        f"collision_card policy={p} inwin={card['cardinality']} blank={card['blank_cardinality']} "
        f"pulses={card['pulse_count']} included={card['beat_included']} agreement={int(bool(card.get('agreement')))}",
    ]
    rows = [
        ["窗内重合样本", str(card["pulse_count"]), str(card["nominal_cardinality"]),
         LABEL[p] + ("·计入" if card["beat_included"] else "·剔除"), str(card["cardinality"])],
        ["消隐对照样本", str(card["pulse_count"]), str(card["nominal_cardinality"]), "脉冲在窗外·不裁定",
         str(card["blank_cardinality"])],
        ["重合拍坐标", "—", "—", f"pix({b['pix_x']},{b['pix_y']}) h{b['h_count']}/v{b['v_count']}", "—"],
        ["邻路隔离", "—", "—",
         {1: "dual 私有册未串改", 0: "发现串改", -1: "双册产物未生成"}[card.get("neighbor_isolation", -1)],
         "—"],
    ]
    return {
        "title": "当拍重合口径",
        "summary": (
            f"{LABEL[p]}：重合拍{'计入' if card['beat_included'] else '剔除'}，"
            f"窗内基数 {card['cardinality']}；消隐对照 {card['blank_cardinality']}（两口径同值）"
        ),
        "lines": lines,
        "table": {
            "headers": ["样本", "脉冲次数", "名义窗拍", "重合拍裁定", "有效集合基数"],
            "rows": rows,
        },
        "ok": bool(card["ok"]),
        "card": card,
    }


def _maybe_int(v: Any) -> int | str:
    try:
        return int(v)
    except (TypeError, ValueError):
        return "NA"


def verify(policy: str | None = None) -> list[str]:
    """对照当前 meta/日志/账本做断言，返回错误列表（空列表=通过）。"""
    p = normalize_policy(policy) or resolve_policy()
    card = ledger(p)
    errors: list[str] = []
    meta = _meta_kv()
    if not meta:
        errors.append("缺少 data/runs/collision_meta.txt，请先运行 scripts/run_collision.sh")
        return errors
    if meta.get("policy") != p:
        errors.append(f"meta policy={meta.get('policy')} 与目标口径 {p} 不一致")
    expect_in = str(card["cardinality"])
    if meta.get("inwin_cardinality") != expect_in:
        errors.append(f"窗内基数 meta={meta.get('inwin_cardinality')} expect={expect_in}")
    if meta.get("blank_cardinality") != str(card["blank_cardinality"]):
        errors.append("消隐对照基数两口径必须同值 128")
    if meta.get("pulse_count") != "1":
        errors.append("脉冲次数统计必须恒为 1")
    if meta.get("agreement") != "1":
        errors.append("RTL 与坐标校尺账本未一致")
    if meta.get("collision_ok") != "1":
        errors.append("collision_ok 非 1")
    log = _read_text_file(RUNS / "collision.log")
    parsed = parse_collision_log(log)
    if not parsed["passed"]:
        errors.append("collision.log 缺少 COLLISION_PASS")
    ci = parsed["cases"].get("inwin", {})
    cb = parsed["cases"].get("blank", {})
    if ci.get("delivered") != expect_in:
        errors.append(f"RTL 窗内 delivered={ci.get('delivered')} expect={expect_in}")
    if cb.get("delivered") != "128":
        errors.append(f"RTL 消隐 delivered={cb.get('delivered')} expect=128")
    if ci.get("pulses") != "1" or cb.get("pulses") != "1":
        errors.append("RTL 脉冲计数不是各 1 次")
    return errors


def verify_suite(policy: str | None = None) -> list[str]:
    """冷启动完整合取后，核对通关总页报告/conj 标记/邻路隔离仍遵循同一口径。"""
    p = normalize_policy(policy) or resolve_policy()
    card = ledger(p)
    errors: list[str] = verify(p)
    conj = _read_text_file(RUNS / "conj.txt")
    if "CONJ_PASS" not in conj:
        errors.append("conj.txt 不是 CONJ_PASS（综合净室或合取门禁未过）")
    report = _read_text_file(RUNS / "suite_report.txt")
    if card["cardinality"] not in {int(x) for x in re.findall(r"(?<!\d)(\d{2,3})(?!\d)", report)}:
        errors.append(f"通关总页报告未出现当前口径基数 {card['cardinality']}")
    if LABEL[p] not in report:
        errors.append(f"通关总页报告未标注当前口径 {LABEL[p]}")
    iso = neighbor_isolation()
    if iso != 1:
        errors.append(f"邻路隔离核对失败 neighbor_isolated={iso}")
    synth = _read_text_file(RUNS / "synth.log")
    if "SYNTH_PASS" not in synth:
        errors.append("综合净室 synth.log 缺少 SYNTH_PASS")
    return errors


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="当拍重合口径：解析/翻转/对拍/验收")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("policy-value", help="打印当前规范口径（供 shell 使用）")
    sub.add_parser("status", help="打印当前口径与账本")

    p_set = sub.add_parser("set", help="持久化设置口径")
    p_set.add_argument("policy")

    sub.add_parser("flip", help="翻转到另一侧并持久化")

    sub.add_parser("run", help="运行 RTL 对拍并落盘 meta")

    p_ver = sub.add_parser("verify", help="核对最近一次对拍产物")
    p_ver.add_argument("--policy", default=None)

    p_vs = sub.add_parser("verify-suite", help="合取后核对通关总页")
    p_vs.add_argument("--policy", default=None)

    args = parser.parse_args(argv)

    if args.cmd in (None, "status"):
        view = collision_view()
        print(view["summary"])
        for line in view["lines"]:
            print(line)
        print(f"[ok={view['ok']}]")
        return 0 if view["ok"] else 1

    if args.cmd == "policy-value":
        print(policy_value())
        return 0

    if args.cmd == "set":
        try:
            card = set_policy(args.policy, source="cli")
        except ValueError as exc:
            print(f"COLLISION_POLICY_FAIL {exc}")
            return 2
        print(f"policy={card['policy']} label={card['label']} cardinality={card['cardinality']}")
        return 0

    if args.cmd == "flip":
        card = flip_policy(source="cli")
        print(f"flipped -> policy={card['policy']} label={card['label']} cardinality={card['cardinality']}")
        return 0

    if args.cmd == "run":
        card = run_collision()
        print(
            f"policy={card['policy']} inwin={card['inwin']['cardinality']} "
            f"blank={card['blank_cardinality']} agreement={int(card['agreement'])} ok={int(card['ok'])}"
        )
        return 0 if card["ok"] else 1

    if args.cmd == "verify":
        errs = verify(args.policy)
        for e in errs:
            print(f"COLLISION_VERIFY_FAIL {e}")
        if errs:
            return 1
        print(f"COLLISION_VERIFY_PASS policy={normalize_policy(args.policy) or resolve_policy()}")
        return 0

    if args.cmd == "verify-suite":
        errs = verify_suite(args.policy)
        for e in errs:
            print(f"COLLISION_SUITE_VERIFY_FAIL {e}")
        if errs:
            return 1
        print(f"COLLISION_SUITE_VERIFY_PASS policy={normalize_policy(args.policy) or resolve_policy()}")
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(_main())
