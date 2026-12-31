"""Physics-first, sample-anchored, empirically self-calibrating compression size estimator."""

import math
import statistics
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

from models import (
    VIDEO_PROFILES,
    EstimateRequest,
    EstimateResult,
    ModelParams,
    Observation,
    default_buckets,
)

BITS_PER_MB = 8.0 * 1048576.0
LOG_CLIP = 1.10  # winsorize extreme outliers (~0.33x to ~3.0x)


def _codec_factor(codec: str) -> float:
    c = (codec or "").lower()
    if c in ("hevc", "h265", "av1", "vp9"):
        return 1.35
    if c in ("mpeg4", "msmpeg4v3", "wmv2", "wmv3", "mpeg2video", "flv1"):
        return 0.65
    return 1.0


def _content_factor(flat_ratio: Optional[float], white_ratio: Optional[float]) -> float:
    if flat_ratio is None:
        return 1.0
    if flat_ratio >= 0.70:
        return 0.80
    if flat_ratio <= 0.30:
        return 1.15
    if white_ratio is not None and white_ratio >= 0.40:
        return 0.90
    return 1.0


def infer_audio_action(req: EstimateRequest) -> str:
    if req.profile == "MP3_64K_MONO":
        return "MP3_64K_MONO"
    if req.profile == "SKIP":
        return "COPY" if req.src_a_ch > 0 else "NONE"
    if req.audio_action:
        return req.audio_action.upper()
    if req.src_a_ch == 0:
        return "NONE"
    codec = (req.src_a_codec or "").lower()
    if (req.src_a_ch == 1 and 0 < req.src_a_kbps <= 98.0) or (codec in ("opus", "vorbis") and 0 < req.src_a_kbps <= 98.0):
        return "COPY"
    return "AAC_96K_MONO"


def _bucket_key(req: EstimateRequest) -> Tuple[str, bool]:
    if req.profile in VIDEO_PROFILES and req.sample_kbps and req.sample_kbps > 0:
        return f"{req.profile}:sample", True
    return req.profile, False


def _confidence_label(n: int, used_sample: bool) -> str:
    if n == 0:
        return "prior-sample" if used_sample else "prior"
    if used_sample and n >= 10:
        return "high"
    if n >= 20:
        return "high"
    if n >= 6:
        return "medium"
    return "low"


def _estimate_raw_components(req: EstimateRequest, model: ModelParams) -> Tuple[float, float, str, bool, str]:
    """Return uncalibrated (video_mb, audio_mb, audio_action, used_sample, bucket_key)."""
    audio_act = infer_audio_action(req)
    dur = max(0.0, float(req.duration_s))

    if audio_act == "NONE" or dur <= 0:
        a_mb = 0.0
    elif audio_act == "COPY":
        a_kbps = max(0.0, float(req.src_a_kbps))
        a_mb = (a_kbps * 1000.0 * dur) / BITS_PER_MB
    elif audio_act == "MP3_64K_MONO":
        a_mb = (64.0 * 1000.0 * dur) / BITS_PER_MB
    else:  # AAC_96K_MONO
        a_mb = (96.0 * 1000.0 * dur) / BITS_PER_MB

    if req.profile == "MP3_64K_MONO":
        return 0.0, a_mb, audio_act, False, "MP3_64K_MONO"

    if req.profile == "SKIP":
        return max(0.0, req.orig_mb - a_mb), a_mb, audio_act, False, "SKIP"

    if req.profile == "COPY_VIDEO":
        src_v_kbps = max(0.0, float(req.src_v_kbps))
        if src_v_kbps <= 0 and dur > 0 and req.orig_mb > 0:
            est_src_a = (max(0.0, float(req.src_a_kbps)) * 1000.0 * dur) / BITS_PER_MB
            v_mb = max(0.0, req.orig_mb - est_src_a)
        else:
            v_mb = (src_v_kbps * 1000.0 * dur) / BITS_PER_MB
        return v_mb, a_mb, audio_act, False, "COPY_VIDEO"

    # Re-encoding video profiles
    spec = VIDEO_PROFILES[req.profile]
    target_crf = float(req.target_crf) if req.target_crf is not None else spec["crf"]
    if req.target_fps is not None and req.target_fps > 0:
        t_fps = float(req.target_fps)
    elif req.src_fps > 0:
        t_fps = min(spec["fps"], float(req.src_fps))
    else:
        t_fps = spec["fps"]

    bkey, used_sample = _bucket_key(req)
    if used_sample and dur > 0:
        s_crf = float(req.sample_crf) if req.sample_crf is not None else 28.0
        s_fps = float(req.sample_fps) if (req.sample_fps and req.sample_fps > 0) else min(10.0, req.src_fps or 10.0)
        crf_factor = 2.0 ** ((s_crf - target_crf) / max(model.crf_step, 1.0))
        fps_factor = (t_fps / max(s_fps, 1.0)) ** model.fps_exp
        est_v_kbps = float(req.sample_kbps) * crf_factor * fps_factor
        v_mb = (est_v_kbps * 1000.0 * dur) / BITS_PER_MB
        return v_mb, a_mb, audio_act, True, bkey

    # Unsampled fallback
    src_v_kbps = max(0.0, float(req.src_v_kbps))
    if src_v_kbps <= 0 and dur > 0 and req.orig_mb > 0:
        est_src_a_mb = (max(0.0, float(req.src_a_kbps)) * 1000.0 * dur) / BITS_PER_MB
        raw_v_mb = max(0.0, req.orig_mb - est_src_a_mb)
    else:
        raw_v_mb = (src_v_kbps * 1000.0 * dur) / BITS_PER_MB

    fps_ratio = (t_fps / max(req.src_fps, 1.0)) ** 0.35 if req.src_fps > 0 else 1.0
    fps_ratio = max(0.65, min(1.15, fps_ratio))
    ratio = spec["base_ratio"] * _codec_factor(req.src_v_codec) * _content_factor(req.flat_ratio, req.white_ratio) * fps_ratio
    v_mb = raw_v_mb * ratio
    return v_mb, a_mb, audio_act, False, bkey


