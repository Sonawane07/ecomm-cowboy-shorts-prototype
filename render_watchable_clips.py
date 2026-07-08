from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

import imageio_ffmpeg


CAPTION_STYLE = (
    "force_style='Fontsize=12,PrimaryColour=&HFFFFFF&,"
    "OutlineColour=&H000000&,BorderStyle=3,MarginV=18'"
)


def ffmpeg_path() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()


def srt_time_to_seconds(value: str) -> float:
    match = re.fullmatch(r"(\d{2}):(\d{2}):(\d{2}),(\d{3})", value.strip())
    if not match:
        raise ValueError(f"Invalid SRT time: {value}")
    hours, minutes, seconds, milliseconds = (int(part) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds + milliseconds / 1000


def seconds_to_srt_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    whole = int(seconds)
    milliseconds = int(round((seconds - whole) * 1000))
    if milliseconds == 1000:
        whole += 1
        milliseconds = 0
    hours = whole // 3600
    minutes = (whole % 3600) // 60
    secs = whole % 60
    return f"{hours:02}:{minutes:02}:{secs:02},{milliseconds:03}"


def write_relative_srt(source_srt: Path, output_srt: Path, clip_start: float) -> None:
    content = source_srt.read_text(encoding="utf-8").strip()
    blocks = re.split(r"\n\s*\n", content)
    shifted_blocks: list[str] = []
    for new_index, block in enumerate(blocks, start=1):
        lines = [line for line in block.splitlines() if line.strip()]
        if len(lines) < 3 or "-->" not in lines[1]:
            continue
        start_raw, end_raw = [part.strip() for part in lines[1].split("-->")]
        start = srt_time_to_seconds(start_raw) - clip_start
        end = srt_time_to_seconds(end_raw) - clip_start
        if end <= 0:
            continue
        shifted_blocks.append(
            "\n".join(
                [
                    str(new_index),
                    f"{seconds_to_srt_time(start)} --> {seconds_to_srt_time(end)}",
                    *lines[2:],
                ]
            )
        )
    output_srt.write_text("\n\n".join(shifted_blocks) + "\n", encoding="utf-8")


def render_clip(
    source_video: Path,
    captions_dir: Path,
    clip: dict,
    output_path: Path,
    width: int,
    height: int,
    layout: str,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    caption_path = captions_dir / clip["caption_file"]
    relative_caption_path = output_path.with_suffix(".render.srt")
    write_relative_srt(caption_path, relative_caption_path, float(clip["start_seconds"]))
    command = base_ffmpeg_command(source_video, clip)
    if layout == "split-stack":
        caption_band_height = make_even(max(180, height // 6))
        panel_height = (height - caption_band_height) // 2
        panel_height = make_even(panel_height)
        caption_band_height = height - panel_height * 2
        filter_complex = (
            "[0:v]split=2[leftsrc][rightsrc];"
            f"[leftsrc]crop=iw/2:ih:0:0,scale=-2:{panel_height},"
            f"pad={width}:{panel_height}:(ow-iw)/2:(oh-ih)/2[left];"
            f"[rightsrc]crop=iw/2:ih:iw/2:0,scale=-2:{panel_height},"
            f"pad={width}:{panel_height}:(ow-iw)/2:(oh-ih)/2[right];"
            f"color=c=black:s={width}x{caption_band_height}:r=24:d={clip['duration_seconds']:.2f}[captionbar];"
            f"[left][right][captionbar]vstack=inputs=3,"
            f"pad={width}:{height}:0:0,"
            "fps=24,setsar=1,"
            f"subtitles='{relative_caption_path.as_posix()}':{CAPTION_STYLE}[v]"
        )
        command.extend(["-filter_complex", filter_complex, "-map", "[v]", "-map", "0:a:0"])
    else:
        vf = (
            f"scale=-2:{height},"
            f"crop={width}:{height}:(iw-{width})/2:0,"
            f"subtitles='{relative_caption_path.as_posix()}':{CAPTION_STYLE}"
        )
        command.extend(["-vf", vf])
    command.extend(output_options(output_path))
    try:
        subprocess.run(command, check=True)
    finally:
        relative_caption_path.unlink(missing_ok=True)


def make_even(value: int) -> int:
    return value if value % 2 == 0 else value - 1


def base_ffmpeg_command(source_video: Path, clip: dict) -> list[str]:
    return [
        ffmpeg_path(),
        "-y",
        "-ss",
        f"{clip['start_seconds']:.2f}",
        "-to",
        f"{clip['end_seconds']:.2f}",
        "-i",
        str(source_video),
    ]


def output_options(output_path: Path) -> list[str]:
    return [
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "30",
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        "-movflags",
        "+faststart",
        str(output_path),
    ]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Render watchable vertical MP4 samples from a clips package.")
    parser.add_argument("--source-video", required=True, type=Path, help="Full source episode video.")
    parser.add_argument("--clips-json", required=True, type=Path, help="Generated clips.json package.")
    parser.add_argument("--captions-dir", required=True, type=Path, help="Directory containing generated .srt files.")
    parser.add_argument("--output-dir", required=True, type=Path, help="Directory for rendered MP4 samples.")
    parser.add_argument("--top", default=3, type=int, help="Number of top clips to render.")
    parser.add_argument("--width", default=720, type=int, help="Output width.")
    parser.add_argument("--height", default=1280, type=int, help="Output height.")
    parser.add_argument(
        "--layout",
        choices=["split-stack", "center-crop"],
        default="split-stack",
        help="Vertical render layout. split-stack keeps both split-screen speakers visible.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    package = json.loads(args.clips_json.read_text(encoding="utf-8"))
    clips = package["clips"][: args.top]
    for clip in clips:
        output_path = args.output_dir / f"clip_{clip['rank']:02}.mp4"
        print(f"Rendering {output_path} from {clip['start_timecode']}-{clip['end_timecode']}...")
        render_clip(args.source_video, args.captions_dir, clip, output_path, args.width, args.height, args.layout)
    print(f"Rendered {len(clips)} MP4 clip(s) to {args.output_dir}")


if __name__ == "__main__":
    main()
