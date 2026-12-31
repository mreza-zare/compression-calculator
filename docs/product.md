# Product

Status: current. Setup and commands live in the [README](../README.md); math and module structure live in [architecture.md](architecture.md); routing lives in [index.md](index.md).

## Purpose and audience

`compression-calculator` estimates the compressed output size of video and standalone audio files before running long encodes, and **improves its own accuracy over time** from real completed encode outcomes.

Audience:
- Operators planning disk space and compression batches (including users of `media-archive-compressor`).
- AI agents and scripts estimating archive savings programmatically via `--json`.

## Scope

**In scope (implemented):**
- Size estimation + uncertainty intervals (`low_mb`, `est_mb`, `high_mb`) across `WHITEBOARD_FAINT`, `TALKING_HEAD`, `ROOM_MIXED`, `SCREEN_SHARE`, `COPY_VIDEO`, `MP3_64K_MONO`, and `SKIP`.
- Sample-anchored estimation (when a `3×5s` probe bitrate is supplied) and unsampled fallback estimation.
- Empirical self-calibration from real completed results (`import-mac`, `import-audio`, `record`, `calibrate`).
- Accuracy reporting (`accuracy`: MAE, MAPE, signed bias, and `P10–P90` interval hit rate comparing baseline priors vs. calibrated model).
- Optional direct file probing (`--file` via `ffprobe`).
- Deduplicated, anonymized local ledger (`obs_id` SHA-1 hashes; filenames and paths are stripped on import).

**Out of scope:**
- Actually encoding media files or editing originals.
- Heavy ML dependencies (`scikit-learn`, `torch`, `numpy`).
- Uploading telemetry or committing local calibration ledgers to Git.

## Observable rules

- **Empirical v2 priors:** default cold-start parameters (`version = 2`: `0.70` short-clip `3×5s` GOP bias, `crf_step = 6.5`, `fps_exp = 0.35`, refined `COPY_VIDEO` & unsampled `base_ratio`s) are grounded in 106 anonymized real-world encodes (~7.1% cold-start MAPE, ~6.9% calibrated MAPE).
- **Zero/empty safety:** `orig_mb == 0`, `duration_s == 0`, or `SKIP` return safe non-negative outputs with no division-by-zero errors.
- **Idempotency & override fidelity:** re-importing the same `state.json` or `audio_report.csv` skips duplicates by `obs_id`; overridden presets (`preset_overrides`) discard stale plan `target_fps`/`target_crf`, and videos whose `sample_3x5_parts` is empty (`[]`) are routed to unsampled buckets rather than polluting `:sample` buckets.
- **Cross-profile isolation:** calibrating `COPY_VIDEO` or `MP3_64K_MONO` never modifies re-encode video buckets, and sample-anchored observations calibrate separately from unsampled observations (`<PROFILE>:sample` vs `<PROFILE>`).
- **Outlier protection:** log-ratios are winsorized to `[-1.10, +1.10]` (`~0.33×` to `~3.0×`), summarized by median, and shrunk toward priors via `n / (n + 5)`.
- **Uncertainty bounds:** `0 <= low_mb <= est_mb <= high_mb` always holds; empirical `P10`/`P90` bands blend in smoothly once a bucket has `>= 4` observations.

## Limitations

- CRF is perceptual-quality-based, so unsampled estimates have wider uncertainty than sample-anchored (`3×5s`) estimates.
- `accuracy` currently evaluates in-sample fit unless evaluated on a held-out split (as tested in `tests/test_calculator.py`).
- No GUI is bundled; CLI (`--json`), MCP `stdio` server (`mcp_server.py`), and direct Python imports are the primary interfaces.
