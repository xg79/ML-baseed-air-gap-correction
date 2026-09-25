from PyQt6.QtCore import QObject, pyqtSignal
import numpy as np
import time
import tarp.client


class pathFunctions:
    """
    Calculate values related to the path
    taken by the M30XY
    """

    def __init__(self, params: dict, v_max: float, acc: float, picobot_freq: float):
        self.xin = params["xmin"]
        self.xend = params["xmax"]
        self.yin = params["ymin"]
        self.yend = params["ymax"]
        self.dy = params["dy"]
        self.v_max = v_max
        self.acc = acc
        self.picobot_freq = picobot_freq

        self.coords = None
        self.diag_lens = None
        self.tot_len = None
        self.est_runtime = None
        self.diffs = None

    def generate_default_grid(self) -> np.ndarray:
        """
        Return the coordinates of the path
        for the default values in .yaml config
        """
        y = np.arange(self.yin(), self.yend() + self.dy(), self.dy())
        y[-1] = self.yend()
        x = np.empty(y.shape)
        x[::2] = self.xin()
        x[1::2] = self.xend()
        out_coords = np.array([x, y])
        self.coords = np.transpose(out_coords)
        return self.coords

    def generate_grid(self) -> np.ndarray:
        """Return the coordinates of the path"""
        y = np.arange(self.yin, self.yend + self.dy, self.dy)
        y[-1] = self.yend
        x = np.empty(y.shape)
        x[::2] = self.xin
        x[1::2] = self.xend
        out_coords = np.array([x, y])
        self.coords = np.transpose(out_coords)
        return self.coords

    def path_length(self) -> tuple:
        """Returns the length of the calculated path"""
        if self.coords is None:
            print("need to generatre coordinates")
            return 0
        else:
            diffs = np.diff(self.coords, axis=0)
            self.diag_lens = np.linalg.norm(diffs, axis=1)
            self.tot_len = self.diag_lens.sum()
            return self.diag_lens, self.tot_len

    def no_path_nodes(self) -> int:
        """Returns how many nodes are on the path"""
        if self.coords is None:
            print("need to generatre coordinates")
            return 0
        elif self.diag_lens is None:
            self.diffs = np.diff(self.coords, axis=0)
            self.diag_lens = np.linalg.norm(self.diffs, axis=1)
            return np.shape(self.diag_lens)[0]
        else:
            return int(np.shape(self.diag_lens)[0])

    def travel_time(self) -> float:
        """
        Estimates the runtime of the calculated path.
        Using SUVAT and estimating the time stopping
        at each node
        """
        if self.coords is None:
            print("need to generate coords")
            return "No est"
        else:
            self.diffs = np.diff(self.coords, axis=0)
            if not self.diag_lens:
                self.diag_lens = np.linalg.norm(self.diffs, axis=1)
            # SUVAT to get eqs
            s_acc = (self.v_max**2) / (2 * self.acc)
            # Case 1: s_a is short (pretty much always)
            time_moving_l = self.diag_lens / self.v_max + self.v_max / self.acc

            # Case 2: s_a is longer than diagonal length (machine broken)
            time_movin_s = 2 * np.sqrt(self.diag_lens / self.acc)

            # 2*s_acc to allow for acceleration and deceleration
            time_moving = np.where(
                self.diag_lens >= 2 * s_acc, time_moving_l, time_movin_s
            )
            tot_time = time_moving.sum()
            self.est_runtime = (
                tot_time + len(time_moving) * 1 + len(time_moving) / self.picobot_freq
            )
            return self.est_runtime


