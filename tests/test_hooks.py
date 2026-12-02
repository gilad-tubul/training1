import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "block_push_to_main.py"


def git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True)


class TestBlockPushToMain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.on_main = str(Path(cls.tmp.name) / "on-main")
        cls.on_feature = str(Path(cls.tmp.name) / "on-feature")
        for repo, branch in ((cls.on_main, "main"), (cls.on_feature, "feature")):
            git(cls.tmp.name, "init", "-q", "-b", branch, repo)
            git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                "--allow-empty", "-m", "init")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_hook(self, command, cwd):
        payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd}
        return subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload),
                              capture_output=True, text=True)

    def assertBlocked(self, command, cwd=None):
        result = self.run_hook(command, cwd or self.on_feature)
        self.assertEqual(result.returncode, 2, f"not blocked: {command}")
        self.assertIn("Blocked:", result.stderr)

    def assertAllowed(self, command, cwd=None):
        result = self.run_hook(command, cwd or self.on_feature)
        self.assertEqual((result.returncode, result.stderr), (0, ""), f"blocked: {command}")

    def test_blocks_explicit_pushes_to_main(self):
        for command in [
            "git push origin main",
            "git push -u origin main",
            "git push --force origin main",
            "git push origin +main",
            "git push origin HEAD:main",
            "git push origin feature:main",
            "git push origin feature:refs/heads/main",
            "git push origin :main",
            "git push origin --delete main",
            "git push origin feature main",
            "git push origin master",
            "git -C /some/repo push origin main",
            "git -c push.negotiate=true push -u origin main",
            "/usr/bin/git push origin main",
            "cd repo && git push origin main",
            "git add -A && git commit -m 'x' && git push origin main",
            "git status; git push origin main",
            "git push --all origin",
            "git push --mirror origin",
        ]:
            with self.subTest(command=command):
                self.assertBlocked(command)

    def test_blocks_implicit_push_of_current_main_branch(self):
        for command in ["git push", "git push origin", "git push -u origin HEAD", "git push origin @"]:
            with self.subTest(command=command):
                self.assertBlocked(command, cwd=self.on_main)

    def test_allows_pushes_to_other_branches(self):
        for command in [
            "git push -u origin block-push-to-main",
            "git push origin main-docs",
            "git push origin fix-main-bug",
            "git push origin HEAD",
            "git push",
            "git push origin feature:feature",
            "git -c push.negotiate=true push -u origin feature",
        ]:
            with self.subTest(command=command):
                self.assertAllowed(command)

    def test_allows_commands_that_only_mention_main(self):
        for command in [
            "git switch main",
            "git pull --ff-only origin main",
            "git fetch origin main",
            "git log origin/main",
            "echo 'git push origin main'",
            "grep -r 'push origin main' .",
            "python3 -m unittest",
        ]:
            with self.subTest(command=command):
                self.assertAllowed(command, cwd=self.on_main)


if __name__ == "__main__":
    unittest.main()
