from __future__ import annotations

import argparse
import json
import math
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.evals.judge import score_script_with_judge
from src.skills.runner import generate_script


ROOT_DIR = Path(__file__).resolve().parent.parent.parent
EVALS_DIR = ROOT_DIR / "evals"


def _eval_paths(channel_id: str) -> dict[str, Path]:
    return {
        "topics": EVALS_DIR / f"{channel_id}_topics.json",
        "blind": EVALS_DIR / f"{channel_id}_blind_eval.json",
        "key": EVALS_DIR / f"{channel_id}_blind_key.json",
        "ratings": EVALS_DIR / f"{channel_id}_human_ratings.json",
    }


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 3:
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx == 0 or dy == 0:
        return None
    return round(num / (dx * dy), 3)


def run_blind_eval(
    channel_id: str,
    limit: int | None = None,
    seed: int = 42,
) -> dict[str, Any]:
    paths = _eval_paths(channel_id)
    topics_data = json.loads(paths["topics"].read_text(encoding="utf-8"))
    topics = topics_data["topics"]
    if limit:
        topics = topics[:limit]

    rng = random.Random(seed)
    items: list[dict[str, Any]] = []
    key_map: dict[str, dict[str, Any]] = {}

    for idx, topic in enumerate(topics, start=1):
        tid = topic["id"]
        title_word = topic["title_word"]
        prompt = topic["prompt"]
        print(f"[{idx}/{len(topics)}] Generating A/B for {title_word}...")

        baseline = generate_script(
            channel_id=channel_id,
            topic=prompt,
            title_word=title_word,
            use_style=False,
        )
        styled = generate_script(
            channel_id=channel_id,
            topic=prompt,
            title_word=title_word,
            use_style=True,
        )

        baseline_judge = score_script_with_judge(
            channel_id=channel_id,
            title_word=title_word,
            topic=prompt,
            hook=baseline.hook,
            story_text=baseline.story_text,
            definition_text=baseline.definition_text,
        )
        styled_judge = score_script_with_judge(
            channel_id=channel_id,
            title_word=title_word,
            topic=prompt,
            hook=styled.hook,
            story_text=styled.story_text,
            definition_text=styled.definition_text,
        )

        if rng.random() < 0.5:
            a_var, b_var = "baseline", "styled"
            script_a, script_b = baseline.model_dump(), styled.model_dump()
            judge_a, judge_b = baseline_judge.model_dump(), styled_judge.model_dump()
        else:
            a_var, b_var = "styled", "baseline"
            script_a, script_b = styled.model_dump(), baseline.model_dump()
            judge_a, judge_b = styled_judge.model_dump(), baseline_judge.model_dump()

        items.append(
            {
                "topic_id": tid,
                "title_word": title_word,
                "group": topic.get("group", ""),
                "prompt": prompt,
                "script_a": script_a,
                "script_b": script_b,
            }
        )
        key_map[tid] = {
            "a": a_var,
            "b": b_var,
            "judge_a": judge_a,
            "judge_b": judge_b,
        }

    eval_payload = {
        "channel_id": channel_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "topic_count": len(items),
        "script_count": len(items) * 2,
        "writer_model": "gpt-4o",
        "judge_model": "gpt-4o",
        "items": items,
    }

    paths["blind"].write_text(
        json.dumps(eval_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    paths["key"].write_text(
        json.dumps(key_map, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Saved {len(items)} blind pairs ({len(items)*2} scripts) -> {paths['blind']}")
    return eval_payload


def compute_eval_summary(channel_id: str) -> dict[str, Any]:
    paths = _eval_paths(channel_id)
    if not paths["key"].exists():
        return {"ready": False}

    key_map = json.loads(paths["key"].read_text(encoding="utf-8"))
    ratings = (
        json.loads(paths["ratings"].read_text(encoding="utf-8"))
        if paths["ratings"].exists()
        else {"pairs": {}}
    )
    pair_ratings = ratings.get("pairs", {})

    styled_wins = 0
    baseline_wins = 0
    ties = 0
    human_scores: list[float] = []
    judge_scores: list[float] = []
    styled_judge_scores: list[float] = []
    baseline_judge_scores: list[float] = []

    for tid, k in key_map.items():
        if k["a"] == "styled":
            styled_judge_scores.append(k["judge_a"]["avg_score"])
            baseline_judge_scores.append(k["judge_b"]["avg_score"])
        else:
            styled_judge_scores.append(k["judge_b"]["avg_score"])
            baseline_judge_scores.append(k["judge_a"]["avg_score"])

        r = pair_ratings.get(tid)
        if not r:
            continue
        winner = r.get("winner")
        if winner == "a":
            if k["a"] == "styled":
                styled_wins += 1
            else:
                baseline_wins += 1
        elif winner == "b":
            if k["b"] == "styled":
                styled_wins += 1
            else:
                baseline_wins += 1
        elif winner == "tie":
            ties += 1

        for side in ("a", "b"):
            s_dict = r.get(f"scores_{side}")
            if isinstance(s_dict, dict) and s_dict:
                vals = [float(v) for v in s_dict.values() if isinstance(v, (int, float))]
                if vals:
                    human_scores.append(sum(vals) / len(vals))
                    judge_scores.append(float(k[f"judge_{side}"]["avg_score"]))

    mae = (
        round(sum(abs(h - j) for h, j in zip(human_scores, judge_scores)) / len(human_scores), 3)
        if human_scores
        else None
    )

    return {
        "ready": True,
        "total_pairs": len(key_map),
        "rated_pairs": styled_wins + baseline_wins + ties,
        "styled_wins": styled_wins,
        "baseline_wins": baseline_wins,
        "ties": ties,
        "styled_judge_avg": round(sum(styled_judge_scores) / len(styled_judge_scores), 2)
        if styled_judge_scores
        else None,
        "baseline_judge_avg": round(sum(baseline_judge_scores) / len(baseline_judge_scores), 2)
        if baseline_judge_scores
        else None,
        "calibrated_scripts": len(human_scores),
        "judge_mae": mae,
        "judge_pearson": _pearson(human_scores, judge_scores),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run blind A/B eval and LLM judge scoring.")
    parser.add_argument("--channel", required=True, help="Channel ID")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of topics")
    parser.add_argument("--seed", type=int, default=42, help="Shuffle seed")
    args = parser.parse_args()
    run_blind_eval(channel_id=args.channel, limit=args.limit, seed=args.seed)


if __name__ == "__main__":
    main()
