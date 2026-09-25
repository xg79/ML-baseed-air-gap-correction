# import rospy
# import rosbag
# import matplotlib.pyplot as plt
# from geometry_msgs.msg import TransformStamped, WrenchStamped
# import os, sys
# class ROSBagReader:
#     def __init__(self, filename):
#         self.bag_name = filename
#         self.ee_pose_data = []
#         self.wrench_tool_data= []

#     def read_bag(self):
#         with rosbag.Bag(self.bag_name) as bag:
#             for topic, msg, t in bag.read_messages(topics=['/tool_link_ee_pose', '/cartesian_wrench_tool_ts']):
#                 if topic == '/tool_link_ee_pose':
#                     self.ee_pose_data.append((t.to_sec(), msg.transform.translation.z))
#                 elif topic == '/cartesian_wrench_tool_ts':
#                     self.wrench_tool_data.append((t.to_sec(), msg.wrench.force.z))
    
#     def plot_data(self):
#         fig, axs = plt.subplots(2,1,figsize=(10,8),sharex=True)

#         ee_pose_data = list(zip(*self.ee_pose_data))
#         axs[0].plot(ee_pose_data[0], ee_pose_data[1], label='Z position of the Tip')
#         axs[0].set_title('Probe tip Pose in Z')
#         axs[0].legend()

#         wrench_tool_data = list(zip(*self.wrench_tool_data))
#         axs[1].plot(wrench_tool_data[0], wrench_tool_data[1], label='Z force of the Tool')
#         axs[1].set_title('Tool wrench in Z')
#         axs[1].legend()

#         plt.tight_layout()
#         plt.show()

# if __name__ == '__main__':
#     rospy.init_node("read_bag", anonymous=True)
#     home = os.path.expanduser("~")
#     filename = sys.argv[1]
#     bag_name = home + '/Recordings/bags/'+ filename +'.bag'
#     reader = ROSBagReader(bag_name)
#     reader.read_bag()
#     reader.plot_data()


#!/usr/bin/env python3
# -*- coding: utf-8 -*-

#!/usr/bin/env python3
# -*- coding: utf-8 -*-

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import sys
import math
import rospy
import rosbag
import matplotlib.pyplot as plt


