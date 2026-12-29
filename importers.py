"""Importers turning completed media encodes into anonymized Observation rows."""

import csv
import hashlib
import json
from pathlib import Path
from typing import List, Optional

from models import ALL_PROFILES, Observation


def make_obs_id(source: str, identity: str) -> str:
    return hashlib.sha1(f"{source}:{identity}".encode("utf-8")).hexdigest()[:16]


def _opt_float(val) -> Optional[float]:
    if val in (None, "", "None", "null"):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def import_mac_video_plan_state(plan_json: Path, state_json: Path) -> List[Observation]:
    """Import DONE videos from media-archive-compressor video_plan.json + state.json.

    Strips all filenames and file paths into deterministic SHA-1 obs_ids so local
    calibration ledgers never leak private archive information.
    """
    plan_data = json.loads(Path(plan_json).read_text(encoding="utf-8"))
    state_data = json.loads(Path(state_json).read_text(encoding="utf-8"))
    items = state_data.get("items", {})
    overrides = state_data.get("preset_overrides", {})

    out: List[Observation] = []
    for v in plan_data.get("videos", []):
        k = str(v.get("idx"))
        st = items.get(k, {})
        if st.get("status") != "DONE":
            continue
        actual_mb = _opt_float(st.get("actual_mb"))
        orig_mb = _opt_float(v.get("orig_mb"))
        dur_min = _opt_float(v.get("duration_min"))
        if not actual_mb or not orig_mb or not dur_min or actual_mb <= 0 or orig_mb <= 0 or dur_min <= 0:
            continue
        profile = str(overrides.get(k, v.get("preset", "")))
        if profile not in ALL_PROFILES or profile == "SKIP":
            continue
        ident = f"{v.get('idx')}:{orig_mb:.2f}:{dur_min:.2f}:{profile}"
        out.append(
            Observation(
                obs_id=make_obs_id("mac_video", ident),
                profile=profile,
                orig_mb=orig_mb,
                actual_mb=actual_mb,
                duration_s=dur_min * 60.0,
                src_v_codec=str(v.get("src_v_codec") or "").lower(),
                src_fps=float(v.get("src_fps") or 0.0),
                src_v_kbps=float(v.get("src_v_kbps") or 0.0),
                src_a_codec=str(v.get("src_a_codec") or "").lower(),
                src_a_ch=int(v.get("src_a_ch") or 0),
                src_a_kbps=float(v.get("src_a_kbps") or 0.0),
                audio_action=str(v.get("audio_action") or ""),
                target_fps=_opt_float(v.get("target_fps")),
                target_crf=_opt_float(v.get("target_crf")),
                sample_kbps=_opt_float(v.get("sample_3x5_kbps_crf28")),
                sample_crf=28.0 if _opt_float(v.get("sample_3x5_kbps_crf28")) else None,
                sample_fps=min(10.0, float(v.get("src_fps") or 10.0)) if _opt_float(v.get("sample_3x5_kbps_crf28")) else None,
                flat_ratio=_opt_float(v.get("flat_ratio")),
                white_ratio=_opt_float(v.get("white_ratio")),
                source="mac_video",
            )
        )
    return out


def import_mac_audio_csv(csv_path: Path) -> List[Observation]:
    """Import completed standalone MP3 64k mono encodes from audio_report.csv (anonymized)."""
    out: List[Observation] = []
    with Path(csv_path).open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row.get("status") != "DONE":
                continue
            orig_mb = _opt_float(row.get("orig_mb"))
            actual_mb = _opt_float(row.get("actual_mb"))
            dur_s = _opt_float(row.get("duration_s"))
            if not orig_mb or not actual_mb or not dur_s or actual_mb <= 0 or orig_mb <= 0 or dur_s <= 0:
                continue
            ident = f"{orig_mb:.2f}:{dur_s:.2f}:{row.get('codec','')}:{row.get('bitrate_kbps','')}"
            out.append(
                Observation(
                    obs_id=make_obs_id("mac_audio", ident),
                    profile="MP3_64K_MONO",
                    orig_mb=orig_mb,
                    actual_mb=actual_mb,
                    duration_s=dur_s,
                    src_a_codec=str(row.get("codec") or "").lower(),
                    src_a_ch=int(float(row.get("channels") or 0)),
                    src_a_kbps=float(row.get("bitrate_kbps") or 0.0),
                    audio_action="MP3_64K_MONO",
                    source="mac_audio",
                )
            )
    return out


def import_generic_jsonl(jsonl_path: Path) -> List[Observation]:
    """Import Observation objects from a generic JSONL file."""
    out: List[Observation] = []
    for i, line in enumerate(Path(jsonl_path).read_text(encoding="utf-8").splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        raw = json.loads(line)
        if "obs_id" not in raw:
            raw["obs_id"] = make_obs_id("generic", f"{i}:{raw.get('profile')}:{raw.get('orig_mb')}:{raw.get('actual_mb')}:{raw.get('duration_s')}")
        out.append(Observation(**raw))
    return out
