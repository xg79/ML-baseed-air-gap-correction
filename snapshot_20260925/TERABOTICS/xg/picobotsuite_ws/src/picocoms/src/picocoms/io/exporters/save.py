import numpy as np
from pathlib import Path
import logging

# def clean_folder(folder: str):

# def clean_file(filename: str):
#     name = filename.strip()

logger = logging.getLogger(__name__)
# def build_save_path(base_folder: Path, folder: str, file: str):


def save_results(
    results: dict[str, np.ndarray | None], file_path: Path | str, file_name: str
) -> None:
    logger.debug(
        "Saving results to file", extra={"file_path": file_path, "file_name": file_name}
    )
    print(file_path, file_name)
    cleaned_results = {k: v for k, v in results.items() if v is not None}
    file_path = Path(file_path)
    file_path.mkdir(parents=True, exist_ok=True)
    np.savez(file_path / file_name, **cleaned_results)
