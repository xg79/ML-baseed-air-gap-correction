from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest import mock

import numpy as np


LIVE_DIR = Path(__file__).resolve().parents[1] / "live_client"
if str(LIVE_DIR) not in sys.path:
    sys.path.insert(0, str(LIVE_DIR))

import air_gap_client_force_prior as live  # noqa: E402
from amplitude_phase_model import (  # noqa: E402
    ForcePriorManager,
    ForcePriorRuntimeConfig,
    ForceSampleBuffer,
    OnlineAmplitudePhaseGP,
    PointFeatures,
    ROS1ForceSubscriber,
    detect_contact_transient,
    spot_coverage_mask,
)


ARTIFACT = LIVE_DIR / "amplitude_phase_force_prior_v1.json"
V2_ARTIFACT = LIVE_DIR / "amplitude_phase_force_prior_v2.json"


def test_v2_uses_covered_uncertainty_and_absolute_gap_evidence_gates():
    model = live.AmplitudePhaseModelConfig.load(V2_ARTIFACT)
    assert model.uncertainty_stop_threshold == 0.5
    assert model.minimum_gap_area_fraction == 0.05
    assert model.minimum_observed_air_points == 5


def test_spot_coverage_mask_uses_spot_radius_not_full_plane():
    query = np.asarray([[0.0, 0.0], [1.5, 0.0], [1.51, 0.0], [4.0, 0.0]])
    measured = np.asarray([[0.0, 0.0]])
    np.testing.assert_array_equal(
        spot_coverage_mask(query, measured, spot_size_mm=3.0),
        [True, True, False, False],
    )


def synthetic_force_buffer():
    buffer = ForceSampleBuffer(retention_s=10.0)
    time_s = np.arange(0.0, 7.0, 0.01)
    force = np.zeros((len(time_s), 3), dtype=np.float64)
    approach = time_s >= 1.2
    force[approach, 2] = -0.7 * np.minimum(time_s[approach] - 1.2, 2.5)
    contact = time_s >= 3.5
    force[contact, 2] = -3.0
    overshoot = (time_s >= 3.5) & (time_s < 3.7)
    force[overshoot, 2] = -4.0
    # Lateral response starts at first touch, before the later 1 N gate and PID
    # overshoot, matching the event ordering in the scan3 force bags.
    force[time_s >= 1.30, 0] = 0.05
    # Raw sensor -Y maps to THz +Y through diag(+1, -1).  The transformed
    # contact reaction already points toward the gap, so no extra sign flip is
    # applied by the calibrated detector.
    force[time_s >= 1.30, 1] = -0.35
    rng = np.random.default_rng(3)
    force += rng.normal(0.0, 0.003, force.shape)
    for timestamp, values in zip(time_s, force):
        buffer.append(*values, timestamp_s=float(timestamp), frame_id="base_link")
    return buffer


def force_config(enabled=True, minimum_snr=2.0):
    return ForcePriorRuntimeConfig(
        enabled=enabled,
        topic="/force_xyz/biased",
        lookback_s=8.0,
        settle_wait_s=0.0,
        maximum_contact_age_s=5.0,
        minimum_xy_snr=minimum_snr,
        minimum_direction_concentration=0.9,
        gap_direction_sign=1.0,
        sensor_to_thz_xy=((1.0, 0.0), (0.0, -1.0)),
        acquisition_timeout_s=0.0,
        retry_interval_s=0.01,
    )


def test_force_prior_strength_can_be_reduced_from_environment():
    with mock.patch.dict(
        live.os.environ,
        {
            "AIRGAP_MODEL_ARTIFACT": str(ARTIFACT),
            "AIRGAP_FORCE_PRIOR_STRENGTH": "0.1",
        },
        clear=False,
    ):
        model, _ = live.load_configs()
    assert model.prior_strength == 0.1


