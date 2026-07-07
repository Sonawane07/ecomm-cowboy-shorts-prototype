from __future__ import annotations

import argparse
import json
import math
import os
import re
import textwrap
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Iterable


DEFAULT_MIN_SECONDS = 28
DEFAULT_MAX_SECONDS = 60
DEFAULT_LLM_MODEL = "gpt-5.5"

ECOMMERCE_TERMS = {
    "aov",
    "amazon",
    "attribution",
    "cart",
    "checkout",
    "conversion",
    "creative",
    "creator",
    "cro",
    "customer",
    "dtc",
    "ecommerce",
    "email",
    "inventory",
    "klaviyo",
    "lifetime value",
    "ltv",
    "margin",
    "marketplace",
    "meta",
    "offer",
    "paid social",
    "prime day",
    "retention",
    "revenue",
    "roas",
    "shopify",
    "subscribe",
    "tiktok",
    "ugc",
}

AI_TERMS = {
    "agent",
    "ai",
    "automation",
    "chatgpt",
    "claude",
    "computer vision",
    "generative",
    "llm",
    "openai",
    "smart glasses",
    "workflow",
}

HOOK_PATTERNS = [
    r"\bthe mistake\b",
    r"\bwhat most brands miss\b",
    r"\bthe uncomfortable truth\b",
    r"\bhere's the play\b",
    r"\bthat means\b",
    r"\bif you're a brand\b",
    r"\bthis is where\b",
    r"\bthe takeaway\b",
    r"\bthe simplest way\b",
    r"\bwatch what happens\b",
]

TAKEAWAY_PATTERNS = [
    r"\bdo this\b",
    r"\bstart with\b",
    r"\bstop\b",
    r"\bmeasure\b",
    r"\bask\b",
    r"\bbuild\b",
    r"\bship\b",
    r"\btest\b",
    r"\bturn\b",
]

HASHTAG_MAP = {
    "ai": "#AI",
    "openai": "#OpenAI",
    "shopify": "#Shopify",
    "prime day": "#PrimeDay",
    "amazon": "#Amazon",
    "meta": "#MetaAds",
    "tiktok": "#TikTokShop",
    "conversion": "#CRO",
    "retention": "#Retention",
    "dtc": "#DTC",
    "ecommerce": "#Ecommerce",
}


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    speaker: str
    text: str

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


@dataclass(frozen=True)
class Candidate:
    start: float
    end: float
    score: float
    score_breakdown: dict[str, float]
    speakers: list[str]
    transcript: str
    hook: str
    title_options: list[str]
    hashtags: list[str]
    broll_prompts: list[str]
    llm_score: float | None = None
    llm_reason: str = ""
    llm_description: str = ""
    llm_edit_notes: list[str] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return self.end - self.start


