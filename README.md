# Compression Calculator

A lightweight, pure-Python, self-calibrating media compression size estimator. It starts from physics/sample priors, learns from your own completed encode results (`media-archive-compressor` plans/states, audio CSV reports, or manual observations), and outputs both point estimates and empirical uncertainty ranges (`low_mb` – `high_mb`).

- **Zero external Python dependencies:** core estimator, storage, importers, and CLI use only the Python standard library (`ffprobe` is optional for direct `--file` inspection).
- **Privacy-first:** importers anonymize all filenames and paths into SHA-1 `obs_id` hashes, and local `data/` / `observations*.jsonl` / `model_params*.json` stay gitignored.
- **Empirically tuned v2 priors & shrinkage calibration:** built-in v2 priors (`bias = 0.70` for `3×5s` short-clip GOP overhead, `crf_step = 6.5`, `fps_exp = 0.35`, refined `COPY_VIDEO` & unsampled ratios) plus winsorized median log-ratio shrinkage (`n / (n + 5)`) deliver ~7% MAPE out of the box and sharpen automatically as real encodes accumulate.

---

## Quick Start

Estimate a video using a `3×5s` probe sample (`libx265 CRF 28 @ 10 fps`):

```bash
python cli.py --json estimate \
  --profile ROOM_MIXED --orig-mb 1000 --duration-min 60 \
  --v-kbps 2100 --a-codec aac --a-ch 2 --a-kbps 128 \
  --sample-kbps 350 --sample-crf 28 --sample-fps 10
```

Estimate directly from a local media file (requires `ffprobe` on `PATH` or `CC_FFPROBE`):

```bash
python cli.py --json estimate --profile COPY_VIDEO --file path/to/video.mp4
```

Import completed encodes and self-calibrate:

```bash
# From media-archive-compressor video_plan.json + state.json
python cli.py import-mac --plan path/to/video_plan.json --state path/to/state.json

# From media-archive-compressor audio_report.csv
python cli.py import-audio --csv path/to/audio_report.csv

# Compare baseline prior vs calibrated accuracy (MAE, MAPE, bias, P10-P90 hit rate)
python cli.py --json accuracy
```

Record a single manual observation:

```bash
python cli.py record --profile SCREEN_SHARE \
  --orig-mb 900 --actual-mb 185 --duration-min 60 \
  --v-kbps 1900 --sample-kbps 320 --sample-crf 28 --sample-fps 10
```

Other commands: `calibrate`, `stats`, `reset` (pass `--data-dir <dir>` or set `CC_DATA_DIR` to target a custom folder).

### MCP Server

Optional dependency: `pip install -r requirements-mcp.txt` (`mcp>=1.0`). Run over `stdio`:

```bash
python mcp_server.py
```

Available MCP tools (8): `estimate_size`, `record_observation`, `import_mac_video_results`, `import_mac_audio_results`, `calibrate`, `get_accuracy`, `get_stats`, `reset_data` (requires `confirm=True`).

### 4-Repo Media Suite Workflow