def test_force_prior_strength_rejects_amplification():
    with mock.patch.dict(
        live.os.environ,
        {
            "AIRGAP_MODEL_ARTIFACT": str(ARTIFACT),
            "AIRGAP_FORCE_PRIOR_STRENGTH": "1.1",
        },
        clear=False,
    ):
        try:
            live.load_configs()
        except ValueError as exc:
            assert "between 0 and 1" in str(exc)
        else:
            raise AssertionError("invalid force-prior strength was accepted")


def test_covered_uncertainty_threshold_can_be_changed_from_environment():
    with mock.patch.dict(
        live.os.environ,
        {
            "AIRGAP_MODEL_ARTIFACT": str(V2_ARTIFACT),
            "AIRGAP_COVERED_UNCERTAINTY_THRESHOLD": "0.6",
        },
        clear=False,
    ):
        model, _ = live.load_configs()
    assert model.uncertainty_stop_threshold == 0.6


def test_uncovered_gp_prior_cannot_create_a_good_contact_centroid():
    model = live.AmplitudePhaseModelConfig.load(V2_ARTIFACT)
    bounds = (-2.0, 2.0, -2.0, 2.0)
    prior = ForcePriorManager(
        model,
        bounds,
        force_config(enabled=False),
        start_ros=False,
    ).build()
    gp = OnlineAmplitudePhaseGP(model, bounds, query_spacing_mm=0.5)
    coordinates = np.asarray([[-2.0, 0.0], [0.0, 0.0], [2.0, 0.0]])
    prediction = gp.predict(
        coordinates,
        np.full(3, -0.5),
        np.full(3, -0.5),
        prior,
    )
    assert prediction.observed_air_count == 0
    assert prediction.direction == "good_contact"
    assert prediction.decision_reason == "insufficient_observed_air_evidence"
    assert prediction.centroid is None
    assert prediction.covered_query_fraction < 1.0


def test_matching_live_force_buffer_activates_positive_y_gap_prior():
    model = live.AmplitudePhaseModelConfig.load(ARTIFACT)
    manager = ForcePriorManager(
        model,
        (-11.0, 11.0, -11.0, 11.0),
        force_config(),
        sample_buffer=synthetic_force_buffer(),
        start_ros=False,
    )
    result = manager.build()
    assert result.active
    assert result.status == "FORCE PRIOR ACTIVE"
    assert result.contact.xy_jump_snr > 2.0
    assert result.contact.gap_direction_thz_xy[1] > 0.9
    assert 1.2 <= result.contact.contact_onset_time_s <= 1.4
    assert 2.5 <= result.contact.contact_threshold_crossing_time_s <= 2.8
    assert (
        result.contact.contact_onset_time_s
        < result.contact.contact_threshold_crossing_time_s
        < 3.5
    )
    points = np.asarray([[0.0, -11.0], [0.0, 11.0]])
    phase_mean = result.phase_mean(points)
    assert phase_mean[1] < phase_mean[0]


def test_force_quality_failure_uses_fixed_training_means():
    model = live.AmplitudePhaseModelConfig.load(ARTIFACT)
    manager = ForcePriorManager(
        model,
        (-11.0, 11.0, -11.0, 11.0),
        force_config(minimum_snr=1e9),
        sample_buffer=synthetic_force_buffer(),
        start_ros=False,
    )
    result = manager.build()
    assert not result.active
    points = np.asarray([[-2.0, -3.0], [4.0, 5.0]])
    np.testing.assert_allclose(
        result.amplitude_mean(points), model.amplitude.target_mean
    )
    np.testing.assert_allclose(result.phase_mean(points), model.phase.target_mean)


