"""Static checks of the jflow cards, the flow cards and the policy file."""
import json
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
AGENTS = REPO / "harness/agents"
JFLOW = REPO / "harness/jflow"
ROLES = ("chief", "plan", "test", "work", "review")


def front_matter(path):
    text = path.read_text(encoding="utf-8")
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert match, f"{path} has no front matter"
    fields = dict(line.split(":", 1) for line in match.group(1).splitlines())
    return {key.strip(): value.strip() for key, value in fields.items()}, text[match.end():]


class CardsTest(unittest.TestCase):
    def test_role_cards(self):
        for role in ROLES:
            with self.subTest(role):
                fields, body = front_matter(AGENTS / f"jflow-{role}.md")
                self.assertEqual(fields["name"], f"jflow-{role}")
                self.assertIn("Never use as a subagent", fields["description"])
                self.assertIn("## Limits", body)
                # The real ~/.claude may hold another version: every path goes through <cfg>.
                self.assertNotIn("~/.claude", body)
                self.assertNotIn("$HOME/.claude/jflow", body)

    def test_review_cannot_edit(self):
        fields, _ = front_matter(AGENTS / "jflow-review.md")
        self.assertEqual(fields["tools"], "Read, Grep, Glob, Bash, Write")

    def test_cards_use_the_ledger_words_of_the_script(self):
        script = "".join((JFLOW / name).read_text(encoding="utf-8") for name in ("jflow.py", "jflow_folder.py", "jflow_node.py"))
        chief = (AGENTS / "jflow-chief.md").read_text(encoding="utf-8")
        for kind in ("job.added", "submit.reset", "submit.blocked", "review.done", "job.closed",
                     "tests.locked", "test.skipped", "plan.returned", "job.stopped", "exported", "nodes.allowed"):
            with self.subTest(kind):
                self.assertIn(f'"{kind}"', script)
                self.assertIn(kind, chief)
        for card in ("plan", "test", "work", "review"):
            self.assertIn('"job":"<job>"', (AGENTS / f"jflow-{card}.md").read_text(encoding="utf-8"))

    def test_nodes_go_through_jflow_node(self):
        chief = (AGENTS / "jflow-chief.md").read_text(encoding="utf-8")
        self.assertIn("nodes.json", chief)
        self.assertIn("sudo (true or false)", chief)
        for card in ("plan", "test", "work"):
            with self.subTest(card):
                self.assertIn('/jflow/jflow.py" node <node> --', (AGENTS / f"jflow-{card}.md").read_text(encoding="utf-8"))
        for card in ("test", "work"):
            self.assertIn("Never ssh to a node yourself", (AGENTS / f"jflow-{card}.md").read_text(encoding="utf-8"))

    def test_flow_card(self):
        fields, body = front_matter(JFLOW / "flows/code.md")
        self.assertEqual(fields["name"], "code")
        self.assertEqual(fields["types"], "feature, fix, refactor, perf")
        for section in ("plan", "test", "work", "review", "report"):
            self.assertIn(f"\n## {section}\n", body)
        for kind in fields["types"].split(", ")[1:]:
            self.assertGreaterEqual(body.count(f"\n`{kind}`:"), 3, kind)

    def test_research_flow_card(self):
        fields, body = front_matter(JFLOW / "flows/research.md")
        self.assertEqual((fields["name"], fields["pin"], fields["exits"]), ("research", "hash", "none, file, vault"))
        self.assertNotIn("test", fields["steps"])
        for section in ("plan", "work", "review", "report"):
            self.assertIn(f"\n## {section}\n", body)
        for kind in fields["types"].split(", "):
            self.assertEqual(body.count(f"\n`{kind}`:"), 3, kind)

    def test_policy(self):
        policy = json.loads((JFLOW / "policy.json").read_text(encoding="utf-8"))
        self.assertEqual(set(policy["roles"]), {"plan", "test", "work", "review"})
        self.assertEqual(set(policy["codex"]), set(policy["roles"]))
        self.assertIn("codex", policy["max_live_sessions"])
        chief = (AGENTS / "jflow-chief.md").read_text(encoding="utf-8")
        self.assertIn("## Codex sessions", chief)
        self.assertIn("codex exec --json --skip-git-repo-check -C <work_root>/<job> -p jflow-<role> --add-dir <home>", chief)
        for key in ("stall_minutes", "max_review_rounds", "max_restarts", "ci_wait_minutes", "max_ci_fixes",
                    "max_branch_length"):
            self.assertIsInstance(policy[key], int)
        self.assertIn("max_branch_length", (AGENTS / "jflow-chief.md").read_text(encoding="utf-8"))

    def test_gh_commands_name_the_host(self):
        # chief runs gh outside any repository, where gh takes github.com unless the command names
        # the host: a pull request address, --repo <host>/<owner>/<name> or --hostname.
        for role in ROLES:
            text = (AGENTS / f"jflow-{role}.md").read_text(encoding="utf-8")
            for command in re.findall(r"`[^`\n]*\bgh (?:pr|run|api) [^`]*<[^`]*`", text):  # with arguments
                with self.subTest(command):
                    self.assertRegex(command, r"<url>|--repo <target>|--hostname <host>")
            self.assertNotIn("<owner/name>", text)
        chief = (AGENTS / "jflow-chief.md").read_text(encoding="utf-8")
        self.assertIn("`<host>/<owner>/<name>`", chief)

    def test_links_into_the_settings_folder(self):
        self.assertTrue((REPO / "claude/agents/jflow-chief.md").is_file())
        self.assertTrue((REPO / "claude/jflow/jflow.py").is_file())
        self.assertTrue((REPO / "claude/jflow/flows/code.md").is_file())


if __name__ == "__main__":
    unittest.main()
