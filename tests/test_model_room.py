import tempfile
import unittest
from pathlib import Path
import model_room as m
import team_roles


class ModelingRoom(unittest.TestCase):
    def test_model_provider_combinations_and_override(self):
        choices = [
            ((1,0,0), "codex"), ((0,1,0), "claude"), ((0,0,1), "deepseek"),
            ((1,1,0), "claude"), ((1,0,1), "codex"), ((0,1,1), "claude"),
        ]
        for counts, expected in choices:
            with self.subTest(counts=counts):
                for size in (2,3,4):
                    result, team = team_roles.plan(counts,seat_count=size)
                    self.assertEqual(sum(result),size)
                    self.assertEqual([bool(n) for n in result],[bool(n) for n in counts])
                    self.assertEqual(team_roles.provider(team["leader"]),expected)
                    self.assertEqual(len(set(team["members"])),size)
        self.assertEqual(team_roles.plan((2,1,1),seat_count=3)[0],(1,1,1))
        with self.assertRaisesRegex(ValueError,"模型种类数"):
            team_roles.plan((1,1,1),seat_count=2)
        _, team = team_roles.plan((1,1,0),overrides={"leader":"codex","programmer":"claude"})
        self.assertEqual(team["leader"],"codex")
        self.assertEqual(team["programmer"],"claude")
        self.assertIn("@codex",m.instruction("claude",1,team))
        with self.assertRaises(ValueError):
            team_roles.plan((1,0,0),overrides={"leader":"claude"})

    def test_restart_and_isolation(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            project = root / "题目"
            project.mkdir()
            data = m.prepare(project, root / "state")
            self.assertNotEqual(data, m.room_dir(root / "其他", root / "state"))
            self.assertFalse(data.is_relative_to(project))
            (data / "settings.json").write_text('{"title":"自定义"}', encoding="utf8")
            (project / "建模任务.md").write_text("原有任务", encoding="utf8")
            self.assertEqual(data, m.prepare(project, root / "state"))
            self.assertIn("自定义", (data / "settings.json").read_text("utf8"))
            self.assertEqual((project / "建模任务.md").read_text("utf8"), "原有任务")
            self.assertEqual(m.inventory(project)["results"], 0)
            (project / "results" / "q1.csv").touch()
            self.assertEqual(m.inventory(project)["results"], 1)
            self.assertTrue((project / "使用指南.md").is_file())

    def test_workers(self):
        self.assertNotEqual(m.role("codex", 1), m.role("codex", 2))
        self.assertIn("复现", m.instruction("codex", 2))
        self.assertIn("chat_resync", m.instruction("claude", 1))
        self.assertIn("不能", m.instruction("deepseek", 1))

    def test_guard(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaises(ValueError):
                m.prepare(root, root / "state")


    def test_batching(self):
        from wrapper import _model_batches
        a, b = '{"channel":"q1"}', '{"channel":"q2"}'
        self.assertEqual(_model_batches([a,b,a]), [[a,a],[b]])

    def test_upgrade_default_only(self):
        import json
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"p"
            p.mkdir()
            state=Path(root)/"rooms"
            file=m.prepare(p,state)/"settings.json"
            original=json.loads(file.read_text())
            self.assertEqual(original["max_agent_hops"],12)
            for hops in (4,8):
                file.write_text(json.dumps(dict(original,max_agent_hops=hops)))
                m.prepare(p,state)
                self.assertEqual(json.loads(file.read_text())["max_agent_hops"],12 if hops==4 else 8)