def test_stale_live_force_samples_fall_back_to_thz_only():
    model = live.AmplitudePhaseModelConfig.load(ARTIFACT)
    source = synthetic_force_buffer()
    timestamps, forces, frame_id = source.snapshot(10.0)
    stale = ForceSampleBuffer(retention_s=10.0)
    offset = time.monotonic() - 10.0 - float(timestamps[-1])
    for timestamp, values in zip(timestamps, forces):
        stale.append(
            *values,
            timestamp_s=float(timestamp + offset),
            frame_id=frame_id,
        )
    manager = ForcePriorManager(
        model,
        (-11.0, 11.0, -11.0, 11.0),
        force_config(),
        sample_buffer=stale,
        start_ros=False,
    )
    manager.manage_ros = True
    manager.source_started = True
    result = manager.build()
    assert not result.active
    assert "latest force sample age" in result.reason


def test_force_prior_retries_until_contact_window_arrives():
    model = live.AmplitudePhaseModelConfig.load(ARTIFACT)
    source = synthetic_force_buffer()
    timestamps, forces, frame_id = source.snapshot(10.0)
    target = ForceSampleBuffer(retention_s=10.0)

    def publish_later():
        time.sleep(0.03)
        for timestamp, values in zip(timestamps, forces):
            target.append(
                *values,
                timestamp_s=float(timestamp),
                frame_id=frame_id,
            )

    publisher = threading.Thread(target=publish_later)
    publisher.start()
    config = replace(
        force_config(),
        acquisition_timeout_s=0.25,
        retry_interval_s=0.01,
    )
    result = ForcePriorManager(
        model,
        (-11.0, 11.0, -11.0, 11.0),
        config,
        sample_buffer=target,
        start_ros=False,
    ).build()
    publisher.join()
    assert result.active
    assert 50 <= result.sample_count <= len(timestamps)
    assert target.status()["sample_count"] == len(timestamps)


def test_ros_force_extraction_accepts_field_path_message_shapes():
    class Value:
        x = 1.0
        y = 2.0
        z = 3.0

    class VectorMessage:
        vector = Value()

    class Wrench:
        force = Value()

    class WrenchMessage:
        wrench = Wrench()

    for message in (Value(), VectorMessage(), WrenchMessage()):
        value = ROS1ForceSubscriber._extract_vector(message)
        assert (value.x, value.y, value.z) == (1.0, 2.0, 3.0)


def test_force_mean_changes_mean_not_gp_latent_uncertainty():
    model = live.AmplitudePhaseModelConfig.load(ARTIFACT)
    bounds = (-11.0, 11.0, -11.0, 11.0)
    active_manager = ForcePriorManager(
        model,
        bounds,
        force_config(),
        sample_buffer=synthetic_force_buffer(),
        start_ros=False,
    )
    fallback_manager = ForcePriorManager(
        model,
        bounds,
        force_config(enabled=False),
        sample_buffer=synthetic_force_buffer(),
        start_ros=False,
    )
    active = active_manager.build()
    fallback = fallback_manager.build()
    gp = OnlineAmplitudePhaseGP(model, bounds, 1.0)
    coordinates = np.asarray(
        [[-11.0, 11.0], [0.0, 11.0], [11.0, 11.0], [11.0, 5.0]]
    )
    amplitude = active.amplitude_mean(coordinates)
    phase = active.phase_mean(coordinates)
    active_prediction = gp.predict(coordinates, amplitude, phase, active)
    fallback_prediction = gp.predict(coordinates, amplitude, phase, fallback)
    np.testing.assert_allclose(
        active_prediction.amplitude.latent_std,
        fallback_prediction.amplitude.latent_std,
        atol=1e-12,
    )
    np.testing.assert_allclose(
        active_prediction.phase.latent_std,
        fallback_prediction.phase.latent_std,
        atol=1e-12,
    )
    assert not np.allclose(
        active_prediction.phase.mean, fallback_prediction.phase.mean
    )


class FakeHardware:
    def __init__(self, feature_function, step_mm=0.25):
        self.position = np.asarray([0.0, 0.0], dtype=np.float64)
        self.feature_function = feature_function
        self.step_mm = float(step_mm)
        self.initialized = False
        self.targets = []
        self.pulse_positions = []

    def initialize(self):
        self.initialized = True

    def get_pulse(self):
        self.pulse_positions.append(self.position.copy())
        return np.asarray(self.feature_function(self.position), dtype=np.float64)

    def get_time_axis(self):
        return np.asarray([0.0, 1.0])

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


