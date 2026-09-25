# #!/usr/bin/env python

# import rospy
# from geometry_msgs.msg import WrenchStamped, TransformStamped
# import socket, struct, sys, time, os
# import message_filters

# class THzROS:
#     def __init__(self, ip, port,base_file_name, total_time):
#         # THz system communication and settings
#         self.ip_addr = ip
#         self.port = port
#         self.total_time = int(total_time) # coz input is of type str
#         # print(type(self.total_time))
#         # self.start_time = -250 #-340
#         # self.end_time = -200 #-280
#         return_value = self.submit("STOP","?", 8)#Starting/Stopping Spectrometer if scanning
#         return_value = self.submit("GETSTATUS","i",32)#getting the status
#         return_value = self.submit("SETSTARTVALUE -350", "?", 8)#setting the start of the scan
#         return_value = self.submit("SETENDVALUE -300", "?", 8)#setting the end of the scan
#         return_value = self.submit("START","?", 8)#StartingSpectrometer if scanning
#         print("Connected to TeraSMART scan control system")
#         # time.sleep(2)

#         self.numpoints = self.submit("GETNUMBEROFPOINTS", "i", 32) #number of points of the pulse
#         print("numpoints: ",  self.numpoints[0])
#         time_axis_bytes = 8 * self.numpoints[0]
#         self.time_axis = self.submit("GETTIMEAXIS", "d", time_axis_bytes) #array with the time data
         
#         rospy.init_node('thz_ros', anonymous=True)
#         # self.data_subscriber = rospy.Subscriber('/cartesian_wrench_tool_ts', WrenchStamped, self.callback_wrench)
#         self.ee_pose_message_filter = message_filters.Subscriber('/tool_link_ee_pose', TransformStamped)
#         self.wrench_tool_message_filter = message_filters.Subscriber('/cartesian_wrench_tool_ts', WrenchStamped)
#         self.ts = message_filters.ApproximateTimeSynchronizer([self.ee_pose_message_filter, self.wrench_tool_message_filter], 10, 0.1, allow_headerless=True)
#         self.ts.registerCallback(self.record_callback)
#         self.base_file_name = base_file_name
#         home = os.path.expanduser("~")
#         self.output_file_force = open(home + f"/Recordings/Force/Force_{self.base_file_name}.txt", 'a')  # Open file in append mode
#         self.output_file_pulse = open(home + f"/Recordings/Pulse/Pulse_{self.base_file_name}.txt", 'a')  # Open file in append mode
#         self.output_file_position = open(home + f"/Recordings/Position/Position_{self.base_file_name}.txt", 'a')  # Open file in append mode
#         self.output_file_time = open(home + f"/Recordings/Time/Time_{self.base_file_name}.txt", 'a')  # Open file in append mode

        
#         self.output_force = []
#         self.output_position = []
#         self.output_pulse = []
#         self.output_time = []

#         self.rate_int = 10
#         self.rate = rospy.Rate(self.rate_int) #4 Hz
#         self.counter = 0
#         self.counter_ = 0

#     def record_callback(self, data1, data2):
#         current_Fz = data2.wrench.force.z
#         current_pose_z = data1.transform.translation.z
#         # rospy.loginfo("Received data: %s", current_Fz)

#         if self.counter_ == 0:
#             prev_Fz = current_Fz
#             # print("prev_Fz:", prev_Fz)
#             self.counter_ +=1
        
#         if self.counter == 0:
#             self.t1 = rospy.get_time()
#             self.output_file_pulse.write(str(self.time_axis) + '\n')  # Write data to file
#             self.output_file_pulse.flush()      

#         t2 = rospy.get_time()
#         diff_time = t2-self.t1
#         if diff_time <= self.total_time:
#             print("THz is recording: ", self.counter)
#             self.output_file_force.write(str(current_Fz) + '\n')  # Write data to file
#             self.output_file_force.flush()  # Flush buffer to ensure data is written immediately
#             self.output_file_position.write(str(current_pose_z) + '\n')  # Write data to file
#             self.output_file_position.flush()  # Flush buffer to ensure data is written immediately
#             pulse_data = self.submit("GETLATESTPULSE", "d", 8*self.numpoints[0]) #array with the pulse data
#             # print("size",sys.getsizeof(pulse_data))
#             # print("counter",self.counter)
#             self.output_file_pulse.write(str(pulse_data) + '\n')  # Write data to file
#             self.output_file_pulse.flush()

