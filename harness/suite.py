# -*- coding: utf-8 -*-
"""合取闸与各观测页数据：波形 ∧ 中途 ∧ 肩宽 ∧ 综合 ∧ 双册 ∧ 并跑 ∧ 坐标。"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import List

from harness import batch_profiles, collision, dual_slot, synth_parse, timing_table, wave_parse

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"


def _run(script: str) -> tuple[bool, str]:
    path = ROOT / "scripts" / script
    RUNS.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["sh", str(path)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=240,
    )
    text = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    return proc.returncode == 0, text


def catalog_view() -> dict:
    rtl = sorted((ROOT / "rtl").glob("*.v"))
    hdr = sorted((ROOT / "rtl").glob("*.vh"))
    tb = sorted((ROOT / "tb").glob("*.v"))
    fix = timing_table.catalog_rows()
    return {
        "title": "时序总册",
        "summary": f"{len(rtl)} 个模块 · {len(tb)} 套激励 · {len(fix)} 份夹具",
        "lines": [f"{p.name}（器件）" for p in rtl]
        + [f"{p.name}（激励）" for p in tb]
        + [f"{r[0]}（夹具）" for r in fix[:8]],
        "table": {
            "headers": ["夹具", "说明", "行总", "场总", "有效拍"],
            "rows": fix,
        },
        "ok": len(rtl) >= 10 and len(tb) >= 5 and len(fix) >= 18,
    }


def run_simulation() -> dict:
    ok, log = _run("run_sim.sh")
    lines = [ln for ln in log.splitlines() if ln.strip()][-16:]
    return {
        "title": "行距刻度",
        "summary": "主激励与坐标激励均通过" if ok else "行距/坐标激励未通过",
        "lines": lines or ["（无输出）"],
        "table": {
            "headers": ["项", "结果"],
            "rows": [
                ["主激励", "通过" if "TB_PASS" in log else "失败"],
                ["坐标激励", "通过" if "XY_PASS" in log else "失败"],
                ["标记", wave_parse.sim_banner()],
            ],
        },
        "ok": ok,
    }


def vline_view() -> dict:
    rows = timing_table.truth_rows_vline()
    mid_ok = "MID_PASS" in (RUNS / "mid.log").read_text(encoding="utf-8", errors="replace") if (RUNS / "mid.log").exists() else False
    return {
        "title": "场距刻度",
        "summary": "场向参数与中途清场激励对照",
        "lines": [
            "场同步、场肩与有效纵窗决定帧高。",
            f"中途清场激励：{wave_parse.mid_banner()}",
        ],
        "table": {"headers": ["项", "拍数"], "rows": rows},
        "ok": bool(rows) and mid_ok,
    }


def sync_view() -> dict:
    return {
        "title": "同步脉宽",
        "summary": "行/场同步默认低有效，极性可作分叉埋面",
        "lines": [
            f"主激励标记：{wave_parse.sim_banner()}",
            "同步脉宽必须落在消隐区内，不得吞掉有效窗。",
        ],
        "table": {
            "headers": ["项", "口径"],
            "rows": [
                ["行同步", "低有效默认"],
                ["场同步", "低有效默认"],
                ["极性钩子", "已接到成形模块"],
            ],
        },
        "ok": "TB_PASS" in wave_parse.sim_banner() or wave_parse.sim_banner() == "SIM_SUITE_PASS",
    }


def run_porch() -> dict:
    ok, log = _run("run_porch.sh")
    lines = [ln for ln in log.splitlines() if ln.strip()][-12:]
    return {
        "title": "消隐肩宽",
        "summary": "肩宽册可装载并读回" if ok else "肩宽装载未通过",
        "lines": lines or ["（无输出）"],
        "table": {
            "headers": ["项", "结果"],
            "rows": [
                ["装载激励", "通过" if ok else "失败"],
                ["标记", wave_parse.porch_banner()],
            ],
        },
        "ok": ok,
    }


def window_view() -> dict:
    rows = timing_table.truth_rows_hline()
    xy = wave_parse.xy_banner()
    col = collision.collision_view()
    card = col.get("card", {})
    p = card.get("policy", collision.resolve_policy())
    rows = rows + [
        ["当拍口径", f"{card.get('label', collision.LABEL[p])}（{p}）"],
        ["重合拍裁定", card.get("verdict", "")],
        ["窗内重合样本基数", str(card.get("cardinality", "—"))],
        ["消隐对照基数", str(card.get("blank_cardinality", "—"))],
        ["脉冲次数", "1（两口径同值）"],
    ]
    lines = [
        f"坐标激励：{xy}",
        "窗外坐标必须归零，窗内横纵从零起算。",
        f"当拍口径（{p}）：{card.get('verdict', '')}；有效窗格对重合拍的计入判定与坐标校尺同一账本。",
        f"窗内重合样本有效集合基数={card.get('cardinality', '—')}，消隐对照基数={card.get('blank_cardinality', '—')}。",
    ]
    return {
        "title": "有效窗格",
        "summary": "有效窗由行肩与场肩夹出；当拍重合按当前口径裁定并入集/剔除",
        "lines": lines,
        "table": {"headers": ["行向项", "拍数/裁定"], "rows": rows},
        "ok": xy == "XY_PASS" and bool(col["ok"]),
        "collision": col,
    }


def coords_view() -> dict:
    rows = wave_parse.scenario_rows()
    col = collision.collision_view()
    card = col.get("card", {})
    p = card.get("policy", collision.resolve_policy())
    col_ok = bool(col["ok"])
    rows = rows + [
        [
            "05",
            f"当拍重合口径·{collision.LABEL.get(p, p)}",
            "过" if col_ok else "未过",
        ],
    ]
    ok = all(r[2] == "过" for r in rows)
    return {
        "title": "坐标校尺",
        "summary": "多套激励对拍，含当拍重合入集/剔除裁定" if ok else "仍有激励未过",
        "lines": [
            "校尺覆盖主激励、坐标、中途清场、肩宽装载、当拍重合对拍。",
            f"最近坐标标记：{wave_parse.xy_banner()}",
            f"当前口径 {collision.LABEL.get(p, p)}（{p}）：重合拍"
            f"{'计入' if card.get('beat_included') else '剔除'}，"
            f"校尺有效集合基数={card.get('cardinality', '—')}；"
            f"消隐对照={card.get('blank_cardinality', '—')}。",
            "校尺与有效窗格、通关总页共用 collision 账本，翻转口径后同步互换。",
        ],
        "table": {"headers": ["序号", "用例", "状态"], "rows": rows},
        "ok": ok,
        "collision": col,
    }


def run_mid() -> dict:
    ok, log = _run("run_mid.sh")
    lines = [ln for ln in log.splitlines() if ln.strip()][-10:]
    return {
        "title": "中途清场",
        "summary": "帧内清场脉冲可触发" if ok else "中途清场未通过",
        "lines": lines or ["（无输出）"],
        "table": {
            "headers": ["项", "结果"],
            "rows": [["清场激励", "通过" if ok else "失败"]],
        },
        "ok": ok,
    }


def run_synth() -> dict:
    ok, log = _run("run_synth.sh")
    status = synth_parse.synth_status()
    latch_hit = synth_parse.latch_hit(log) if log else status["latch_hit"]
    ok = ok and (not latch_hit) and ("SYNTH_PASS" in log)
    lines = [ln for ln in log.splitlines() if ln.strip()][-12:] or status["lines"]
    return {
        "title": "综合净室",
        "summary": "未发现锁存器痕迹" if ok else "综合净室未通过",
        "lines": lines or ["（无输出）"],
        "table": {
            "headers": ["项", "结果"],
            "rows": [
                ["综合脚本", "通过" if ok else "失败"],
                ["锁存器痕迹", "有" if latch_hit else "无"],
            ],
        },
        "ok": ok,
    }


def guide_view() -> dict:
    return {
        "title": "使用须知",
        "summary": "通关总页与行场、综合、邻签须同时可核对",
        "lines": [
            "本仓是扫描线时序发生器，不是同步队列，也不是温度格网。",
            "页面只展示摘要、条目和表格，不展示原始结构包。",
            "合取要求：波形、中途、肩宽、坐标、综合、双册、邻签禁串、并跑同时过。",
            "不要做成游戏渲染器或 Canvas 画布。",
        ],
        "table": {
            "headers": ["只做一半", "后果"],
            "rows": [
                ["只仿真", "可能漏掉锁存器"],
                ["只综合", "可能漏掉坐标对拍"],
                ["不看双册/邻签", "听甲听乙与禁串无法核"],
            ],
        },
        "ok": True,
    }


def run_neighbor() -> dict:
    ok, log = _run("run_neighbor.sh")
    hooks_ok, hooks_log = _run("run_hooks.sh")
    lines = [ln for ln in (log + "\n" + hooks_log).splitlines() if ln.strip()][-16:]
    return {
        "title": "邻签禁串",
        "summary": "双线程邻签与双核激励均过" if (ok and hooks_ok) else "邻签或双核激励未过",
        "lines": lines or ["（无输出）"],
        "table": {
            "headers": ["项", "结果"],
            "rows": [
                ["双线程邻签", "通过" if ok else "失败"],
                ["双核激励", "通过" if hooks_ok else "失败"],
            ],
        },
        "ok": ok and hooks_ok,
    }


def run_suite() -> dict:
    sim = run_simulation()
    mid = run_mid()
    porch = run_porch()
    syn = run_synth()
    dual = dual_slot.dual_view()
    neighbor = run_neighbor()
    batch = batch_profiles.batch_view()
    collision.run_collision()
    coords = coords_view()
    col = collision.collision_view()
    card = col.get("card", {})
    parts: List[str] = [
        f"行距/坐标：{'过' if sim['ok'] else '否'}",
        f"中途清场：{'过' if mid['ok'] else '否'}",
        f"消隐肩宽：{'过' if porch['ok'] else '否'}",
        f"综合净室：{'过' if syn['ok'] else '否'}",
        f"双册对读：{'过' if dual['ok'] else '否'}",
        f"邻签禁串：{'过' if neighbor['ok'] else '否'}",
        f"并跑时序：{'过' if batch['ok'] else '否'}",
        f"坐标校尺：{'过' if coords['ok'] else '否'}",
        f"当拍口径：{'过' if col['ok'] else '否'}",
    ]
    ok = all(
        [
            sim["ok"],
            mid["ok"],
            porch["ok"],
            syn["ok"],
            dual["ok"],
            neighbor["ok"],
            batch["ok"],
            coords["ok"],
            col["ok"],
        ]
    )
    iso_text = {1: "邻路私有册未串改", 0: "发现邻路串改", -1: "双册产物未生成"}.get(
        card.get("neighbor_isolation", -1), "未知"
    )
    report = "通关总页\n" + "\n".join(parts)
    report += (
        "\n当拍重合口径（本次对外验收）\n"
        f"口径裁定：{card.get('label', '')}（policy={card.get('policy', '')}）——{card.get('verdict', '')}\n"
        f"窗内碰撞样本 {card.get('inwin_fixture', '')}：清场脉冲 {card.get('pulse_count', 1)} 次；"
        f"重合拍 pix(5,3) {'计入有效集合' if card.get('beat_included') else '剔除出有效集合'}；"
        f"通关总页有效集合基数={card.get('cardinality', 'NA')}（名义 128）\n"
        f"消隐对照 {card.get('blank_fixture', '')}：脉冲落 h_wrap 前肩，"
        f"两种口径同值，有效集合基数={card.get('blank_cardinality', 'NA')}\n"
        f"RTL 对拍：窗内={card.get('rtl', {}).get('inwin_count', 'NA')} "
        f"消隐={card.get('rtl', {}).get('blank_count', 'NA')}；"
        f"RTL/校尺一致={int(bool(card.get('agreement')))}；{iso_text}\n"
    )
    report += "\n总评：通过" if ok else "\n总评：未通过"
    (RUNS / "conj.txt").write_text("CONJ_PASS\n" if ok else "CONJ_FAIL\n", encoding="utf-8")
    (RUNS / "suite_report.txt").write_text(report + "\n", encoding="utf-8")
    gate_rows = [[a.split("：", 1)[0], a.split("：", 1)[1]] for a in parts]
    gate_rows += [
        ["当拍口径", f"{card.get('label', '')}（{card.get('policy', '')}）"],
        ["窗内重合有效基数", str(card.get("cardinality", "—"))],
        ["消隐对照有效基数", str(card.get("blank_cardinality", "—"))],
        ["重合拍计入集合", "是" if card.get("beat_included") else "否"],
        ["清场脉冲次数", "1（口径翻转不变，统计同一套）"],
        ["有效窗格/校尺/总页一致", "是" if card.get("agreement") else "否"],
        ["邻路扫描隔离", iso_text],
    ]
    return {
        "title": "通关总页",
        "summary": "全部通过" if ok else "未全部通过",
        "lines": parts
        + [
            f"当拍基数：窗内 {card.get('cardinality', '—')} / 消隐 {card.get('blank_cardinality', '—')}"
            f"（{card.get('label', '')}，翻转口径后同步互换）"
        ],
        "report": report,
        "table": {
            "headers": ["门禁", "结果"],
            "rows": gate_rows,
        },
        "collision": col,
        "ok": ok,
    }
