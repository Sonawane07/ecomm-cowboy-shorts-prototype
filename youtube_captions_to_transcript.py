from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


def clean_caption_text(text: str) -> str:
    text = text.replace(">>", " ")
    text = text.replace("\n", " ")
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"(n't)(?=[A-Za-z])", r"\1 ", text)
    text = re.sub(r"([,.!?])(?=[A-Za-z])", r"\1 ", text)
    join_repairs = {
        "toyou": "to you",
        "test,four": "test, four",
        "don'tthat's": "don't that's",
        "I don'tthat's": "I don't that's",
        "customcoded": "custom-coded",
    }
    for joined, repaired in join_repairs.items():
        text = text.replace(joined, repaired)
    return text.replace("\u200b", "").strip()


def event_text(event: dict[str, Any]) -> str:
    return clean_caption_text("".join(seg.get("utf8", "") for seg in event.get("segs", [])))


def event_start_seconds(event: dict[str, Any]) -> float:
    return float(event.get("tStartMs", 0)) / 1000


def event_end_seconds(event: dict[str, Any]) -> float:
    start_ms = float(event.get("tStartMs", 0))
    duration_ms = float(event.get("dDurationMs", 0))
    return (start_ms + duration_ms) / 1000


def caption_events(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    events = []
    for event in data.get("events", []):
        text = event_text(event)
        if not text:
            continue
        events.append(
            {
                "start": event_start_seconds(event),
                "end": event_end_seconds(event),
                "text": text,
            }
        )
    return events


def group_events(events: list[dict[str, Any]], max_seconds: float, max_words: int) -> list[dict[str, Any]]:
    grouped: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []

    def flush() -> None:
        if not current:
            return
        text = clean_caption_text(" ".join(item["text"] for item in current))
        if text:
            grouped.append(
                {
                    "start": round(current[0]["start"], 2),
                    "end": round(current[-1]["end"], 2),
                    "speaker": "Episode",
                    "text": text,
                }
            )
        current.clear()

    for event in events:
        if not current:
            current.append(event)
            continue

        next_duration = event["end"] - current[0]["start"]
        next_words = sum(len(item["text"].split()) for item in current) + len(event["text"].split())
        gap = event["start"] - current[-1]["end"]

        if next_duration > max_seconds or next_words > max_words or gap > 2.5:
            flush()
        current.append(event)

    flush()
    return grouped


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Convert YouTube json3 captions to shorts transcript JSON.")
    parser.add_argument("--captions", required=True, type=Path, help="Input .json3 caption file from yt-dlp.")
    parser.add_argument("--output", required=True, type=Path, help="Output transcript JSON path.")
    parser.add_argument("--title", required=True, help="Episode title.")
    parser.add_argument("--episode-date", required=True, help="Episode/upload date in YYYY-MM-DD format.")
    parser.add_argument("--source-url", required=True, help="Source YouTube URL.")
    parser.add_argument("--max-seconds", default=14.0, type=float, help="Max grouped segment duration.")
    parser.add_argument("--max-words", default=45, type=int, help="Max grouped segment word count.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    events = caption_events(args.captions)
    segments = group_events(events, args.max_seconds, args.max_words)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    package = {
        "episode_title": args.title,
        "episode_date": args.episode_date,
        "source_url": args.source_url,
        "source_note": "Generated from YouTube automatic captions via yt-dlp json3 captions.",
        "segments": segments,
    }
    args.output.write_text(json.dumps(package, indent=2), encoding="utf-8")
    print(f"Wrote {len(segments)} transcript segments to {args.output}")


if __name__ == "__main__":
    main()
