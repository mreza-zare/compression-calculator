"""Optional ffprobe helper to build EstimateRequest directly from a local media file."""

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from models import EstimateRequest


def _ffprobe_bin() -> str:
    env = os.environ.get("CC_FFPROBE")
    if env:
        return env
    return shutil.which("ffprobe") or "ffprobe"


def _parse_fps(rate_str: str) -> float:
    if not rate_str or "/" not in rate_str:
        try:
            return float(rate_str or 0.0)
        except ValueError:
            return 0.0
    n, d = rate_str.split("/", 1)
    try:
        nf, df = float(n), float(d)
        return nf / df if df else 0.0
    except ValueError:
        return 0.0


def probe_media_specs(
    path: Path,
    profile: str,
    ffprobe: Optional[str] = None,
    sample_kbps: Optional[float] = None,
    sample_crf: Optional[float] = None,
    sample_fps: Optional[float] = None,
) -> EstimateRequest:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Media file not found: {p}")
    bin_path = ffprobe or _ffprobe_bin()
    res = subprocess.run(
        [bin_path, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(p)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed ({res.returncode}): {res.stderr.strip()[:160]}")
    data = json.loads(res.stdout)
    streams = data.get("streams", [])
    fmt = data.get("format", {})
    size_mb = p.stat().st_size / 1048576.0
    dur_s = float(fmt.get("duration") or 0.0)
    total_kbps = float(fmt.get("bit_rate") or 0.0) / 1000.0
    if total_kbps <= 0 and dur_s > 0:
        total_kbps = (p.stat().st_size * 8.0) / dur_s / 1000.0

    v = next((s for s in streams if s.get("codec_type") == "video" and s.get("disposition", {}).get("attached_pic", 0) == 0), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    a_kbps = (float(a["bit_rate"]) / 1000.0) if (a and a.get("bit_rate")) else (128.0 if a else 0.0)
    v_kbps = (float(v["bit_rate"]) / 1000.0) if (v and v.get("bit_rate")) else max(0.0, total_kbps - a_kbps)
    fps = _parse_fps((v.get("avg_frame_rate") or v.get("r_frame_rate") or "0/1") if v else "0/1")

    return EstimateRequest(
        profile=profile,
        orig_mb=size_mb,
        duration_s=dur_s,
        src_v_codec=str(v.get("codec_name") or "").lower() if v else "",
        src_fps=fps,
        src_v_kbps=v_kbps if v else 0.0,
        src_a_codec=str(a.get("codec_name") or "").lower() if a else "",
        src_a_ch=int(a.get("channels") or 0) if a else 0,
        src_a_kbps=a_kbps,
        sample_kbps=sample_kbps,
        sample_crf=sample_crf,
        sample_fps=sample_fps,
    )
