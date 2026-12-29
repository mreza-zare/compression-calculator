"""MCP stdio server for compression-calculator."""

import sys
from pathlib import Path
from typing import Optional

from mcp.server.fastmcp import FastMCP

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from estimator import calibrate_model, estimate_size as _estimate_size, evaluate_accuracy
from importers import import_mac_audio_csv, import_mac_video_plan_state, make_obs_id
from models import ALL_PROFILES, EstimateRequest, ModelParams, Observation
from probe import probe_media_specs
from store import append_observations, load_model, load_observations, reset_store, save_model

mcp = FastMCP(
    "compression-calculator",
    instructions=(
        "Estimate compressed media output sizes (with calibrated P10-P90 uncertainty bands) "
        "and self-calibrate from real completed encodes. Works seamlessly alongside "
        "meeting-silence-tool, media-archive-compressor, and thermal-guard: "
        "import DONE results with import_mac_video_results or import_mac_audio_results "
        "(all filenames/paths are stripped into SHA-1 obs_ids)."
    ),
)


def _dir(data_dir: Optional[str]) -> Optional[Path]:
    return Path(data_dir) if data_dir else None


@mcp.tool()
def estimate_size(
    profile: str,
    file_path: Optional[str] = None,
    orig_mb: float = 0.0,
    duration_s: float = 0.0,
    src_v_codec: str = "h264",
    src_fps: float = 24.0,
    src_v_kbps: float = 0.0,
    src_a_codec: str = "aac",
    src_a_ch: int = 2,
    src_a_kbps: float = 128.0,
    audio_action: str = "",
    target_fps: Optional[float] = None,
    target_crf: Optional[float] = None,
    sample_kbps: Optional[float] = None,
    sample_crf: Optional[float] = None,
    sample_fps: Optional[float] = None,
    flat_ratio: Optional[float] = None,
    white_ratio: Optional[float] = None,
    data_dir: Optional[str] = None,
) -> dict:
    """Estimate output size and uncertainty range from either file_path (ffprobe) or explicit specs."""
    model = load_model(_dir(data_dir))
    if file_path:
        req = probe_media_specs(
            Path(file_path),
            profile=profile,
            sample_kbps=sample_kbps,
            sample_crf=sample_crf,
            sample_fps=sample_fps,
        )
    else:
        req = EstimateRequest(
            profile=profile,
            orig_mb=orig_mb,
            duration_s=duration_s,
            src_v_codec=src_v_codec,
            src_fps=src_fps,
            src_v_kbps=src_v_kbps,
            src_a_codec=src_a_codec,
            src_a_ch=src_a_ch,
            src_a_kbps=src_a_kbps,
            audio_action=audio_action,
            target_fps=target_fps,
            target_crf=target_crf,
            sample_kbps=sample_kbps,
            sample_crf=sample_crf,
            sample_fps=sample_fps,
            flat_ratio=flat_ratio,
            white_ratio=white_ratio,
        )
    return _estimate_size(req, model).to_dict()


@mcp.tool()
def record_observation(
    profile: str,
    orig_mb: float,
    actual_mb: float,
    duration_s: float,
    src_v_codec: str = "h264",
    src_fps: float = 24.0,
    src_v_kbps: float = 0.0,
    src_a_codec: str = "aac",
    src_a_ch: int = 2,
    src_a_kbps: float = 128.0,
    sample_kbps: Optional[float] = None,
    sample_crf: Optional[float] = None,
    sample_fps: Optional[float] = None,
    data_dir: Optional[str] = None,
) -> dict:
    """Record one completed encode result (anonymized) and immediately recalibrate the model."""
    if profile not in ALL_PROFILES:
        raise ValueError(f"Unsupported profile '{profile}'. Allowed: {sorted(ALL_PROFILES)}")
    dd = _dir(data_dir)
    obs = Observation(
        obs_id=make_obs_id("manual", f"{profile}:{orig_mb:.2f}:{actual_mb:.2f}:{duration_s:.2f}"),
        profile=profile,
        orig_mb=orig_mb,
        actual_mb=actual_mb,
        duration_s=duration_s,
        src_v_codec=src_v_codec,
        src_fps=src_fps,
        src_v_kbps=src_v_kbps,
        src_a_codec=src_a_codec,
        src_a_ch=src_a_ch,
        src_a_kbps=src_a_kbps,
        sample_kbps=sample_kbps,
        sample_crf=sample_crf,
        sample_fps=sample_fps,
        source="manual",
    )
    added, dup = append_observations([obs], dd)
    model = calibrate_model(load_observations(dd))
    save_model(model, dd)
    return {"added": added, "duplicates": dup, "total_observations": model.total_observations}


@mcp.tool()
def import_mac_video_results(
    plan_json: str,
    state_json: str,
    data_dir: Optional[str] = None,
) -> dict:
    """Import anonymized DONE video results from media-archive-compressor and recalibrate."""
    dd = _dir(data_dir)
    obs = import_mac_video_plan_state(Path(plan_json), Path(state_json))
    added, dup = append_observations(obs, dd)
    model = calibrate_model(load_observations(dd))
    save_model(model, dd)
    return {"imported": added, "duplicates": dup, "total_observations": model.total_observations}


@mcp.tool()
def import_mac_audio_results(
    csv_path: str,
    data_dir: Optional[str] = None,
) -> dict:
    """Import anonymized DONE audio results from media-archive-compressor audio_report.csv and recalibrate."""
    dd = _dir(data_dir)
    obs = import_mac_audio_csv(Path(csv_path))
    added, dup = append_observations(obs, dd)
    model = calibrate_model(load_observations(dd))
    save_model(model, dd)
    return {"imported": added, "duplicates": dup, "total_observations": model.total_observations}


@mcp.tool()
def calibrate(shrinkage_k: float = 5.0, data_dir: Optional[str] = None) -> dict:
    """Recalibrate model parameters from all stored observations using Bayesian shrinkage."""
    dd = _dir(data_dir)
    model = calibrate_model(load_observations(dd), shrinkage_k=shrinkage_k)
    save_model(model, dd)
    return model.to_dict()


@mcp.tool()
def get_accuracy(data_dir: Optional[str] = None) -> dict:
    """Compare baseline prior vs calibrated accuracy (MAE, MAPE, signed bias, P10-P90 hit rate)."""
    dd = _dir(data_dir)
    obs = load_observations(dd)
    return {
        "prior": evaluate_accuracy(obs, ModelParams()),
        "calibrated": evaluate_accuracy(obs, load_model(dd)),
    }


@mcp.tool()
def get_stats(data_dir: Optional[str] = None) -> dict:
    """Return total stored observations and calibrated bucket parameters."""
    dd = _dir(data_dir)
    obs = load_observations(dd)
    model = load_model(dd)
    active = {k: v for k, v in model.buckets.items() if v.get("n", 0) > 0}
    return {"total_observations": len(obs), "calibrated_buckets": active}


@mcp.tool()
def reset_data(confirm: bool = False, data_dir: Optional[str] = None) -> dict:
    """Delete local observations and calibrated model (requires confirm=True)."""
    if not confirm:
        return {"reset": False, "reason": "Pass confirm=True to delete local calibration data."}
    reset_store(_dir(data_dir))
    return {"reset": True}


if __name__ == "__main__":
    mcp.run(transport="stdio")
