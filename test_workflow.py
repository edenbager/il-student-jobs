"""Offline tests for the workflow's last step: it runs on throwaway git repositories, nothing is sent out."""
import json
import os
import shutil
import subprocess
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, ".github", "workflows", "update.yml"), encoding="utf-8") as f:
    WORKFLOW = f.read()
COMMIT_STEP = WORKFLOW.split("- name: Commit updated data", 1)[1]


@unittest.skipUnless(shutil.which("git") and shutil.which("bash"), "needs git and bash")
class CommitStep(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        for who in ("AUTHOR", "COMMITTER"):
            self.env.update({f"GIT_{who}_NAME": "t", f"GIT_{who}_EMAIL": "t@example.com"})
        self.git(".", "init", "-q", "--bare", "-b", "main", "server")
        self.git(".", "clone", "-q", "server", "owner")
        self.write("owner", "docs/jobs.json", json.dumps({"count": 1}))
        self.write("owner", "README.md", "old")
        self.push_as_owner()
        # One commit deep, like actions/checkout.
        self.git(".", "clone", "-q", "--depth", "1", "file://" + os.path.join(self.root, "server"), "robot")

    def git(self, folder, *args):
        return subprocess.run(["git", *args], cwd=os.path.join(self.root, folder), env=self.env,
                              capture_output=True, encoding="utf-8", check=True).stdout

    def write(self, folder, name, text):
        path = os.path.join(self.root, folder, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def push_as_owner(self):
        self.git("owner", "add", ".")
        self.git("owner", "commit", "-qm", "change")
        self.git("owner", "push", "-q", "origin", "HEAD:main")

    def commit_step(self):
        """Run the step the way GitHub does: bash that stops at the first error."""
        script = textwrap.dedent(COMMIT_STEP.split("run: |\n", 1)[1])
        return subprocess.run(["bash", "-e", "-c", script], cwd=os.path.join(self.root, "robot"), env=self.env,
                              capture_output=True, encoding="utf-8")

    def on_server(self, name):
        return self.git("server", "show", f"main:{name}")

    def test_a_pr_merged_during_the_scan_does_not_stop_the_update(self):
        self.write("robot", "docs/jobs.json", json.dumps({"count": 2}))
        self.write("owner", "README.md", "new")
        self.push_as_owner()
        run = self.commit_step()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(self.on_server("docs/jobs.json")), {"count": 2})
        self.assertEqual(self.on_server("README.md"), "new")

    def test_a_conflict_fails_and_publishes_nothing(self):
        self.write("robot", "docs/jobs.json", json.dumps({"count": 2}))
        self.write("owner", "docs/jobs.json", json.dumps({"count": 3}))
        self.push_as_owner()
        run = self.commit_step()
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("CONFLICT", run.stdout + run.stderr)
        self.assertEqual(json.loads(self.on_server("docs/jobs.json")), {"count": 3})

    def test_a_merge_that_breaks_the_json_is_not_published(self):
        """Git joins lines, not JSON: two changes far apart can fit for git and still break the file."""
        self.write("owner", "docs/jobs.json", "[\n1,\n2,\n3,\n4,\n5,\n6,\n7\n]\n")
        self.push_as_owner()
        self.git("robot", "pull", "-q")
        self.write("robot", "docs/jobs.json", "[\n1,\n2,\n3,\n4,\n5,\n6\n]\n")
        self.write("owner", "docs/jobs.json", "[[\n1,\n2,\n3,\n4,\n5,\n6,\n7\n]\n")
        self.push_as_owner()
        before = self.git("server", "rev-parse", "main")
        self.assertNotEqual(self.commit_step().returncode, 0)
        self.assertEqual(self.git("server", "rev-parse", "main"), before)

    def test_a_run_started_again_does_not_undo_the_first_try(self):
        """"Re-run" on GitHub keeps the commit the run began with. Without a `ref` the checkout takes that old commit,
        so the roles already sent look new and the commit step meets a conflict."""
        first = self.git("robot", "rev-parse", "HEAD").strip()
        self.write("robot", "docs/jobs.json", json.dumps({"count": 2}))
        self.write("robot", "state/seen.json", '["sent"]')
        self.assertEqual(self.commit_step().returncode, 0)
        checkout = WORKFLOW.split("actions/checkout", 1)[1].split("- uses", 1)[0]
        self.git("robot", "reset", "-q", "--hard", "origin/main" if "ref: ${{ github.ref }}" in checkout else first)
        self.write("robot", "docs/jobs.json", json.dumps({"count": 3}))
        again = self.commit_step()
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertEqual(json.loads(self.on_server("docs/jobs.json")), {"count": 3})

    def test_nothing_new_is_not_an_error(self):
        self.assertEqual(self.commit_step().returncode, 0)


class AlertStep(unittest.TestCase):
    def test_the_page_is_updated_when_telegram_fails(self):
        """The commit step asks only that the scan worked. The alert step has no continue-on-error,
        so a Telegram failure still turns the run red."""
        self.assertIn("        id: scan\n        run: python export_site.py --live\n", WORKFLOW)
        self.assertIn("if: ${{ !cancelled() && steps.scan.outcome == 'success' }}", COMMIT_STEP)
        self.assertNotIn("continue-on-error", WORKFLOW)


if __name__ == "__main__":
    unittest.main()