def estimate_size(req: EstimateRequest, model: Optional[ModelParams] = None) -> EstimateResult:
    """Estimate output size and uncertainty range for one file."""
    req.validate()
    m = model or ModelParams()
    if req.profile == "SKIP" or req.duration_s == 0 or req.orig_mb == 0:
        orig = round(max(0.0, req.orig_mb), 2)
        return EstimateResult(
            profile=req.profile,
            audio_action=infer_audio_action(req),
            used_sample=False,
            est_video_mb=orig if req.profile != "MP3_64K_MONO" else 0.0,
            est_audio_mb=orig if req.profile == "MP3_64K_MONO" else 0.0,
            est_mb=orig,
            low_mb=orig,
            high_mb=orig,
            saved_mb=0.0,
            saved_pct=0.0,
            confidence="exact" if req.profile == "SKIP" else "prior",
            sample_count=0,
            bias_applied=1.0,
        )

    raw_v, raw_a, audio_act, used_sample, bkey = _estimate_raw_components(req, m)
    b = m.buckets.get(bkey, {"bias": 1.0, "low_mult": 0.75, "high_mult": 1.25, "n": 0})
    bias = float(b.get("bias", 1.0))
    n = int(b.get("n", 0))
    low_mult = float(b.get("low_mult", 0.75))
    high_mult = float(b.get("high_mult", 1.25))

    if req.profile == "MP3_64K_MONO":
        est_v, est_a = 0.0, raw_a * bias
    elif req.profile == "COPY_VIDEO":
        est_v, est_a = raw_v * bias, raw_a * bias
    else:
        est_v, est_a = raw_v * bias, raw_a

    est_mb = max(0.0, est_v + est_a)
    low_mb = max(0.0, min(est_mb, est_mb * low_mult))
    high_mb = max(est_mb, est_mb * high_mult)
    saved_mb = req.orig_mb - est_mb
    saved_pct = (saved_mb / req.orig_mb * 100.0) if req.orig_mb > 0 else 0.0

    return EstimateResult(
        profile=req.profile,
        audio_action=audio_act,
        used_sample=used_sample,
        est_video_mb=round(est_v, 2),
        est_audio_mb=round(est_a, 2),
        est_mb=round(est_mb, 2),
        low_mb=round(low_mb, 2),
        high_mb=round(high_mb, 2),
        saved_mb=round(saved_mb, 2),
        saved_pct=round(saved_pct, 1),
        confidence=_confidence_label(n, used_sample),
        sample_count=n,
        bias_applied=round(bias, 4),
    )


