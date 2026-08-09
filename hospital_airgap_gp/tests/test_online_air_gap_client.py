import json
import tempfile
import threading
import unittest
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

import air_gap_client as client


ARTIFACT = (
    Path(__file__).resolve().parents[1]
    / "deployment"
    / "online_severity_gp_v1.json"
)


def encoded_feature_extractor(pulse, reference, time_axis, model):
    severity = float(np.asarray(pulse).reshape(-1)[0])
    return client.PointFeatures(-severity, -severity, severity)


class FakeHardware:
    def __init__(self, severity_function, step_mm=0.25):
        self.position = np.asarray([0.0, 0.0], dtype=np.float64)
        self.severity_function = severity_function
        self.step_mm = float(step_mm)
        self.initialized = False
        self.targets = []

    def initialize(self):
        self.initialized = True

    def get_pulse(self):
        return np.asarray([self.severity_function(self.position)])

    def get_time_axis(self):
        return np.asarray([0.0])

    def get_position(self):
        return self.position.copy()

    def move_to(self, target):
        self.position = np.asarray(target, dtype=np.float64).copy()
        self.targets.append(self.position.copy())

    def stream_move(self, target):
        target = np.asarray(target, dtype=np.float64)
        start = self.position.copy()
        distance = float(np.linalg.norm(target - start))
        count = max(1, int(np.ceil(distance / self.step_mm)))
        for fraction in np.linspace(0.0, 1.0, count + 1)[1:]:
            self.position = start + fraction * (target - start)
            yield self.position.copy(), self.get_pulse()
        self.targets.append(target.copy())


class OnlineAirGapClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_model = client.ModelConfig.load(ARTIFACT)

    def make_config(self, output_dir, early_stop=False):
        config = client.ClientConfig(
            server_url="http://mock.invalid",
            thz_ip="127.0.0.1",
            thz_port=8001,
            output_dir=Path(output_dir),
            hardware_enabled=True,
            early_stop_enabled=early_stop,
            return_home=True,
            scan_x_min_mm=-2.0,
            scan_x_max_mm=2.0,
            scan_y_min_mm=-2.0,
            scan_y_max_mm=2.0,
            soft_limit_min_mm=-3.0,
            soft_limit_max_mm=3.0,
            spiral_pitch_mm=1.0,
            query_grid_spacing_mm=0.25,
            minimum_sample_spacing_mm=0.2,
            position_tolerance_mm=0.05,
            segment_timeout_s=5.0,
            request_timeout_s=1.0,
            sample_poll_interval_s=0.0,
            control_token="",
            listen_host="127.0.0.1",
            listen_port=5000,
            plot_enabled=False,
            live_plot_enabled=False,
            plot_update_interval_s=0.0,
            initialization_settle_s=0.0,
        )
        config.validate()
        return config

    def test_spiral_stays_inside_bounds_and_ends_at_center(self):
        vertices = client.rectangular_spiral_vertices(
            (-11.0, 11.0, -11.0, 11.0), 2.0
        )
        self.assertTrue(np.all(vertices >= -11.0))
        self.assertTrue(np.all(vertices <= 11.0))
        np.testing.assert_allclose(vertices[0], [-11.0, 11.0])
        np.testing.assert_allclose(vertices[-1], [0.0, 0.0])
        events, distance = client.build_route_events(vertices, 50.0)
        self.assertAlmostEqual(distance, 288.0, places=6)
        self.assertTrue(events[-1].is_checkpoint)
        self.assertTrue(events[-1].is_final)

    def test_four_mm_spiral_has_no_diagonal_route_segments(self):
        vertices = client.rectangular_spiral_vertices(
            (-11.0, 11.0, -11.0, 11.0), 4.0
        )
        differences = np.diff(vertices, axis=0)
        axis_aligned = np.isclose(differences[:, 0], 0.0) | np.isclose(
            differences[:, 1], 0.0
        )
        self.assertTrue(np.all(axis_aligned))
        np.testing.assert_allclose(vertices[0], [-11.0, 11.0])
        np.testing.assert_allclose(vertices[-1], [0.0, 0.0])

    def test_off_route_coordinate_is_excluded_from_gp_input(self):
        class OneGlitchHardware(FakeHardware):
            def __init__(self):
                super().__init__(lambda position: 0.0)
                self.injected_glitch = False

            def stream_move(self, target):
                if not self.injected_glitch:
                    self.injected_glitch = True
                    yield np.asarray([0.0, 0.0]), self.get_pulse()
                yield from super().stream_move(target)

        with tempfile.TemporaryDirectory() as directory:
            model = replace(self.base_model, checkpoint_distance_mm=4.0)
            scanner = client.AirGapScanner(
                model,
                self.make_config(directory),
                feature_extractor=encoded_feature_extractor,
            )
            result = scanner.run(OneGlitchHardware())
            self.assertEqual(result.rejected_coordinate_count, 1)
            self.assertEqual(
                result.response_payload()["rejected_coordinate_count"], 1
            )
            saved = np.load(result.data_file, allow_pickle=True)
            self.assertEqual(int(saved["rejected_coordinate_count"]), 1)

    def test_gp_localizes_a_right_side_field(self):
        model = replace(
            self.base_model,
            global_gap_area_fraction=0.9,
            minimum_gap_area_fraction=0.01,
        )
        gp = client.OnlineSeverityGP(
            model, (-2.0, 2.0, -2.0, 2.0), 0.25
        )
        axis = np.linspace(-2.0, 2.0, 17)
        xx, yy = np.meshgrid(axis, axis)
        coords = np.column_stack([xx.ravel(), yy.ravel()])
        severity = np.where(coords[:, 0] > 0.75, 4.0, 0.0)
        prediction = gp.predict(coords, severity)
        self.assertEqual(prediction.direction, "right")
        self.assertIsNotNone(prediction.centroid)
        self.assertGreater(prediction.centroid[0], 0.5)
        self.assertGreater(prediction.maximum_gap_probability, 0.95)

    def test_force_contact_jump_points_prior_to_opposite_side(self):
        timestamps = np.linspace(0.0, 1.0, 101)
        forces = np.zeros((len(timestamps), 3), dtype=np.float64)
        forces[50:55, 0] = 2.0
        forces[50, 2] = 5.0
        estimate = client.estimate_force_contact(
            timestamps,
            forces,
            contact_index=50,
            baseline_window_s=0.1,
            response_window_s=0.04,
        )
        np.testing.assert_allclose(
            estimate.contact_direction_stage_xy, [1.0, 0.0]
        )
        np.testing.assert_allclose(
            estimate.gap_direction_stage_xy, [-1.0, 0.0]
        )
        self.assertAlmostEqual(estimate.xy_jump_magnitude, 2.0)

        prior = client.DirectionalForcePrior.from_contact_estimate(
            estimate,
            (-2.0, 2.0, -2.0, 2.0),
        )
        relative = prior.relative_probability(
            np.asarray([[2.0, 0.0], [0.0, 0.0], [-2.0, 0.0]])
        )
        np.testing.assert_allclose(relative, [0.0, 0.5, 1.0])

    def test_force_direction_uses_sensor_to_stage_transform(self):
        timestamps = np.linspace(0.0, 1.0, 101)
        forces = np.zeros((len(timestamps), 3), dtype=np.float64)
        forces[50:55, 0] = 3.0
        transform = np.asarray([[0.0, -1.0], [1.0, 0.0]])
        estimate = client.estimate_force_contact(
            timestamps,
            forces,
            contact_index=50,
            sensor_to_stage_xy=transform,
            gap_direction_sign=1.0,
        )
        np.testing.assert_allclose(
            estimate.gap_direction_stage_xy, [0.0, 1.0], atol=1e-12
        )

    def test_force_contact_can_be_located_from_fz_transient(self):
        timestamps = np.linspace(0.0, 1.0, 101)
        forces = np.zeros((len(timestamps), 3), dtype=np.float64)
        forces[30:50, 2] = np.linspace(0.0, -0.2, 20)
        forces[50, 2] = 5.0
        forces[51, 2] = 1.0
        forces[50:55, 1] = -2.0
        estimate = client.estimate_force_contact(
            timestamps,
            forces,
            search_start_s=0.4,
            search_end_s=0.7,
        )
        self.assertEqual(
            estimate.detection_method, "largest_robust_fz_derivative"
        )
        self.assertLess(abs(estimate.contact_time_s - 0.5), 0.04)
        self.assertGreater(estimate.z_transient_score, 1.0)
        np.testing.assert_allclose(
            estimate.gap_direction_stage_xy, [0.0, 1.0], atol=1e-12
        )

    def test_gp_uses_force_field_as_a_true_nonzero_mean(self):
        gp = client.OnlineSeverityGP(
            self.base_model, (-2.0, 2.0, -2.0, 2.0), 0.5
        )
        prior = client.DirectionalForcePrior(
            gap_direction_stage_xy=(1.0, 0.0),
            bounds=(-2.0, 2.0, -2.0, 2.0),
            severity_baseline=1.0,
            severity_scale=2.0,
        )
        coordinates = np.asarray(
            [[-2.0, -2.0], [-1.0, 0.0], [0.0, 1.0], [2.0, 2.0]]
        )
        severity = prior.severity_mean(coordinates)
        prediction = gp.predict(
            coordinates,
            severity,
            mean_function=prior.severity_mean,
        )
        np.testing.assert_allclose(
            prediction.mean, prediction.prior_mean, atol=1e-10
        )
        self.assertIn("DirectionalForcePrior", prediction.prior_kind)

    def test_default_gp_prior_remains_prefix_empirical_mean(self):
        gp = client.OnlineSeverityGP(
            self.base_model, (-2.0, 2.0, -2.0, 2.0), 0.5
        )
        coordinates = np.asarray([[-1.0, 0.0], [1.0, 0.0]])
        prediction = gp.predict(coordinates, np.asarray([2.0, 4.0]))
        self.assertEqual(prediction.prior_kind, "empirical_constant")
        np.testing.assert_allclose(prediction.prior_mean, 3.0)

    def test_full_mock_scan_outputs_legacy_metres_and_saves_raw_data(self):
        with tempfile.TemporaryDirectory() as directory:
            model = replace(
                self.base_model,
                checkpoint_distance_mm=4.0,
                global_gap_area_fraction=0.9,
            )
            config = replace(
                self.make_config(directory, early_stop=False),
                plot_enabled=True,
                live_plot_enabled=False,
            )
            hardware = FakeHardware(
                lambda position: 4.0 if position[0] > 0.75 else 0.0
            )
            scanner = client.AirGapScanner(
                model, config, feature_extractor=encoded_feature_extractor
            )
            result = scanner.run(hardware)
            payload = result.response_payload()
            self.assertTrue(hardware.initialized)
            self.assertFalse(result.early_stopped)
            self.assertTrue(result.returned_home)
            self.assertEqual(payload["direction"], "right")
            self.assertAlmostEqual(payload["x"], payload["x_mm"] / 1000.0)
            self.assertAlmostEqual(payload["y"], payload["y_mm"] / 1000.0)
            self.assertAlmostEqual(payload["x_mm"], payload["stage_x_mm"])
            self.assertAlmostEqual(payload["y_mm"], -payload["stage_y_mm"])
            self.assertEqual(
                payload["output_coordinate_transform"], "legacy_x_neg_y"
            )
            self.assertTrue(result.data_file.exists())
            self.assertIsNotNone(result.plot_file)
            self.assertTrue(result.plot_file.exists())
            saved = np.load(result.data_file, allow_pickle=True)
            self.assertGreater(len(saved["coords"]), 10)
            self.assertEqual(saved["wfs"].shape[0], saved["coords"].shape[0])
            self.assertIn("predicted_prior_mean", saved.files)
            self.assertEqual(str(saved["gp_prior_kind"]), "empirical_constant")
            np.testing.assert_allclose(hardware.position, [0.0, 0.0])

    def test_no_gap_scan_returns_no_point(self):
        with tempfile.TemporaryDirectory() as directory:
            model = replace(self.base_model, checkpoint_distance_mm=4.0)
            config = self.make_config(directory, early_stop=False)
            hardware = FakeHardware(lambda position: 0.0)
            scanner = client.AirGapScanner(
                model, config, feature_extractor=encoded_feature_extractor
            )
            result = scanner.run(hardware)
            payload = result.response_payload()
            self.assertEqual(payload["direction"], "good_contact")
            self.assertFalse(payload["air_gap_detected"])
            self.assertIsNone(payload["x"])
            self.assertIsNone(payload["y"])

    def test_early_stop_requires_two_stable_action_checkpoints(self):
        with tempfile.TemporaryDirectory() as directory:
            model = replace(
                self.base_model,
                checkpoint_distance_mm=4.0,
                stop_minimum_distance_mm=4.0,
                stop_stable_checkpoints=2,
                stop_peak_probability=0.9,
                global_gap_area_fraction=0.9,
            )
            config = self.make_config(directory, early_stop=True)
            hardware = FakeHardware(
                lambda position: 4.0 if position[0] > 0.75 else 0.0
            )
            scanner = client.AirGapScanner(
                model, config, feature_extractor=encoded_feature_extractor
            )
            result = scanner.run(hardware)
            self.assertTrue(result.early_stopped)
            self.assertLess(result.distance_mm, result.full_route_distance_mm)
            self.assertGreaterEqual(
                result.checkpoint_predictions[-1]["stable_checkpoint_count"],
                2,
            )
            self.assertEqual(result.prediction.direction, "right")

    def test_http_service_reports_disabled_hardware_without_flask(self):
        with tempfile.TemporaryDirectory() as directory:
            config = replace(
                self.make_config(directory), hardware_enabled=False
            )
            hardware = FakeHardware(lambda position: 0.0)
            service = client.AirGapHTTPService(
                self.base_model, config, hardware_factory=lambda: hardware
            )
            health, health_status = service.health()
            scan, scan_status = service.run_scan()
            connection, connection_status = service.stage_connection()
            self.assertEqual(health_status, 200)
            self.assertEqual(health["status"], "disabled")
            self.assertEqual(health["spiral_pitch_mm"], 1.0)
            self.assertGreater(health["full_route_distance_mm"], 0.0)
            self.assertEqual(scan_status, 503)
            self.assertIn("AIRGAP_ENABLE_STAGE", scan["required_environment"])
            self.assertEqual(connection_status, 200)
            self.assertEqual(connection["status"], "connected")

    def test_http_hardware_adapter_matches_legacy_endpoint_contract(self):
        state = {
            "position": [0.0, 0.0],
            "initialized": False,
            "init_calls": 0,
        }

        class Handler(BaseHTTPRequestHandler):
            def send_json(self, payload, status=200):
                body = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/position":
                    self.send_json(
                        {"x": state["position"][0], "y": state["position"][1]}
                    )
                elif self.path == "/pulse":
                    if state["initialized"]:
                        self.send_json({"pulse": [0.0, 1.0, 0.0, 1.0]})
                    else:
                        self.send_json({"error": "not initialized"}, 503)
                elif self.path == "/time_axis":
                    if state["initialized"]:
                        self.send_json(
                            {"time_axis": [0.0, 1.0, 2.0, 3.0]}
                        )
                    else:
                        self.send_json({"error": "not initialized"}, 503)
                else:
                    self.send_error(404)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length) or b"{}")
                if self.path == "/move":
                    state["position"] = [float(payload["x"]), float(payload["y"])]
                elif self.path == "/init":
                    state["initialized"] = True
                    state["init_calls"] += 1
                else:
                    self.send_error(404)
                    return
                self.send_json({"ok": True})

            def log_message(self, format, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                config = replace(
                    self.make_config(directory),
                    server_url=f"http://127.0.0.1:{server.server_port}",
                )
                hardware = client.HTTPStageTHzClient(config)
                hardware.initialize()
                hardware.move_to(np.asarray([1.25, -0.75]))
                np.testing.assert_allclose(
                    hardware.get_position(), [1.25, -0.75]
                )
                self.assertEqual(hardware.get_pulse().shape, (4,))
                self.assertEqual(hardware.get_time_axis().shape, (4,))
                self.assertEqual(state["init_calls"], 1)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)

    def test_http_hardware_adapter_reuses_ready_devices_after_init_500(self):
        state = {"ready": False, "init_calls": 0}

        class Handler(BaseHTTPRequestHandler):
            def send_json(self, payload, status=200):
                body = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/position":
                    self.send_json({"x": 0.0, "y": 0.0})
                elif self.path == "/pulse":
                    if state["ready"]:
                        self.send_json({"pulse": [0.0, 1.0, 0.0, 1.0]})
                    else:
                        self.send_json({"error": "not ready"}, status=503)
                elif self.path == "/time_axis":
                    if state["ready"]:
                        self.send_json(
                            {"time_axis": [0.0, 1.0, 2.0, 3.0]}
                        )
                    else:
                        self.send_json({"error": "not ready"}, status=503)
                else:
                    self.send_error(404)

            def do_POST(self):
                if self.path == "/init":
                    state["ready"] = True
                    state["init_calls"] += 1
                    self.send_json(
                        {"error": "devices already initialized"}, status=500
                    )
                else:
                    self.send_error(404)

            def log_message(self, format, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                config = replace(
                    self.make_config(directory),
                    server_url=f"http://127.0.0.1:{server.server_port}",
                )
                client.HTTPStageTHzClient(config).initialize()
                self.assertEqual(state["init_calls"], 1)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)

    def test_http_hardware_adapter_skips_duplicate_init_when_ready(self):
        state = {"init_calls": 0}

        class Handler(BaseHTTPRequestHandler):
            def send_json(self, payload):
                body = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/position":
                    self.send_json({"x": 0.0, "y": 0.0})
                elif self.path == "/pulse":
                    self.send_json({"pulse": [0.0, 1.0, 0.0, 1.0]})
                elif self.path == "/time_axis":
                    self.send_json({"time_axis": [0.0, 1.0, 2.0, 3.0]})
                else:
                    self.send_error(404)

            def do_POST(self):
                state["init_calls"] += 1
                self.send_error(500)

            def log_message(self, format, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                config = replace(
                    self.make_config(directory),
                    server_url=f"http://127.0.0.1:{server.server_port}",
                )
                client.HTTPStageTHzClient(config).initialize()
                self.assertEqual(state["init_calls"], 0)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)

    def test_http_hardware_adapter_reports_init_body_when_not_ready(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_error(503, "THz unavailable")

            def do_POST(self):
                self.send_error(500, "THz connection failed")

            def log_message(self, format, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                config = replace(
                    self.make_config(directory),
                    server_url=f"http://127.0.0.1:{server.server_port}",
                )
                with self.assertRaises(client.AirGapClientError) as caught:
                    client.HTTPStageTHzClient(config).initialize()
                message = str(caught.exception)
                self.assertIn("HTTP 500", message)
                self.assertIn("THz connection failed", message)
                self.assertIn("readiness check also failed", message)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)


if __name__ == "__main__":
    unittest.main()
