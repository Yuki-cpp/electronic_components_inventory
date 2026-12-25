"""Puts the interface into the wheel, so that `uv tool install .` gives a complete app."""

import sys
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class InterfaceHook(BuildHookInterface):
    def initialize(self, version, build_data):
        # While developing, the interface is built or served by hand.
        if version == 'editable':
            return
        folder = str(Path(self.root) / 'packaging')
        sys.path.insert(0, folder)
        try:
            import interface
        finally:
            sys.path.remove(folder)
        interface.build()
