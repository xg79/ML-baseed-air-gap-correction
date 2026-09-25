#!/usr/bin/env python3
from dataclasses import dataclass
import math
from pathlib import Path

import numpy as np
from scipy import constants


@dataclass
class CalibrationContext:
    path: str
    time_ps: np.ndarray
    measured_reference: np.ndarray
    incident_spectrum: np.ndarray
    frequency_thz: np.ndarray
    air_reference_reflection: np.ndarray
    extended_length: int
    original_length: int
    effective_frequency_thz: float
    noise_std: float
    incidence_angle_rad: float
    quartz_index: np.ndarray
    quartz_thickness_m: float
    n_air: complex


def fresnel_reflection_s(n1, n2, theta_i):
    theta_t = np.arcsin(
        (n1 / n2 * np.sin(theta_i)).astype(np.complex128)
    )
    return (
        n1 * np.cos(theta_i) - n2 * np.cos(theta_t)
    ) / (
        n1 * np.cos(theta_i) + n2 * np.cos(theta_t)
    )


def quartz_refractive_index(frequency_thz):
    frequency_thz = np.asarray(frequency_thz)
    return np.where(
        (frequency_thz >= 0.0) & (frequency_thz < 1.0),
        2.12,
        np.where(
            frequency_thz < 5.5,
            2.1225
            - 0.0065 * frequency_thz
            + 0.004 * frequency_thz**2,
            2.122 - 0.006 * 5.5 + 0.004 * 5.5**2,
        ),
    ).astype(np.complex128)


def debye_free_water(frequency_thz):
    ep_inf = 3.48
    ep1 = 78.36
    ep2 = 4.98
    tau1 = 8.24e-12
    tau2 = 181e-15
    omega = 2.0 * np.pi * frequency_thz * 1e12
    return (
        ep_inf
        + (ep1 - ep2) / (1.0 + 1j * omega * tau1)
        + (ep2 - ep_inf) / (1.0 + 1j * omega * tau2)
    )


def looyenga_eps(permittivities, fractions):
    return np.sum(
        fractions[:, None] * permittivities ** (1.0 / 3.0),
        axis=0,
    ) ** 3


def skin_refractive_index(frequency_thz, hydration, layer):
    nonaqueous = 1.0 - hydration
    water = debye_free_water(frequency_thz)
    keratin = np.full_like(water, (1.7 + 0.13j) ** 2)
    lipid = np.full_like(water, (1.5 + 0.05j) ** 2)
    if layer == "SC":
        lipid_fraction = 0.25 * nonaqueous
        keratin_fraction = 0.75 * nonaqueous
    elif layer in {"Epidermis", "Dermis"}:
        lipid_fraction = 0.10 * nonaqueous
        keratin_fraction = 0.90 * nonaqueous
    elif layer == "EpidermisBCC":
        lipid_fraction = 0.05 * nonaqueous
        keratin_fraction = 0.95 * nonaqueous
    else:
        raise ValueError(f"Unknown skin layer: {layer}")
    permittivity = looyenga_eps(
        np.vstack([water, lipid, keratin]),
        np.asarray(
            [hydration, lipid_fraction, keratin_fraction]
        ),
    )
    return np.sqrt(permittivity)


def recursive_fresnel_s(
    refractive_indices,
    thicknesses_m,
    frequency_thz,
    theta_incident,
):
    frequency_hz = np.asarray(frequency_thz) * 1e12
    omega = 2.0 * np.pi * frequency_hz
    theta = [theta_incident]
    for index in range(1, len(refractive_indices)):
        previous = refractive_indices[index - 1]
        current = refractive_indices[index]
        sine = previous * np.sin(theta[-1]) / current
        theta.append(np.arcsin(sine.astype(np.complex128)))

    effective = np.zeros_like(
        frequency_thz, dtype=np.complex128
    )
    for index in reversed(range(len(refractive_indices) - 1)):
        n_i = refractive_indices[index]
        n_next = refractive_indices[index + 1]
        theta_i = theta[index]
        theta_next = theta[index + 1]
        reflection = (
            n_i * np.cos(theta_i)
            - n_next * np.cos(theta_next)
        ) / (
            n_i * np.cos(theta_i)
            + n_next * np.cos(theta_next)
        )
        if index < len(thicknesses_m):
            thickness = thicknesses_m[index]
            delta = (
                omega
                * n_next
                * thickness
                * np.cos(theta_next)
                / constants.c
            )
            phase = np.exp(-2j * delta)
            effective = (
                reflection + effective * phase
            ) / (
                1.0 + reflection * effective * phase
            )
        else:
            effective = reflection
    return effective