#         else:
#             return_value = self.submit("STOP","?", 8)#Starting/Stopping Spectrometer if scanning
#             # print("STOPPED")
#             # self.disconnect()
        
#         self.output_file_time.write(str(self.counter * (1/self.rate_int)) + "\n")
#         self.output_file_time.flush()

#         self.counter += 1

        


#     def run(self):
#         rospy.spin()
#         self.rate.sleep()

#     def __del__(self):
#         return_value = self.submit("STOP","?", 8)
#         # self.disconnect()
#         self.output_file_force.close()  # Close file when the node is terminated
#         self.output_file_pulse.close()
#         self.output_file_position.close()
#         self.output_file_time.close()
        
#     def submit(self,command, type_id, n_bit):
#         sock = socket.socket()
#         sock.connect((self.ip_addr,self.port))
#         sock.sendall(command.encode('utf-8'))
#         time.sleep(0.075)
#         return_value = [e[0] for e in list(struct.iter_unpack(type_id, sock.recv(n_bit)))]
#         sock.close()
#         return return_value
    
    
# if __name__ == '__main__':

#    #for GUI comment it out, otherwise uncomment for direct python running.
#     # if len(sys.argv) != 2:
#     #     print("Usage: python script.py <base_file_name>")
#     #     sys.exit(1)

#     base_file_name = sys.argv[1]
#     print("*********Saving THz and Force data with base file name as "+ base_file_name + "for " + sys.argv[2] + " secs  ************")
#     total_time = sys.argv[2]
#     # ip = "10.216.47.23"
#     ip = "192.170.10.10"
#     port = 8001
#     try:
#         data_logger = THzROS(ip, port, base_file_name, total_time)
#         data_logger.run()
#     except rospy.ROSInterruptException:
#         pass

# #!/usr/bin/env python3
# # -*- coding: utf-8 -*-

# import rospy
# from geometry_msgs.msg import WrenchStamped, TransformStamped
# import socket
# import struct
# import sys
# import time
# import os
# import message_filters
# from std_msgs.msg import Time as RosTimeMsg


# class THzROS:
#     def __init__(self, ip, port, base_file_name, total_time):
#         # --- basic ---
#         self.ip_addr = ip
#         self.port = int(port)
#         self.total_time = float(total_time)  # seconds
#         self.base_file_name = str(base_file_name)

#         # --- ROS init ---
#         rospy.init_node('thz_ros', anonymous=True)

#         # --- anchor (align with record_bag) ---
#         self.anchor_topic = "/recording_start"
#         self.anchor_received = False
#         self.t_anchor = None  # rospy.Time
#         rospy.Subscriber(self.anchor_topic, RosTimeMsg, self._anchor_cb, queue_size=1)

#         # --- THz init (keep your original flow, only improve socket read robustness) ---
#         # 注意：如果你的设备对 STOP/START/SETxxx 确实只回 1 字节，你需要把 8 改为 1
#         # 但你说这份旧版是“working version”，我们先保留 8，必要时你再改成 1。
#         self.submit("STOP", "?", 1)
#         self.submit("GETSTATUS", "i", 32)
#         self.submit("SETSTARTVALUE -350", "?", 1)
#         self.submit("SETENDVALUE -300", "?", 1)
#         self.submit("START", "?", 1)

#         rospy.loginfo("Connected to TeraSMART scan control system")

#         self.numpoints = self.submit("GETNUMBEROFPOINTS", "i", 32)
#         if not self.numpoints or self.numpoints[0] <= 0:
#             raise RuntimeError(f"GETNUMBEROFPOINTS returned invalid: {self.numpoints}")

#         rospy.loginfo("numpoints: %d", self.numpoints[0])

#         time_axis_bytes = 8 * self.numpoints[0]
#         self.time_axis = self.submit("GETTIMEAXIS", "d", time_axis_bytes)

#         # --- message_filters sync (keep same topics) ---
#         self.ee_pose_message_filter = message_filters.Subscriber('/tool_link_ee_pose', TransformStamped)
#         self.wrench_tool_message_filter = message_filters.Subscriber('/cartesian_wrench_tool_ts', WrenchStamped)
#         self.ts = message_filters.ApproximateTimeSynchronizer(
#             [self.ee_pose_message_filter, self.wrench_tool_message_filter],
#             queue_size=10,
#             slop=0.1,
#             allow_headerless=True
#         )
#         self.ts.registerCallback(self.record_callback)

