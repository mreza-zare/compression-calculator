# Architecture

Status: current. See [product.md](product.md) for rules and [README](../README.md) for usage; all docs are indexed in [index.md](index.md).

## Module layout

Pure Python standard library (zero required third-party packages; optional `ffprobe` for `--file`):

- [`models.py`](../models.py) — profile priors (`VIDEO_PROFILES`), validated dataclasses (`EstimateRequest`, `EstimateResult`, `Observation`, `BucketParams`, `ModelParams`).
- [`store.py`](../store.py) — atomic JSON/JSONL persistence (`_safe_replace` with Windows `PermissionError` retry) and `obs_id` deduplication.
- [`estimator.py`](../estimator.py) — physics/sample-anchored size estimator (`estimate_size`), robust empirical calibration (`calibrate_model`), and metric evaluation (`evaluate_accuracy`).
- [`importers.py`](../importers.py) — anonymized adapters for `media-archive-compressor` (`import_mac_video_plan_state`, `import_mac_audio_csv`) and generic JSONL (`import_generic_jsonl`), handling `preset_overrides` (clearing stale plan `target_fps`/`target_crf`) and empty `sample_3x5_parts` (routing skipped probes to unsampled buckets).
- [`probe.py`](../probe.py) — optional `ffprobe` subprocess wrapper (`probe_media_specs`, never `shell=True`).
- [`cli.py`](../cli.py) — `argparse` interface (`estimate`, `record`, `import-mac`, `import-audio`, `calibrate`, `accuracy`, `stats`, `reset`).
- [`mcp_server.py`](../mcp_server.py) — optional `FastMCP("compression-calculator")` `stdio` server exposing 8 tools (`requirements-mcp.txt`).
- [`tests/test_calculator.py`](../tests/test_calculator.py) — isolated `unittest` suite.

## Estimation & calibration math

1. **Audio component:** `COPY` uses source audio kbps; `MP3_64K_MONO` uses `64 kbps`; `AAC_96K_MONO` uses `96 kbps`; `NONE` uses `0`.
2. **Video component (v2 empirical priors, `version = 2`):**
   - `COPY_VIDEO`: source video kbps + target audio kbps, scaled by calibrated container overhead bucket `COPY_VIDEO` (prior `1.018`, band `0.985–1.035`).
   - Sample-anchored re-encode (`<PROFILE>:sample`): `sample_kbps * 2^((sample_crf - target_crf) / crf_step) * (target_fps / sample_fps)^fps_exp * bias` (`crf_step = 6.5`, `fps_exp = 0.35`, prior `bias = 0.70`, band `0.70–1.28`, accounting for short-clip `3×5s` I-frame/GOP overhead vs full-length `keyint=20s` encodes).
   - Unsampled fallback (`<PROFILE>`): `src_v_kbps * base_ratio * codec_factor * content_factor * fps_ratio * bias` (`base_ratio`: `WHITEBOARD_FAINT 0.22`, `ROOM_MIXED 0.22`, `SCREEN_SHARE 0.22`, `TALKING_HEAD 0.34`; `fps_ratio` exponent `0.35`).
3. **Calibration (`calibrate_model`):**
   - For each valid observation, computes clipped log-ratio `r = clip(log(actual / raw_prior), -1.10, +1.10)`.
   - Uses median `med_r` shrunk toward prior log-bias with `w = n / (n + shrinkage_k)` (`shrinkage_k = 5.0`).
   - Computes residual `P10`/`P90` multipliers around the shrunk bias and blends with prior bands starting at `n >= 4` (`bw = n / (n + 4)`).

## Persistence & privacy

No database is used. Local files under `CC_DATA_DIR` (default `./data/`, gitignored):
- `observations.jsonl` — append-only deduplicated observation ledger (SHA-1 `obs_id`, zero filenames/paths).
- `model_params.json` — calibrated per-bucket multipliers and sample counts.

## Verification

- `python -m unittest discover -s tests -v` (7 unit/CLI/MCP integration tests covering zero/skip edge cases, `COPY_VIDEO`/`MP3` physics, held-out calibration accuracy improvement & cross-profile isolation, low-`n` outlier shrinkage, importer anonymization & dedupe, `preset_overrides` & empty `sample_3x5_parts` handling, CLI `--json` execution, and MCP server tools/safety).
