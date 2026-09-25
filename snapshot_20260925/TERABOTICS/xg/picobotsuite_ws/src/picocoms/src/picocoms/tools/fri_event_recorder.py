import argparse
import os
import signal
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path


class DurableEventLog:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_APPEND | os.O_CREAT | os.O_WRONLY
        if hasattr(os, "O_DSYNC"):
            flags |= os.O_DSYNC
        self._fd = os.open(path, flags, 0o644)
        self._lock = threading.Lock()

    def write(self, event: str, **values) -> None:
        timestamp = datetime.now(timezone.utc).astimezone().isoformat(
            timespec="milliseconds"
        )
        details = " ".join(f"{key}={value}" for key, value in values.items())
        line = f"{timestamp} event={event}"
        if details:
            line += f" {details}"
        line += "\n"
        with self._lock:
            os.write(self._fd, line.encode("utf-8", errors="replace"))
            os.fsync(self._fd)

    def close(self) -> None:
        with self._lock:
            if self._fd is not None:
                os.close(self._fd)
                self._fd = None


class FRIEventRecorder:
    STALE_AFTER_SECONDS = 0.5
    HEARTBEAT_SECONDS = 5.0

    def __init__(self, event_log, rospy, bool_message, fri_state_message):
        self._log = event_log
        self._rospy = rospy
        self._lock = threading.Lock()
        self._last_commanding = None
        self._last_quality = None
        self._last_commanding_message = None
        self._last_fri_message = None
        self._commanding_stale = False
        self._fri_stale = False
        self._stopping = threading.Event()

        self._subscribers = [
            rospy.Subscriber(
                "/iiwa/commanding_status",
                bool_message,
                self._on_commanding,
                queue_size=1,
                tcp_nodelay=True,
            ),
            rospy.Subscriber(
                "/fri_state",
                fri_state_message,
                self._on_fri_state,
                queue_size=1,
                tcp_nodelay=True,
            ),
        ]

        self._watchdog = threading.Thread(
            target=self._watch_messages,
            name="fri-event-watchdog",
            daemon=True,
        )
        self._watchdog.start()

    def _on_commanding(self, message) -> None:
        now = time.monotonic()
        commanding = bool(message.data)
        with self._lock:
            previous = self._last_commanding
            self._last_commanding = commanding
            self._last_commanding_message = now
            recovered = self._commanding_stale
            self._commanding_stale = False

        if previous is None:
            self._log.write("COMMANDING_INITIAL", value=commanding)
        elif commanding != previous:
            self._log.write(
                "COMMANDING_CHANGE", previous=previous, value=commanding
            )
        if recovered:
            self._log.write("COMMANDING_MESSAGES_RECOVERED")

    def _on_fri_state(self, message) -> None:
        now = time.monotonic()
        quality = int(message.connection_quality.connection_quality)
        quality_name = {
            0: "POOR",
            1: "FAIR",
            2: "GOOD",
            3: "EXCELLENT",
        }.get(quality, "UNKNOWN")
        with self._lock:
            previous = self._last_quality
            self._last_quality = quality
            self._last_fri_message = now
      
      
            recovered = self._fri_stale
            self._fri_stale = False

        if previous is None:
            self._log.write(
                "FRI_QUALITY_INITIAL", value=quality, name=quality_name
            )
        elif quality != previous:
            self._log.write(
                "FRI_QUALITY_CHANGE",
                previous=previous,
                value=quality,
                name=quality_name,
            )
        if recovered:
            self._log.write("FRI_MESSAGES_RECOVERED")

    def _watch_messages(self) -> None:
        next_heartbeat = time.monotonic() + self.HEARTBEAT_SECONDS
        while not self._stopping.wait(0.1):
            now = time.monotonic()
            events = []
            with self._lock:
                command_age = self._message_age(
                    now, self._last_commanding_message
                )
                fri_age = self._message_age(now, self._last_fri_message)

                if (
                    command_age is not None
                    and command_age > self.STALE_AFTER_SECONDS
                    and not self._commanding_stale
                ):
                    self._commanding_stale = True
                    events.append(
                        ("COMMANDING_MESSAGES_STALE", {"age_s": f"{command_age:.3f}"})
                    )

                if (
                    fri_age is not None
                    and fri_age > self.STALE_AFTER_SECONDS
                    and not self._fri_stale
                ):
                    self._fri_stale = True
                    events.append(
                        ("FRI_MESSAGES_STALE", {"age_s": f"{fri_age:.3f}"})
                    )

                if now >= next_heartbeat:
                    events.append(
                        (
                            "HEARTBEAT",
                            {
                                "commanding": self._last_commanding,
                                "quality": self._last_quality,
                                "command_age_s": self._format_age(command_age),
                                "fri_age_s": self._format_age(fri_age),
                            },
                        )
                    )
                    next_heartbeat = now + self.HEARTBEAT_SECONDS

            for event, values in events:
                self._log.write(event, **values)

    @staticmethod
    def _message_age(now, last_message):
        if last_message is None:
            return None
        return now - last_message

    @staticmethod
    def _format_age(age):
        return "none" if age is None else f"{age:.3f}"

    def stop(self) -> None:
        self._stopping.set()
        for subscriber in self._subscribers:
            subscriber.unregister()
        self._watchdog.join(timeout=1.0)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--log-dir", required=True)
    parser.add_argument("--check-imports", action="store_true")
    args = parser.parse_args()

    import rospy
    from iiwa_driver.msg import FRIState
    from std_msgs.msg import Bool

    if args.check_imports:
        return 0

    event_log = DurableEventLog(Path(args.log_dir) / "fri_events.log")
    recorder = None
    stopping = threading.Event()
    ros_initialized = threading.Event()

    def stop_handler(signum=None, frame=None):
        if stopping.is_set():
            return
        stopping.set()
        event_log.write("RECORDER_STOPPING", signal=signum)
        rospy.signal_shutdown("FRI event recorder stopping")

    signal.signal(signal.SIGINT, stop_handler)
    signal.signal(signal.SIGTERM, stop_handler)

    event_log.write(
        "RECORDER_PROCESS_STARTED",
        pid=os.getpid(),
        python=os.path.realpath(sys.executable),
        ros_master_uri=os.environ.get("ROS_MASTER_URI", "unset"),
        ros_ip=os.environ.get("ROS_IP", "unset"),
        ros_hostname=os.environ.get("ROS_HOSTNAME", "unset"),
    )

    def watch_ros_initialization():
        if not ros_initialized.wait(5.0):
            event_log.write("ROS_INITIALIZATION_TIMEOUT")
            os._exit(2)

    initialization_watchdog = threading.Thread(
        target=watch_ros_initialization,
        name="ros-initialization-watchdog",
        daemon=True,
    )
    initialization_watchdog.start()

    try:
        rospy.init_node(
            "picocoms_fri_event_recorder",
            anonymous=True,
            disable_signals=True,
        )
        ros_initialized.set()
        event_log.write("ROS_INITIALIZED")
        recorder = FRIEventRecorder(event_log, rospy, Bool, FRIState)
        event_log.write("RECORDER_READY")
        rospy.spin()
    except Exception as error:
        event_log.write(
            "RECORDER_ERROR",
            error=type(error).__name__,
            message=repr(str(error)),
        )
        raise
    finally:
        if recorder is not None:
            recorder.stop()
        event_log.write("RECORDER_STOPPED")
        event_log.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
