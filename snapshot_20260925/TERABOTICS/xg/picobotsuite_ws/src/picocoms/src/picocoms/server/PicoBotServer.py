"""
Runs the M30XY stage using the Benchtop .NET Dlls
"""

import numpy as np
import time
import clr
import tarp.server
from typing import Dict
from picocoms.utils.singleton import configSingleton
from picocoms.server.thz_manager import THz

# ----- Add References to .NET libraries -----
clr.AddReference(
    "C:\\Program Files\\Thorlabs\\Kinesis\\Thorlabs.MotionControl.DeviceManagerCLI.dll"
)
clr.AddReference(
    "C:\\Program Files\\Thorlabs\\Kinesis\\Thorlabs.MotionControl.GenericMotorCLI.dll"
)
clr.AddReference(
    "C:\\Program Files\\Thorlabs\\Kinesis\\Thorlabs.MotionControl.Benchtop.DCServoCLI.dll"
)

from Thorlabs.MotionControl.DeviceManagerCLI import *
from Thorlabs.MotionControl.GenericMotorCLI import *
from Thorlabs.MotionControl.Benchtop.DCServoCLI import *
from System import Decimal  # Required for real units


"""
Look at diffrerence between coords and targer. If small enough, dont get stuck on going to the set coordinates
Add bounds to reach the limit
"""