1. **`meeting-silence-tool`** cuts long silent gaps first (reducing `duration_s` before probing).
2. **`compression-calculator`** estimates post-cut output sizes (with `P10–P90` ranges) and self-calibrates after real encodes finish.
3. **`media-archive-compressor`** runs Phase 1 planning and Phase 2/3 compression (automatically ignoring `meeting-silence-tool`'s ` - old` backups).
4. **`thermal-guard`** monitors CPU/GPU/SSD/battery health and guards `ffmpeg.exe` (with `check_thermal_ok` pre-flight check).

### Empirical Benchmarks (106 Anonymized Real Encodes)

Measured across 106 completed encodes (`51 COPY_VIDEO`, `35 SCREEN_SHARE`, `10 ROOM_MIXED`, `9 WHITEBOARD_FAINT`, `1 TALKING_HEAD`). Real-world encodes revealed that `3×5s` probe clips systematically overestimate full-length (`keyint=20s`) HEVC bitrates by ~30% due to short-clip I-frame overhead — incorporated into the v2 priors:

| Model | MAE | MAPE | Signed Bias | P10–P90 Hit Rate |
| --- | ---: | ---: | ---: | ---: |
| v1 Theoretical Prior | 43.32 MB | 16.47% | +13.57% | 68.9% |
| **v2 Empirical Prior (cold-start, `n = 0`)** | **15.31 MB** | **7.12%** | **+0.50%** | **96.2%** |
| **v2 Calibrated (`n = 106`)** | **14.98 MB** | **6.90%** | **+0.08%** | **89.6%** |

Per-profile v2 calibrated accuracy (`n = 106`): `COPY_VIDEO` **0.66% MAPE** (`n = 51`), `WHITEBOARD_FAINT` **7.62% MAPE** (`n = 9`), `ROOM_MIXED` **12.07% MAPE** (`n = 10`), `SCREEN_SHARE` **14.34% MAPE** (`n = 35`), `TALKING_HEAD` **6.72% MAPE** (`n = 1`). Unsampled cold-start estimation (without `3×5s` probes) also improved from **13.20% → 8.83% MAPE** (`41.88 → 25.09 MB` MAE).

---

## Open-Source Reuse Note

Before building this repository, reputable open-source alternatives were evaluated:
- `ab-av1` (Rust) excels at single-file AV1 CRF search via VMAF, not cross-archive self-calibrating size prediction across `libx265` / `COPY_VIDEO` / `MP3`.
- Static browser CRF calculators rely on fixed formulas with no Python API, no `3×5s` sample anchoring, and no empirical learning loop.

This project adopts `ab-av1`'s *sample-anchored estimation principle* in a small, dependency-free Python library that learns directly from your completed encodes.

---

## Testing

```bash
python -m unittest discover -s tests -v
```

---

## خلاصه فارسی

ابزار سبک و بدون وابستگی اضافی (پایتون خالص) برای **تخمین حجم خروجی فشرده‌سازی ویدئو و صدا** که از داده‌های واقعی کارهای قبلی شما (خروجی `media-archive-compressor` یا رکوردهای دستی) یاد می‌گیرد و به مرور دقیق‌تر می‌شود:
- خروجی شامل تخمین اصلی، بازه اطمینان (`low_mb` تا `high_mb`) و میزان صرفه‌جویی است.
- هیچ نام فایل یا مسیر شخصی وارد دفترچه کالیبراسیون (`observations.jsonl`) یا گیت نمی‌شود (تبدیل به هش `SHA-1`).
- **پیش‌فرض‌های تجربی نسخه ۲ (کالیبره‌شده روی ۱۰۶ انکد واقعی):** اثر کلیدفریم‌های کلیپ‌های کوتاه `3×5s` (`bias = 0.70`) و توان‌های واقعی HEVC (`crf_step = 6.5`، `fps_exp = 0.35`) خطای شروع سرد را از **۱۶.۴۷٪** به **۷.۱۲٪ MAPE** (و پس از کالیبراسیون به **۶.۹۰٪ MAPE** و بایاس **+۰.۰۸٪**) کاهش داده است.
- با ترکیب مدل فیزیکی/نمونه `3×5s` و **Shrinkage** (`n / (n + 5)`) حتی با داده کم هم نتیجه منطقی و مقاوم در برابر داده‌های پرت می‌دهد.
- دارای سرور MCP (`mcp_server.py` با **۸ ابزار**) و کاملاً سازگار با مجموعه ۴ ریپوی `meeting-silence-tool` → `compression-calculator` → `media-archive-compressor` + `thermal-guard`.

## Documentation

- [Documentation Index](docs/index.md) — map of all project documentation
- [Product](docs/product.md) — purpose, scope, profiles, rules, and limitations
- [Architecture](docs/architecture.md) — module boundaries, math model, storage, and calibration flow

## License

[MIT](LICENSE)
