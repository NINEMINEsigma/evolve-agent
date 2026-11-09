"""Detect runtime package managers through the physical filesystem service."""

from interface.filesystem import IFileSystem
from util.pkgmgr import package_manager_candidates


def detect_package_manager() -> str:
    from system.application import Application

    filesystem = Application.current().get_system(IFileSystem)
    for detect_name, bin_name in package_manager_candidates():
        if filesystem.which(detect_name):
            return bin_name
    raise FileNotFoundError("Neither pnpm nor npm found in PATH")
