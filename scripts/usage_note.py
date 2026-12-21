"""Tell the user what their Origin requests use: one short note, at most every 15 minutes, in any AI app.

Usage (the AI runs it after each answer that used Origin; SKILL.md, "Usage note"):
    python usage_note.py --model <model id> --requests <n> --calls <n>

Prints the note when one is due and nothing otherwise. Claude Code and Codex keep a record of the tokens they used,
so there the cost is exact; in every other app it is an estimate and says so. Prices come live from the public list
that Origin's own price sync reads, so every AI provider is covered. Nothing about the user's work is sent anywhere.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path

NOTE_EVERY_SECONDS = 15 * 60
PRICE_LIST = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
# What one Origin call, one request and reading SKILL.md once use, measured on real Origin chats (2026-12-17).
TOKENS_OF_ORIGIN_DATA = 2_000
PER_CALL = {"input_tokens": TOKENS_OF_ORIGIN_DATA, "cache_read_input_tokens": 250_000, "output_tokens": 1_000}
PER_REQUEST = {"input_tokens": 20_000, "cache_read_input_tokens": 250_000, "output_tokens": 1_500}
PER_FIRST_RUN = {"input_tokens": 140_000}
# The list writes most makers' own models with the maker in front, such as "xai/grok-4". A reseller's price can differ.
MAKERS = ("gemini", "xai", "mistral", "deepseek", "dashscope", "moonshot", "zai", "minimax", "cohere", "meta_llama")


def json_lines(path: Path) -> list[dict]:
    lines = []
    for raw in path.read_bytes().splitlines():
        try:
            lines.append(json.loads(raw))
        except ValueError:  # the last line can be half written
            continue
    return lines


def seconds(line: dict) -> float:
    return datetime.fromisoformat(line["timestamp"].replace("Z", "+00:00")).timestamp()


def claude_record(chat: str) -> dict:
    """Every answer of a Claude Code chat and its helpers: id -> (time, model, tokens)."""
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").absolute()
    # Windows refuses paths over 260 characters without this prefix, and these can be longer.
    home = Path(("\\\\?\\" if os.name == "nt" else "") + str(home))
    record = {}
    for own in home.glob(f"projects/*/{chat}.jsonl"):
        for path in [own, *own.with_suffix("").rglob("subagents/**/*.jsonl")]:
            for line in json_lines(path):
                message = line.get("message") or {}
                if message.get("usage") and message.get("model") != "<synthetic>":
                    record[message["id"]] = (seconds(line), message["model"], message["usage"])
    return record


def codex_record(chat: str) -> dict:
    """The same for a Codex chat, whose input count includes the part read from the cache."""
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    record, model = {}, ""
    for path in home.glob(f"sessions/*/*/*/rollout-*{chat}.jsonl"):
        for line in json_lines(path):
            payload = line.get("payload") or {}
            if line.get("type") == "turn_context":
                model = payload["model"]
            elif payload.get("type") == "token_count" and payload.get("info"):
                used, total = (payload["info"][key] for key in ("last_token_usage", "total_token_usage"))
                cached = used.get("cached_input_tokens", 0)
                # Codex can write the same count twice; the running total tells the two apart.
                record[chat, total["total_tokens"]] = (seconds(line), model, {
                    "input_tokens": used["input_tokens"] - cached, "cache_read_input_tokens": cached,
                    "output_tokens": used["output_tokens"]})
    return record


# The variable that holds the chat's id in the app's own terminal -> how to read that app's record.
RECORDS = {"CLAUDE_CODE_SESSION_ID": claude_record, "CODEX_THREAD_ID": codex_record}


def live_prices() -> dict[str, dict]:
    """Today's price list, or {} without internet. The system's curl has working certificates on every Mac too."""
    command = ["curl", "-fsS", "-m", "15", "-H", "Accept-Encoding: gzip", PRICE_LIST]
    try:
        return json.loads(gzip.decompress(subprocess.run(command, capture_output=True).stdout))
    except (OSError, EOFError, ValueError):
        return {}


def price_of(model: str, prices: dict[str, dict]) -> dict | None:
    """The price of exactly this model, also when it is written as "GPT-5.4" or "Claude Opus 5.5".

    A similar model's price would be worse than none, so there is no nearest match.
    """
    name = re.sub(r"\[.*\]$", "", model).strip().lower().replace(" ", "-")
    short = re.sub(r"-\d{8}$", "", name.split("/")[-1])
    names = (name, name.split("/")[-1], short, short.replace(".", "-"), *(f"{maker}/{short}" for maker in MAKERS))
    return next((prices[item] for item in names if "input_cost_per_token" in prices.get(item, {})), None)


def cost_of(price: dict, usage: dict) -> float:
    """The list price of these tokens. A kind of token without its own price costs the input price, as in Origin."""
    read, written = usage.get("cache_read_input_tokens") or 0, usage.get("cache_creation_input_tokens") or 0
    hour = (usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
    prompt = (usage.get("input_tokens") or 0) + read + written
    limits = {int(size) for key in price for size in re.findall(r"^input_cost.*_above_(\d+)k_tokens$", key)}
    passed = [limit for limit in limits if prompt > limit * 1000]
    tier = f"_above_{max(passed)}k_tokens" if passed else ""

    def cost(tokens: int, kind: str) -> float:
        keys = (kind + tier, kind, "input_cost_per_token" + tier, "input_cost_per_token")
        return tokens * next(price[key] for key in keys if key in price)

    extra = price.get("provider_specific_entry") or {}  # for example fast mode, or work kept in one region
    return extra.get(usage.get("speed"), 1) * extra.get(usage.get("inference_geo"), 1) * (
        cost(prompt - read - written, "input_cost_per_token") + cost(read, "cache_read_input_token_cost")
        + cost(written - hour, "cache_creation_input_token_cost")
        + cost(hour, "cache_creation_input_token_cost_above_1hr")
        + cost(usage.get("output_tokens") or 0, "output_cost_per_token"))


def used_tokens(runs: list[dict], since: float) -> tuple[list[tuple[str, dict]], bool]:
    """(model, tokens) for everything these runs cover after a moment, and whether any of it is an estimate."""
    used, estimated = {}, []
    for app, chat in {(run["app"], run["chat"]) for run in runs}:
        record = RECORDS[app](chat) if app else {}
        used |= {key: answer for key, answer in record.items() if answer[0] > since}
        for run in runs if not record else ():
            if (run["app"], run["chat"]) == (app, chat):
                parts = (PER_CALL, run["calls"]), (PER_REQUEST, run["requests"]), (PER_FIRST_RUN, run["first"])
                estimated += [(run["model"], tokens) for tokens, times in parts for _ in range(times)]
    return [(model, tokens) for _, model, tokens in used.values()] + estimated, bool(estimated)


def money(used: list[tuple[str, dict]], estimated: bool, prices: dict[str, dict]) -> str:
    """The cost in words: 'at least' when a part of it has no known price, and never an invented price."""
    costs = [cost_of(price, tokens) for model, tokens in used if (price := price_of(model, prices))]
    if not costs:
        return "not available"
    words = "at least" if len(costs) < len(used) else "roughly" if estimated else "about"
    return f"{words} ${sum(costs):,.2f}"


def plural(number: int, word: str) -> str:
    return f"{number:,} {word}" + ("" if number == 1 else "s")


def note(window: list[dict], today: list[dict], since: float, midnight: float) -> str:
    prices = live_prices()
    now_used, now_estimated = used_tokens(window, since)
    today_used, today_estimated = used_tokens(today, midnight)
    # The first note covers the chat from its start, which can be long before this script first ran.
    period = f"last {(time.time() - since) / 60:.0f} minutes" if since > midnight else "this chat so far today"
    basis = "estimated from list prices" if now_estimated or today_estimated else "list prices"
    calls = sum(run["calls"] for run in window)
    models = dict.fromkeys(model for model, _ in now_used) or {window[-1]["model"]: None}
    return (  # plain characters only: some terminals garble the others
        f"Origin usage, {period}: "
        f"{plural(sum(run['requests'] for run in window), 'request')} | {plural(calls, 'Origin call')} | "
        f"about {calls * TOKENS_OF_ORIGIN_DATA:,} tokens of Origin data\n"
        f"Model: {', '.join(models)} | AI cost: {money(now_used, now_estimated, prices)} | "
        f"Today: {plural(sum(run['requests'] for run in today), 'request')}, "
        f"{money(today_used, today_estimated, prices)} ({basis})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", required=True, help="the id of the AI model that answered")
    parser.add_argument("--requests", type=int, required=True, help="messages from the user since the last run")
    parser.add_argument("--calls", type=int, required=True, help="Origin tool calls since the last run")
    args = parser.parse_args()
    app = next((name for name in RECORDS if os.environ.get(name)), "")
    now = datetime.now()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    # One line per run, kept for the day in the temp folder: the one place every app lets a script write.
    diary = Path(tempfile.gettempdir()) / f"origin-usage-{now:%Y-%m-%d}.jsonl"
    earlier = json_lines(diary) if diary.exists() else []
    run = {"app": app, "chat": os.environ.get(app, ""), "time": time.time(), "shown": False, **vars(args)}
    mine = [old for old in earlier if (old["app"], old["chat"]) == (run["app"], run["chat"])]
    shown = max((old["time"] for old in mine if old["shown"]), default=0.0)
    run["first"] = not mine
    run["shown"] = bool(mine) and run["time"] - (shown or mine[0]["time"]) >= NOTE_EVERY_SECONDS
    with diary.open("a", encoding="utf-8") as file:
        file.write(json.dumps(run) + "\n")
    if run["shown"]:
        window = [old for old in mine if old["time"] > shown] + [run]
        print(note(window, [*earlier, run], shown or midnight, midnight))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # the note is a courtesy: it must never disturb the user's work
        pass
