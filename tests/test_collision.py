# -*- coding: utf-8 -*-
"""当拍重合口径的纯逻辑单测（不依赖 iverilog/yosys，不写真实 runs 目录）。"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from harness import collision  # noqa: E402


class NormalizeTests(unittest.TestCase):
    def test_canonical(self):
        self.assertEqual(collision.normalize_policy("kill"), collision.KILL)
        self.assertEqual(collision.normalize_policy("KEEP"), collision.KEEP)

    def test_chinese_and_alias(self):
        self.assertEqual(collision.normalize_policy("当拍掐灭"), collision.KILL)
        self.assertEqual(collision.normalize_policy("当拍仍有效"), collision.KEEP)
        self.assertEqual(collision.normalize_policy("cut"), collision.KILL)
        self.assertEqual(collision.normalize_policy("retain"), collision.KEEP)
        self.assertEqual(collision.normalize_policy("policy=当拍掐灭"), collision.KILL)

    def test_invalid(self):
        self.assertIsNone(collision.normalize_policy(None))
        self.assertIsNone(collision.normalize_policy(""))
        self.assertIsNone(collision.normalize_policy("maybe"))


class LedgerTests(unittest.TestCase):
    def test_kill_cardinality_minus_one(self):
        card = collision.ledger("kill")
        self.assertEqual(card["policy"], "kill")
        self.assertEqual(card["cardinality"], 127)
        self.assertEqual(card["inwin"]["cardinality"], 127)
        self.assertEqual(card["inwin"]["beat_included"], 0)
        self.assertEqual(card["inwin"]["delta_vs_nominal"], -1)
        self.assertEqual(card["pulse_count"], 1)

    def test_keep_cardinality_includes_beat(self):
        card = collision.ledger("keep")
        self.assertEqual(card["cardinality"], 128)
        self.assertEqual(card["inwin"]["cardinality"], 128)
        self.assertEqual(card["inwin"]["beat_included"], 1)
        self.assertEqual(card["inwin"]["delta_vs_nominal"], 0)

    def test_blank_control_invariant(self):
        self.assertEqual(collision.ledger("kill")["blank_cardinality"], 128)
        self.assertEqual(collision.ledger("keep")["blank_cardinality"], 128)
        self.assertEqual(
            collision.ledger("kill")["blank"]["cardinality"],
            collision.ledger("keep")["blank"]["cardinality"],
        )

    def test_opposite_on_same_sample(self):
        self.assertNotEqual(
            collision.ledger("kill")["cardinality"],
            collision.ledger("keep")["cardinality"],
        )
        self.assertEqual(
            collision.ledger("keep")["cardinality"]
            - collision.ledger("kill")["cardinality"],
            1,
        )

    def test_collision_beat_matches_timing_header(self):
        b = collision.COLLISION_BEAT
        self.assertEqual((b["pix_x"], b["pix_y"]), (5, 3))
        self.assertEqual(b["h_count"], 4 + 3 + 5)
        self.assertEqual(b["v_count"], 2 + 2 + 3)
        self.assertEqual(collision.NOMINAL_CARDINALITY, 16 * 8)


class PersistencePrecedenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)
        self.json_path = self.t / "collision_policy.json"
        self.txt_path = self.t / "collision_policy.txt"
        self.mode_path = self.t / "mode.txt"
        self._patches = [
            mock.patch.object(collision, "STATE_JSON", self.json_path),
            mock.patch.object(collision, "STATE_TXT", self.txt_path),
            mock.patch.object(collision, "MODE_FILE", self.mode_path),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        self.tmp.cleanup()

    def test_default_when_no_state(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(collision.resolve_policy(), collision.DEFAULT_POLICY)

    def test_set_flip_roundtrip_is_cold_readable(self):
        card = collision.set_policy("keep", source="test")
        self.assertEqual(card["policy"], "keep")
        # 模拟冷启动：全新调用 resolve（模块常量已被重定向到临时目录）。
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(collision.resolve_policy(), "keep")
        data = json.loads(self.json_path.read_text(encoding="utf-8"))
        self.assertEqual(data["policy"], "keep")
        self.assertIn("policy=keep", self.txt_path.read_text(encoding="utf-8"))
        self.assertIn("policy=keep", self.mode_path.read_text(encoding="utf-8"))

        flipped = collision.flip_policy(source="test")
        self.assertEqual(flipped["policy"], "kill")
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(collision.resolve_policy(), "kill")

    def test_env_overrides_persisted(self):
        collision.set_policy("kill", source="test")
        with mock.patch.dict(os.environ, {"SCANORD_COLLISION_POLICY": "keep"}):
            self.assertEqual(collision.resolve_policy(), "keep")
        # 环境移除后仍回到持久化口径（冷启动沿用）。
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(collision.resolve_policy(), "kill")

    def test_plain_text_state_channel(self):
        self.txt_path.write_text("policy=keep\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(collision.resolve_policy(), "keep")

    def test_invalid_set_raises(self):
        with self.assertRaises(ValueError):
            collision.set_policy("nope")


class LogParseTests(unittest.TestCase):
    def test_parse_structured_log(self):
        log = (
            "COLLISION_CASE case=inwin policy=kill kill_mode=1 pulses=1 "
            "raw_active=128 delivered=127 ruler=127 expect=127\n"
            "COLLISION_CASE case=blank policy=kill kill_mode=1 pulses=1 "
            "raw_active=128 delivered=128 ruler=128 expect=128\n"
            "COLLISION_SUMMARY policy=kill inwin_count=127 blank_count=128 "
            "pulse_count=1 agreement=1\n"
            "COLLISION_PASS policy=kill inwin=127 blank=128 pulses=1\n"
        )
        parsed = collision.parse_collision_log(log)
        self.assertTrue(parsed["passed"])
        self.assertEqual(parsed["cases"]["inwin"]["delivered"], "127")
        self.assertEqual(parsed["cases"]["blank"]["delivered"], "128")
        self.assertEqual(parsed["summary"]["inwin_count"], "127")


class ViewSyncTests(unittest.TestCase):
    """翻转后只读视图必须立即跟随当前口径，而不是被旧 meta 钉住。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.runs = Path(self.tmp.name) / "runs"
        self.runs.mkdir()
        self._runs_patch = mock.patch.object(collision, "RUNS", self.runs)
        self._runs_patch.start()

    def tearDown(self):
        self._runs_patch.stop()
        self.tmp.cleanup()

    def _write_meta(self, policy: str, *, agreement: str = "1", ok: str = "1") -> None:
        (self.runs / "collision_meta.txt").write_text(
            f"policy={policy}\n"
            f"agreement={agreement}\n"
            f"collision_ok={ok}\n"
            "neighbor_isolated=1\n"
            f"rtl_policy={policy}\n"
            "rtl_inwin_count=" + ("127" if policy == "kill" else "128") + "\n"
            "rtl_blank_count=128\n"
            "rtl_pulses_in=1\n"
            "rtl_pulses_blank=1\n",
            encoding="utf-8",
        )

    def test_view_follows_resolved_policy_over_stale_meta(self):
        self._write_meta("kill")  # 上一次运行留下的是 kill 证据
        with mock.patch.object(collision, "resolve_policy", return_value="keep"):
            view = collision.collision_view()
        self.assertIn("policy=keep", view["lines"][0])
        self.assertRegex(
            view["lines"][-1],
            r"collision_card policy=keep inwin=128 blank=128 pulses=1 included=1",
        )
        self.assertEqual(view["card"]["policy"], "keep")
        self.assertEqual(view["card"]["cardinality"], 128)
        self.assertEqual(view["table"]["rows"][0][4], "128")
        # 旧硬件证据不得冒充新口径：顶层不过、证据标记陈旧。
        self.assertFalse(view["ok"])
        self.assertFalse(view["card"]["meta_fresh"])
        self.assertEqual(view["card"]["rtl"]["meta_policy"], "kill")
        self.assertIn("旧口径 policy=kill", view["lines"][3])

    def test_view_green_when_meta_matches_current(self):
        self._write_meta("keep")
        with mock.patch.object(collision, "resolve_policy", return_value="keep"):
            view = collision.collision_view()
        self.assertTrue(view["ok"])
        self.assertTrue(view["card"]["meta_fresh"])
        self.assertTrue(view["card"]["agreement"])
        self.assertEqual(view["card"]["rtl"]["inwin_count"], 128)

    def test_view_without_meta_uses_ledger(self):
        with mock.patch.object(collision, "resolve_policy", return_value="kill"):
            view = collision.collision_view()
        self.assertEqual(view["card"]["policy"], "kill")
        self.assertEqual(view["card"]["cardinality"], 127)
        self.assertFalse(view["ok"])
        self.assertFalse(view["card"]["meta_fresh"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