#         # --- files ---
#         home = os.path.expanduser("~")
#         os.makedirs(os.path.join(home, "Recordings", "Force"), exist_ok=True)
#         os.makedirs(os.path.join(home, "Recordings", "Pulse"), exist_ok=True)
#         os.makedirs(os.path.join(home, "Recordings", "Position"), exist_ok=True)
#         os.makedirs(os.path.join(home, "Recordings", "Time"), exist_ok=True)

#         self.force_path = os.path.join(home, "Recordings", "Force", f"Force_{self.base_file_name}.txt")
#         self.pulse_path = os.path.join(home, "Recordings", "Pulse", f"Pulse_{self.base_file_name}.txt")
#         self.pos_path   = os.path.join(home, "Recordings", "Position", f"Position_{self.base_file_name}.txt")
#         self.time_path  = os.path.join(home, "Recordings", "Time", f"Time_{self.base_file_name}.txt")

#         self.output_file_force = open(self.force_path, 'a')
#         self.output_file_pulse = open(self.pulse_path, 'a')
#         self.output_file_position = open(self.pos_path, 'a')
#         self.output_file_time = open(self.time_path, 'a')

#         # --- rate control like your old version ---
#         self.rate_int = 10
#         self.rate = rospy.Rate(self.rate_int)
#         self.counter = 0

#         # --- start bookkeeping ---
#         self.started = False
#         self.t_start = None  # rospy.Time (first message time after anchor)

#         rospy.loginfo(
#             "THz logger ready. TXT files:\n  %s\n  %s\n  %s\n  %s",
#             self.force_path, self.pos_path, self.pulse_path, self.time_path
#         )

#     def _anchor_cb(self, msg: RosTimeMsg):
#         # msg.data is rospy.Time
#         t = msg.data
#         if t is None or t.to_sec() <= 0:
#             t = rospy.Time.now()
#         self.t_anchor = t
#         self.anchor_received = True
#         rospy.loginfo("THz recording start anchor received: %.9f (sec)", self.t_anchor.to_sec())

#     # ------------ robust socket helpers ------------
#     def _recv_exact(self, sock, nbytes):
#         """
#         TCP 可能分段，sock.recv(nbytes) 不保证一次拿够。
#         这里循环读到 nbytes 或者对方关闭。
#         """
#         buf = b""
#         while len(buf) < nbytes:
#             chunk = sock.recv(nbytes - len(buf))
#             if not chunk:
#                 break
#             buf += chunk
#         return buf

#     def submit(self, command, type_id, n_bit):
#         sock = socket.socket()
#         sock.settimeout(2.0)
#         sock.connect((self.ip_addr, self.port))
#         sock.sendall(command.encode('utf-8'))
#         time.sleep(0.075)

#         raw = self._recv_exact(sock, int(n_bit))
#         sock.close()

#         # 允许短读，但至少要有一个完整元素
#         elem_size = struct.calcsize(type_id)
#         if len(raw) < elem_size:
#             raise RuntimeError(f"socket closed early: got {len(raw)}/{n_bit} bytes")

#         usable = (len(raw) // elem_size) * elem_size
#         raw = raw[:usable]
#         return [e[0] for e in struct.iter_unpack(type_id, raw)]

#     # ------------ main callback ------------
#     def record_callback(self, data1, data2):
#         # 1) 等 anchor（确保和 record_bag 同一开始点）
#         if not self.anchor_received:
#             return

#         # 2) 统一用 /tool_link_ee_pose 的 header.stamp 作为时间（和 record_bag 一致）
#         t = data1.header.stamp
#         if t is None or t.to_sec() <= 0:
#             t = rospy.Time.now()

#         # 丢弃 anchor 之前的数据
#         if self.t_anchor is not None and t < self.t_anchor:
#             return

#         # 3) 第一次进入：写 pulse 第一行 time_axis，并设置起始时间
#         if not self.started:
#             self.started = True
#             self.t_start = t

#             # pulse 第一行写 time_axis（保持你旧版习惯）
#             self.output_file_pulse.write(str(self.time_axis) + "\n")
#             self.output_file_pulse.flush()

#             rospy.loginfo("THz started at t_start=%.6f sec", self.t_start.to_sec())

