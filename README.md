# Ecomm Cowboy Shorts Prototype

Prototype for Colin's prompt: take a long-form Ecomm Cowboy episode transcript and package the best moments as short-form candidates for YouTube Shorts, TikTok, and Reels.

The demo is intentionally dependency-light so it can run on any laptop:

- ranks transcript moments by hook strength, DTC/ecommerce relevance, specificity, and practical takeaway density
- produces clipped transcript windows under a configurable Shorts duration
- generates suggested titles, caption files, b-roll prompts, hashtags, upload notes, and ffmpeg render commands
- supports optional source video paths without requiring ffmpeg during the analysis step
- renders lightweight vertical MP4 samples when a source video is available

## Quick Start

Install the optional LLM dependencies:

```powershell
pip install -r requirements.txt
```

```powershell
python shorts_pipeline.py --input sample_data/ecomm_cowboy_episode_transcript.json --output output/demo
```

Then review:

- `output/demo/clips.json` - machine-readable clip package
- `output/demo/shorts_package.md` - human review doc for Colin/the show team
- `output/demo/clip_01.srt` etc. - caption files ready for an editor or burn-in step
- `output/demo/render_commands.ps1` - optional ffmpeg commands if a full episode video is available

A checked-in real-episode sample is available at:

- `examples/real_episode_llm/shorts_package.md`
- `examples/real_episode_llm/clips.json`
- `examples/real_episode_llm/clip_01.srt` etc.
- `examples/real_episode_llm/render_commands.ps1`
- `examples/watchable_clips/clip_01.mp4` etc.

To run with a real episode transcript:

```powershell
python shorts_pipeline.py --input path\to\transcript.json --video path\to\episode.mp4 --output output\real_episode
```

To add the OpenAI editorial judge:

```powershell
python shorts_pipeline.py --input sample_data/ecomm_cowboy_episode_transcript.json --output output/llm_demo --use-llm
```

The LLM path reads `OPENAI_API_KEY` and optional `OPENAI_MODEL` from `.env`. Keep `.env` private and use `.env.example` as the shareable template.

Copy the template before running LLM mode:

```powershell
Copy-Item .env.example .env
```

## Real YouTube Episode

Fetch automatic captions only:

```powershell
uv run yt-dlp --write-auto-subs --sub-lang en-orig --sub-format json3 --skip-download -o "input/%(id)s.%(ext)s" "https://www.youtube.com/watch?v=1RUHsWvJdcI"
```

Convert captions into transcript JSON:

```powershell
uv run python youtube_captions_to_transcript.py --captions input/1RUHsWvJdcI.en-orig.json3 --output sample_data/youtube_1RUHsWvJdcI_transcript.json --title "Shopify Editions Winter '26 is Art | Chris x Colin" --episode-date 2025-12-18 --source-url "https://www.youtube.com/watch?v=1RUHsWvJdcI"
```

Run the Shorts pipeline on the real episode:

```powershell
uv run python shorts_pipeline.py --input sample_data/youtube_1RUHsWvJdcI_transcript.json --output output/real_episode_llm --use-llm
```

For a stronger real-episode pass, let the LLM judge a larger candidate pool and keep the best 5:

```powershell
uv run python shorts_pipeline.py --input sample_data/youtube_1RUHsWvJdcI_transcript.json --output output/real_episode_llm --use-llm --candidate-pool 15 --top 5
```

Render watchable vertical MP4 samples:

```powershell
uv run yt-dlp -f 18 -o "input/1RUHsWvJdcI.mp4" "https://www.youtube.com/watch?v=1RUHsWvJdcI"
uv run python render_watchable_clips.py --source-video input/1RUHsWvJdcI.mp4 --clips-json output/real_episode_llm/clips.json --captions-dir output/real_episode_llm --output-dir examples/watchable_clips --top 3
```

The default render layout is `split-stack`, which preserves both sides of a horizontal split-screen episode by stacking the two speaker panels vertically and reserving a caption band at the bottom.

## Transcript Format

```json
{
  "episode_title": "OpenAI Smart Glasses? Plus Serge Liberman joins live",
  "episode_date": "2026-06-29",
  "source_note": "Synthetic demo transcript for prototype testing.",
  "segments": [
    {
      "start": 0,
      "end": 12,
      "speaker": "Colin",
      "text": "..."
    }
  ]
}
```

Times are seconds from the start of the episode. This format matches the structure returned by most transcription systems after a light normalization pass.

## How I Would Productionize It

1. Transcribe daily episode with Whisper, Deepgram, AssemblyAI, or Captions API.
2. Run this ranking pass to find candidate moments.
3. Send top candidates through the optional LLM judge using the show's criteria: hook, self-contained idea, ecommerce relevance, novelty, and payoff.
4. Render vertical clips with ffmpeg/MoviePy/Remotion, using face crop detection and branded caption presets.
5. Push draft assets and metadata into a review queue, then publish through YouTube/TikTok APIs after approval.

## Notes

The included sample transcript is synthetic and only exists to demonstrate the workflow. It is tailored to the public Ecomm Cowboy newsletter/show style: practical DTC topics, guest segments, daily ecommerce news, and short-form packaging.
