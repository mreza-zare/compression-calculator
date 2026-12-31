"""Isolated unit tests for compression-calculator."""

import csv
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from estimator import calibrate_model, estimate_size, evaluate_accuracy
from importers import import_mac_audio_csv, import_mac_video_plan_state
from models import EstimateRequest, ModelParams, Observation, default_buckets
from store import append_observations, load_model, load_observations, save_model


class TestCompressionCalculator(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cc_test_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_zero_inputs_and_skip_do_not_crash(self):
        r0 = estimate_size(EstimateRequest(profile="ROOM_MIXED", orig_mb=0.0, duration_s=0.0))
        self.assertEqual(r0.est_mb, 0.0)
        self.assertEqual(r0.low_mb, 0.0)
        self.assertEqual(r0.high_mb, 0.0)

        r_skip = estimate_size(EstimateRequest(profile="SKIP", orig_mb=250.0, duration_s=1200.0))
        self.assertEqual(r_skip.est_mb, 250.0)
        self.assertEqual(r_skip.saved_mb, 0.0)
        self.assertEqual(r_skip.confidence, "exact")

        with self.assertRaises(ValueError):
            estimate_size(EstimateRequest(profile="INVALID", orig_mb=10.0, duration_s=60.0))

    def test_copy_video_and_mp3_physics(self):
        req_copy = EstimateRequest(
            profile="COPY_VIDEO", orig_mb=500.0, duration_s=3600.0,
            src_v_kbps=950.0, src_a_codec="aac", src_a_ch=2, src_a_kbps=192.0,
        )
        res = estimate_size(req_copy)
        self.assertLessEqual(res.low_mb, res.est_mb)
        self.assertLessEqual(res.est_mb, res.high_mb)
        self.assertEqual(res.audio_action, "AAC_96K_MONO")
        self.assertGreater(res.saved_mb, 0.0)

        # 64 kbps mono MP3 for 1 hour ~= 27.47 MiB raw -> ~27.7 MiB with 1.01 prior overhead
        req_mp3 = EstimateRequest(profile="MP3_64K_MONO", orig_mb=82.0, duration_s=3600.0, src_a_ch=2, src_a_kbps=192.0)
        res_mp3 = estimate_size(req_mp3)
        self.assertGreater(res_mp3.est_mb, 26.0)
        self.assertLess(res_mp3.est_mb, 29.5)
        self.assertEqual(res_mp3.est_video_mb, 0.0)

    def test_calibration_improves_held_out_accuracy_and_isolates_profiles(self):
        # Synthetic world: ROOM_MIXED sample-anchored encodes systematically come out 1.35x prior
        train_obs = []
        holdout_obs = []
        for i in range(25):
            sample_kbps = 300.0 + i * 10.0
            dur_s = 1800.0
            raw_prior_v = (sample_kbps * 1000.0 * dur_s) / (8.0 * 1048576.0)
            audio_mb = (96.0 * 1000.0 * dur_s) / (8.0 * 1048576.0)
            actual_mb = raw_prior_v * 1.35 + audio_mb
            obs = Observation(
                obs_id=f"rm_{i}",
                profile="ROOM_MIXED",
                orig_mb=600.0,
                actual_mb=actual_mb,
                duration_s=dur_s,
                src_v_codec="h264",
                src_fps=24.0,
                src_v_kbps=1800.0,
                src_a_codec="aac",
                src_a_ch=2,
                src_a_kbps=128.0,
                sample_kbps=sample_kbps,
                sample_crf=28.0,
                sample_fps=10.0,
            )
            if i < 20:
                train_obs.append(obs)
            else:
                holdout_obs.append(obs)

        prior_model = ModelParams()
        cal_model = calibrate_model(train_obs, shrinkage_k=5.0)
        prior_acc = evaluate_accuracy(holdout_obs, prior_model)["overall"]
        cal_acc = evaluate_accuracy(holdout_obs, cal_model)["overall"]

        self.assertLess(cal_acc["mape_pct"], prior_acc["mape_pct"])
        self.assertLess(cal_acc["mape_pct"], 12.0)
        # Cross-profile isolation: WHITEBOARD_FAINT bucket stays untouched at its prior
        prior_buckets = default_buckets()
        self.assertEqual(cal_model.buckets["WHITEBOARD_FAINT:sample"]["n"], 0)
        self.assertEqual(cal_model.buckets["WHITEBOARD_FAINT:sample"]["bias"], prior_buckets["WHITEBOARD_FAINT:sample"]["bias"])
        self.assertEqual(cal_model.buckets["COPY_VIDEO"]["n"], 0)

    def test_outlier_resistance_with_shrinkage_at_low_n(self):
        obs = [
            Observation(
                obs_id="out_1", profile="WHITEBOARD_FAINT", orig_mb=500.0, actual_mb=1500.0,
                duration_s=1800.0, src_v_kbps=1500.0, src_a_ch=2, src_a_kbps=128.0,
                sample_kbps=300.0, sample_crf=28.0, sample_fps=10.0,
            )
        ]
        m = calibrate_model(obs, shrinkage_k=5.0)
        prior_bias = default_buckets()["WHITEBOARD_FAINT:sample"]["bias"]
        bias = m.buckets["WHITEBOARD_FAINT:sample"]["bias"]
        # Winsorized + shrunk with w=1/6 must stay far below the raw ~5x outlier
        self.assertGreater(bias, prior_bias)
        self.assertLess(bias, prior_bias * 1.35)

    def test_importers_anonymize_and_deduplicate(self):
        plan_p = self.tmp / "video_plan.json"
        state_p = self.tmp / "state.json"
        audio_p = self.tmp / "audio_report.csv"

        plan_p.write_text(json.dumps({
            "videos": [
                {
                    "idx": 1, "name": "private_secret_name.mp4", "path": "Z:/Private/Course/private_secret_name.mp4",
                    "orig_mb": 400.0, "duration_min": 40.0, "src_v_codec": "h264", "src_fps": 24.0,
                    "src_v_kbps": 1100, "src_a_codec": "aac", "src_a_ch": 2, "src_a_kbps": 160,
                    "preset": "COPY_VIDEO", "target_fps": 24.0, "target_crf": "",
                    "audio_action": "AAC_96K_MONO", "flat_ratio": 0.4, "white_ratio": 0.2,
                },
                {"idx": 2, "name": "pending.mp4", "orig_mb": 300.0, "duration_min": 30.0, "preset": "ROOM_MIXED"},
            ]
        }), encoding="utf-8")
        state_p.write_text(json.dumps({
            "items": {"1": {"status": "DONE", "actual_mb": 360.0}},
            "preset_overrides": {},
        }), encoding="utf-8")

        v_obs = import_mac_video_plan_state(plan_p, state_p)
        self.assertEqual(len(v_obs), 1)
        # Ensure private filename/path never enters stored Observation
        dump = json.dumps(v_obs[0].to_dict())
        self.assertNotIn("private_secret_name", dump)
        self.assertNotIn("Z:/Private", dump)

        added1, dup1 = append_observations(v_obs, self.tmp / "store")
        added2, dup2 = append_observations(v_obs, self.tmp / "store")
        self.assertEqual((added1, dup1), (1, 0))
        self.assertEqual((added2, dup2), (0, 1))

        with audio_p.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["rel", "path", "codec", "channels", "bitrate_kbps", "duration_s", "status", "orig_mb", "actual_mb"])
            w.writeheader()
            w.writerow({"rel": "secret_audio.mp3", "path": "Z:/Private/secret_audio.mp3", "codec": "mp3", "channels": 2, "bitrate_kbps": 192, "duration_s": 600, "status": "DONE", "orig_mb": 13.7, "actual_mb": 4.6})
            w.writerow({"rel": "skip.mp3", "path": "Z:/Private/skip.mp3", "codec": "mp3", "channels": 1, "bitrate_kbps": 48, "duration_s": 600, "status": "SKIPPED_ALREADY_LOW", "orig_mb": 3.4, "actual_mb": ""})
        a_obs = import_mac_audio_csv(audio_p)
        self.assertEqual(len(a_obs), 1)
        self.assertNotIn("secret_audio", json.dumps(a_obs[0].to_dict()))

        added_a, dup_a = append_observations(a_obs, self.tmp / "store")
        self.assertEqual((added_a, dup_a), (1, 0))
        self.assertEqual(len(load_observations(self.tmp / "store")), 2)

        # CLI end-to-end JSON smoke test
        dd = self.tmp / "cli_store"
        res = subprocess.run(
            [sys.executable, str(REPO_ROOT / "cli.py"), "--data-dir", str(dd), "--json",
             "estimate", "--profile", "ROOM_MIXED", "--orig-mb", "800", "--duration-min", "60",
             "--v-kbps", "1600", "--sample-kbps", "350", "--sample-crf", "28", "--sample-fps", "10"],
            capture_output=True, text=True, check=True,
        )
        parsed = json.loads(res.stdout)
        self.assertTrue(parsed["used_sample"])
        self.assertLess(parsed["low_mb"], parsed["high_mb"])

        save_model(calibrate_model(load_observations(self.tmp / "store")), dd)
        self.assertEqual(load_model(dd).total_observations, 2)

    def test_importer_handles_preset_overrides_and_empty_sample_parts(self):
        plan_p = self.tmp / "plan_override.json"
        state_p = self.tmp / "state_override.json"
        plan_p.write_text(json.dumps({
            "videos": [
                {
                    "idx": 10, "orig_mb": 250.0, "duration_min": 80.0,
                    "src_v_codec": "h264", "src_fps": 30.0, "src_v_kbps": 260,
                    "src_a_codec": "aac", "src_a_ch": 2, "src_a_kbps": 128,
                    "preset": "COPY_VIDEO", "target_fps": 30.0, "target_crf": "",
                    "audio_action": "AAC_96K_MONO",
                    "sample_3x5_kbps_crf28": 260, "sample_3x5_parts": "[]",
                },
                {
                    "idx": 11, "orig_mb": 500.0, "duration_min": 60.0,
                    "src_v_codec": "h264", "src_fps": 24.0, "src_v_kbps": 1100,
                    "src_a_codec": "aac", "src_a_ch": 2, "src_a_kbps": 128,
                    "preset": "ROOM_MIXED", "target_fps": 10.0, "target_crf": 28,
                    "audio_action": "AAC_96K_MONO",
                    "sample_3x5_kbps_crf28": 320, "sample_3x5_parts": "[300, 320, 340]",
                },
            ]
        }), encoding="utf-8")
        state_p.write_text(json.dumps({
            "items": {
                "10": {"status": "DONE", "actual_mb": 210.0},
                "11": {"status": "DONE", "actual_mb": 145.0},
            },
            "preset_overrides": {"10": "SCREEN_SHARE"},
        }), encoding="utf-8")

        obs = import_mac_video_plan_state(plan_p, state_p)
        self.assertEqual(len(obs), 2)
        ov, normal = obs[0], obs[1]
        # Overridden row must clear stale COPY_VIDEO target_fps and ignore fallback sample_3x5_parts='[]'
        self.assertEqual(ov.profile, "SCREEN_SHARE")
        self.assertIsNone(ov.target_fps)
        self.assertIsNone(ov.target_crf)
        self.assertIsNone(ov.sample_kbps)
        self.assertIsNone(ov.sample_crf)
        self.assertIsNone(ov.sample_fps)
        # Normal row with real sample_3x5_parts keeps its sample and target params
        self.assertEqual(normal.profile, "ROOM_MIXED")
        self.assertEqual(normal.target_fps, 10.0)
        self.assertEqual(normal.target_crf, 28.0)
        self.assertEqual(normal.sample_kbps, 320.0)
        self.assertEqual(normal.sample_crf, 28.0)
        self.assertEqual(normal.sample_fps, 10.0)

    def test_mcp_server_tools_and_safety(self):
        try:
            import mcp_server
        except ImportError:
            return
        dd = str(self.tmp / "mcp_store")
        est = mcp_server.estimate_size(
            profile="ROOM_MIXED", orig_mb=500.0, duration_s=1800.0,
            src_v_kbps=1800.0, sample_kbps=320.0, sample_crf=28.0, sample_fps=10.0, data_dir=dd,
        )
        self.assertTrue(est["used_sample"])
        rec = mcp_server.record_observation(
            profile="ROOM_MIXED", orig_mb=500.0, actual_mb=150.0, duration_s=1800.0,
            src_v_kbps=1800.0, sample_kbps=320.0, sample_crf=28.0, sample_fps=10.0, data_dir=dd,
        )
        self.assertEqual(rec["added"], 1)
        self.assertEqual(mcp_server.get_stats(data_dir=dd)["total_observations"], 1)
        acc = mcp_server.get_accuracy(data_dir=dd)
        self.assertEqual(acc["calibrated"]["overall"]["count"], 1)
        # reset_data requires confirm=True
        self.assertFalse(mcp_server.reset_data(confirm=False, data_dir=dd)["reset"])
        self.assertTrue(mcp_server.reset_data(confirm=True, data_dir=dd)["reset"])
        self.assertEqual(mcp_server.get_stats(data_dir=dd)["total_observations"], 0)


if __name__ == "__main__":
    unittest.main()
