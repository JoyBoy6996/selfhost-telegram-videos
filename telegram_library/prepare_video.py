"""Prepare an optional browser-compatible MP4 with local FFmpeg."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile


def prepare(source: Path, message_id: int, destination: Path, audio_only=False) -> Path:
    output = destination / f"playback-{message_id}.mp4"
    if output.exists():
        raise FileExistsError(f"{output} already exists")
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(source.resolve())],
        check=True, capture_output=True, text=True,
    )
    streams = json.loads(probe.stdout)["streams"]
    videos = [s for s in streams if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")]
    if not videos:
        raise ValueError("The input has no video stream")
    video = videos[0]
    audios = [s for s in streams if s["codec_type"] == "audio"]
    args = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(source.resolve()),
            "-map", f"0:{video['index']}"]
    if video["codec_name"] == "h264" and video.get("pix_fmt") == "yuv420p":
        args += ["-c:v", "copy"]
    elif audio_only:
        raise ValueError("Video is not browser-compatible H.264; use full conversion or VLC")
    else:
        args += ["-c:v", "libx264", "-pix_fmt", "yuv420p",
                 "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2"]
    for i, audio in enumerate(audios):
        args += ["-map", f"0:{audio['index']}"]
        args += [f"-c:a:{i}", "copy"] if audio["codec_name"] == "aac" and audio["channels"] <= 2 else [f"-c:a:{i}", "aac", f"-ac:a:{i}", "2", f"-b:a:{i}", "192k"]
    with tempfile.TemporaryDirectory(dir=destination) as temporary:
        prepared = Path(temporary) / output.name
        subprocess.run([*args, "-movflags", "+faststart", str(prepared)], check=True)
        with prepared.open("rb") as source_file, output.open("xb") as output_file:
            try:
                shutil.copyfileobj(source_file, output_file)
            except BaseException:
                output_file.close()
                output.unlink()
                raise
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("message_id", type=int)
    parser.add_argument("--output-dir", type=Path, default=Path("."))
    parser.add_argument("--audio-only", action="store_true", help="Never re-encode video")
    options = parser.parse_args()
    if options.message_id <= 0:
        parser.error("message_id must be positive")
    try:
        print(prepare(options.source, options.message_id, options.output_dir, options.audio_only))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Could not prepare playback copy: {error}\n")
