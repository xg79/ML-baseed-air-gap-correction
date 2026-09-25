import requests
import time



# Replace with the IP of your Windows machine running the Flask server
SERVER_URL = "http://192.170.10.10:5000"

def init_devices():
    print("→ Initializing THz and stage devices ...")
    data = {
        "ip": "127.0.0.1",  # Must be localhost from the perspective of the Windows machine
        "port": 8001
    }
    try:
        r = requests.post(f"{SERVER_URL}/init", json=data, timeout=10)
        print("Initialization response:", r.status_code, r.text)
    except Exception as e:
        print("Initialization failed:", e)

def get_pulse():
    print("→ Requesting pulse data ...")
    try:
        r = requests.get(f"{SERVER_URL}/pulse", timeout=10)
        print("Pulse response:", r.status_code)
        if r.ok:
            pulse = r.json().get("pulse", [])
            print(f"Number of pulse data points received: {len(pulse)}")
        else:
            print("Error message:", r.text)
    except Exception as e:
        print("Error while requesting pulse data:", e)


def get_time_axis():
    print("→ Requesting time axis ...")
    try:
        r = requests.get(f"{SERVER_URL}/time_axis", timeout=5)
        print("Time axis response:", r.status_code)
        if r.ok:
            time_axis = r.json().get("time_axis", [])
            print(f"Number of time axis points received: {len(time_axis)}")
        else:
            print("Error message:", r.text)
    except Exception as e:
        print("Error while requesting time axis:", e)



def move_stage(x, y):
    print(f"→ Moving stage to x={x}, y={y} ...")
    try:
        r = requests.post(
            f"{SERVER_URL}/move",
            json={"x": x, "y": y},
            timeout=10
        )
        print("Move response:", r.status_code, r.text)
    except Exception as e:
        print("Move failed:", e)

def home_stage():
    print("→ Moving stage to home position (0, 0) ...")
    move_stage(0, 0)

def get_position():
    print("→ Getting current stage position ...")
    try:
        r = requests.get(f"{SERVER_URL}/position", timeout=5)
        print("Position response:", r.status_code, r.text)
    except Exception as e:
        print("Failed to get position:", e)

if __name__ == "__main__":
    print("===== Remote Control Test from Linux Client =====")

    init_devices()
    time.sleep(2)

    get_pulse()
    time.sleep(1)

    move_stage(5, 10)
    time.sleep(2)

    get_position()
    time.sleep(1)

    home_stage()
    time.sleep(2)

    get_position()

    get_time_axis()

