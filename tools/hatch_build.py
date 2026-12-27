"""Builds the Blood engine and tags the wheel for this platform, for any Python 3."""

import platform
import subprocess
import sys

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class EngineHook(BuildHookInterface):
    def initialize(self, version, build_data):
        subprocess.run(["sh", "tools/build_engine.sh"], cwd=self.root, check=True)
        if sys.platform == "darwin":
            system = "macosx_15_0"  # The oldest Blood supports.
        else:
            # Linked against this system's glibc, it may not run with an older one.
            system = "manylinux_" + platform.libc_ver()[1].replace(".", "_")
        build_data["pure_python"] = False
        build_data["tag"] = f"py3-none-{system}_{platform.machine()}"