class Server:
    """Defines all communication between the TARP server and client"""

    def __init__(self):
        """
        Defines name and type of each function
        Sync:   - Rapid functions <0.1s
                - Run immediately and pass the results to the server
        Async:  - Long running functions >0.1s
                - Poll the server to check completion
                - Must define polling rate
        """
        self.devices = {}
        self.result_dict = {}
        self.last_append = {}

        self._stop_flag = False
        self.THz_obj = None

        # ----- Create TARP server -----
        """multiTHreaded=True allows for async functions and polling"""
        self.server = tarp.server.makeServer(multiThreaded=True)

        # ----- Register RPC endpoints (sync and async) -----
        self.server.addRPCEndpoint("start_sim", self.start_sim)
        self.server.addRPCEndpoint("end_sim", self.end_sim)
        self.server.addRPCEndpoint("get_home_params", self.get_home_params)
        self.server.addRPCEndpoint("set_vel_params", self.set_vel_params)
        self.server.addRPCEndpoint("check_result_len", self.check_result_len)
        self.server.addRPCEndpoint("end_poll", self.end_poll)
        self.server.addRPCEndpoint("stop_thz", self.stop_thz)
        self.server.addRPCEndpoint("is_device_enabled", self.is_device_enabled)

        self.server.addAsyncRPCEndpoint(
            "build_device", self.build_device, suggested_wait=0.4
        )
        self.server.addAsyncRPCEndpoint(
            "start_poll", self.start_poll, suggested_wait=0.5
        )
        self.server.addAsyncRPCEndpoint(
            "get_settings", self.get_settings, suggested_wait=0.4
        )
        self.server.addAsyncRPCEndpoint("HOME", self.HOME, suggested_wait=0.4)
        self.server.addAsyncRPCEndpoint("home", self.home, suggested_wait=0.4)
        self.server.addAsyncRPCEndpoint(
            "image_init_pos", self.image_init_pos, suggested_wait=0.2
        )
        self.server.addAsyncRPCEndpoint(
            "image_movement", self.image_movement, suggested_wait=0.5
        )

        self.server.addRPCEndpoint("init_THz", self.init_THz)
        self.server.addAsyncRPCEndpoint("ref_pulse", self.ref_pulse, suggested_wait=0.2)
        self.server.addRPCEndpoint("stop_measurement", self.stop_measurement)
        self.server.addRPCEndpoint("remove_stop_flag", self.remove_stop_flag)
        self.server.addAsyncRPCEndpoint(
            "point_measure", self.point_measure, suggested_wait=0.5
        )
        self.server.addRPCEndpoint("connect_thz", self.connect_thz)

        # ----- Read config file -----
        server_args = configSingleton.get_instance()

        # ----- Parse the command line arguments -----
        # 1) Secure connection (--secure)
        # 2) Port number (--port)
        # 3) Bind address (--bind)
        # 4) Certificate and key files for secure connection
        self.server_instance = tarp.server.runServer(
            self.server,
            secure=server_args.gui.server.secure,
            certfile=server_args.gui.server.certfile,
            keyfile=server_args.gui.server.keyfile,
            port=server_args.gui.server.port,
            bindTo=server_args.gui.server.bind,
        )
        self.server_instance.serve_forever()

    # ----------------------------------------------------------------------
    # M30XY Simulation
    # ----------------------------------------------------------------------
    def start_sim(self) -> str:
        """If simulating M30XY start simulation"""
        SimulationManager.Instance.InitializeSimulations()
        return "sim started"

    def end_sim(self) -> str:
        """If simulating M30XY end simulation"""
        SimulationManager.Instance.UninitializeSimulations()
        return "sim ended"

    # ----------------------------------------------------------------------
    # M30XY initialisation/termination
    # ----------------------------------------------------------------------
    def build_device(self, serial_no: str) -> str:
        try:
            if serial_no in self.devices:
                return "Device already initialised"
            DeviceManagerCLI.BuildDeviceList()
            device = BenchtopDCServo.CreateBenchtopDCServo(serial_no)

            if device.IsDeviceBusy:
                self._stop_movement(serial_no)

            device.Connect(serial_no)
            time.sleep(
                0.25
            )  # wait statements are important to allow settings to be sent to the device

            # Get Device Information and display description
            device.GetDeviceInfo()
            # device_info = device.GetDeviceInfo()
            # print(device_info.Description)

            # Get the channel for the device
            x_channel = device.GetChannel(1)  # Returns a benchtop channel object
            y_channel = device.GetChannel(2)

            self.devices[serial_no] = {
                "device": device,
                "x_channel": x_channel,
                "y_channel": y_channel,
                "settings_initialised": False,
                "home_params_set": False,
                "vel_params_set": False,
            }

            return "Device initalised"
        except Exception as e:
            print(f"Error building device: {e}")
            return

    def start_poll(self, serial_no: str) -> str:
        """
        Start Polling and enable channel
        Polling:    rate that the device reports in terms of
                    interval in ms between updates
        """
        dev = self.check_devices(serial_no)
        x_channel = dev["x_channel"]
        y_channel = dev["y_channel"]
        x_channel.StartPolling(250)
        y_channel.StartPolling(250)
        time.sleep(0.25)
        x_channel.EnableDevice()
        y_channel.EnableDevice()
        time.sleep(0.25)
        return "Polling started"

    def end_poll(self, serial_no: str) -> str:
        """Stop polling and disconnect device"""
        dev = self.check_devices(serial_no)
        x_channel = dev["x_channel"]
        y_channel = dev["y_channel"]
        device = dev["device"]
        x_channel.StopPolling()
        y_channel.StopPolling()
        device.Disconnect()
        del self.devices[serial_no]
        return "Devivce stopped"

    def get_settings(self, serial_no: str) -> str:
        """Get the settings for the device"""
        dev = self.check_devices(serial_no)
        device = dev["device"]
        x_channel = dev["x_channel"]
        y_channel = dev["y_channel"]

        if not dev.get("settings_initialised", False):
            # Check that the settings are initialised, else error.
            if (
                not x_channel.IsSettingsInitialized()
                or not y_channel.IsSettingsInitialized()
            ):
                x_channel.WaitForSettingsInitialized(10000)  # 10 second timeout
                y_channel.WaitForSettingsInitialized(10000)
                assert device.IsSettingsInitialized() is True
            print("Connected to translation stage")
            # Load the motor configuration on the channel
            x_channel.LoadMotorConfiguration(x_channel.DeviceID)
            y_channel.LoadMotorConfiguration(y_channel.DeviceID)

            # Read in the device settings
            x_channel.MotorDeviceSettings
            dev["settings_initialised"] = True
            return "Setting initailised"
        else:
            return "Settings already initialised"

    def get_home_params(self, serial_no: str) -> str:
        """get the homing parameters for the device"""
        dev = self.check_devices(serial_no)
        x_channel = dev["x_channel"]
        y_channel = dev["y_channel"]
        if not dev.get("home_params_set", False):
            x_home_params = x_channel.GetHomingParams()
            y_home_params = y_channel.GetHomingParams()
            x_home_params.Velocity = Decimal(10.0)
            y_home_params.Velocity = Decimal(10.0)
            x_channel.SetHomingParams(x_home_params)
            y_channel.SetHomingParams(y_home_params)
            dev["home_params_set"] = True
            return "Homing parameters set"
        else:
            return "Homing parameters already set"

    def set_vel_params(self, serial_no: str, v_meas: float, acc: float) -> str:
        """
        Speed parameters for moving to the initial position
        v_meas = 2.5 [velocity is in mm/s]
        acc = 45
        """
        dev = self.check_devices(serial_no)
        x_channel = dev["x_channel"]
        y_channel = dev["y_channel"]

        if not dev.get("vel_params_set", False):
            x_vel_params = x_channel.GetVelocityParams()
            y_vel_params = y_channel.GetVelocityParams()
            x_vel_params.Acceleration = Decimal(acc)
            x_vel_params.MaxVelocity = Decimal(v_meas)
            y_vel_params.Acceleration = Decimal(acc)
            y_vel_params.MaxVelocity = Decimal(v_meas)
            x_channel.SetVelocityParams(x_vel_params)
            y_channel.SetVelocityParams(y_vel_params)
            dev["vel_params_set"] = True
            return "Velocity parameters set"
        else:
            return "Velocity parameters already set"

    # ----------------------------------------------------------------------
    # M30XY motion
    # ----------------------------------------------------------------------    
    def HOME(self, serial_no: str):
        dev = self.check_devices(serial_no)
        channels = [
            dev["x_channel"],
            dev["y_channel"]
        ]
        channels = [c for c in channels if c.CanHome]
        if not channels:
            return "No channels can home"
        for ch in channels[:-1]:
            ch.Home(0)
        channels[-1].Home(100000)
        time.sleep(0.25)
        return "Full Home"

    def home(self, serial_no: str) -> str:
        """Return to home"""
        dev = self.check_devices(serial_no)
        x_channel = dev["x_channel"]
        y_channel = dev["y_channel"]

        if dev["device"].IsDeviceBusy:
            self._stop_movement(serial_no)
            time.sleep(0.25)

        print("\nHoming stage ...")
        x_channel.MoveTo(Decimal(0), 0)
        y_channel.MoveTo(Decimal(0), 100000)
        print("Homing stage complete")
        time.sleep(0.25)
        return "Home position reached"

    def image_init_pos(self, serial_no: int, coords: np.ndarray) -> str:
        """Move M30XY and record THz pulses"""
        dev = self.check_devices(serial_no)
        x_channel = dev["x_channel"]
        y_channel = dev["y_channel"]
        device = dev["device"]

        if device.IsDeviceBusy:
            self._stop_movement(serial_no)
            time.sleep(0.25)

        x_initial = float(coords[0, 0])  # position in mm
        y_initial = float(coords[0, 1])  # position in mm
        print("\nMoving to initial position ...")

        x_channel.MoveTo(Decimal(x_initial), 0)
        y_channel.MoveTo(Decimal(y_initial), 100000)
        time.sleep(0.25)
        return "Initial position reached"

    def image_movement(self, serial_no: int, coords: np.ndarray) -> str:
        """Move M30XY and record THz pulses"""
        dev = self.check_devices(serial_no)
        x_channel = dev["x_channel"]
        y_channel = dev["y_channel"]
        device = dev["device"]

        print("\nImaging with THz ...")
        # time the measurement
        measurement_time_start = time.time()

        self.result_dict[serial_no] = {}

        # Move stage and record pulses
        for i in range(1, len(coords)):
            print("loop at", i)
            if self._stop_flag:
                break

            self._stop_movement(serial_no)

            loop_time_start = time.time()
            first_coord = True

            time.sleep(0.25)

            x_channel.MoveTo(Decimal(float(coords[i, 0])), 0)
            y_channel.MoveTo(Decimal(float(coords[i, 1])), 0)

            # check if enough time has passes
            # wait so allow previous movement to complete
            time.sleep(0.25)

            print("\nEnd Point: ", i)
            while True:
                if self._stop_flag:
                    self._stop_movement(serial_no)
                    break
                # record current position
                x0 = float(str(x_channel.Position).replace(",", "."))
                y0 = float(str(y_channel.Position).replace(",", "."))

                # record THz pulse
                if self.THz_obj.thz_connection:
                    pulse_single = np.array(self.THz_obj.record_a_pulse2())
                else:
                    pulse_single = 0
                    time.sleep(0.09)

                # record current position
                x1 = float(str(x_channel.Position).replace(",", "."))
                y1 = float(str(y_channel.Position).replace(",", "."))

                # record coordinate position during THz measurement
                pos = [(x0 + x1) / 2, (y0 + y1) / 2]
                if first_coord:
                    coord_list = [pos]
                    wf_list = [pulse_single]
                    first_coord = False
                else:
                    coord_list.append(pos)
                    wf_list.append(pulse_single)
                if not x_channel.IsEnabled:
                    print("CHANNEL NOT ENABLED")
                    break
                if pos[0] == coords[i, 0] and pos[1] == coords[i, 1]:
                    break

            # Add results to a dict
            # Each path between nodes will have seperate indices
            coord_array = np.vstack(coord_list)
            wf_array = np.vstack(wf_list)
            self.result_dict[serial_no][i] = {
                "coord_array": coord_array,
                "wf_array": wf_array,
            }
            loop_time_end = time.time()
            self.result_dict[serial_no][i]["loop_time"] = (
                loop_time_end - loop_time_start
            )
            self.result_dict[serial_no][i]["progress"] = i / (len(coords) - 1)

        measurement_time_end = time.time()
        m_time = measurement_time_end - measurement_time_start
        # print(devices, result_dict, last_append)
        return (
            f"Measurement Complete - OK to remove the probe\nMeasurement took {m_time}s"
        )

    # ----------------------------------------------------------------------
    # Results utils
    # ----------------------------------------------------------------------
    def check_result_len(self, serial_no: str) -> Dict | None:
        current_dict = self.result_dict.get(serial_no, {})
        if not current_dict:
            current_entry = -1
        else:
            current_entry = max(current_dict.keys())
        if current_entry != self.last_append.get(serial_no, -1):
            if current_entry == -1:
                return None
            self.last_append[serial_no] = current_entry
            # print(result_dict)
            # print(f"New value appended is {current_entry}")
            return self.result_dict[serial_no][current_entry]
        return None

    # ----------------------------------------------------------------------
    # M30XY utils
    # ----------------------------------------------------------------------
    def check_devices(self, serial_no: str) -> dict:
        """Checks if device has been initialised"""
        dev = self.devices.get(serial_no)
        if not dev:
            raise Exception(f"No device with serial number {serial_no} found")
        return dev

    def stop_measurement(self) -> None:
        """Called when measurement aborted"""
        self._stop_flag = True
        print(f"stop flagged {self._stop_flag}")

    def _stop_movement(self, serial_no: str) -> None:
        """Stops M30XY motion"""
        dev = self.check_devices(serial_no)
        x_channel = dev["x_channel"]
        y_channel = dev["y_channel"]

        if self._check_moving(x_channel):
            x_channel.Stop(0)
        if self._check_moving(y_channel):
            y_channel.Stop(0)
        time.sleep(0.25)
        if self._check_moving(x_channel) and self._check_moving(y_channel):
            self._stop_movement(serial_no)

    def _check_moving(self, channel):
        return channel.Status.IsInMotion

    def remove_stop_flag(self) -> None:
        self._stop_flag = False

    def _check_enabled(self, channel) -> bool:
        return channel.IsEnabled

    def is_device_enabled(self, serial_no: str) -> bool:
        dev = self.check_devices(serial_no)
        x_channel = dev["x_channel"]
        y_channel = dev["y_channel"]
        if self._check_enabled(x_channel) and self._check_enabled(y_channel):
            return True
        else:
            return False
    # ----------------------------------------------------------------------
    # THz control
    # ----------------------------------------------------------------------
    def init_THz(self, ip: str, port: int):
        """Initialise THz device"""
        print("in init")
        self.THz_obj = THz(ip, port)
        print(len(self.THz_obj.time_axis))
        if self.THz_obj.thz_connection:
            if len(self.THz_obj.time_axis) > 0:
                print(len(self.THz_obj.time_axis))
                return self.THz_obj.time_axis

    def connect_thz(self):
        print("in connection")
        self.THz_obj.connect()
        if self.THz_obj.thz_connection:
            if len(self.THz_obj.time_axis) > 0:
                print(len(self.THz_obj.time_axis))
                return self.THz_obj.time_axis

    def ref_pulse(self):
        """
        Record a ref pulse and also
        use for storage size of wfs.
        Must be at home position"""
        if self.THz_obj.thz_connection:
            pulse_ref = np.array(self.THz_obj.record_a_pulse2())
            print("\nReference recorded")
        else:
            pulse_ref = 0
            print("\nNo THz connection, reference pulse not recorded")
        return pulse_ref

    def point_measure(self, measurement_time: float):
        """
        Record a point measurement for X seconds.
        Must be at home position
        """
        start_time = time.time()
        if self.THz_obj.thz_connection:
            wf_array_occ = [np.array(self.THz_obj.record_a_pulse2())]
        else:
            wf_array_occ = 0
            print("\nNo THz connection, point measurement not recorded")
        while time.time() - start_time < measurement_time:
            if self._stop_flag:
                break

            if self.THz_obj.thz_connection:
                pulse_single = np.array(self.THz_obj.record_a_pulse2())
            else:
                pulse_single = 0
            wf_array_occ = np.vstack((wf_array_occ, pulse_single))
        print("Point measurement complete")
        return wf_array_occ

    def stop_thz(self):
        self.THz_obj.stop_recording()

def main() -> None:
    Server()


if __name__ == "__main__":
    main()
