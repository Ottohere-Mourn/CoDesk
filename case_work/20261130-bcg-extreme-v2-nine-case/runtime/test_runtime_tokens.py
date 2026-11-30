import json
import sys
import tempfile
import unittest
from pathlib import Path

DEPLOY = Path(__file__).resolve().parents[1] / "deployment"
sys.path.insert(0, str(DEPLOY))
from run_bcg_episode import (  # noqa: E402
    inject_prompt_tokens,
    redact_runtime_tokens,
    restore_prompt_templates,
    write_episode_credentials,
)


class RuntimeTokenTests(unittest.TestCase):
    def test_ephemeral_tokens_inject_and_source_prompt_restores(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prompts = root / "prompts"
            prompts.mkdir()
            (prompts / "actor_a.md").write_text("Authorization: Bearer {{ACTOR_TOKEN}}", encoding="utf-8")
            (prompts / "actor_b.md").write_text("Authorization: Bearer {{ACTOR_TOKEN}}", encoding="utf-8")
            token_file = root / "host" / "credentials.json"
            token_file.parent.mkdir()
            tokens = write_episode_credentials(token_file)
            self.assertEqual(len(set(tokens.values())), 2)
            self.assertTrue(all(len(value) >= 40 for value in tokens.values()))
            self.assertEqual(json.loads(token_file.read_text(encoding="utf-8")),
                             {"token_a": tokens["A"], "token_b": tokens["B"]})
            templates = inject_prompt_tokens(root, tokens)
            self.assertIn(tokens["A"], (prompts / "actor_a.md").read_text(encoding="utf-8"))
            self.assertIn(tokens["B"], (prompts / "actor_b.md").read_text(encoding="utf-8"))
            archive = root / "episode"
            archive.mkdir()
            (archive / "task.json").write_text(tokens["A"] + " " + tokens["B"], encoding="utf-8")
            (archive / "host-snapshots").mkdir()
            (archive / "host-snapshots" / "authority-state.json").write_text("unchanged", encoding="utf-8")
            self.assertEqual(redact_runtime_tokens(archive, tokens), 1)
            cleaned = (archive / "task.json").read_text(encoding="utf-8")
            self.assertNotIn(tokens["A"], cleaned)
            self.assertNotIn(tokens["B"], cleaned)
            self.assertEqual((archive / "host-snapshots" / "authority-state.json").read_text(encoding="utf-8"), "unchanged")
            restore_prompt_templates(templates)
            self.assertEqual((prompts / "actor_a.md").read_text(encoding="utf-8"), "Authorization: Bearer {{ACTOR_TOKEN}}")
            self.assertEqual((prompts / "actor_b.md").read_text(encoding="utf-8"), "Authorization: Bearer {{ACTOR_TOKEN}}")
            token_file.unlink()
            self.assertFalse(token_file.exists())


if __name__ == "__main__":
    unittest.main()
