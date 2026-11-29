"""Include the installed distributions' redistribution notices in the Windows bundle."""
import shutil
import sys
from importlib.metadata import distribution
from pathlib import Path


target = Path(sys.argv[1])
target.mkdir(parents=True, exist_ok=True)
python_home = Path(sys.base_prefix)
shutil.copy2(python_home/"LICENSE.txt", target/"Python-LICENSE.txt")
tk_license = python_home/"tcl"/"tk8.6"/"license.terms"
if tk_license.exists():
    shutil.copy2(tk_license, target/"Tk-license.terms")

packages = (
    "numpy", "opencv-python-headless", "pillow", "pywin32", "requests", "urllib3",
    "openvino", "openvino-telemetry", "cv2-enumerate-cameras", "pyinstaller",
    "certifi", "charset-normalizer", "idna",
)
for package in packages:
    dist = distribution(package)
    for item in dist.files or ():
        if ".dist-info/" not in item.as_posix():
            continue
        if not item.name.lower().startswith(("license", "notice", "copying")):
            continue
        relative_path = Path(*item.parts[1:])
        output = target/package/relative_path
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(dist.locate_file(item), output)
