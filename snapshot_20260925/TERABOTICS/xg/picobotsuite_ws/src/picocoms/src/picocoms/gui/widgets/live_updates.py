"""
Live data update system for streaming measurement data to UI
Enables real-time visualization during measurements with minimal overhead
"""

from PyQt6.QtCore import QObject, pyqtSignal
from dataclasses import dataclass
from typing import Optional, Dict, Any
import numpy as np


@dataclass
class PlotUpdateEvent:
    """Event for updating a plot with new data"""

    plot_id: str  # Unique identifier for plot (e.g., "image_force", "point_z")
    data: np.ndarray  # Updated data array
    labels: Optional[Dict[str, str]] = (
        None  # Optional {"xlabel": "...", "ylabel": "..."}
    )
    metadata: Optional[Dict[str, Any]] = None  # Optional extra data


class MeasurementDataStream(QObject):
    """
    Stream of measurement data during active measurement.
    Emits signals that UI can connect to for live updates.
    """

    # Signals
    point_wfs_updated = pyqtSignal(np.ndarray)  # Point mode waveform
    image_wfs_updated = pyqtSignal(np.ndarray)  # Image mode waveforms
    coords_updated = pyqtSignal(np.ndarray)  # Coordinate positions
    force_updated = pyqtSignal(float)  # Current force reading
    z_position_updated = pyqtSignal(float)  # Current Z position
    progress_updated = pyqtSignal(int)  # Measurement progress (0-100)
    measurement_complete = pyqtSignal(dict)  # Complete results dict
    measurement_error = pyqtSignal(str)  # Error message

    def __init__(self):
        super().__init__()
        self._buffered_updates = {}
        self._update_threshold = 10  # Buffer N updates before emitting

    def emit_point_wfs(self, wfs: np.ndarray):
        """Emit waveform update for point mode"""
        self.point_wfs_updated.emit(wfs)

    def emit_image_wfs(self, wfs: np.ndarray):
        """Emit waveform update for image mode"""
        self.image_wfs_updated.emit(wfs)

    def emit_coordinates(self, coords: np.ndarray):
        """Emit coordinate update"""
        self.coords_updated.emit(coords)

    def emit_force(self, force: float):
        """Emit force reading"""
        self.force_updated.emit(force)

    def emit_z_position(self, z: float):
        """Emit Z position reading"""
        self.z_position_updated.emit(z)

    def emit_progress(self, progress: int):
        """Emit measurement progress (0-100)"""
        self.progress_updated.emit(min(100, max(0, progress)))

    def emit_complete(self, results: dict):
        """Emit complete measurement results"""
        self.measurement_complete.emit(results)

    def emit_error(self, error_msg: str):
        """Emit error message"""
        self.measurement_error.emit(error_msg)


class LivePlotUpdater:
    """
    Manages live plot updates with throttling and caching.
    Prevents excessive redraws while keeping data current.
    """

    def __init__(self, canvas, min_update_interval: float = 0.1):
        """
        Initialize live plot updater.

        Args:
            canvas: ResponsiveMplCanvas instance
            min_update_interval: Minimum seconds between plot updates
        """
        self.canvas = canvas
        self.min_update_interval = min_update_interval
        self._last_update_time = 0
        self._pending_data = None

    def queue_update(self, data: np.ndarray, plot_func):
        """
        Queue a plot update with automatic throttling.

        Args:
            data: Data to plot
            plot_func: Function(axes, data) that performs the actual plotting
        """
        import time

        self._pending_data = (data, plot_func)
        current_time = time.time()

        if current_time - self._last_update_time >= self.min_update_interval:
            self._flush_update()

    def _flush_update(self):
        """Apply pending update to canvas"""
        import time

        if self._pending_data is None:
            return

        data, plot_func = self._pending_data
        try:
            self.canvas.axes.cla()
            plot_func(self.canvas.axes, data)
            self.canvas.draw_plot()
            self._last_update_time = time.time()
            self._pending_data = None
        except Exception as e:
            print(f"Error updating plot: {e}")
            self._pending_data = None

    def flush(self):
        """Force flush any pending updates"""
        self._flush_update()