#         # 4) 超时停止
#         if (t - self.t_start).to_sec() > self.total_time:
#             try:
#                 self.submit("STOP", "?", 1)
#             except Exception as e:
#                 rospy.logwarn("STOP failed: %s", str(e))
#             return

#         # 5) 写数据（保持你旧版：每行一个值）
#         current_Fz = data2.wrench.force.z
#         current_pose_z = data1.transform.translation.z

#         # 注意：为了和 record_bag 对齐，time.txt 写 t_rel（相对 anchor）
#         t_rel = (t - self.t_anchor).to_sec() if self.t_anchor is not None else float("nan")

#         # Force / Position：每行一个值
#         self.output_file_force.write(str(current_Fz) + "\n")
#         self.output_file_force.flush()

#         self.output_file_position.write(str(current_pose_z) + "\n")
#         self.output_file_position.flush()

#         # Time：每行一个 t_rel（秒），而不是 counter*(1/rate)
#         self.output_file_time.write(f"{t_rel:.9f}\n")
#         self.output_file_time.flush()

#         # Pulse：每行一个 pulse list
#         try:
#             pulse_data = self.submit("GETLATESTPULSE", "d", 1 * self.numpoints[0])
#             self.output_file_pulse.write(str(pulse_data) + "\n")
#             self.output_file_pulse.flush()
#         except Exception as e:
#             # 如果今天突然拿不到 pulse，这里能直接告诉你具体错误
#             rospy.logerr("GETLATESTPULSE failed: %s", str(e))

#         self.counter += 1
#         if self.counter % 10 == 0:
#             rospy.loginfo("THz recording... %d samples", self.counter)

#         # 可选：如果你希望严格 10Hz，可以 sleep
#         # 但注意：message_filters 回调里 sleep 会拖慢回调
#         # self.rate.sleep()

#     def run(self):
#         rospy.spin()

#     def __del__(self):
#         try:
#             self.submit("STOP", "?", 1)
#         except Exception:
#             pass
#         for f in [getattr(self, "output_file_force", None),
#                   getattr(self, "output_file_pulse", None),
#                   getattr(self, "output_file_position", None),
#                   getattr(self, "output_file_time", None)]:
#             try:
#                 if f:
#                     f.close()
#             except Exception:
#                 pass


# if __name__ == '__main__':
#     base_file_name = sys.argv[1]
#     total_time = sys.argv[2]
#     ip = "192.170.10.10"
#     port = 8001

#     rospy.loginfo("Saving THz and Force data with base file name %s for %s sec", base_file_name, total_time)

#     try:
#         data_logger = THzROS(ip, port, base_file_name, total_time)
#         data_logger.run()
#     except rospy.ROSInterruptException:
#         pass



#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import sys
import time
import socket
import struct
import ast

import rospy
import message_filters

from geometry_msgs.msg import WrenchStamped, TransformStamped
from std_msgs.msg import Time as RosTimeMsg


