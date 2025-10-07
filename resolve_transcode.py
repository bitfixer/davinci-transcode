#!/usr/bin/env python3
import os
import sys
import shlex
import subprocess
import re
from tqdm import tqdm

VIDEO_EXTS = {'.mp4', '.mov', '.mkv', '.avi', '.m4v', '.mts'}

# ---------- Helper Functions ----------

def get_duration(file_path):
    """Get video duration in seconds using ffprobe."""
    cmd = f'ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 {shlex.quote(file_path)}'
    result = subprocess.run(shlex.split(cmd), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return float(result.stdout.strip())

def generate_ffmpeg_cmd(input_path, output_path, codec):
    """Return FFmpeg command for import codec (FFV1 or DNxHR)."""
    if codec == 'ffv1':
        return (
            f'ffmpeg -y -i {shlex.quote(input_path)} '
            f'-c:v ffv1 -level 3 -g 1 '
            f'-c:a pcm_s16le -threads 12 {shlex.quote(output_path)}'
        )
    elif codec == 'dnxhr':
        return (
            f'ffmpeg -y -i {shlex.quote(input_path)} '
            f'-c:v dnxhd -profile:v dnxhr_hqx -pix_fmt yuv422p10le '
            f'-c:a pcm_s16le {shlex.quote(output_path)}'
        )
    else:
        raise ValueError(f"Unsupported codec: {codec}")

def generate_youtube_cmd(input_path, output_path):
    """FFmpeg command for YouTube-friendly H.264."""
    return (
        f'ffmpeg -y -i {shlex.quote(input_path)} '
        f'-c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p '
        f'-movflags +faststart '
        f'-c:a aac -b:a 192k {shlex.quote(output_path)}'
    )

def run_ffmpeg_with_progress(cmd, duration, pbar):
    """Run FFmpeg while updating tqdm progress bar by parsing time= from stderr."""
    time_re = re.compile(r'time=(\d+):(\d+):(\d+).(\d+)')
    proc = subprocess.Popen(shlex.split(cmd), stderr=subprocess.PIPE, universal_newlines=True)

    while True:
        line = proc.stderr.readline()
        if not line:
            break
        m = time_re.search(line)
        if m:
            h, m_, s, cs = map(int, m.groups())
            elapsed = h*3600 + m_*60 + s + cs/100
            elapsed = min(elapsed, duration)
            pbar.n = pbar.start + elapsed
            pbar.refresh()

    proc.wait()
    pbar.n = pbar.start + duration
    pbar.refresh()
    return proc.returncode == 0

# ---------- Main Pipeline ----------

def main():
    if len(sys.argv) < 2:
        print("Usage: resolve_auto_transcode_progress.py <folder> [ffv1|dnxhr]")
        sys.exit(1)

    folder = os.path.abspath(sys.argv[1])
    codec = sys.argv[2].lower() if len(sys.argv) > 2 else 'ffv1'
    if codec not in ('ffv1', 'dnxhr'):
        print("Codec must be 'ffv1' or 'dnxhr'")
        sys.exit(1)

    transcoded_dir = os.path.join(folder, 'transcoded')
    export_dir = os.path.join(folder, 'export')
    youtube_dir = os.path.join(folder, 'youtube')

    os.makedirs(transcoded_dir, exist_ok=True)
    os.makedirs(export_dir, exist_ok=True)
    os.makedirs(youtube_dir, exist_ok=True)

    # ---------- Prepare import files ----------
    import_jobs = []
    total_duration = 0.0
    for entry in os.scandir(folder):
        if not entry.is_file():
            continue
        ext = os.path.splitext(entry.name)[1].lower()
        if ext not in VIDEO_EXTS:
            continue
        input_path = entry.path
        base_name = os.path.splitext(entry.name)[0]
        output_path = os.path.join(transcoded_dir, f"{base_name}_{codec}.mov")
        if not os.path.exists(output_path):
            duration = get_duration(input_path)
            total_duration += duration
            import_jobs.append((input_path, output_path, duration))

    # ---------- Transcode import files ----------
    print(f"\n=== Import Transcode Stage ({codec}) ===")
    with tqdm(total=total_duration, unit="s", dynamic_ncols=True, desc="Import Progress") as pbar:
        for input_path, output_path, duration in import_jobs:
            pbar.start = pbar.n
            cmd = generate_ffmpeg_cmd(input_path, output_path, codec)
            run_ffmpeg_with_progress(cmd, duration, pbar)

    # ---------- Prepare export files ----------
    export_jobs = []
    total_duration_export = 0.0
    for entry in os.scandir(export_dir):
        if not entry.is_file():
            continue
        ext = os.path.splitext(entry.name)[1].lower()
        if ext not in VIDEO_EXTS:
            continue
        input_path = entry.path
        base_name = os.path.splitext(entry.name)[0]
        output_path = os.path.join(youtube_dir, f"{base_name}_yt.mp4")
        if not os.path.exists(output_path):
            duration = get_duration(input_path)
            total_duration_export += duration
            export_jobs.append((input_path, output_path, duration))

    # ---------- Transcode export files ----------
    if export_jobs:
        print(f"\n=== Export to YouTube Stage ===")
        with tqdm(total=total_duration_export, unit="s", dynamic_ncols=True, desc="YouTube Progress") as pbar:
            for input_path, output_path, duration in export_jobs:
                pbar.start = pbar.n
                cmd = generate_youtube_cmd(input_path, output_path)
                run_ffmpeg_with_progress(cmd, duration, pbar)

    print("\ndone.")

if __name__ == "__main__":
    main()
