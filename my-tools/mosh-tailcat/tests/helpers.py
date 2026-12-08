"""Load the mosh-tailcat script as a module, with its state in a temp folder."""
import importlib.machinery
import importlib.util
import os
import shutil
import tempfile
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", ".local", "bin", "mosh-tailcat")


def load_script(path=SCRIPT, name="mosh_tailcat"):
    loader = importlib.machinery.SourceFileLoader(name, os.path.abspath(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def temp_folder(test_case):
    folder = tempfile.mkdtemp(prefix="mosh-tailcat-test-")
    test_case.addCleanup(shutil.rmtree, folder, True)
    return folder


def isolated_script(test_case):
    """The script with its hosts file, cache and log in a temp folder."""
    module = load_script()
    folder = temp_folder(test_case)
    module.HOSTS_FILE = os.path.join(folder, "hosts")
    module.CACHE_DIR = os.path.join(folder, "cache")
    os.makedirs(module.CACHE_DIR)
    module.CLIENT_LOG = os.path.join(module.CACHE_DIR, "client.log")
    module.log_path = module.CLIENT_LOG
    return module, folder


# The forwarder is detached on purpose and outlives the Popen object.
warnings.filterwarnings("ignore", message="subprocess .* is still running", category=ResourceWarning)