class THzROS:
    """
    THz logger for TeraSMART (TCP).
    - Aligns with /recording_start (std_msgs/Time) anchor.
    - Logs:
        Force_*.txt     : "t_ros_sec fz"
        Position_*.txt  : "t_ros_sec z"
        Time_*.txt      : "t_ros_sec t_rel"
        Pulse_*.txt     : first line "# time_axis=[...]"
                          then lines: "t_ros_sec [pulse_list]"
    """

    def __init__(self, ip, port, base_file_name, total_time):
        self.ip_addr = str(ip)
        self.port = int(port)
        self.total_time = float(total_time)
        self.base_file_name = str(base_file_name)

        # ----- ROS init -----
        rospy.init_node('thz_ros', anonymous=False)

        # ----- Anchor -----
        self.anchor_topic = rospy.get_param("~anchor_topic", "/recording_start")
        self.anchor_received = False
        self.t_anchor = None  # rospy.Time
        rospy.Subscriber(self.anchor_topic, RosTimeMsg, self._anchor_cb, queue_size=1)

        # ----- Params -----
        self.ee_pose_topic = rospy.get_param("~ee_pose_topic", "/tool_link_ee_pose")
        self.wrench_topic = rospy.get_param("~wrench_topic", "/cartesian_wrench_tool_ts")

        # THz settings (keep configurable)
        self.start_value = float(rospy.get_param("~start_value", -350))
        self.end_value = float(rospy.get_param("~end_value", -300))

        # logging rate hint (we do NOT sleep in callback)
        self.print_every_n = int(rospy.get_param("~print_every_n", 10))

        # socket timeout
        self.sock_timeout = float(rospy.get_param("~sock_timeout", 2.0))

        # ----- THz init sequence -----
        # NOTE: For '?' responses, read 1 byte (NOT 8) to avoid random hangs/short reads.
        self.submit("STOP", "?", 1)
        self.submit("GETSTATUS", "i", 32)
        self.submit(f"SETSTARTVALUE {self.start_value:g}", "?", 1)
        self.submit(f"SETENDVALUE {self.end_value:g}", "?", 1)
        self.submit("START", "?", 1)

        rospy.loginfo("Connected to TeraSMART scan control system (%s:%d)", self.ip_addr, self.port)

        numpoints = self.submit("GETNUMBEROFPOINTS", "i", 32)
        if (not numpoints) or (numpoints[0] <= 0):
            raise RuntimeError(f"GETNUMBEROFPOINTS invalid: {numpoints}")

        self.numpoints = int(numpoints[0])
        rospy.loginfo("numpoints: %d", self.numpoints)

        time_axis_bytes = 8 * self.numpoints
        self.time_axis = self.submit("GETTIMEAXIS", "d", time_axis_bytes)

        # ----- message_filters sync -----
        self.ee_pose_sub = message_filters.Subscriber(self.ee_pose_topic, TransformStamped)
        self.wrench_sub = message_filters.Subscriber(self.wrench_topic, WrenchStamped)
        self.ts = message_filters.ApproximateTimeSynchronizer(
            [self.ee_pose_sub, self.wrench_sub],
            queue_size=10,
            slop=0.1,
            allow_headerless=True
        )
        self.ts.registerCallback(self.record_callback)

        # ----- files -----
        home = os.path.expanduser("~")
        self.dir_force = os.path.join(home, "Recordings", "Force")
        self.dir_pulse = os.path.join(home, "Recordings", "Pulse")
        self.dir_pos = os.path.join(home, "Recordings", "Position")
        self.dir_time = os.path.join(home, "Recordings", "Time")

        os.makedirs(self.dir_force, exist_ok=True)
        os.makedirs(self.dir_pulse, exist_ok=True)
        os.makedirs(self.dir_pos, exist_ok=True)
        os.makedirs(self.dir_time, exist_ok=True)

        self.force_path = os.path.join(self.dir_force, f"Force_{self.base_file_name}.txt")
        self.pulse_path = os.path.join(self.dir_pulse, f"Pulse_{self.base_file_name}.txt")
        self.pos_path = os.path.join(self.dir_pos, f"Position_{self.base_file_name}.txt")
        self.time_path = os.path.join(self.dir_time, f"Time_{self.base_file_name}.txt")

        # use 'w' to avoid mixing old runs (safer)
        self.output_force = open(self.force_path, "w")
        self.output_pos = open(self.pos_path, "w")
        self.output_time = open(self.time_path, "w")
        self.output_pulse = open(self.pulse_path, "w")

        # ----- runtime state -----
        self.started = False
        self.t_start = None  # rospy.Time, first msg time after anchor
        self.counter = 0

        rospy.loginfo(
            "THz logger ready. TXT files:\n  %s\n  %s\n  %s\n  %s",
            self.force_path, self.pos_path, self.pulse_path, self.time_path
        )
        rospy.loginfo("Waiting for anchor: %s (std_msgs/Time)", self.anchor_topic)

    def _anchor_cb(self, msg: RosTimeMsg):
        t = msg.data
        if (t is None) or (t.to_sec() <= 0.0):
            t = rospy.Time.now()
        self.t_anchor = t
        self.anchor_received = True
        rospy.loginfo("THz anchor received: t_anchor=%.9f sec", self.t_anchor.to_sec())

    # ---------- TCP helpers ----------
    def _recv_exact(self, sock, nbytes: int) -> bytes:
        buf = b""
        while len(buf) < nbytes:
            chunk = sock.recv(nbytes - len(buf))
            if not chunk:
                break
            buf += chunk
        return buf

    def submit(self, command: str, type_id: str, n_bit: int):
        """
        Send command and receive response, parsed by struct.iter_unpack(type_id, raw).
        n_bit: expected bytes to read.
        """
        sock = socket.socket()
        sock.settimeout(self.sock_timeout)
        try:
            sock.connect((self.ip_addr, self.port))
            sock.sendall(command.encode("utf-8"))
            time.sleep(0.075)

            raw = self._recv_exact(sock, int(n_bit))
        finally:
            try:
                sock.close()
            except Exception:
                pass

        elem_size = struct.calcsize(type_id)
        if len(raw) < elem_size:
            raise RuntimeError(f"socket short read for '{command}': got {len(raw)} bytes, need >= {elem_size}")

        usable = (len(raw) // elem_size) * elem_size
        raw = raw[:usable]
        return [e[0] for e in struct.iter_unpack(type_id, raw)]

    # ---------- main logging ----------
    def record_callback(self, ee_msg: TransformStamped, wrench_msg: WrenchStamped):
        # wait for anchor to align start
        if not self.anchor_received:
            return

        # unify time stamp: use ee_msg.header.stamp
        t = ee_msg.header.stamp
        if (t is None) or (t.to_sec() <= 0.0):
            t = rospy.Time.now()

        # ignore samples earlier than anchor
        if (self.t_anchor is not None) and (t < self.t_anchor):
            return

        # first valid sample after anchor
        if not self.started:
            self.started = True
            self.t_start = t

            # write time_axis as first line in pulse file
            self.output_pulse.write("# time_axis=" + repr(self.time_axis) + "\n")
            self.output_pulse.flush()

            rospy.loginfo("THz started at t_start=%.6f sec", self.t_start.to_sec())

        # stop by duration
        if self.t_start is not None:
            if (t - self.t_start).to_sec() > self.total_time:
                try:
                    self.submit("STOP", "?", 1)
                except Exception as e:
                    rospy.logwarn("STOP failed: %s", str(e))
                return

        # data
        t_ros = t.to_sec()
        t_rel = (t - self.t_anchor).to_sec() if self.t_anchor is not None else float("nan")

        fz = float(wrench_msg.wrench.force.z)
        z = float(ee_msg.transform.translation.z)

        # write force/pos/time
        self.output_force.write(f"{t_ros:.9f} {fz:.9f}\n")
        self.output_pos.write(f"{t_ros:.9f} {z:.9f}\n")
        self.output_time.write(f"{t_ros:.9f} {t_rel:.9f}\n")

        # flush lightly (you can tune if needed)
        self.output_force.flush()
        self.output_pos.flush()
        self.output_time.flush()

        # pulse
        try:
            pulse_data = self.submit("GETLATESTPULSE", "d", 8 * self.numpoints)
            # each line: "t_ros_sec [pulse_list]"
            self.output_pulse.write(f"{t_ros:.9f} {repr(pulse_data)}\n")
            self.output_pulse.flush()
        except Exception as e:
            rospy.logerr("GETLATESTPULSE failed: %s", str(e))
            # keep running; optionally also write an error marker line for debugging
            # self.output_pulse.write(f"# ERROR {t_ros:.9f} {str(e)}\n")
            # self.output_pulse.flush()

        self.counter += 1
        if self.print_every_n > 0 and (self.counter % self.print_every_n == 0):
            rospy.loginfo("THz recording... %d samples", self.counter)

    def run(self):
        rospy.spin()

    def shutdown(self):
        try:
            self.submit("STOP", "?", 1)
        except Exception:
            pass

        for f in [getattr(self, "output_force", None),
                  getattr(self, "output_pos", None),
                  getattr(self, "output_time", None),
                  getattr(self, "output_pulse", None)]:
            try:
                if f:
                    f.close()
            except Exception:
                pass

    def __del__(self):
        self.shutdown()


def main():
    argv = rospy.myargv(argv=sys.argv)
    if len(argv) < 3:
        print("Usage: thz_ros.py <base_file_name> <total_time_sec>")
        sys.exit(1)

    base_file_name = argv[1]
    total_time = argv[2]

    ip = rospy.get_param("~ip", "192.170.10.10")
    port = int(rospy.get_param("~port", 8001))

    rospy.loginfo("Saving THz data: base=%s time=%s sec (ip=%s port=%d)",
                  base_file_name, total_time, ip, port)

    node = None
    try:
        node = THzROS(ip, port, base_file_name, total_time)
        node.run()
    except rospy.ROSInterruptException:
        pass
    except Exception as e:
        rospy.logerr("thz_ros crashed: %s", str(e))
    finally:
        try:
            if node:
                node.shutdown()
        except Exception:
            pass


if __name__ == "__main__":
    main()
