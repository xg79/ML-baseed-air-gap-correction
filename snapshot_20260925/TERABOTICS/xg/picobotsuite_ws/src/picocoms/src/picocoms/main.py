import sys
import traceback
import logging
from logging.handlers import RotatingFileHandler
from PyQt6.QtWidgets import QApplication, QFileDialog
from picocoms.gui.main_window import MainWindow
from picocoms.utils.singleton import configSingleton
from picocoms.config.config import Config
import argparse


# -----------------------
# Logging Setup
# -----------------------
def setup_logging(config: Config):
    """Set up logging based on the provided configuration."""
    path = config.gui.paths.logs

    # If log path not set, prompt user
    if not path or str(path).strip() == "":
        app = QApplication(sys.argv)
        selected_path = QFileDialog.getExistingDirectory(
            None, "Select log folder path", "", QFileDialog.Option.ShowDirsOnly
        )
        if not selected_path:
            print("No path selected. Exiting.")
            sys.exit(1)
        config.gui.paths.logs = selected_path
        config.reload()

    log_file_path = str(config.gui.paths.logs) + "/picocoms.log"

    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            RotatingFileHandler(
                log_file_path,
                maxBytes=1024 * 1024,
                backupCount=5,
                mode="w",
            ),
        ],
    )
    return log_file_path


# -----------------------
# Main
# -----------------------
def main():
    import faulthandler

    faulthandler.enable()

    parser = argparse.ArgumentParser(description="PicoComs GUI")
    parser.add_argument("--dev", action="store_true", help="Run in simulation mode")
    args = parser.parse_args()
    DEV_MODE = args.dev

    config = configSingleton.get_instance()

    # -----------------------
    # Setup logging
    # -----------------------
    try:
        log_file_path = setup_logging(config)
    except FileNotFoundError:
        print("Logs directory not found or inaccessible.")
        sys.exit(1)

    logger = logging.getLogger(__name__)
    logger.info("=" * 60)
    logger.info("Starting PicoComs GUI")
    logger.info("=" * 60)
    print("=" * 60)
    print(f"Log file: {log_file_path}")
    print("=" * 60)

    # -----------------------
    # Create application
    # -----------------------
    app = QApplication(sys.argv)

    # -----------------------
    # Create main window
    # -----------------------
    window = MainWindow(dev_mode=DEV_MODE)

    # -----------------------
    # Combined exception hook
    # -----------------------
    def combined_exception_hook(exctype, value, tb):
        # 1. Log exception
        logger.critical("Unhandled exception", exc_info=(exctype, value, tb))

        # 2. Print to console
        print("\nUnhandled exception:", value)
        traceback.print_exception(exctype, value, tb)

        # 3. Graceful shutdown
        try:
            if window is not None:
                window.graceful_shutdown()
        except Exception as e:
            logger.error(f"Error during graceful shutdown: {e}")

        # 4. Call original excepthook
        sys.__excepthook__(exctype, value, tb)

    sys.excepthook = combined_exception_hook

    # -----------------------
    # Start event loop
    # -----------------------
    try:
        # window.show()
        exit_code = app.exec()
        logger.info(f"Event loop exited with code: {exit_code}")
        sys.exit(exit_code)
    except Exception as e:
        logger.critical(f"CRITICAL ERROR: {e}", exc_info=True)
        print("\nCRITICAL ERROR:", e)
        traceback.print_exc()
        print(f"Debug log written to: {log_file_path}")
        sys.exit(1)


if __name__ == "__main__":
    main()


# import sys
# import traceback
# import logging
# from logging.handlers import RotatingFileHandler
# from PyQt6.QtWidgets import QApplication, QFileDialog
# from picocoms.gui.main_window import MainWindow
# from picocoms.utils.singleton import configSingleton
# from picocoms.config.config import Config
# import argparse


# # Configure logging for GUI and crash capture
# def setup_logging(config: Config):
#     """Set up logging based on the provided configuration."""
#     path = config.gui.paths.logs

#     # Check if logs path is configured, if not prompt user
#     path = config.gui.paths.logs
#     if not path or str(path).strip() == "":
#         app = QApplication(sys.argv)
#         selected_path = QFileDialog.getExistingDirectory(
#             None, "Select log folder path", "", QFileDialog.Option.ShowDirsOnly
#         )
#         if not selected_path:
#             print("No path selected. Exiting.")
#             sys.exit(1)
#         config.gui.paths.logs = selected_path
#         config.reload()

#     log_file_path = config.gui.paths.logs + "/picocoms.log"

#     """Set up logging based on the provided configuration."""
#     logging.basicConfig(
#         level=logging.DEBUG,
#         format="%(asctime)s %(levelname)s %(name)s: %(message)s",
#         handlers=[
#             RotatingFileHandler(
#                 str(log_file_path),
#                 maxBytes=1024 * 1024,
#                 backupCount=5,
#                 mode="w",
#             ),
#         ],
#     )
#     return log_file_path


# def log_exceptions(logger, type, value, tb):
#     try:
#         logger.exception("Uncaught exception", exc_info=(type, value, tb))
#     except Exception:
#         # Fallback to stdout if logging fails
#         traceback.print_exception(type, value, tb)
#     try:
#         sys.__excepthook__(type, value, tb)
#     except Exception:
#         pass


# def main():
#     parser = argparse.ArgumentParser(description="PicoComs GUI")
#     parser.add_argument("--dev", action="store_true", help="Run in simulation mode")
#     args = parser.parse_args()
#     DEV_MODE = args.dev
#     config = configSingleton.get_instance()
#     try:
#         log_file_path = setup_logging(config)
#         logger = logging.getLogger(__name__)
#         sys.excepthook = lambda t, v, tb: log_exceptions(logger, t, v, tb)
#         logger.info("=" * 60)
#         logger.info("Starting PicoComs GUI")
#         logger.info("=" * 60)
#         print("=" * 60)
#         print(log_file_path)
#         print("=" * 60)

#     except FileNotFoundError:
#         logger.error("Logs directory not found or inaccessible.")
#         sys.exit(1)

#     try:
#         logger.info("Creating QApplication...")
#         if "app" not in locals():
#             app = QApplication(sys.argv)
#         logger.info("QApplication created successfully")

#         logger.info("Getting config singleton...")
#         config = configSingleton.get_instance()
#         logger.info(f"Config loaded: {config}")
#         logger.info("Creating MainWindow...")
#         window = MainWindow(dev_mode=DEV_MODE)
#         logger.info("MainWindow created successfully")

#         def exception_hook(exctype, value, tb):
#             print("Unhandled exception:", value)
#             window.graceful_shutdown()   # better than cleanup()
#             sys.__excepthook__(exctype, value, tb)

#         sys.excepthook = exception_hook

#         logger.info("Starting event loop...")
#         exit_code = app.exec()
#         logger.info(f"Event loop exited with code: {exit_code}")
#         sys.exit(exit_code)

#     except Exception as e:
#         logger.critical(f"CRITICAL ERROR: {e}", exc_info=True)
#         print(f"\n{'=' * 60}")
#         print(f"EXCEPTION: {e}")
#         print("Full traceback:")
#         traceback.print_exc()
#         print(f"{'=' * 60}\n")
#         print(f"Debug log written to: {log_file_path}")
#         sys.exit(1)


# if __name__ == "__main__":
#     main()