class runAsyncFunction(QObject):
    """
    Runs all Asynchronous TARP functions

    Emits:  - nodeReached (int):    The node that has been reached.
                                    - Progress bar updates
                                    - Progress plot updates
            - measurementFinished (bool):   True when '_get_result_arrays'
                                            is called. This only happens
                                            if function if timed,
                                            i.e. for 'image_movement'
    """

    nodeReached = pyqtSignal(int)
    # Added to allow for aborts later
    measurementFinished = pyqtSignal(bool)

    def __init__(self, controller: tarp.client.client):
        super().__init__()
        self.client = controller
        self.coord_array = []
        self.wf_array = []
        self.loop_times = []
        self.node_number = None
        self.coord_result = None
        self.wf_result = None
        self._stop_flag = None

    def run(
        self, function_name: str, *args, callback: callable = None, **kargs
    ) -> str | dict:
        """The parent 'run' function"""
        func = self._get_function(function_name)
        handle = func(*args, **kargs)
        timed = self._timed(function_name)
        return self._execute_async(handle, function_name, callback, timed)

    def _get_function(self, name: str) -> callable:
        """Checks to see if the inputted function is valid"""
        func = getattr(self.client, name)
        if not func:
            raise AttributeError(f"Function '{name}' not found")
        return func

    def _timed(self, name: str) -> bool:
        """Set specific async function to be timed"""
        self.node_number = 0
        return name == "image_movement"

    def _execute_async(
        self,
        handle: tarp.client.client.asyncResult,
        name: str,
        callback: callable,
        timed: bool | None,
    ) -> str | np.ndarray:
        """Run the asynchronous functions"""
        start_time = time.time() if timed else None

        while True:
            if self._stop_flag:
                print("STOPPING")
                self.client.stop_measurement()
                print("WAITCYCLE")
                time.sleep(0.4)
                result = handle.waitCycle()
                print(result)
                print("CALLBACK")
                self._run_callback(callback)
                self._get_result_arrays()
                # if result:
                #     return self._finalise(handle, start_time, timed)
                return
            status = handle.status()

            if status == "in_progress":
                result = handle.waitCycle()
                self._run_callback(callback)
                if result is not None:
                    return self._finalise(handle, start_time, timed)

            elif status == "completed":
                self._run_callback(callback)
                return self._finalise(handle, start_time, timed)

            elif status == "failed":
                raise RuntimeError(f"{name} failed")
            else:
                raise RuntimeError(f"Unexpected status : {status}")

    def _run_callback(self, callback: callable) -> None:
        """If callable, run the callable each poll"""
        if not callback:
            return
        result_state = callback()
        if result_state:
            self.coord_array.append(result_state["coord_array"])
            self.wf_array.append(result_state["wf_array"])
            self.loop_times.append(result_state["loop_time"])
            self.node_number += 1
            self.nodeReached.emit(self.node_number)

    def _finalise(
        self,
        handle: tarp.client.client.asyncResult,
        start: float | None,
        timed: bool | None,
    ) -> str | np.ndarray:
        """Finish the asynchronous function, send final poll to the server"""
        if timed:
            end = time.time()
            # print(f"Linux runtime is {end - start}s")
            self._get_result_arrays()
        # wait = handle.wait()
        # print(f"returned type: {type(wait)}")
        # return wait
        return handle.wait()

    def _get_result_arrays(self) -> None:
        """Put results from callback into np.ndarrays"""
        # Defensive: callbacks may not have appended any results (abort early)
        self.coord_result = None
        self.wf_result = None

        if self.coord_array:
            # Try to stack into a 2D array; fall back to a plain array if shapes differ
            try:
                self.coord_result = np.vstack(self.coord_array)
            except Exception:
                try:
                    self.coord_result = np.array(self.coord_array)
                except Exception:
                    self.coord_result = None

        if self.wf_array:
            try:
                self.wf_result = np.vstack(self.wf_array)
            except Exception:
                try:
                    self.wf_result = np.array(self.wf_array)
                except Exception:
                    self.wf_result = None

        # Signal that measurement processing (including abort cases) has finished
        self.measurementFinished.emit(True)
        return

    def collect_results(self) -> dict[str, np.ndarray | None]:
        """
        wf_array_occ -> point_wfs
        """
        return {
            "coords": self.coord_result,
            "wfs": self.wf_result,
        }

    def clear_results(self):
        self.coord_array = []
        self.wf_array = []
        self.coord_result = None
        self.wf_result = None