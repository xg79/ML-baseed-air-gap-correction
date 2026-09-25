import tarp.server

class NullServer:
    """
    Defines all communication between the TARP server and client
    Set requests to be 5 per second for GETs
    """

    def __init__(self):
        """
        Defines name and type of each function
        GET:   - Read from the server
        POST:  - Send data to the server
        """

        self.ALLOWED_CALLS = {
            "go_home": self.go_home,
            "toggle_robot_motion": self.toggle_robot_motion,
            "toggle_wrench": self.toggle_wrench,
            "toggle_detection": self.toggle_detection,
            "toggle_send_pose": self.toggle_send_pose,
            "bias_force_b": self.bias_force_b,
            "measurement_started": self.measurement_started,
            "measurement_stopped": self.measurement_stopped,
        }

        # ----- Create TARP server -----
        self.server = tarp.server.makeServer()

        # ----- Register RPC endpoints (sync and async) -----
        self.server.addPostEndpoint("robot_launch_sim", self.robot_launch_sim)
        self.server.addPostEndpoint("launch_robot", self.launch_robot)
        self.server.addPostEndpoint("launch_cam", self.launch_cam)
        self.server.addPostEndpoint("stop_robot", self.stop_robot)
        self.server.addPostEndpoint("cam_stop", self.cam_stop)

        self.server.addPostEndpoint("_call", self._call)

        self.server.addGetEndpoint("get_vals", self.get_vals)


        self.server_instance = tarp.server.runServer(
            self.server,
            secure="",  # "Run server with secure connection (HTTPS)"
            certfile="",  # "Certificate file for secure connection (default: snakeoil.pem)"
            keyfile="",  # "Key file for secure connection (default: snakeoil.key)"
            port=8282,
            bindTo="127.0.0.1",
            single_thread=True,
        )

        self.server_instance.serve_forever()

    # ----------------------------------------------------------------------
    # Setup
    # ----------------------------------------------------------------------

    def robot_launch_sim(self, params, body):
        print(params)
        print(body)

    def launch_robot(self, params, body):
        print(params)
        print(body)

    def launch_cam(self, params, body):
        print(params)
        print(body)

    def stop_robot(self, params, body):
        print(params)
        print(body)

    def cam_stop(self, params, body):
        print(params)
        print(body)

    def _call(self, params, body):
        print(params)
        print(body)
        call_args = {k: v for k, v in body.items() if k != "function_name"}

        name = body.get("function_name", None)
        if name not in self.ALLOWED_CALLS:
            return {"error": "Invalid function"}, 400

        func = self.ALLOWED_CALLS[name]
        print("_call invoked: function_name=", name, " args=", call_args)

        if call_args:
            func(**call_args)
        else:
            func()


    def toggle_robot_motion(self, state: bool) -> None:
        print("Called: toggle_robot_motion")
        print(state)

    def toggle_wrench(self, state: bool) -> None:
        print("Called: toggle_wrench")
        print(state)

    def toggle_detection(self, state):
        print("Called: toggle_detection")
        print(state)

    def bias_force_b(self):
        print("Called: bias_forece_b")

    def go_home(self):
        print("Called: go_home")

    def toggle_send_pose(self, state: bool):
        print("Called: toggle_detection")
        print(state)

    def toggle_force_controller(self, state, desired_force=None, **settings):
        print("Called: toggle_force_controller")
        print(state, desired_force, settings)

    def configure_force_controller(self, **settings):
        print("Called: configure_force_controller")
        print(settings)

    def stop_timer(self) -> None:
        print("Called: stop_timer")


    def measurement_started(self):
        print("Called: measurement_started")

    def measurement_stopped(self):
        print("Called: measurement_stopped")

    def get_vals(self):
        print("Called: get_vals")


def main():
    NullServer()

if __name__ == "__main__":
    NullServer()
