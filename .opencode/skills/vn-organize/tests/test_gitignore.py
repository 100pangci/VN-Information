import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]


@unittest.skipUnless(shutil.which("git"), "Git is required to verify publication rules")
class GitignoreTests(unittest.TestCase):
    def test_private_files_are_ignored_but_skill_sources_are_publishable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copyfile(PROJECT_ROOT / ".gitignore", root / ".gitignore")
            subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True)
            private = [
                "reports/inventory.json", "reports/execution.md", "reports/progress.json",
                ".opencode/skills/vn-organize/library.local.json",
                "AGENTS.md", "notes.local.md", ".env", ".env.production",
                ".opencode/package.json", ".opencode/node_modules/package/index.js",
                ".opencode/skills/vn-organize/scripts/__pycache__/module.cpython-313.pyc",
            ]
            public = [
                "README.md", ".gitignore", ".env.example",
                ".opencode/skills/vn-organize/SKILL.md",
                ".opencode/skills/vn-organize/library.example.json",
                ".opencode/skills/vn-organize/naming.json",
                ".opencode/skills/vn-organize/scripts/vndb_query.py",
                ".opencode/skills/vn-organize/tests/test_workflows.py",
            ]
            for name in private + public:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                if name != ".gitignore":
                    path.write_text("example\n", encoding="utf-8")
            result = subprocess.run([
                "git", "-c", "core.excludesFile=/dev/null", "-C", str(root),
                "ls-files", "--others", "--exclude-standard", "-z",
            ], check=True, capture_output=True)
            manifest = set(result.stdout.decode().rstrip("\0").split("\0"))
            self.assertEqual(manifest, set(public))


if __name__ == "__main__":
    unittest.main()
