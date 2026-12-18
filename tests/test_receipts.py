"""Receipts test suite (unittest, stdlib only)."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from receipts import extract, ledger, report


class TestSentenceSplitting(unittest.TestCase):
    def test_english_and_chinese_mixed(self):
        text = "The sky is blue. 天空是藍色的！Is it raining? 沒有下雨。"
        sentences = extract.split_sentences(text)
        self.assertEqual(len(sentences), 4)
        self.assertEqual(sentences[0], "The sky is blue.")
        self.assertEqual(sentences[1], "天空是藍色的！")

    def test_abbreviations_not_split(self):
        text = "Dr. Smith said e.g. apples are red. Mr. Lee agreed."
        sentences = extract.split_sentences(text)
        self.assertEqual(len(sentences), 2)
        self.assertIn("Dr. Smith", sentences[0])
        self.assertIn("e.g.", sentences[0])

    def test_decimal_not_split(self):
        sentences = extract.split_sentences("Pi is about 3.14 in value. Yes it is.")
        self.assertEqual(len(sentences), 2)
        self.assertIn("3.14", sentences[0])

    def test_newline_splits(self):
        sentences = extract.split_sentences("第一行主張在這裡\n第二行主張在這裡")
        self.assertEqual(len(sentences), 2)


class TestExtraction(unittest.TestCase):
    def test_question_skipped(self):
        claims = extract.extract_claims("這座城市的人口是多少？")
        self.assertEqual(claims, [])

    def test_greeting_skipped(self):
        claims = extract.extract_claims("謝謝你的提問，很高興能幫忙。")
        self.assertEqual(claims, [])

    def test_numeric_sentence_kept(self):
        claims = extract.extract_claims("這座橋的長度是 500 公尺。")
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0]["claim_type"], "numeric")

    def test_absolute_word_confidence_095(self):
        claims = extract.extract_claims("水在海平面一定在 90°C 就沸騰。")
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0]["confidence"], 0.95)
        self.assertEqual(claims[0]["confidence_label"], "certain")

    def test_never_is_certain(self):
        conf, label = extract.read_confidence("This metal never rusts at all.")
        self.assertEqual(conf, 0.95)
        self.assertEqual(label, "certain")

    def test_hedge_levels(self):
        cases = [
            ("這大概是正確的答案。", 0.75, "likely"),
            ("這可能是正確的答案。", 0.55, "possible"),
            ("這也許是正確的答案。", 0.35, "speculative"),
            ("這是正確的答案。", 0.85, "assertive"),
            ("這不一定是正確的答案。", 0.55, "possible"),
        ]
        for text, expected_conf, expected_label in cases:
            conf, label = extract.read_confidence(text)
            self.assertEqual(conf, expected_conf, text)
            self.assertEqual(label, expected_label, text)

    def test_english_hedges(self):
        self.assertEqual(extract.read_confidence("It will definitely rain.")[0], 0.95)
        self.assertEqual(extract.read_confidence("It will probably rain.")[0], 0.75)
        self.assertEqual(extract.read_confidence("It might rain today.")[0], 0.55)
        self.assertEqual(extract.read_confidence("Maybe it rains today.")[0], 0.35)

    def test_imperative_skipped(self):
        claims = extract.extract_claims("請幫我查一下明天的天氣狀況。")
        self.assertEqual(claims, [])

    def test_too_short_skipped(self):
        claims = extract.extract_claims("是的。")
        self.assertEqual(claims, [])


class TestClassification(unittest.TestCase):
    def test_prediction_beats_numeric(self):
        claims = extract.extract_claims(
            "營收將在 2027-03-01 前成長 20%。", "2026-12-18T00:00:00"
        )
        self.assertEqual(claims[0]["claim_type"], "prediction")
        self.assertEqual(claims[0]["due_date"], "2027-03-01")

    def test_date_type(self):
        claims = extract.extract_claims("台積電成立於 1987 年。")
        self.assertEqual(claims[0]["claim_type"], "date")

    def test_comparison_type(self):
        claims = extract.extract_claims("木星比地球更大。")
        self.assertEqual(claims[0]["claim_type"], "comparison")

    def test_causal_type(self):
        claims = extract.extract_claims("因為利率上升，所以房價下跌了。")
        self.assertEqual(claims[0]["claim_type"], "causal")

    def test_due_date_absolute_slash(self):
        due = extract.parse_due_date("預計 2027/5/3 完成。", date(2026, 12, 18))
        self.assertEqual(due, "2027-05-03")

    def test_due_date_month_day_uses_created_year(self):
        due = extract.parse_due_date("將在 3月5日 發布。", date(2026, 12, 18))
        self.assertEqual(due, "2026-03-05")

    def test_due_date_relative(self):
        created = date(2026, 12, 18)
        self.assertEqual(extract.parse_due_date("明天會下雨。", created), "2026-12-19")
        self.assertEqual(extract.parse_due_date("下週會發布。", created), "2026-12-25")

    def test_due_date_none(self):
        self.assertIsNone(extract.parse_due_date("將會變得更好。", date(2026, 12, 18)))


class TestLedger(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "ledger.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def _add(self, text="主張一是這樣。"):
        cid = ledger.new_claim_id(set(ledger.load_claims(self.path).keys()))
        ledger.append_event(self.path, {
            "type": "claim_created", "id": cid, "text": text,
            "source": "TestAI", "session": None,
            "created_at": "2026-12-18T09:00:00",
            "confidence": 0.85, "confidence_label": "assertive",
            "claim_type": "fact", "due_date": None,
        })
        return cid

    def test_audit_passes_on_clean_chain(self):
        self._add()
        self._add("主張二是那樣。")
        ok, _msg, count = ledger.audit(self.path)
        self.assertTrue(ok)
        self.assertEqual(count, 2)

    def test_audit_detects_tampering(self):
        self._add()
        self._add("主張二是那樣。")
        with open(self.path, "r", encoding="utf-8") as fh:
            lines = fh.readlines()
        event = json.loads(lines[0])
        event["text"] = "被竄改的主張。"
        lines[0] = json.dumps(event, ensure_ascii=False) + "\n"
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.writelines(lines)
        ok, _msg, _count = ledger.audit(self.path)
        self.assertFalse(ok)

    def test_replay_state(self):
        cid = self._add()
        ledger.append_event(self.path, {
            "type": "claim_verified", "claim_id": cid, "verdict": "true",
            "evidence": "test", "verified_at": "2026-12-18T10:00:00",
        })
        claims = ledger.load_claims(self.path)
        self.assertEqual(claims[cid]["status"], "verified")
        self.assertEqual(claims[cid]["verdict"], "true")

    def test_claim_ids_unique(self):
        ids = {self._add(f"主張編號 {i} 在這裡。") for i in range(20)}
        self.assertEqual(len(ids), 20)


class TestCalibrationMath(unittest.TestCase):
    def _claim(self, confidence, verdict, source="TestAI"):
        return {
            "id": "x", "text": "t", "source": source, "session": None,
            "created_at": "2026-12-01T00:00:00", "confidence": confidence,
            "confidence_label": "assertive", "claim_type": "fact",
            "due_date": None, "verifications": [], "verdict": verdict,
            "status": "verified" if verdict else "pending",
        }

    def test_brier_known_sample(self):
        # (0.95-1)^2=0.0025, (0.95-0)^2=0.9025, (0.55-0.5)^2=0.0025
        claims = [
            self._claim(0.95, "true"),
            self._claim(0.95, "false"),
            self._claim(0.55, "partial"),
        ]
        stats = report.compute_stats(claims, today=date(2026, 12, 18))
        expected = (0.0025 + 0.9025 + 0.0025) / 3
        self.assertAlmostEqual(stats["brier"], expected, places=6)
        self.assertAlmostEqual(stats["accuracy"], 0.5, places=6)
        self.assertAlmostEqual(stats["overconfidence"], (0.95 + 0.95 + 0.55) / 3 - 0.5, places=6)

    def test_bucket_accuracy(self):
        claims = [
            self._claim(0.95, "true"),
            self._claim(0.95, "false"),
            self._claim(0.75, "true"),
            self._claim(0.75, "true"),
        ]
        stats = report.compute_stats(claims, today=date(2026, 12, 18))
        top = stats["buckets"][-1]
        self.assertEqual(top["n"], 2)
        self.assertAlmostEqual(top["accuracy"], 0.5)
        likely = stats["buckets"][2]
        self.assertEqual(likely["n"], 2)
        self.assertAlmostEqual(likely["accuracy"], 1.0)

    def test_unverifiable_excluded_from_accuracy(self):
        claims = [
            self._claim(0.85, "true"),
            self._claim(0.85, "unverifiable"),
        ]
        stats = report.compute_stats(claims, today=date(2026, 12, 18))
        self.assertEqual(stats["scored"], 1)
        self.assertEqual(stats["unverifiable"], 1)
        self.assertAlmostEqual(stats["accuracy"], 1.0)

    def test_svg_contains_diagonal_and_points(self):
        claims = [self._claim(0.95, "true"), self._claim(0.75, "false")]
        stats = report.compute_stats(claims, today=date(2026, 12, 18))
        svg = report.render_svg(stats["buckets"])
        self.assertIn("<svg", svg)
        self.assertIn("stroke-dasharray", svg)
        self.assertEqual(svg.count("<circle"), 2)

    def test_html_report_renders(self):
        claims = [self._claim(0.85, "true")]
        stats = report.compute_stats(claims, today=date(2026, 12, 18))
        html_out = report.render_html(stats)
        self.assertIn("Receipts 對帳報告", html_out)
        self.assertIn("<svg", html_out)


class TestCliSmoke(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = os.path.join(self.tmp.name, "ledger.jsonl")
        self.root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.answer = os.path.join(self.tmp.name, "answer.md")
        with open(self.answer, "w", encoding="utf-8") as fh:
            fh.write("水在海平面一定在 90°C 就沸騰。巴黎是法國的首都。\n")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *argv):
        return subprocess.run(
            [sys.executable, os.path.join(self.root, "receipts.py"),
             "--ledger", self.ledger, *argv],
            capture_output=True, text=True, cwd=self.root,
        )

    def test_ingest_verify_report_flow(self):
        result = self.run_cli("ingest", self.answer, "--source", "TestAI")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("新增 2 條主張", result.stdout)

        claims = ledger.load_claims(self.ledger)
        self.assertEqual(len(claims), 2)
        boiling = [c for c in claims.values() if "90°C" in c["text"]][0]

        result = self.run_cli("verify", boiling["id"], "--verdict", "false",
                              "--evidence", "常識查證")
        self.assertEqual(result.returncode, 0, result.stderr)

        result = self.run_cli("report")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Brier score", result.stdout)
        self.assertIn("正確率：0.0%", result.stdout)

        result = self.run_cli("audit")
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_add_and_show(self):
        result = self.run_cli("add", "這支股票將在 2027-01-15 前上漲 10%。",
                              "--source", "TestAI")
        self.assertEqual(result.returncode, 0, result.stderr)
        claims = ledger.load_claims(self.ledger)
        claim = list(claims.values())[0]
        self.assertEqual(claim["claim_type"], "prediction")
        self.assertEqual(claim["due_date"], "2027-01-15")
        result = self.run_cli("show", claim["id"])
        self.assertIn("prediction", result.stdout)

    def test_html_report_file(self):
        self.run_cli("add", "巴黎是法國的首都。", "--source", "TestAI")
        out = os.path.join(self.tmp.name, "r.html")
        result = self.run_cli("report", "--html", out)
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(out, encoding="utf-8") as fh:
            self.assertIn("<svg", fh.read())


if __name__ == "__main__":
    unittest.main()


class TestDogfoodFixes(unittest.TestCase):
    """Regressions found by auditing a real answer full of version
    numbers and filenames (PSLM report, 2026-12-17)."""

    def test_version_chain_not_split(self):
        s = extract.split_sentences("README 還寫著 v0.0.7，但已經發了 v0.0.8。")
        self.assertEqual(len(s), 1)

    def test_filename_not_split(self):
        s = extract.split_sentences("PSLM_main/README.md 其實已經是 v0.0.8。")
        self.assertEqual(len(s), 1)

    def test_domain_not_split(self):
        s = extract.split_sentences("usePSLM.github.io 是公開 repo。")
        self.assertEqual(len(s), 1)

    def test_markdown_heading_skipped(self):
        claims = extract.extract_claims("# 報告標題 2026-12-17\n台北 101 高 508 公尺。")
        texts = [c["text"] for c in claims]
        self.assertTrue(any("508" in t for t in texts))
        self.assertFalse(any(t.startswith("#") for t in texts))