def _power_weighted_frequency(
    frequency_thz,
    spectrum,
    frequency_band_thz,
):
    low, high = frequency_band_thz
    mask = (
        (frequency_thz >= low)
        & (frequency_thz <= high)
    )
    power = np.abs(spectrum[mask]) ** 2
    return float(
        np.sum(frequency_thz[mask] * power)
        / np.sum(power)
    )


def prepare_calibration(
    path,
    incidence_angle_deg=8.8,
    quartz_thickness_m=0.002059,
    frequency_band_thz=(0.15, 1.20),
    maximum_air_gap_m=0.002,
    trace_index_for_noise=1000,
):
    path = Path(path).resolve()
    data = np.load(path, allow_pickle=True)
    time_ps = np.asarray(data["time"], dtype=np.float64)
    if "ref" in data.files:
        measured_reference = np.asarray(
            data["ref"], dtype=np.float64
        )
    else:
        measured_reference = np.asarray(
            data["ref_start"], dtype=np.float64
        )
    waveforms = np.asarray(data["wfs"], dtype=np.float64)
    if waveforms.shape[1] != len(time_ps):
        waveforms = waveforms.T
    trace_index = min(
        int(trace_index_for_noise), len(waveforms) - 1
    )

    n_air = 1.0001 + 0.0001j
    theta = math.radians(float(incidence_angle_deg))
    n_quartz_front = 2.12
    front_reflection = fresnel_reflection_s(
        np.asarray(n_air),
        np.asarray(n_quartz_front),
        theta,
    )
    original_length = len(time_ps)
    first_pulse = measured_reference[: original_length // 2]
    padded_first = np.zeros(original_length, dtype=np.float64)
    padded_first[: len(first_pulse)] = first_pulse
    incident_time = np.fft.irfft(
        np.fft.rfft(padded_first) / front_reflection,
        original_length,
    )

    dt_ps = float(time_ps[1] - time_ps[0])
    quartz_round_trip_ps = (
        2.0
        * n_quartz_front
        * quartz_thickness_m
        / constants.c
        * 1e12
    )
    gap_round_trip_ps = (
        2.0 * maximum_air_gap_m / constants.c * 1e12
    )
    extra = int(
        math.ceil(
            4.0
            * (quartz_round_trip_ps + gap_round_trip_ps)
            / dt_ps
        )
    )
    extended_length = original_length + extra
    incident_spectrum = np.fft.rfft(
        np.pad(incident_time, (0, extra))
    )
    frequency_hz = np.fft.rfftfreq(
        extended_length, d=dt_ps * 1e-12
    )
    frequency_thz = frequency_hz * 1e-12
    n_quartz = quartz_refractive_index(frequency_thz)
    air_reference_reflection = recursive_fresnel_s(
        [n_air, n_quartz, n_air],
        [quartz_thickness_m],
        frequency_thz,
        theta,
    )
    effective_frequency = _power_weighted_frequency(
        frequency_thz,
        incident_spectrum,
        frequency_band_thz,
    )
    noise_region = waveforms[trace_index, :80]
    noise_std = float(np.std(noise_region))
    return CalibrationContext(
        path=str(path),
        time_ps=time_ps,
        measured_reference=measured_reference,
        incident_spectrum=incident_spectrum,
        frequency_thz=frequency_thz,
        air_reference_reflection=air_reference_reflection,
        extended_length=extended_length,
        original_length=original_length,
        effective_frequency_thz=effective_frequency,
        noise_std=noise_std,
        incidence_angle_rad=theta,
        quartz_index=n_quartz,
        quartz_thickness_m=float(quartz_thickness_m),
        n_air=n_air,
    )


def skin_reflection(
    calibration,
    H0,
    d0_m,
    H1,
    d1_m,
    H2,
    air_gap_m=0.0,
    bcc=False,
):
    frequency = calibration.frequency_thz
    sc_layer_count = 12
    epidermis_layer_count = 6

    sc_step = float(d0_m) / sc_layer_count
    depth_um = (
        np.linspace(
            sc_step / 2.0,
            sc_step * sc_layer_count - sc_step / 2.0,
            sc_layer_count,
        )
        * 1e6
    )
    hydration_sc = H0 + (H1 - H0) / (
        1.0 + np.exp(-0.15 * (depth_um - 15.0))
    )
    sc_indices = [
        skin_refractive_index(frequency, value, "SC")
        for value in hydration_sc
    ]

    epidermis_step = float(d1_m) / epidermis_layer_count
    hydration_epidermis = np.linspace(
        H1, H2, epidermis_layer_count
    )
    epidermis_type = (
        "EpidermisBCC" if bcc else "Epidermis"
    )
    epidermis_indices = [
        skin_refractive_index(
            frequency, value, epidermis_type
        )
        for value in hydration_epidermis
    ]
    dermis_index = skin_refractive_index(
        frequency, H2, "Dermis"
    )

    refractive_indices = (
        [
            calibration.n_air,
            calibration.quartz_index,
            calibration.n_air,
        ]
        + sc_indices
        + epidermis_indices
        + [dermis_index]
    )
    thicknesses = (
        [
            calibration.quartz_thickness_m,
            float(air_gap_m),
        ]
        + [sc_step] * sc_layer_count
        + [epidermis_step] * epidermis_layer_count
    )
    return recursive_fresnel_s(
        refractive_indices,
        thicknesses,
        frequency,
        calibration.incidence_angle_rad,
    )


def reflection_to_waveform(
    calibration,
    reflection,
    noise_scale=0.0,
    rng=None,
):
    reflected_spectrum = (
        np.asarray(reflection)
        * calibration.incident_spectrum
    )
    waveform = np.fft.irfft(
        reflected_spectrum,
        n=calibration.extended_length,
    )[: calibration.original_length]
    if noise_scale > 0.0:
        rng = np.random.default_rng() if rng is None else rng
        waveform = waveform + rng.normal(
            0.0,
            calibration.noise_std * noise_scale,
            len(waveform),
        )
    return waveform.astype(np.float32)


def transfer_against_air(calibration, reflection):
    denominator = calibration.air_reference_reflection
    return np.asarray(reflection) / (
        denominator + 1e-12
    )


def amplitude_phase_severity(
    calibration,
    reflection,
    frequency_band_thz=(0.15, 1.20),
):
    transfer = transfer_against_air(
        calibration, reflection
    )
    low, high = frequency_band_thz
    mask = (
        (calibration.frequency_thz >= low)
        & (calibration.frequency_thz <= high)
    )
    selected = transfer[..., mask]
    amplitude_error = np.log(
        np.sqrt(
            np.mean((np.abs(selected) - 1.0) ** 2, axis=-1)
        )
        + 1e-12
    )
    phase_error = np.log(
        np.sqrt(
            np.mean(np.angle(selected) ** 2, axis=-1)
        )
        + 1e-12
    )
    severity = np.maximum(
        -amplitude_error, -phase_error
    )
    return amplitude_error, phase_error, severity


def frequency_dependent_spot_fwhm_mm(
    frequency_thz,
    reference_frequency_thz,
    fwhm_at_reference_mm=3.0,
    frequency_floor_thz=0.15,
    frequency_ceiling_thz=1.20,
):
    effective_frequency = np.clip(
        np.asarray(frequency_thz, dtype=np.float64),
        frequency_floor_thz,
        frequency_ceiling_thz,
    )
    return (
        float(fwhm_at_reference_mm)
        * float(reference_frequency_thz)
        / effective_frequency
    )


def spectral_feature_indices(
    calibration,
    count=32,
    frequency_band_thz=(0.15, 1.20),
):
    low, high = frequency_band_thz
    edges = np.linspace(low, high, int(count) + 1)
    reference_spectrum = (
        calibration.air_reference_reflection
        * calibration.incident_spectrum
    )
    reference_power = np.abs(reference_spectrum) ** 2
    selected = []
    for bin_index in range(int(count)):
        if bin_index == int(count) - 1:
            candidates = np.flatnonzero(
                (calibration.frequency_thz >= edges[bin_index])
                & (calibration.frequency_thz <= edges[bin_index + 1])
            )
        else:
            candidates = np.flatnonzero(
                (calibration.frequency_thz >= edges[bin_index])
                & (calibration.frequency_thz < edges[bin_index + 1])
            )
        if len(candidates) == 0:
            target = (edges[bin_index] + edges[bin_index + 1]) / 2.0
            selected.append(
                int(
                    np.argmin(
                        np.abs(calibration.frequency_thz - target)
                    )
                )
            )
        else:
            selected.append(
                int(candidates[np.argmax(reference_power[candidates])])
            )
    return np.asarray(selected, dtype=np.int64)


def compact_spectral_features(
    calibration,
    reflection,
    indices,
):
    transfer = transfer_against_air(
        calibration, reflection
    )[..., indices]
    return np.concatenate(
        [
            np.log(np.abs(transfer) + 1e-12),
            np.cos(np.angle(transfer)),
            np.sin(np.angle(transfer)),
        ],
        axis=-1,
    ).astype(np.float32)
