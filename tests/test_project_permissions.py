import unittest
from pathlib import Path
import wrapper

class ProjectPermissions(unittest.TestCase):
    def test_menu_project_writable(self):
        self.assertEqual(wrapper.codex_sandbox(str(Path.cwd())), "workspace-write")

    def test_without_selected_project_read_only(self):
        for path in (None, "", "."):
            self.assertEqual(wrapper.codex_sandbox(path), "read-only")
