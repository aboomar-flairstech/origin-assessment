"""Tests of the usage note: what the user sees, what is counted and what it costs. No internet needed."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import usage_note
from usage_note import cost_of, money, price_of, used_tokens

MODEL = {"input_cost_per_token": 4e-06, "output_cost_per_token": 2e-05, "cache_read_input_token_cost": 2e-07,
         "input_cost_per_token_above_272k_tokens": 8e-06, "provider_specific_entry": {"fast": 2}}
NOW = datetime.now(timezone.utc).isoformat()


def run(app: str = "", chat: str = "", model: str = "a", requests: int = 1, calls: int = 2) -> dict:
    return {"app": app, "chat": chat, "model": model, "requests": requests, "calls": calls, "first": False}


class Cost(unittest.TestCase):
    def test_long_prompts_options_and_missing_prices(self) -> None:
        self.assertAlmostEqual(cost_of(MODEL, {"input_tokens": 1000, "cache_read_input_tokens": 10_000}), 0.006)
        self.assertAlmostEqual(cost_of(MODEL, {"input_tokens": 300_000, "speed": "fast"}), 4.8)
        self.assertAlmostEqual(cost_of(MODEL, {"cache_creation_input_tokens": 1000}), 0.004)

    def test_every_way_to_write_a_model_but_never_a_similar_one(self) -> None:
        prices = {"gpt-5.4": MODEL, "claude-opus-5-5": MODEL, "xai/grok-4": MODEL}
        for name in ("GPT-5.4", "gpt 5.4", "openai/gpt-5.4", "gpt-5.4-20260101", "Claude Opus 5.5",
                     "claude-opus-5-5[1m]", "Grok 4"):
            self.assertEqual(price_of(name, prices), MODEL, name)
        self.assertIsNone(price_of("gpt-5.4-mini", prices))

    def test_the_words_say_how_sure_the_cost_is(self) -> None:
        known, unknown = ("gpt", {"input_tokens": 100_000}), ("b", {"input_tokens": 5})
        self.assertEqual(money([known], False, {"gpt": MODEL}), "about $0.40")
        self.assertEqual(money([known], True, {"gpt": MODEL}), "roughly $0.40")
        self.assertEqual(money([known, unknown], False, {"gpt": MODEL}), "at least $0.40")
        self.assertEqual(money([known], False, {}), "not available")

    def test_no_internet_means_no_prices(self) -> None:
        with mock.patch("subprocess.run", side_effect=OSError):
            self.assertEqual(usage_note.live_prices(), {})


class Records(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp())

    def write(self, name: str, lines: list[dict]) -> None:
        path = self.home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(map(json.dumps, lines)) + "\n{half", encoding="utf-8")

    def test_claude_code_with_a_helper_and_a_repeated_answer(self) -> None:
        def answer(number: int) -> dict:
            return {"timestamp": NOW, "message": {"id": str(number), "model": "a", "usage": {"input_tokens": number}}}
        self.write("projects/p/chat.jsonl", [answer(1), answer(1), {"type": "other"}])
        self.write("projects/p/chat/subagents/helper.jsonl", [answer(2)])
        with mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(self.home)):
            used, estimated = used_tokens([run("CLAUDE_CODE_SESSION_ID", "chat")], 0)
        self.assertEqual((sorted(tokens["input_tokens"] for _, tokens in used), estimated), ([1, 2], False))

    def test_codex_counts_the_cached_part_once(self) -> None:
        count = {"timestamp": NOW, "type": "event_msg", "payload": {"type": "token_count", "info": {
            "last_token_usage": {"input_tokens": 900, "cached_input_tokens": 600, "output_tokens": 50},
            "total_token_usage": {"total_tokens": 950}}}}
        turn = {"timestamp": NOW, "type": "turn_context", "payload": {"model": "gpt"}}
        self.write("sessions/2026/12/17/rollout-2026-chat.jsonl", [turn, count, count])
        with mock.patch.dict(os.environ, CODEX_HOME=str(self.home)):
            used, estimated = used_tokens([run("CODEX_THREAD_ID", "chat")], 0)
        tokens = {"input_tokens": 300, "cache_read_input_tokens": 600, "output_tokens": 50}
        self.assertEqual((used, estimated), ([("gpt", tokens)], False))

    def test_any_other_app_is_an_estimate(self) -> None:
        used, estimated = used_tokens([run(requests=1, calls=2)], 0)
        self.assertEqual((len(used), estimated), (3, True))
        self.assertEqual(len(used_tokens([run() | {"first": True}, run()], 0)[0]), 7)  # SKILL.md is read once


class WhatTheUserSees(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.mkdtemp()

    def show(self, *arguments: str) -> str:
        env = {key: value for key, value in os.environ.items() if key not in usage_note.RECORDS}
        done = subprocess.run(
            [sys.executable, "-I", "-B", usage_note.__file__, *arguments], capture_output=True, text=True,
            env=env | dict.fromkeys(("TEMP", "TMP", "TMPDIR"), self.temp) | {"https_proxy": "http://127.0.0.1:9"})
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout

    def wait(self, minutes: int) -> None:
        diary = next(Path(self.temp).glob("origin-usage-*.jsonl"))
        lines = [json.loads(line) for line in diary.read_text().splitlines()]
        diary.write_text("".join(json.dumps(line | {"time": line["time"] - minutes * 60}) + "\n" for line in lines))

    def test_once_every_15_minutes_with_everything_since_the_last_note(self) -> None:
        ask = ("--model", "gpt-5.4", "--requests", "1", "--calls", "3")
        self.assertEqual(self.show(*ask), "")
        self.wait(14)
        self.assertEqual(self.show(*ask), "")
        self.wait(2)
        shown = self.show(*ask)
        self.assertIn("this chat so far today: 3 requests | 9 Origin calls | about 18,000 tokens", shown)
        self.assertIn("Model: gpt-5.4 | AI cost: not available | Today: 3 requests, not available (estimated from", shown)
        self.assertEqual(self.show(*ask), "")
        self.wait(16)
        self.assertIn("last 16 minutes: 2 requests | 6 Origin calls", self.show(*ask))

    def test_a_broken_diary_stays_silent(self) -> None:
        Path(self.temp, f"origin-usage-{time.strftime('%Y-%m-%d')}.jsonl").write_text('{"app": 1}\n')
        self.assertEqual(self.show("--model", "a", "--requests", "1", "--calls", "1"), "")


if __name__ == "__main__":
    unittest.main()
