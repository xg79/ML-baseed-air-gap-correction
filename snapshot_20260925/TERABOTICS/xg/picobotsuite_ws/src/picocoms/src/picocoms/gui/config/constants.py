"""
GUI Constants and Configuration
Centralized place for magic numbers and UI configuration
"""

# Window and Layout Constants
SCROLL_AREA_MARGIN = 10  # pixels
FLOATING_BUTTON_WIDTH = 150  # pixels
FLOATING_BUTTON_HEIGHT = 40  # pixels
PLOT_PADDING = 0.3  # inches
MIN_DRAW_INTERVAL = 0.05  # seconds (50ms minimum between plot redraws)
PLOT_DPI = 100  # dots per inch for matplotlib figures

# Performance Thresholds
SCROLL_THROTTLE_MS = 100  # minimum milliseconds between scroll event handlers
CAMERA_UPDATE_INTERVAL = 30  # milliseconds (33 FPS max)
CAMERA_SKIP_FRAMES = 6  # Skip frames when not saving (render every 6th frame)

# Styling and Colors
BUTTON_HOVER_COLOR = "#0078d7"
BUTTON_PRESSED_COLOR = "#005a9e"
BACKGROUND_COLOR = "#f5f5f5"
TEXT_COLOR = "#333333"
ERROR_COLOR = "#d32f2f"
WARNING_COLOR = "#f57c00"
SUCCESS_COLOR = "#388e3c"

# Logging
LOG_ROTATION_SIZE = 5242880  # 5MB
LOG_BACKUP_COUNT = 5

# Measurement
DEFAULT_MEASUREMENT_TIMEOUT = 600  # seconds (10 minutes)
MAX_SCROLL_CACHE = 1000  # maximum items to keep in scroll cache

# Plot Presets
PLOT_PRESETS = {
    "contour": {
        "cmap": "viridis",
        "xlabel": "X [mm]",
        "ylabel": "Y [mm]",
    },
    "force": {
        "xlabel": "Time [s]",
        "ylabel": "Force [N]",
        "color": "#1f77b4",
    },
    "z_position": {
        "xlabel": "Time [s]",
        "ylabel": "Z [mm]",
        "color": "#ff7f0e",
    },
    "occlusion": {
        "xlabel": "Time [s]",
        "ylabel": "Signal Peak to Peak",
        "color": "#2ca02c",
    },
}
