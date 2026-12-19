import unittest

import contest_intake as intake


class IntakeTests(unittest.TestCase):
    def test_numbering_and_evidence(self):
        text = """## 共享单车调度
工作日分时建模。
问题一：根据附件一估计需求。
（1）调查数据质量。
（2）预测需求。
问题二：由第 1 问结果评估调度成本，读取 fleet.csv。
问题三：综合问题一和问题二的结论分析敏感性。"""
        draft = intake.split(text, ["inputs/附件1-订单.xlsx","inputs/附件10.csv","inputs/fleet.csv"])
        self.assertEqual(draft["name"], "共享单车调度")
        a,b,c = draft["questions"]
        self.assertEqual(a["inputs"],["inputs/附件1-订单.xlsx"])
        self.assertIn("调查数据质量",a["goal"])
        self.assertIn("工作日分时建模",b["goal"])
        self.assertEqual(b["inputs"],["inputs/fleet.csv"])
        self.assertEqual(b["depends"],["q1"])
        self.assertEqual(c["depends"],["q1","q2"])

    def test_english_decimal_negation_and_ambiguity(self):
        draft = intake.split("Demand\nTask 1: Use Attachment 2.\nTask 2: Using the results of Task 1, optimize.\nTask 3: Independent of Task 2, predict.",
                             ["inputs/附件2A.csv","inputs/附件2B.csv"])
        a,b,c=draft["questions"]
        self.assertFalse(a["inputs"])
        self.assertIn("多个",str(a["warnings"]))
        self.assertEqual(b["depends"],["q1"])
        self.assertFalse(c["depends"])
        draft=intake.split("1. 测试 1.25\n2.3 不是题号\n2. 使用上一问的结果，读取 absent.csv。",[])
        self.assertEqual(draft["questions"][1]["depends"],["q1"])
        self.assertIn("absent.csv",str(draft["questions"][1]["warnings"]))

    def test_grouped_dependencies_and_math(self):
        text="**问题一：** 计算 x**2\n- 3 + y\n问题二：使用前一问的预测值。\n问题三：对前两问进行检验。"
        a,b,c=intake.split(text,[])["questions"]
        self.assertIn("x**2\n- 3 + y",a["goal"])
        self.assertEqual(b["depends"],["q1"])
        self.assertEqual(c["depends"],["q1","q2"])

    def test_malformed_or_incomplete(self):
        for text in ("", "只有一段", "问题一：a\n问题一：b", "问题1：a\n问题3：b",
                     "（1）a\n（2）", "\n".join(f"Task {i}: x" for i in range(1,22))):
            with self.subTest(text=text), self.assertRaises(ValueError):
                intake.split(text,[])

    def test_do_not_normalize_math_or_create_a_cycle(self):
        draft=intake.split("（１）取 x²，并参考第2问。\n（２）不依赖问题一，估计 y。",[])
        a,b=draft["questions"]
        self.assertIn("x²",a["goal"])
        self.assertFalse(a["depends"])
        self.assertTrue(a["warnings"])
        self.assertFalse(b["depends"])