def encoded_feature_extractor(pulse, reference, time_axis, model):
    values = np.asarray(pulse, dtype=np.float64)
    return PointFeatures(float(values[0]), float(values[1]))


def small_client_config(output_dir, model):
    config = live.ClientConfig(
        server_url="http://mock.invalid",
        thz_ip="127.0.0.1",
        thz_port=8001,
        output_dir=Path(output_dir),
        hardware_enabled=True,
        return_home=True,
        scan_x_min_mm=-2.0,
        scan_x_max_mm=2.0,
        scan_y_min_mm=-2.0,
        scan_y_max_mm=2.0,
        soft_limit_min_mm=-3.0,
        soft_limit_max_mm=3.0,
        spiral_pitch_mm=1.0,
        route_inset_mm=0.0,
        query_grid_spacing_mm=0.5,
        monitor_update_distance_mm=0.5,
        minimum_sample_spacing_mm=0.2,
        position_tolerance_mm=0.05,
        segment_timeout_s=5.0,
        request_timeout_s=1.0,
        sample_poll_interval_s=0.0,
        turn_dwell_s=0.0,
        route_sample_tolerance_mm=0.75,
        max_consecutive_route_rejections=20,
        initialization_settle_s=0.0,
        contact_wait_timeout_s=0.05,
        allow_ready_init_fallback=True,
        control_token="",
        listen_host="127.0.0.1",
        listen_port=5000,
        plot_enabled=False,
        live_plot_enabled=False,
        plot_update_interval_s=0.0,
        output_coordinate_transform="legacy_x_neg_y",
        stage_to_thz_xy=((0.0, -1.0), (-1.0, 0.0)),
        force=force_config(enabled=False),
    )
    config.validate()
    return config


def test_full_mock_scan_never_early_stops_and_saves_two_gp_maps():
    model = live.AmplitudePhaseModelConfig.load(ARTIFACT)
    with tempfile.TemporaryDirectory() as directory:
        config = small_client_config(directory, model)
        force_manager = ForcePriorManager(
            model,
            config.bounds,
            force_config(enabled=False),
            start_ros=False,
        )
        hardware = FakeHardware(
            lambda position: (
                -2.5 if position[0] > 0.5 else -0.5,
                -2.5 if position[0] > 0.5 else -0.5,
            )
        )
        scanner = live.AirGapScanner(
            model,
            config,
            force_manager,
            feature_extractor=encoded_feature_extractor,
        )
        result = scanner.run(hardware)
        payload = result.response_payload()
        assert hardware.initialized
        assert payload["early_stopped"] is False
        assert payload["scanned_distance_mm"] == payload["full_route_distance_mm"]
        assert (
            payload["stopping_strategy"]
            == "covered_spot_footprint_uncertainty_monitor_only"
        )
        assert payload["uncertainty_fraction"] == payload[
            "covered_uncertainty_fraction"
        ]
        assert 0.0 < payload["covered_query_fraction"] <= 1.0
        assert result.data_file.exists()
        with np.load(result.data_file, allow_pickle=False) as saved:
            assert "predicted_amplitude_latent_std" in saved.files
            assert "predicted_phase_latent_std" in saved.files
            assert "predicted_decision_state" in saved.files
            assert "predicted_covered_mask" in saved.files
            assert "global_uncertainty_fraction" in saved.files
            assert int(saved["early_stop_executed"]) == 0
            np.testing.assert_allclose(
                saved["coords"], config.stage_to_thz(saved["stage_coords"])
            )

        # A below-area-threshold diagnostic centroid must never leak into the
        # robot response after the map-level decision is good contact.
        good_prediction = replace(
            result.prediction,
            direction="good_contact",
            centroid=np.asarray([1.0, -1.0]),
        )
        good_payload = replace(
            result, prediction=good_prediction
        ).response_payload()
        assert good_payload["air_gap_detected"] is False
        for key in (
            "x",
            "y",
            "x_mm",
            "y_mm",
            "stage_x_mm",
            "stage_y_mm",
            "thz_x_mm",
            "thz_y_mm",
        ):
            assert good_payload[key] is None