def load_episode(path: Path) -> tuple[dict, list[Segment]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    segments = [
        Segment(
            start=float(item["start"]),
            end=float(item["end"]),
            speaker=str(item.get("speaker", "Speaker")).strip() or "Speaker",
            text=clean_text(str(item["text"])),
        )
        for item in raw["segments"]
    ]
    segments.sort(key=lambda item: item.start)
    return raw, [segment for segment in segments if segment.text]


def clean_text(text: str) -> str:
    replacements = {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u2026": "...",
    }
    for original, replacement in replacements.items():
        text = text.replace(original, replacement)
    join_repairs = {
        "butthe": "but the",
        "productis": "product is",
        "beforegoing": "before going",
        "pushinglive": "pushing live",
        "customcoded": "custom-coded",
    }
    for joined, repaired in join_repairs.items():
        text = text.replace(joined, repaired)
    return re.sub(r"\s+", " ", text).strip()


def sentence_split(text: str) -> list[str]:
    text = re.sub(r"\b[A-Za-z]+:\s*", "", clean_text(text))
    parts = re.split(r"(?<=[.!?])\s+", text)
    return [part.strip() for part in parts if part.strip()]


def term_in_text(text: str, term: str) -> bool:
    escaped = re.escape(term.lower())
    if " " in term:
        return bool(re.search(rf"\b{escaped}\b", text))
    return bool(re.search(rf"\b{escaped}\b", text))


def count_matches(text: str, terms: Iterable[str]) -> int:
    lowered = text.lower()
    return sum(1 for term in terms if term_in_text(lowered, term))


def pattern_hits(text: str, patterns: Iterable[str]) -> int:
    lowered = text.lower()
    return sum(1 for pattern in patterns if re.search(pattern, lowered))


def has_number(text: str) -> bool:
    return bool(re.search(r"(\$?\d+(\.\d+)?%?|\bone\b|\btwo\b|\bthree\b|\bfive\b|\bten\b)", text.lower()))


def build_windows(segments: list[Segment], min_seconds: int, max_seconds: int) -> list[list[Segment]]:
    windows: list[list[Segment]] = []
    for start_index in range(len(segments)):
        current: list[Segment] = []
        for segment in segments[start_index:]:
            current.append(segment)
            duration = current[-1].end - current[0].start
            if duration > max_seconds:
                break
            if duration >= min_seconds:
                windows.append(current.copy())
    return windows


def score_window(window: list[Segment]) -> tuple[float, dict[str, float]]:
    text = " ".join(segment.text for segment in window)
    words = len(text.split())
    speakers = {segment.speaker for segment in window}

    hook = min(pattern_hits(text, HOOK_PATTERNS) * 1.5, 4.5)
    ecommerce = min(count_matches(text, ECOMMERCE_TERMS) * 0.8, 5.0)
    ai = min(count_matches(text, AI_TERMS) * 0.75, 3.0)
    takeaway = min(pattern_hits(text, TAKEAWAY_PATTERNS) * 0.9, 3.6)
    specificity = 1.7 if has_number(text) else 0.0
    dialogue = 1.0 if len(speakers) > 1 else 0.2
    density = 1.2 if 85 <= words <= 155 else 0.5
    intro_penalty = -2.5 if re.search(r"\bsubscribe|like and follow|welcome back\b", text.lower()) else 0.0
    ramble_penalty = -1.2 if words > 175 else 0.0

    breakdown = {
        "hook": hook,
        "ecommerce_relevance": ecommerce,
        "ai_relevance": ai,
        "practical_takeaway": takeaway,
        "specificity": specificity,
        "dialogue_energy": dialogue,
        "caption_density": density,
        "intro_or_outro_penalty": intro_penalty,
        "ramble_penalty": ramble_penalty,
    }
    return round(sum(breakdown.values()), 2), breakdown


def choose_hook(text: str) -> str:
    sentences = sentence_split(text)
    if not sentences:
        return ""
    ranked = sorted(
        sentences,
        key=lambda sentence: (
            pattern_hits(sentence, HOOK_PATTERNS) * 3
            + count_matches(sentence, ECOMMERCE_TERMS)
            + count_matches(sentence, AI_TERMS)
            + (2 if has_number(sentence) else 0)
            - abs(len(sentence.split()) - 14) * 0.08
        ),
        reverse=True,
    )
    return ranked[0]


def key_topic(text: str) -> str:
    lowered = text.lower()
    priority = [
        ("OpenAI smart glasses", ["openai", "smart glasses"]),
        ("Prime Day demand", ["prime day", "amazon"]),
        ("AI workflows for DTC", ["ai", "automation"]),
        ("Shopify growth", ["shopify"]),
        ("creative testing", ["creative", "test"]),
        ("conversion lift", ["conversion", "checkout"]),
    ]
    for label, terms in priority:
        if any(term in lowered for term in terms):
            return label
    return "DTC growth"


def title_options(text: str) -> list[str]:
    topic = key_topic(text)
    hook = choose_hook(text).rstrip(".!?")
    short_hook = " ".join(hook.split()[:9])
    return [
        f"{topic}: what brands should do next",
        f"The {topic} takeaway DTC teams can use today",
        f"{short_hook}...",
    ]


def hashtags(text: str) -> list[str]:
    lowered = text.lower()
    tags = [tag for term, tag in HASHTAG_MAP.items() if term_in_text(lowered, term)]
    base = ["#EcommCowboy", "#DTC", "#Ecommerce"]
    merged: list[str] = []
    for tag in tags + base:
        if tag not in merged:
            merged.append(tag)
    return merged[:6]


def broll_prompts(text: str) -> list[str]:
    topic = key_topic(text)
    prompts = [
        f"9:16 screen recording style shot showing a marketer reviewing {topic} notes on a laptop",
        "tight crop of ecommerce dashboard cards with revenue, conversion rate, and customer segments",
        "caption-friendly host reaction shot with space in the lower third for bold subtitles",
    ]
    if "smart glasses" in text.lower():
        prompts.insert(1, "close-up product-style shot of lightweight smart glasses on a work desk")
    if "prime day" in text.lower() or "amazon" in text.lower():
        prompts.insert(1, "fast montage of marketplace deal tiles, checkout screens, and inventory notes")
    return prompts[:3]


def make_candidate(window: list[Segment]) -> Candidate:
    text = format_transcript(window)
    score, breakdown = score_window(window)
    return Candidate(
        start=window[0].start,
        end=window[-1].end,
        score=score,
        score_breakdown=breakdown,
        speakers=sorted({segment.speaker for segment in window}),
        transcript=text,
        hook=choose_hook(text),
        title_options=title_options(text),
        hashtags=hashtags(text),
        broll_prompts=broll_prompts(text),
    )


def format_transcript(window: list[Segment]) -> str:
    grouped: list[tuple[str, list[str]]] = []
    for segment in window:
        if grouped and grouped[-1][0] == segment.speaker:
            grouped[-1][1].append(segment.text)
        else:
            grouped.append((segment.speaker, [segment.text]))
    return " ".join(f"{speaker}: {' '.join(parts)}" for speaker, parts in grouped)


def overlaps_too_much(candidate: Candidate, chosen: list[Candidate], threshold: float = 0.45) -> bool:
    for existing in chosen:
        overlap = max(0.0, min(candidate.end, existing.end) - max(candidate.start, existing.start))
        shorter = min(candidate.duration, existing.duration)
        if shorter and overlap / shorter > threshold:
            return True
    return False


def rank_candidates(segments: list[Segment], min_seconds: int, max_seconds: int, top_n: int) -> list[Candidate]:
    candidates = [make_candidate(window) for window in build_windows(segments, min_seconds, max_seconds)]
    candidates.sort(key=lambda item: item.score, reverse=True)

    chosen: list[Candidate] = []
    for candidate in candidates:
        if candidate.score <= 0:
            continue
        if overlaps_too_much(candidate, chosen):
            continue
        chosen.append(candidate)
        if len(chosen) == top_n:
            break
    return chosen


def load_env_file(path: Path = Path(".env")) -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv(path)
        return
    except ImportError:
        pass

    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def clamp_score(value: Any, minimum: float = 0.0, maximum: float = 10.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return minimum
    return max(minimum, min(maximum, number))


def coerce_string_list(value: Any, fallback: list[str], limit: int) -> list[str]:
    if not isinstance(value, list):
        return fallback[:limit]
    cleaned = [clean_text(str(item)) for item in value if clean_text(str(item))]
    return (cleaned or fallback)[:limit]


def llm_judge_prompt(raw_episode: dict, candidate: Candidate, index: int) -> str:
    payload = {
        "episode_title": raw_episode.get("episode_title", "Episode"),
        "episode_date": raw_episode.get("episode_date", "Unknown date"),
        "candidate_rank_before_llm": index,
        "start_timecode": seconds_to_stamp(candidate.start),
        "end_timecode": seconds_to_stamp(candidate.end),
        "duration_seconds": round(candidate.duration, 1),
        "rule_score": candidate.score,
        "rule_score_breakdown": candidate.score_breakdown,
        "current_hook": candidate.hook,
        "current_titles": candidate.title_options,
        "current_hashtags": candidate.hashtags,
        "transcript": candidate.transcript,
    }
    return (
        "You are the short-form editorial judge for Ecomm Cowboy, a daily live show for DTC "
        "ecommerce marketers. Score this candidate clip for YouTube Shorts/TikTok usefulness.\n\n"
        "Return only valid JSON with this shape:\n"
        "{\n"
        '  "llm_score": number from 0 to 10,\n'
        '  "reason": "one concise sentence explaining why this clip should or should not be used",\n'
        '  "hook": "best opening hook sentence",\n'
        '  "title_options": ["title 1", "title 2", "title 3"],\n'
        '  "description": "short upload description",\n'
        '  "hashtags": ["#tag1", "#tag2", "#tag3"],\n'
        '  "edit_notes": ["specific edit note 1", "specific edit note 2"]\n'
        "}\n\n"
        "Editorial criteria: self-contained, practical, ecommerce-specific, clear payoff, strong "
        "first 3 seconds, minimal context required, and not generic banter.\n\n"
        f"Candidate JSON:\n{json.dumps(payload, indent=2)}"
    )


def parse_llm_json(text: str) -> dict:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            raise
        return json.loads(match.group(0))


def call_openai_json(prompt: str, model: str) -> dict:
    from openai import OpenAI

    client = OpenAI()
    try:
        response = client.responses.create(
            model=model,
            input=[
                {
                    "role": "system",
                    "content": "Return only valid JSON. Do not include markdown.",
                },
                {"role": "user", "content": prompt},
            ],
        )
        return parse_llm_json(response.output_text)
    except AttributeError:
        response = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": "Return only valid JSON. Do not include markdown.",
                },
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content or "{}"
        return parse_llm_json(content)


def apply_llm_judgment(candidate: Candidate, judgment: dict) -> Candidate:
    llm_score = clamp_score(judgment.get("llm_score"))
    hook = clean_text(str(judgment.get("hook", ""))) or candidate.hook
    reason = clean_text(str(judgment.get("reason", "")))
    description = clean_text(str(judgment.get("description", "")))
    edit_notes = coerce_string_list(judgment.get("edit_notes"), candidate.broll_prompts, 4)
    blended_score = round((candidate.score * 0.35) + (llm_score * 1.5 * 0.65), 2)

    return replace(
        candidate,
        score=blended_score,
        hook=hook,
        title_options=coerce_string_list(judgment.get("title_options"), candidate.title_options, 3),
        hashtags=coerce_string_list(judgment.get("hashtags"), candidate.hashtags, 6),
        llm_score=llm_score,
        llm_reason=reason,
        llm_description=description,
        llm_edit_notes=edit_notes,
    )


def judge_candidates_with_llm(raw_episode: dict, candidates: list[Candidate], model: str) -> list[Candidate]:
    judged: list[Candidate] = []
    for index, candidate in enumerate(candidates, start=1):
        prompt = llm_judge_prompt(raw_episode, candidate, index)
        judgment = call_openai_json(prompt, model)
        judged.append(apply_llm_judgment(candidate, judgment))
    judged.sort(key=lambda item: item.score, reverse=True)
    return judged


def seconds_to_srt_time(seconds: float) -> str:
    milliseconds = int(round((seconds - math.floor(seconds)) * 1000))
    whole = int(math.floor(seconds))
    hrs = whole // 3600
    mins = (whole % 3600) // 60
    secs = whole % 60
    return f"{hrs:02}:{mins:02}:{secs:02},{milliseconds:03}"


def seconds_to_stamp(seconds: float) -> str:
    whole = int(round(seconds))
    mins = whole // 60
    secs = whole % 60
    return f"{mins:02}:{secs:02}"


def caption_lines(candidate: Candidate) -> list[str]:
    text = re.sub(r"\b[A-Za-z]+:\s*", "", candidate.transcript)
    words = text.split()
    chunks: list[str] = []
    for index in range(0, len(words), 9):
        chunks.append(" ".join(words[index : index + 9]))
    return chunks


def write_srt(candidate: Candidate, path: Path) -> None:
    chunks = caption_lines(candidate)
    if not chunks:
        path.write_text("", encoding="utf-8")
        return

    cue_duration = candidate.duration / len(chunks)
    lines: list[str] = []
    for index, chunk in enumerate(chunks, start=1):
        start = candidate.start + (index - 1) * cue_duration
        end = min(candidate.end, start + cue_duration)
        lines.extend(
            [
                str(index),
                f"{seconds_to_srt_time(start)} --> {seconds_to_srt_time(end)}",
                chunk,
                "",
            ]
        )
    path.write_text("\n".join(lines), encoding="utf-8")


def clip_to_dict(candidate: Candidate, index: int) -> dict:
    clip = {
        "rank": index,
        "start_seconds": candidate.start,
        "end_seconds": candidate.end,
        "start_timecode": seconds_to_stamp(candidate.start),
        "end_timecode": seconds_to_stamp(candidate.end),
        "duration_seconds": round(candidate.duration, 1),
        "score": candidate.score,
        "score_breakdown": candidate.score_breakdown,
        "speakers": candidate.speakers,
        "hook": candidate.hook,
        "title_options": candidate.title_options,
        "hashtags": candidate.hashtags,
        "broll_prompts": candidate.broll_prompts,
        "transcript": candidate.transcript,
        "caption_file": f"clip_{index:02}.srt",
    }
    if candidate.llm_score is not None:
        clip["llm_judgment"] = {
            "score": candidate.llm_score,
            "reason": candidate.llm_reason,
            "description": candidate.llm_description,
            "edit_notes": candidate.llm_edit_notes,
        }
    return clip


def ffmpeg_command(candidate: Candidate, index: int, video_path: str | None, output_dir: Path) -> str:
    source = video_path or "FULL_EPISODE_VIDEO.mp4"
    clip_name = output_dir / f"clip_{index:02}.mp4"
    subtitles = output_dir / f"clip_{index:02}.srt"
    vf = (
        "scale=-2:1920,"
        "crop=1080:1920:(iw-1080)/2:0,"
        f"subtitles='{subtitles.as_posix()}':force_style='Fontsize=14,PrimaryColour=&HFFFFFF&,OutlineColour=&H000000&,BorderStyle=3'"
    )
    return (
        f"ffmpeg -y -ss {candidate.start:.2f} -to {candidate.end:.2f} "
        f"-i \"{source}\" -vf \"{vf}\" -c:a aac -b:a 160k \"{clip_name.as_posix()}\""
    )


def write_markdown(raw_episode: dict, candidates: list[Candidate], output_dir: Path, video_path: str | None) -> None:
    title = raw_episode.get("episode_title", "Episode")
    date = raw_episode.get("episode_date", "Unknown date")
    source_note = raw_episode.get("source_note", "")
    lines = [
        f"# Shorts Package: {title}",
        "",
        f"Episode date: {date}",
        "",
    ]
    if source_note:
        lines.extend([f"Source note: {source_note}", ""])
    lines.extend(
        [
            "## Editorial Criteria",
            "",
            "Ranked for short-form moments that are self-contained, specific, practical for DTC marketers, and strong enough to hook a viewer in the first three seconds.",
            "",
        ]
    )

    for index, candidate in enumerate(candidates, start=1):
        lines.extend(
            [
                f"## Clip {index}: {seconds_to_stamp(candidate.start)}-{seconds_to_stamp(candidate.end)}",
                "",
                f"Score: {candidate.score}",
                "",
            ]
        )
        if candidate.llm_score is not None:
            lines.extend(
                [
                    f"LLM score: {candidate.llm_score}/10",
                    "",
                    f"Why it works: {candidate.llm_reason}",
                    "",
                ]
            )
        lines.extend(
            [
                f"Hook: {candidate.hook}",
                "",
                "Title options:",
                "",
            ]
        )
        lines.extend(f"- {title_option}" for title_option in candidate.title_options)
        lines.extend(
            [
                "",
                f"Hashtags: {' '.join(candidate.hashtags)}",
                "",
            ]
        )
        if candidate.llm_description:
            lines.extend(["Upload description:", "", candidate.llm_description, ""])
        if candidate.llm_edit_notes:
            lines.extend(["Edit notes:", ""])
            lines.extend(f"- {note}" for note in candidate.llm_edit_notes)
            lines.append("")
        lines.extend(["B-roll prompts:", ""])
        lines.extend(f"- {prompt}" for prompt in candidate.broll_prompts)
        lines.extend(
            [
                "",
                "Transcript:",
                "",
                textwrap.fill(candidate.transcript, width=100),
                "",
                "Render command:",
                "",
                "```powershell",
                ffmpeg_command(candidate, index, video_path, output_dir),
                "```",
                "",
            ]
        )

    (output_dir / "shorts_package.md").write_text("\n".join(lines), encoding="utf-8")


def write_outputs(raw_episode: dict, candidates: list[Candidate], output_dir: Path, video_path: str | None) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    clips = [clip_to_dict(candidate, index) for index, candidate in enumerate(candidates, start=1)]
    package = {
        "episode_title": raw_episode.get("episode_title"),
        "episode_date": raw_episode.get("episode_date"),
        "generated_clip_count": len(clips),
        "clips": clips,
        "next_steps": [
            "Human reviews top ranked clips.",
            "Render vertical cuts with captions.",
            "Publish approved clips with generated titles and hashtags.",
        ],
    }
    (output_dir / "clips.json").write_text(json.dumps(package, indent=2), encoding="utf-8")

    commands: list[str] = []
    for index, candidate in enumerate(candidates, start=1):
        write_srt(candidate, output_dir / f"clip_{index:02}.srt")
        commands.append(ffmpeg_command(candidate, index, video_path, output_dir))
    (output_dir / "render_commands.ps1").write_text("\n".join(commands) + "\n", encoding="utf-8")
    write_markdown(raw_episode, candidates, output_dir, video_path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Rank long-form episode transcript moments for Shorts.")
    parser.add_argument("--input", required=True, type=Path, help="Transcript JSON file.")
    parser.add_argument("--output", required=True, type=Path, help="Directory for generated package.")
    parser.add_argument("--video", default=None, help="Optional full episode video path for ffmpeg commands.")
    parser.add_argument("--top", default=5, type=int, help="Number of clip candidates to output.")
    parser.add_argument(
        "--candidate-pool",
        default=None,
        type=int,
        help="Rule-ranked candidate count to judge with --use-llm before keeping --top results.",
    )
    parser.add_argument("--min-seconds", default=DEFAULT_MIN_SECONDS, type=int, help="Minimum clip duration.")
    parser.add_argument("--max-seconds", default=DEFAULT_MAX_SECONDS, type=int, help="Maximum clip duration.")
    parser.add_argument("--use-llm", action="store_true", help="Use OpenAI to judge and rerank candidates.")
    parser.add_argument(
        "--llm-model",
        default=None,
        help="OpenAI model for --use-llm. Defaults to OPENAI_MODEL or the project default.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    raw_episode, segments = load_episode(args.input)
    candidate_count = args.top
    if args.use_llm:
        candidate_count = args.candidate_pool or max(args.top * 3, 10)
    candidates = rank_candidates(segments, args.min_seconds, args.max_seconds, candidate_count)
    if args.use_llm:
        load_env_file()
        model = args.llm_model or os.getenv("OPENAI_MODEL") or DEFAULT_LLM_MODEL
        if not os.getenv("OPENAI_API_KEY"):
            raise SystemExit("OPENAI_API_KEY is missing. Add it to .env or your shell environment.")
        print(f"Judging {len(candidates)} candidates with OpenAI model {model}...")
        candidates = judge_candidates_with_llm(raw_episode, candidates, model)[: args.top]
    write_outputs(raw_episode, candidates, args.output, args.video)
    print(f"Generated {len(candidates)} clip candidates in {args.output}")
    for index, candidate in enumerate(candidates, start=1):
        print(
            f"{index}. {seconds_to_stamp(candidate.start)}-{seconds_to_stamp(candidate.end)} "
            f"score={candidate.score}: {candidate.title_options[0]}"
        )


if __name__ == "__main__":
    main()
