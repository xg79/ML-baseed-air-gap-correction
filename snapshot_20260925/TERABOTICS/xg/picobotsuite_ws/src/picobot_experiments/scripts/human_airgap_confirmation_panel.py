#!/usr/bin/env python3
"""Small operator gate for vision-guided human Air Gap validation."""

import json
import math
import sys
import threading

import rospy
from geometry_msgs.msg import PoseStamped
from std_msgs.msg import String
from std_srvs.srv import SetBool
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QApplication,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class ConfirmationPanel(QWidget):
    pose_received = pyqtSignal(object)
    status_received = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Human Air Gap Validation - Operator Gate")
        self.setMinimumWidth(620)
        self.candidate_id = None
        self.status_candidate_id = None
        self.current_state = "starting"

        self.status_label = QLabel(
            "Waiting for the human-validation node and a vision pose"
        )
        self.status_label.setWordWrap(True)
        self.pose_label = QLabel("No locked pose candidate")
        self.pose_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.pose_label.setWordWrap(True)
        self.warning_label = QLabel(
            "Keep picobot_GUI Send Pose OFF. Confirm only after checking the "
            "person, probe, robot path and physical emergency stop."
        )
        self.warning_label.setWordWrap(True)
        self.warning_label.setStyleSheet(
            "color: #8a4b00; font-weight: bold; padding: 8px;"
        )
        self.site_label_input = QLineEdit()
        self.site_label_input.setPlaceholderText(
            "Required site label, e.g. forearm_lateral"
        )

        self.confirm_button = QPushButton("Confirm & Run This Locked Pose")
        self.reject_button = QPushButton("Reject Pose")
        self.abort_button = QPushButton("STOP Trial / Force Controller OFF")
        self.abort_button.setStyleSheet(
            "background-color: #b00020; color: white; font-weight: bold; "
            "padding: 10px;"
        )
        self.confirm_button.setEnabled(False)
        self.reject_button.setEnabled(False)

        layout = QVBoxLayout()
        layout.addWidget(self.warning_label)
        layout.addWidget(self.status_label)
        layout.addWidget(self.pose_label)
        layout.addWidget(self.site_label_input)
        layout.addWidget(self.confirm_button)
        layout.addWidget(self.reject_button)
        layout.addWidget(self.abort_button)
        self.setLayout(layout)

        self.confirmation_pub = rospy.Publisher(
            "/human_airgap_validation/confirmation",
            String,
            queue_size=1,
        )
        rospy.Subscriber(
            "/human_airgap_validation/pose_candidate",
            PoseStamped,
            self._pose_cb,
        )
        rospy.Subscriber(
            "/human_airgap_validation/status",
            String,
            self._status_cb,
        )
        self.pose_received.connect(self._show_pose)
        self.status_received.connect(self._show_status)
        self.confirm_button.clicked.connect(
            lambda: self._send_decision("confirm")
        )
        self.reject_button.clicked.connect(
            lambda: self._send_decision("reject")
        )
        self.abort_button.clicked.connect(self._abort)
        self.site_label_input.textChanged.connect(
            self._update_decision_buttons
        )

    def _pose_cb(self, message):
        self.pose_received.emit(message)

    def _status_cb(self, message):
        try:
            payload = json.loads(message.data)
        except (TypeError, ValueError):
            payload = {"state": "unknown", "text": message.data}
        self.status_received.emit(payload)

    def _show_pose(self, message):
        previous_candidate_id = self.candidate_id
        self.candidate_id = int(message.header.seq)
        if previous_candidate_id != self.candidate_id:
            self.site_label_input.clear()
        pose = message.pose
        q = pose.orientation
        quaternion_norm = math.sqrt(q.x*q.x + q.y*q.y + q.z*q.z + q.w*q.w)
        self.pose_label.setText(
            "Locked candidate #{:d}\n"
            "frame: {}\n"
            "position [m]: x={:+.5f}, y={:+.5f}, z={:+.5f}\n"
            "quaternion: x={:+.6f}, y={:+.6f}, z={:+.6f}, w={:+.6f} "
            "(norm={:.5f})".format(
                self.candidate_id,
                message.header.frame_id,
                pose.position.x,
                pose.position.y,
                pose.position.z,
                q.x,
                q.y,
                q.z,
                q.w,
                quaternion_norm,
            )
        )
        self._update_decision_buttons()

    def _show_status(self, payload):
        self.current_state = str(payload.get("state", "unknown"))
        text = str(payload.get("text", ""))
        self.status_candidate_id = payload.get("candidate_id")
        self.status_label.setText(
            "State: {}\n{}".format(self.current_state, text)
        )
        self._update_decision_buttons()

    def _update_decision_buttons(self, *_args):
        ready = bool(
            self.current_state == "awaiting_confirmation"
            and self.candidate_id is not None
            and self.status_candidate_id == self.candidate_id
            and bool(self.site_label_input.text().strip())
        )
        self.confirm_button.setEnabled(ready)
        self.reject_button.setEnabled(ready)

    def _send_decision(self, decision):
        if self.candidate_id is None:
            return
        self.confirmation_pub.publish(String(data=json.dumps({
            "candidate_id": self.candidate_id,
            "decision": decision,
            "site_label": self.site_label_input.text().strip(),
            "stamp": rospy.Time.now().to_sec(),
        }, sort_keys=True)))
        self.confirm_button.setEnabled(False)
        self.reject_button.setEnabled(False)
        self.status_label.setText(
            "Decision sent for candidate #{}: {}".format(
                self.candidate_id, decision
            )
        )

    def _abort(self):
        candidate_id = -1 if self.candidate_id is None else self.candidate_id
        self.confirmation_pub.publish(String(data=json.dumps({
            "candidate_id": candidate_id,
            "decision": "abort",
            "stamp": rospy.Time.now().to_sec(),
        }, sort_keys=True)))
        self.confirm_button.setEnabled(False)
        self.reject_button.setEnabled(False)
        self.status_label.setText(
            "STOP requested; requesting force controller OFF through picobot_GUI"
        )

        def stop_force():
            try:
                rospy.wait_for_service(
                    "/picobot_gui/set_force_controller", timeout=2.0
                )
                rospy.ServiceProxy(
                    "/picobot_gui/set_force_controller", SetBool
                )(False)
            except Exception as exc:
                rospy.logerr("Could not request force controller OFF: %s", exc)

        worker = threading.Thread(target=stop_force)
        worker.daemon = True
        worker.start()


def main():
    rospy.init_node(
        "human_airgap_confirmation_panel",
        anonymous=False,
        disable_signals=True,
    )
    app = QApplication(sys.argv)
    panel = ConfirmationPanel()
    panel.show()
    exit_code = app.exec_()
    rospy.signal_shutdown("confirmation panel closed")
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