def test_contact_detector_can_ignore_a_contact_before_reference():
    time_s = np.arange(0.0, 8.0, 0.01)
    force = np.zeros((len(time_s), 3), dtype=np.float64)
    force[time_s >= 2.0, 2] = -3.0
    force[(time_s >= 2.0) & (time_s < 2.2), 2] = -4.0
    force[time_s >= 2.1, 0] = 0.4
    force[time_s >= 5.0, 2] = -6.0
    force[(time_s >= 5.0) & (time_s < 5.2), 2] = -7.0
    force[time_s >= 5.1, 1] = 0.5
    rng = np.random.default_rng(8)
    force += rng.normal(0.0, 0.002, force.shape)
    contact = detect_contact_transient(
        time_s,
        force,
        np.eye(2),
        minimum_contact_time_s=4.0,
    )
    assert 4.9 <= contact.contact_onset_time_s <= 5.1


def test_scanner_captures_air_reference_before_waiting_for_new_contact():
    model = live.AmplitudePhaseModelConfig.load(ARTIFACT)
    with tempfile.TemporaryDirectory() as directory:
        config = replace(
            small_client_config(directory, model),
            force=force_config(enabled=True),
            contact_wait_timeout_s=3.0,
        )
        hardware = FakeHardware(lambda position: (-0.5, -0.5))
        active_prior = ForcePriorManager(
            model,
            config.bounds,
            force_config(enabled=True),
            sample_buffer=synthetic_force_buffer(),
            start_ros=False,
        ).build()

        class RecordingForceManager:
            def __init__(self):
                self.minimum_contact_time_s = None
                self.timeout_s = None

            def build(
                self,
                minimum_contact_time_s=None,
                acquisition_timeout_s=None,
            ):
                assert hardware.initialized
                assert len(hardware.pulse_positions) == 1
                np.testing.assert_allclose(hardware.pulse_positions[0], [0.0, 0.0])
                assert len(hardware.targets) == 1
                np.testing.assert_allclose(hardware.targets[0], [0.0, 0.0])
                self.minimum_contact_time_s = minimum_contact_time_s
                self.timeout_s = acquisition_timeout_s
                return active_prior

        manager = RecordingForceManager()
        result = live.AirGapScanner(
            model,
            config,
            manager,
            feature_extractor=encoded_feature_extractor,
        ).run(hardware)
        assert manager.minimum_contact_time_s is not None
        assert manager.timeout_s == 3.0
        assert len(hardware.targets) > 1
        assert (
            result.response_payload()["acquisition_sequence"]
            == "air_reference_then_new_contact_then_scan"
        )


def test_scanner_does_not_move_to_route_without_new_contact():
    model = live.AmplitudePhaseModelConfig.load(ARTIFACT)
    with tempfile.TemporaryDirectory() as directory:
        config = replace(
            small_client_config(directory, model),
            force=force_config(enabled=True),
            contact_wait_timeout_s=0.02,
        )
        hardware = FakeHardware(lambda position: (-0.5, -0.5))
        manager = ForcePriorManager(
            model,
            config.bounds,
            force_config(enabled=True),
            sample_buffer=ForceSampleBuffer(),
            start_ros=False,
        )
        try:
            live.AirGapScanner(
                model,
                config,
                manager,
                feature_extractor=encoded_feature_extractor,
            ).run(hardware)
        except live.AirGapClientError as exc:
            assert "stage scanning was not started" in str(exc)
        else:
            raise AssertionError("scan unexpectedly started without contact")
        assert len(hardware.pulse_positions) == 1
        assert len(hardware.targets) == 1
        np.testing.assert_allclose(hardware.targets[0], [0.0, 0.0])


