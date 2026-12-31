"""Data models and baseline physics/codec priors for compression-calculator."""

from dataclasses import asdict, dataclass, field
from typing import Dict, Optional

VIDEO_PROFILES = {
    "WHITEBOARD_FAINT": {"fps": 15.0, "crf": 26.0, "base_ratio": 0.22, "prior_band": 0.35},
    "TALKING_HEAD": {"fps": 15.0, "crf": 27.0, "base_ratio": 0.34, "prior_band": 0.35},
    "ROOM_MIXED": {"fps": 10.0, "crf": 28.0, "base_ratio": 0.22, "prior_band": 0.38},
    "SCREEN_SHARE": {"fps": 10.0, "crf": 28.0, "base_ratio": 0.22, "prior_band": 0.40},
}

ALL_PROFILES = {
    *VIDEO_PROFILES.keys(),
    "COPY_VIDEO",
    "SKIP",
    "MP3_64K_MONO",
}

AUDIO_MODES = {"NONE", "COPY", "AAC_96K_MONO", "MP3_64K_MONO"}


@dataclass
class EstimateRequest:
    profile: str
    orig_mb: float
    duration_s: float
    src_v_codec: str = ""
    src_fps: float = 0.0
    src_v_kbps: float = 0.0
    src_a_codec: str = ""
    src_a_ch: int = 0
    src_a_kbps: float = 0.0
    audio_action: str = ""  # Optional explicit override: NONE | COPY | AAC_96K_MONO | MP3_64K_MONO
    target_fps: Optional[float] = None
    target_crf: Optional[float] = None
    sample_kbps: Optional[float] = None
    sample_crf: Optional[float] = None
    sample_fps: Optional[float] = None
    flat_ratio: Optional[float] = None
    white_ratio: Optional[float] = None

    def validate(self) -> None:
        if self.profile not in ALL_PROFILES:
            raise ValueError(f"Unsupported profile '{self.profile}'. Allowed: {sorted(ALL_PROFILES)}")
        if self.orig_mb < 0:
            raise ValueError("orig_mb must be >= 0")
        if self.duration_s < 0:
            raise ValueError("duration_s must be >= 0")


@dataclass
class EstimateResult:
    profile: str
    audio_action: str
    used_sample: bool
    est_video_mb: float
    est_audio_mb: float
    est_mb: float
    low_mb: float
    high_mb: float
    saved_mb: float
    saved_pct: float
    confidence: str
    sample_count: int
    bias_applied: float

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Observation:
    obs_id: str
    profile: str
    orig_mb: float
    actual_mb: float
    duration_s: float
    src_v_codec: str = ""
    src_fps: float = 0.0
    src_v_kbps: float = 0.0
    src_a_codec: str = ""
    src_a_ch: int = 0
    src_a_kbps: float = 0.0
    audio_action: str = ""
    target_fps: Optional[float] = None
    target_crf: Optional[float] = None
    sample_kbps: Optional[float] = None
    sample_crf: Optional[float] = None
    sample_fps: Optional[float] = None
    flat_ratio: Optional[float] = None
    white_ratio: Optional[float] = None
    source: str = "manual"

    def to_request(self) -> EstimateRequest:
        return EstimateRequest(
            profile=self.profile,
            orig_mb=self.orig_mb,
            duration_s=self.duration_s,
            src_v_codec=self.src_v_codec,
            src_fps=self.src_fps,
            src_v_kbps=self.src_v_kbps,
            src_a_codec=self.src_a_codec,
            src_a_ch=self.src_a_ch,
            src_a_kbps=self.src_a_kbps,
            audio_action=self.audio_action,
            target_fps=self.target_fps,
            target_crf=self.target_crf,
            sample_kbps=self.sample_kbps,
            sample_crf=self.sample_crf,
            sample_fps=self.sample_fps,
            flat_ratio=self.flat_ratio,
            white_ratio=self.white_ratio,
        )

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class BucketParams:
    bias: float = 1.0
    low_mult: float = 0.75
    high_mult: float = 1.25
    n: int = 0


def default_buckets() -> Dict[str, dict]:
    buckets: Dict[str, dict] = {
        "COPY_VIDEO": asdict(BucketParams(bias=1.018, low_mult=0.985, high_mult=1.035, n=0)),
        "MP3_64K_MONO": asdict(BucketParams(bias=1.01, low_mult=0.97, high_mult=1.05, n=0)),
    }
    for name, spec in VIDEO_PROFILES.items():
        b = spec["prior_band"]
        buckets[name] = asdict(BucketParams(bias=1.0, low_mult=round(1.0 - b, 4), high_mult=round(1.0 + b, 4), n=0))
        # Short 3x5s probe clips include extra I-frame/GOP overhead (~0.70x on full keyint=20s encodes)
        buckets[f"{name}:sample"] = asdict(BucketParams(bias=0.70, low_mult=0.70, high_mult=1.28, n=0))
    return buckets


@dataclass
class ModelParams:
    version: int = 2
    shrinkage_k: float = 5.0
    crf_step: float = 6.5
    fps_exp: float = 0.35
    total_observations: int = 0
    buckets: Dict[str, dict] = field(default_factory=default_buckets)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ModelParams":
        merged = default_buckets()
        for k, v in (data.get("buckets") or {}).items():
            if isinstance(v, dict):
                merged[k] = {**merged.get(k, asdict(BucketParams())), **v}
        return cls(
            version=int(data.get("version") or 2),
            shrinkage_k=float(data.get("shrinkage_k") or 5.0),
            crf_step=float(data.get("crf_step") or 6.5),
            fps_exp=float(data.get("fps_exp") or 0.35),
            total_observations=int(data.get("total_observations") or 0),
            buckets=merged,
        )
