"""Command-line interface for compression-calculator."""

import argparse
import json
from pathlib import Path
from typing import Optional

from estimator import calibrate_model, estimate_size, evaluate_accuracy
from importers import import_mac_audio_csv, import_mac_video_plan_state, make_obs_id
from models import ALL_PROFILES, EstimateRequest, ModelParams, Observation
from probe import probe_media_specs
from store import (
    append_observations,
    load_model,
    load_observations,
    reset_store,
    save_model,
)


def _out(payload: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    for k, v in payload.items():
        print(f"{k}: {v}")


def _data_dir(args) -> Optional[Path]:
    return Path(args.data_dir) if args.data_dir else None


def cmd_estimate(args) -> None:
    dd = _data_dir(args)
    model = load_model(dd)
    if args.file:
        req = probe_media_specs(
            Path(args.file),
            profile=args.profile,
            ffprobe=args.ffprobe,
            sample_kbps=args.sample_kbps,
            sample_crf=args.sample_crf,
            sample_fps=args.sample_fps,
        )
    else:
        req = EstimateRequest(
            profile=args.profile,
            orig_mb=args.orig_mb,
            duration_s=args.duration_min * 60.0 if args.duration_min is not None else args.duration_s,
            src_v_codec=args.v_codec,
            src_fps=args.fps,
            src_v_kbps=args.v_kbps,
            src_a_codec=args.a_codec,
            src_a_ch=args.a_ch,
            src_a_kbps=args.a_kbps,
            audio_action=args.audio_action,
            target_fps=args.target_fps,
            target_crf=args.target_crf,
            sample_kbps=args.sample_kbps,
            sample_crf=args.sample_crf,
            sample_fps=args.sample_fps,
            flat_ratio=args.flat_ratio,
            white_ratio=args.white_ratio,
        )
    res = estimate_size(req, model)
    _out(res.to_dict(), args.json)


def cmd_record(args) -> None:
    dd = _data_dir(args)
    dur_s = args.duration_min * 60.0 if args.duration_min is not None else args.duration_s
    obs_id = make_obs_id("manual", f"{args.profile}:{args.orig_mb:.2f}:{args.actual_mb:.2f}:{dur_s:.2f}")
    obs = Observation(
        obs_id=obs_id,
        profile=args.profile,
        orig_mb=args.orig_mb,
        actual_mb=args.actual_mb,
        duration_s=dur_s,
        src_v_codec=args.v_codec,
        src_fps=args.fps,
        src_v_kbps=args.v_kbps,
        src_a_codec=args.a_codec,
        src_a_ch=args.a_ch,
        src_a_kbps=args.a_kbps,
        sample_kbps=args.sample_kbps,
        sample_crf=args.sample_crf,
        sample_fps=args.sample_fps,
        source="manual",
    )
    added, dup = append_observations([obs], dd)
    model = calibrate_model(load_observations(dd))
    save_model(model, dd)
    _out({"added": added, "duplicates": dup, "total_observations": model.total_observations}, args.json)


def cmd_import_mac(args) -> None:
    dd = _data_dir(args)
    obs = import_mac_video_plan_state(Path(args.plan), Path(args.state))
    added, dup = append_observations(obs, dd)
    model = calibrate_model(load_observations(dd))
    save_model(model, dd)
    _out({"imported": added, "duplicates": dup, "total_observations": model.total_observations}, args.json)


def cmd_import_audio(args) -> None:
    dd = _data_dir(args)
    obs = import_mac_audio_csv(Path(args.csv))
    added, dup = append_observations(obs, dd)
    model = calibrate_model(load_observations(dd))
    save_model(model, dd)
    _out({"imported": added, "duplicates": dup, "total_observations": model.total_observations}, args.json)


def cmd_calibrate(args) -> None:
    dd = _data_dir(args)
    obs = load_observations(dd)
    model = calibrate_model(obs, shrinkage_k=args.shrinkage_k)
    save_model(model, dd)
    _out(model.to_dict(), args.json)


def cmd_accuracy(args) -> None:
    dd = _data_dir(args)
    obs = load_observations(dd)
    prior_acc = evaluate_accuracy(obs, ModelParams())
    cal_acc = evaluate_accuracy(obs, load_model(dd))
    _out({"prior": prior_acc, "calibrated": cal_acc}, args.json)


def cmd_stats(args) -> None:
    dd = _data_dir(args)
    obs = load_observations(dd)
    model = load_model(dd)
    active = {k: v for k, v in model.buckets.items() if v.get("n", 0) > 0}
    _out({"total_observations": len(obs), "calibrated_buckets": active}, args.json)


def cmd_reset(args) -> None:
    reset_store(_data_dir(args))
    _out({"reset": True}, args.json)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="compression-calculator", description="Self-calibrating media compression size estimator.")
    p.add_argument("--data-dir", default=None, help="Directory holding observations.jsonl and model_params.json")
    p.add_argument("--json", action="store_true", help="Output JSON")
    sub = p.add_subparsers(dest="cmd", required=True)

    pe = sub.add_parser("estimate", help="Estimate compressed file size")
    pe.add_argument("--profile", required=True, choices=sorted(ALL_PROFILES))
    pe.add_argument("--file", default=None, help="Probe this media file with ffprobe")
    pe.add_argument("--ffprobe", default=None, help="Explicit ffprobe path")
    pe.add_argument("--orig-mb", type=float, default=0.0)
    pe.add_argument("--duration-s", type=float, default=0.0)
    pe.add_argument("--duration-min", type=float, default=None)
    pe.add_argument("--v-codec", default="h264")
    pe.add_argument("--fps", type=float, default=24.0)
    pe.add_argument("--v-kbps", type=float, default=0.0)
    pe.add_argument("--a-codec", default="aac")
    pe.add_argument("--a-ch", type=int, default=2)
    pe.add_argument("--a-kbps", type=float, default=128.0)
    pe.add_argument("--audio-action", default="")
    pe.add_argument("--target-fps", type=float, default=None)
    pe.add_argument("--target-crf", type=float, default=None)
    pe.add_argument("--sample-kbps", type=float, default=None)
    pe.add_argument("--sample-crf", type=float, default=None)
    pe.add_argument("--sample-fps", type=float, default=None)
    pe.add_argument("--flat-ratio", type=float, default=None)
    pe.add_argument("--white-ratio", type=float, default=None)
    pe.set_defaults(func=cmd_estimate)

    pr = sub.add_parser("record", help="Record one completed observation and recalibrate")
    pr.add_argument("--profile", required=True, choices=sorted(ALL_PROFILES))
    pr.add_argument("--orig-mb", type=float, required=True)
    pr.add_argument("--actual-mb", type=float, required=True)
    pr.add_argument("--duration-s", type=float, default=0.0)
    pr.add_argument("--duration-min", type=float, default=None)
    pr.add_argument("--v-codec", default="h264")
    pr.add_argument("--fps", type=float, default=24.0)
    pr.add_argument("--v-kbps", type=float, default=0.0)
    pr.add_argument("--a-codec", default="aac")
    pr.add_argument("--a-ch", type=int, default=2)
    pr.add_argument("--a-kbps", type=float, default=128.0)
    pr.add_argument("--sample-kbps", type=float, default=None)
    pr.add_argument("--sample-crf", type=float, default=None)
    pr.add_argument("--sample-fps", type=float, default=None)
    pr.set_defaults(func=cmd_record)

    pm = sub.add_parser("import-mac", help="Import DONE rows from media-archive-compressor video_plan.json + state.json")
    pm.add_argument("--plan", required=True)
    pm.add_argument("--state", required=True)
    pm.set_defaults(func=cmd_import_mac)

    pa = sub.add_parser("import-audio", help="Import DONE rows from media-archive-compressor audio_report.csv")
    pa.add_argument("--csv", required=True)
    pa.set_defaults(func=cmd_import_audio)

    pc = sub.add_parser("calibrate", help="Recalibrate model from stored observations")
    pc.add_argument("--shrinkage-k", type=float, default=5.0)
    pc.set_defaults(func=cmd_calibrate)

    pac = sub.add_parser("accuracy", help="Compare prior vs calibrated accuracy (MAE, MAPE, bias, hit rate)")
    pac.set_defaults(func=cmd_accuracy)

    ps = sub.add_parser("stats", help="Show observation counts and calibrated bucket parameters")
    ps.set_defaults(func=cmd_stats)

    pz = sub.add_parser("reset", help="Delete local observations and calibrated model")
    pz.set_defaults(func=cmd_reset)

    return p


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