def test_scanner_waits_at_reference_route_start_and_each_route_turn():
    model = live.AmplitudePhaseModelConfig.load(ARTIFACT)
    with tempfile.TemporaryDirectory() as directory:
        config = replace(
            small_client_config(directory, model),
            turn_dwell_s=0.25,
        )
        manager = ForcePriorManager(
            model,
            config.thz_bounds,
            force_config(enabled=False),
            start_ros=False,
        )
        hardware = FakeHardware(lambda position: (-0.5, -0.5))
        scanner = live.AirGapScanner(
            model,
            config,
            manager,
            feature_extractor=encoded_feature_extractor,
        )
        vertices = live.rectangular_spiral_vertices(
            config.route_bounds, config.spiral_pitch_mm
        )
        expected_turns = sum(
            scanner._is_turn(vertices, index)
            for index in range(len(vertices) - 1)
        )
        with mock.patch.object(live.time, "sleep") as sleep:
            scanner.run(hardware)
        assert sleep.call_count == expected_turns + 2
        assert all(call.args == (0.25,) for call in sleep.call_args_list)


def test_plotter_keeps_model_when_rendering_is_disabled():
    model = live.AmplitudePhaseModelConfig.load(ARTIFACT)
    with tempfile.TemporaryDirectory() as directory:
        config = small_client_config(directory, model)
        gp = OnlineAmplitudePhaseGP(model, config.thz_bounds, 1.0)
        prior = ForcePriorManager(
            model,
            config.thz_bounds,
            force_config(enabled=False),
            start_ros=False,
        ).build()
        plotter = live.LiveUncertaintyPlotter(
            config,
            model,
            np.asarray([[-2.0, 2.0], [2.0, 2.0]]),
            gp,
            prior,
        )
        assert plotter.model is model


def test_isolated_nonlive_plot_process_saves_a_prediction_figure():
    model = live.AmplitudePhaseModelConfig.load(ARTIFACT)
    with tempfile.TemporaryDirectory() as directory:
        config = replace(
            small_client_config(directory, model),
            plot_enabled=True,
            live_plot_enabled=False,
        )
        gp = OnlineAmplitudePhaseGP(model, config.thz_bounds, 1.0)
        prior = ForcePriorManager(
            model,
            config.thz_bounds,
            force_config(enabled=False),
            start_ros=False,
        ).build()
        vertices = np.asarray(
            [[-2.0, 2.0], [2.0, 2.0], [2.0, -2.0]],
            dtype=np.float64,
        )
        plotter = live.LiveUncertaintyPlotter(
            config, model, vertices, gp, prior
        )
        assert plotter.enabled
        coordinates = np.asarray([[-2.0, 2.0], [2.0, 2.0]])
        plotter.update_path(coordinates, force_draw=True)
        prediction = gp.predict(
            coordinates,
            np.asarray([-0.5, -0.5]),
            np.asarray([-0.5, -0.5]),
            prior,
        )
        plotter.update_prediction(prediction, 4.0, False)
        output = Path(directory) / "isolated_plot.png"
        saved = plotter.finalize(output)
        assert saved == output.resolve()
        assert output.exists()
        assert output.stat().st_size > 0


