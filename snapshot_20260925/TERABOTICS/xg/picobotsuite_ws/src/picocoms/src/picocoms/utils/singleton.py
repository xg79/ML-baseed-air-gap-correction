from picocoms.core.measurement_control.tarp_manager import tarpManager
from picocoms.config.config import Config
from picocoms.server.thz_manager import THz
from picocoms.core.measurement_control.progress import ProgressBar


class configSingleton:
    """Creates config singleton"""

    _instance: Config | None = None

    @classmethod
    def get_instance(cls) -> Config:
        if cls._instance is None:
            cls._instance = Config.load()
        return cls._instance


class tarpManagerSingleton:
    """Creates tarp singleton"""

    _instance: tarpManager | None = None

    @classmethod
    def get_instance(cls) -> tarpManager:
        if cls._instance is not None:
            return cls._instance

        cfg = configSingleton.get_instance()
        cls._instance = tarpManager(config=cfg)
        return cls._instance

    def reload(cls):
        """
        Call when config has been updated
        Forces reload of config and tarp singletons
        """
        cls._instance = None
        configSingleton._instance = None
        return cls.get_instance()


class progressBarSingleton:
    """
    Creates progressbar singleton
    Currently UNUSED
    """

    _instance: ProgressBar | None = None

    @classmethod
    def get_instance(cls, mode, inputs) -> ProgressBar:
        if cls._instance is None:
            cls._instance = ProgressBar(mode, inputs)
        return cls._instance
