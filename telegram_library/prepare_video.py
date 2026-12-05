"""Prepare an optional browser-compatible MP4 with local FFmpeg."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile


def prepare(source: Path, message_id: int, destination: Path) -> Path:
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
    audio = next((s for s in streams if s["codec_type"] == "audio"), None)
    args = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(source.resolve()),
            "-map", f"0:{video['index']}"]
    if video["codec_name"] == "h264" and video.get("pix_fmt") == "yuv420p":
        args += ["-c:v", "copy"]
    else:
        args += ["-c:v", "libx264", "-pix_fmt", "yuv420p",
                 "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2"]
    if audio:
        args += ["-map", f"0:{audio['index']}"]
        args += ["-c:a", "copy"] if audio["codec_name"] == "aac" and audio["channels"] <= 2 else [
            "-c:a", "aac", "-ac", "2",
        ]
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
    options = parser.parse_args()
    if options.message_id <= 0:
        parser.error("message_id must be positive")
    try:
        print(prepare(options.source, options.message_id, options.output_dir))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Could not prepare playback copy: {error}\n")
