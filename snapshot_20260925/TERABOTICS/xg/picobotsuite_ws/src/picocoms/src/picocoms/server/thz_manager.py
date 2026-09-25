import time
import socket
import struct


class THz:
    """
    Connect to the TeraSmart system
    Legacy code: see if it can be improved upon later
    """

    def __init__(self, ip: str, port: int):
        # THz system communication and settings
        self.ip_addr = ip
        self.port = port
        self.start_time = -350
        self.end_time = -300
        self.thz_connection = False
        self.time_axis = None
        self.connect()

    def connect(self) -> None:
        try:
            if self.thz_connection:
                print("Already connected to THz system")
                self.numpoints = self.submit(
                    "GETNUMBEROFPOINTS", "i", 32
                )  # number of points of the pulse
                time_axis_bytes = 8 * self.numpoints[0]
                self.time_axis = self.submit("GETTIMEAXIS", "d", time_axis_bytes)
                return
            return_value = self.submit(
                "STOP", "?", 8
            )  # Starting/Stopping Spectrometer if scanning
            return_value = self.submit("GETSTATUS", "i", 32)  # getting the status
            return_value = self.submit(
                f"SETSTARTVALUE {self.start_time}", "?", 8
            )  # setting the start of the scan
            return_value = self.submit(
                f"SETENDVALUE {self.end_time}", "?", 8
            )  # setting the end of the scan
            return_value = self.submit(
                "START", "?", 8
            )  # StartingSpectrometer if scanning
            print("\nConnected to TeraSMART ScanControl system")
            time.sleep(3)
            self.numpoints = self.submit(
                "GETNUMBEROFPOINTS", "i", 32
            )  # number of points of the pulse
            time_axis_bytes = 8 * self.numpoints[0]
            self.time_axis = self.submit(
                "GETTIMEAXIS", "d", time_axis_bytes
            )  # array with the time data
            # self = properties of the class
            # coord = only there to save data to. Current coordinate
            self.thz_connection = True
            return
        except Exception:
            self.thz_connection = False
            print("THz not initialized")

    def record_a_pulse2(self) -> list:
        pulse_data = self.submit(
            "GETLATESTPULSE", "d", 8 * self.numpoints[0]
        )  # array with the pulse data
        return pulse_data

    def submit(self, command: str, type_id: str, n_bit: int):
        sock = socket.socket()
        sock.connect((self.ip_addr, self.port))
        sock.sendall(command.encode("utf-8"))
        time.sleep(0.075)
        return_value = [
            e[0] for e in list(struct.iter_unpack(type_id, sock.recv(n_bit)))
        ]
        sock.close()
        return return_value

    def CommandCompleteFunction(ulong, taskID):
        if (_taskID > 0) & (_taskID == taskID):
            _taskComplete = True
            return True

    def stop_recording(self):
        return_value = self.submit("STOP", "?", 8)