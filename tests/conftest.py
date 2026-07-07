import os
import pathlib
import shutil
import tempfile

# Configure the plugin BEFORE it is imported so the config/store singletons
# pick up a temporary, isolated data root and skip the host config file.
_data_root = pathlib.Path(tempfile.gettempdir()) / "echo-plugin-test-data"
shutil.rmtree(_data_root, ignore_errors=True)
_data_root.mkdir(parents=True, exist_ok=True)

os.environ["ECHOCONFIGPATH"] = "/nonexistent-echo-config-for-tests"
os.environ["DATAROOTFOLDER"] = str(_data_root)
