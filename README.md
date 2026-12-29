# Compression Calculator

A lightweight, pure-Python, self-calibrating media compression size estimator. It starts from physics/sample priors, learns from your own completed encode results (`media-archive-compressor` plans/states, audio CSV reports, or manual observations), and outputs both point estimates and empirical uncertainty ranges (`low_mb` – `high_mb`).

- **Zero external Python dependencies:** core estimator, storage, importers, and CLI use only the Python standard library (`ffprobe` is optional for direct `--file` inspection).
- **Privacy-first:** importers anonymize all filenames and paths into SHA-1 `obs_id` hashes, and local `data/` / `observations*.jsonl` / `model_params*.json` stay gitignored.
- **Shrinkage-calibrated learning:** winsorized median log-ratio bias per profile bucket (`n / (n + 5)`) keeps cold-start estimates stable and sharpens accuracy automatically as real encodes accumulate.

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
- با ترکیب مدل فیزیکی/نمونه `3×5s` و **Shrinkage** (`n / (n + 5)`) حتی با داده کم هم نتیجه منطقی و مقاوم در برابر داده‌های پرت می‌دهد.
- دارای سرور MCP (`mcp_server.py` با **۸ ابزار**) و کاملاً سازگار با مجموعه ۴ ریپوی `meeting-silence-tool` → `compression-calculator` → `media-archive-compressor` + `thermal-guard`.

## Documentation

- [Documentation Index](docs/index.md) — map of all project documentation
- [Product](docs/product.md) — purpose, scope, profiles, rules, and limitations
- [Architecture](docs/architecture.md) — module boundaries, math model, storage, and calibration flow

## License

[MIT](LICENSE)
