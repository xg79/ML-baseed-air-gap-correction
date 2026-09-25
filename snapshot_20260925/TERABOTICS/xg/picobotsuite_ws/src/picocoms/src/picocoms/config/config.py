import yaml
from pydantic import BaseModel
from picocoms.utils.paths import BASE
from typing import List

# ----- File path to config -----
gui_config_yaml_path = BASE / "config" / "gui_config.yaml"
ros_config_yaml_path = BASE / "config" / "ros_config.yaml"


# ----- Config Subclasses -----
class ServerCongifg(BaseModel):
    """Server information"""

    secure: bool = False
    bind: str
    port: int
    certfile: str
    keyfile: str


class ThzPointConfig(BaseModel):
    """Point measurement parameters"""

    point_time: float


class ThzImageConfig(BaseModel):
    """Image measurement parameters"""

    point_time: float
    xmin: float
    xmax: float
    ymin: float
    ymax: float
    dy: float


# ----- Config Classes -----
class FilePaths(BaseModel):
    """Paths to file storage"""

    logs: str
    results: str
    visual_depth: int


class MenloConfig(BaseModel):
    """MenloTeraSmart information"""

    bind: str
    port: int


class StartStopConfig(BaseModel):
    """Robot subclasses"""

    manual_robot_setup: bool
    manual_robot_shutdown: bool
    manual_camera_kuka_shutdown: bool
    kuka_camera_independant: bool
    get_force: bool
    get_z: bool


class StageConfig(BaseModel):
    """M30XY information"""

    test_serial_no: str
    serial_no: str
    velocity: float
    acceleration: float


class ThzConfig(BaseModel):
    """THz subclasses"""

    point_default: ThzPointConfig
    image_default: ThzImageConfig


class EndoConfig(BaseModel):
    save_wait_time: float


class GuiConfig(BaseModel):
    """GUI related configs"""

    menlo: MenloConfig
    paths: FilePaths
    start_stop: StartStopConfig
    server: ServerCongifg
    stage: StageConfig
    thz: ThzConfig
    endo: EndoConfig


# ----- Config Subsubclasses -----
class RobotHomePosition(BaseModel):
    x: float
    y: float
    z: float


class RobotHomeOrientation(BaseModel):
    x: float
    y: float
    z: float
    w: float


class RobotHomeConfig(BaseModel):
    """Arm home positions"""

    pos: RobotHomePosition
    orientation: RobotHomeOrientation


class Timeout(BaseModel):
    default: float
    max: float


class FileAppendage(BaseModel):
    robot_motion: str
    detection: str
    wrench: str
    force_controller: str
    contact_force_controller: str
    send_pose: str
    record_bag: List[str]
    read_bag: List[str]


class Topics(BaseModel):
    robot_run: str
    force_topic: str
    current_pose: str


class Service(BaseModel):
    set_sensor_bias: str


class ROSServerCongifg(BaseModel):
    """Server information"""

    
    
    secure: bool = False
    bind: str
    port: int
    certfile: str
    keyfile: str


class RosConfig(BaseModel):
    """"""

    timeout: Timeout
    lauch_files_appendage: FileAppendage
    topics: Topics
    service: Service
    home: RobotHomeConfig
    force: float
    package_name: str
    server: ROSServerCongifg


class Config(BaseModel):
    """Parent config class"""

    ros: RosConfig
    gui: GuiConfig

    @classmethod
    def load(
        cls, gui_path: str = gui_config_yaml_path, ros_path: str = ros_config_yaml_path
    ):
        with open(gui_path, "r") as f:
            gui_data = yaml.safe_load(f)
        with open(ros_path, "r") as f:
            ros_data = yaml.safe_load(f)

        gui = GuiConfig(**gui_data)
        ros = RosConfig(**ros_data)

        gui._path = gui_path
        ros._path = ros_path

        return cls(gui=gui, ros=ros)

    # Caveat:
    #       - can no longer use primitive values in QT (i.e. self.value = self.THz_default_value)
    #       - must use object reference:
    #           - self.ref = config.class.subclass, this is a reference to ThzPointConfig instance
    #           - then to get the value:
    #               self.ref.value in functions
    #           - they will update live, hopefully
    #           - If you want to pass them into functions, use:
    #               lambda: self.ref.val
    #               or
    #               lambda: config.class.subclass.val
    #             To call these in the function, must use () appended on the end

    def _find_change(self, old: dict, new: dict) -> dict:
        """
        Find all nested changes between the current
        config instance and old .yaml file
        """
        changes = {}
        for key, new_val in new.items():
            old_val = old.get(key)
            if isinstance(new_val, dict) and isinstance(old_val, dict):
                sub_changes = self._find_change(old_val, new_val)
                if sub_changes:
                    changes[key] = sub_changes
            elif old_val != new_val:
                changes[key] = new_val
        return changes

    def _nested_updates(self, target: BaseModel, updates: dict) -> None:
        """Apply the changes to the instace of the object"""
        for key, value in updates.items():
            current = getattr(target, key)
            if isinstance(value, dict) and isinstance(current, BaseModel):
                self._nested_updates(current, value)
            else:
                setattr(target, key, value)

    def _save_section(self, section: BaseModel, path: str) -> dict:
        with open(path, "r") as f:
            old = yaml.safe_load(f)
        new = section.model_dump()
        changes = self._find_change(old, new)
        self._nested_updates(section, changes)

        if changes:
            with open(path, "w") as f:
                yaml.safe_dump(new, f)
        return changes

    def reload(self) -> dict:
        """Reload and update .yaml file"""
        gui_changes = self._save_section(self.gui, self.gui._path)
        ros_changes = self._save_section(self.ros, self.ros._path)
        changes = {
            "gui": gui_changes,
            "ros": ros_changes,
        }
        return changes