def test_isolated_live_plot_stays_alive_after_final_save():
    model = live.AmplitudePhaseModelConfig.load(ARTIFACT)
    with tempfile.TemporaryDirectory() as directory, mock.patch.dict(
        live.os.environ, {"MPLBACKEND": "Agg"}, clear=False
    ):
        config = replace(
            small_client_config(directory, model),
            plot_enabled=True,
            live_plot_enabled=True,
        )
        gp = OnlineAmplitudePhaseGP(model, config.thz_bounds, 1.0)
        prior = ForcePriorManager(
            model,
            config.thz_bounds,
            force_config(enabled=False),
            start_ros=False,
        ).build()
        plotter = live.LiveUncertaintyPlotter(
            config,
            model,
            np.asarray([[-2.0, 2.0], [2.0, 2.0]]),
            gp,
            prior,
        )
        output = Path(directory) / "persistent_plot.png"
        assert plotter.finalize(output) == output.resolve()
        assert plotter.process is not None
        assert plotter.process.is_alive()
        plotter.close()
        assert plotter.process is None


def test_stage_position_read_retries_a_transient_connection_failure():
    model = live.AmplitudePhaseModelConfig.load(ARTIFACT)
    with tempfile.TemporaryDirectory() as directory:
        config = replace(
            small_client_config(directory, model),
            stage_request_retries=2,
            stage_retry_delay_s=0.0,
        )
        client = live.HTTPStageTHzClient(config)
        response = mock.Mock(ok=True)
        response.json.return_value = {"x": 1.25, "y": -2.5}
        client.session.get = mock.Mock(
            side_effect=[live.requests.ConnectionError("transient"), response]
        )
        np.testing.assert_allclose(client.get_position(), [1.25, -2.5])
        assert client.session.get.call_count == 2


def test_move_worker_retries_an_explicit_stage_busy_response():
    busy = mock.Mock(ok=False, status_code=500, text="Device is busy")
    accepted = mock.Mock(ok=True, status_code=200, text="")
    session = mock.Mock()
    session.post.side_effect = [busy, accepted]
    with mock.patch.object(live.requests, "Session", return_value=session):
        worker = live._MoveWorker(
            "http://stage.invalid",
            np.asarray([1.0, 2.0]),
            timeout_s=1.0,
            retries=1,
            retry_delay_s=0.0,
        )
        worker.thread.join(timeout=1.0)
        worker.raise_if_failed()
    assert session.post.call_count == 2


def test_route_inset_skips_outer_ring_without_shrinking_prediction_bounds():
    model = live.AmplitudePhaseModelConfig.load(ARTIFACT)
    with tempfile.TemporaryDirectory() as directory:
        config = replace(
            small_client_config(directory, model),
            scan_x_min_mm=-11.0,
            scan_x_max_mm=11.0,
            scan_y_min_mm=-11.0,
            scan_y_max_mm=11.0,
            soft_limit_min_mm=-14.5,
            soft_limit_max_mm=14.5,
            spiral_pitch_mm=4.0,
            route_inset_mm=4.0,
        )
        config.validate()
        assert config.bounds == (-11.0, 11.0, -11.0, 11.0)
        assert config.thz_bounds == (-11.0, 11.0, -11.0, 11.0)
        assert config.route_bounds == (-7.0, 7.0, -7.0, 7.0)
        vertices = live.rectangular_spiral_vertices(
            config.route_bounds, config.spiral_pitch_mm
        )
        np.testing.assert_allclose(vertices[0], [-7.0, 7.0])
        assert np.max(np.abs(vertices)) <= 7.0
        route_length = float(
            np.sum(np.linalg.norm(np.diff(vertices, axis=0), axis=1))
        )
        assert route_length == 80.0


def test_original_client_end_to_end_coordinate_transform_is_preserved():
    model = live.AmplitudePhaseModelConfig.load(ARTIFACT)
    with tempfile.TemporaryDirectory() as directory:
        config = small_client_config(directory, model)
        stage_point = np.asarray([2.0, 3.0])
        thz_point = config.stage_to_thz(stage_point)
        np.testing.assert_allclose(thz_point, [-3.0, -2.0])
        np.testing.assert_allclose(config.thz_to_stage(thz_point), stage_point)
        np.testing.assert_allclose(config.stage_to_output(stage_point), [2.0, -3.0])
        np.testing.assert_allclose(config.thz_to_output(thz_point), [2.0, -3.0])