def _percentile(sorted_vals: List[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * p
    lo = math.floor(k)
    hi = math.ceil(k)
    if lo == hi:
        return sorted_vals[int(k)]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


def calibrate_model(observations: List[Observation], shrinkage_k: float = 5.0) -> ModelParams:
    """Fit per-bucket multiplicative bias and P10/P90 uncertainty bands with shrinkage."""
    prior_model = ModelParams(shrinkage_k=max(0.5, float(shrinkage_k)))
    buckets = default_buckets()
    grouped: Dict[str, List[float]] = defaultdict(list)

    for obs in observations:
        if obs.profile == "SKIP" or obs.actual_mb <= 0 or obs.duration_s <= 0 or obs.orig_mb <= 0:
            continue
        req = obs.to_request()
        try:
            req.validate()
        except ValueError:
            continue
        raw_v, raw_a, _, _, bkey = _estimate_raw_components(req, prior_model)
        if bkey == "COPY_VIDEO" or bkey == "MP3_64K_MONO":
            raw_total = raw_v + raw_a
            if raw_total <= 0:
                continue
            ratio = obs.actual_mb / raw_total
        else:
            # Attribute residual to video component when audio is predictable
            est_v_actual = max(0.01, obs.actual_mb - raw_a)
            if raw_v <= 0:
                continue
            ratio = est_v_actual / raw_v
        if ratio <= 0:
            continue
        log_r = max(-LOG_CLIP, min(LOG_CLIP, math.log(ratio)))
        grouped[bkey].append(log_r)

    valid_total = 0
    for bkey, log_ratios in grouped.items():
        n = len(log_ratios)
        valid_total += n
        base = buckets.get(bkey, {"bias": 1.0, "low_mult": 0.75, "high_mult": 1.25, "n": 0})
        prior_bias_log = math.log(max(float(base["bias"]), 1e-6))
        med_r = statistics.median(log_ratios)
        w = n / (n + prior_model.shrinkage_k)
        shrunk_log = prior_bias_log * (1.0 - w) + med_r * w
        bias = max(0.25, min(3.5, math.exp(shrunk_log)))

        # Residual P10/P90 around the shrunk bias (blended with prior band when n is small)
        resids = sorted(math.exp(r - shrunk_log) for r in log_ratios)
        bw = min(1.0, n / (n + 4.0)) if n >= 4 else 0.0
        p10 = _percentile(resids, 0.10) if n >= 4 else float(base["low_mult"])
        p90 = _percentile(resids, 0.90) if n >= 4 else float(base["high_mult"])
        low_mult = float(base["low_mult"]) * (1.0 - bw) + p10 * bw
        high_mult = float(base["high_mult"]) * (1.0 - bw) + p90 * bw
        low_mult = max(0.25, min(1.0, low_mult))
        high_mult = max(1.0, min(3.5, high_mult))

        buckets[bkey] = {
            "bias": round(bias, 4),
            "low_mult": round(low_mult, 4),
            "high_mult": round(high_mult, 4),
            "n": n,
        }

    return ModelParams(
        version=prior_model.version,
        shrinkage_k=prior_model.shrinkage_k,
        crf_step=prior_model.crf_step,
        fps_exp=prior_model.fps_exp,
        total_observations=valid_total,
        buckets=buckets,
    )


def evaluate_accuracy(observations: List[Observation], model: ModelParams) -> dict:
    """Measure MAE, MAPE, signed bias, and interval coverage across observations."""
    rows_by_prof: Dict[str, List[Tuple[float, float, float, float]]] = defaultdict(list)
    all_rows: List[Tuple[float, float, float, float]] = []

    for obs in observations:
        if obs.profile == "SKIP" or obs.actual_mb <= 0 or obs.duration_s <= 0 or obs.orig_mb <= 0:
            continue
        res = estimate_size(obs.to_request(), model)
        tup = (obs.actual_mb, res.est_mb, res.low_mb, res.high_mb)
        rows_by_prof[obs.profile].append(tup)
        all_rows.append(tup)

    def _metrics(rows: List[Tuple[float, float, float, float]]) -> dict:
        if not rows:
            return {"count": 0, "mae_mb": 0.0, "mape_pct": 0.0, "signed_bias_pct": 0.0, "interval_hit_pct": 0.0}
        mae = sum(abs(e - a) for a, e, _, _ in rows) / len(rows)
        mape = sum(abs(e - a) / a * 100.0 for a, e, _, _ in rows) / len(rows)
        bias = sum((e - a) / a * 100.0 for a, e, _, _ in rows) / len(rows)
        hits = sum(1 for a, _, lo, hi in rows if lo <= a <= hi) / len(rows) * 100.0
        return {
            "count": len(rows),
            "mae_mb": round(mae, 2),
            "mape_pct": round(mape, 2),
            "signed_bias_pct": round(bias, 2),
            "interval_hit_pct": round(hits, 1),
        }

    return {
        "overall": _metrics(all_rows),
        "by_profile": {k: _metrics(v) for k, v in sorted(rows_by_prof.items())},
    }