class ROSBagReader:
    def __init__(self, bag_path):
        self.bag_path = bag_path

        # /derived: [t_rel, t_contact_rel, z_abs, dz, fz]
        self.t_rel = []
        self.t_contact_rel = []
        self.z_abs = []
        self.dz = []
        self.fz = []

        self.metadata_text = None
        self.contact_text = None

        self.pre_speed_1s = None
        self.pre_speed_1s_info = None

    def read_bag(self):
        with rosbag.Bag(self.bag_path) as bag:
            for topic, msg, t in bag.read_messages(topics=[
                "/recording_metadata",
                "/contact_event",
                "/pre_contact_speed_1s",
                "/pre_contact_speed_1s_info"
            ]):
                if topic == "/recording_metadata":
                    self.metadata_text = msg.data
                elif topic == "/contact_event":
                    self.contact_text = msg.data
                elif topic == "/pre_contact_speed_1s":
                    self.pre_speed_1s = float(msg.data)
                elif topic == "/pre_contact_speed_1s_info":
                    self.pre_speed_1s_info = msg.data

            for topic, msg, t in bag.read_messages(topics=["/derived"]):
                data = list(msg.data)
                if len(data) < 5:
                    continue
                self.t_rel.append(data[0])
                self.t_contact_rel.append(data[1])
                self.z_abs.append(data[2])
                self.dz.append(data[3])
                self.fz.append(data[4])

    def plot_data(self):
        if len(self.t_rel) == 0:
            print("No /derived data found in bag:", self.bag_path)
            return

        # after contact series
        t_contact_valid = []
        dz_valid = []
        fz_contact_valid = []

        for i in range(len(self.t_rel)):
            tc = self.t_contact_rel[i]
            if tc is not None and not (isinstance(tc, float) and math.isnan(tc)):
                t_contact_valid.append(tc)
                dz_valid.append(self.dz[i])
                fz_contact_valid.append(self.fz[i])

        fig, axs = plt.subplots(3, 1, figsize=(11, 9), sharex=False)

        axs[0].plot(self.t_rel, self.z_abs)
        axs[0].set_title("Absolute Z (TransformStamped.translation.z)")
        axs[0].set_xlabel("t_rel (s) = time since recording start")
        axs[0].set_ylabel("z_abs (m) in header.frame_id Z axis")

        axs[1].plot(self.t_rel, self.fz)
        axs[1].set_title("Force Z (WrenchStamped.wrench.force.z)")
        axs[1].set_xlabel("t_rel (s)")
        axs[1].set_ylabel("fz (N)")

        if self.pre_speed_1s is not None:
            axs[1].text(
                0.02, 0.95,
                "Pre-contact speed (last 1s): {:.6f} m/s".format(self.pre_speed_1s),
                transform=axs[1].transAxes,
                verticalalignment="top"
            )

        if len(t_contact_valid) > 0:
            axs[2].plot(t_contact_valid, dz_valid, label="dz = z_abs - z0 (m)")
            axs[2].plot(t_contact_valid, fz_contact_valid, label="fz (N)")
            axs[2].set_title("After contact: dz and fz")
            axs[2].set_xlabel("t_contact_rel (s) = time since contact")
            axs[2].set_ylabel("dz (m) / fz (N)")
            axs[2].legend()
        else:
            axs[2].text(0.1, 0.5, "No contact detected (t_contact_rel is NaN).", transform=axs[2].transAxes)
            axs[2].set_title("After contact: dz and fz")
            axs[2].set_xlabel("t_contact_rel (s)")
            axs[2].set_ylabel("dz (m) / fz (N)")

        plt.tight_layout()
        plt.show()

        if self.metadata_text:
            print("\n========== /recording_metadata ==========")
            print(self.metadata_text)
        if self.contact_text:
            print("\n========== /contact_event ==========")
            print(self.contact_text)
        if self.pre_speed_1s_info:
            print("\n========== /pre_contact_speed_1s_info ==========")
            print(self.pre_speed_1s_info)

    @staticmethod
    def explain_easy():
        print("\nEasy explanation:")
        print(" - Absolute Z: tool_link_ee position along iiwa_link_0 Z axis (unit: meter).")
        print(" - Force Z: force along Z (unit: Newton). Contact is when |Fz| >= threshold (default 2N).")
        print(" - dz: displacement after contact, dz = z_abs - z0.")
        print(" - Pre-contact speed (last 1s): average dz/dt in 1 second before contact.")


def _get_file_base_from_rosparam_or_argv():
    if rospy.has_param("~file"):
        v = str(rospy.get_param("~file")).strip()
        if v:
            return v

    argv = rospy.myargv(argv=sys.argv)
    if len(argv) >= 2:
        v = str(argv[1]).strip()
        if v and not v.startswith("__"):
            return v

    return None


def _resolve_bag_path(file_base):
    home = os.path.expanduser("~")
    if os.path.isabs(file_base) and file_base.endswith(".bag"):
        return file_base
    name = file_base if file_base.endswith(".bag") else (file_base + ".bag")
    return os.path.join(home, "Recordings", "bags", name)


def main():
    rospy.init_node("read_bag", anonymous=False)

    file_base = _get_file_base_from_rosparam_or_argv()
    if file_base is None:
        print("Usage: roslaunch ... file:=asd  (or set private param ~file)")
        sys.exit(1)

    bag_path = _resolve_bag_path(file_base)
    if not os.path.exists(bag_path):
        print("Bag not found:", bag_path)
        sys.exit(1)

    reader = ROSBagReader(bag_path)
    reader.read_bag()
    reader.explain_easy()
    reader.plot_data()


if __name__ == "__main__":
    main()
