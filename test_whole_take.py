import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

from whole_take import Segment, plan


ROOT = Path(__file__).resolve().parent
DEMO = ROOT / "examples" / "planetarium.json"


class WholeTakeCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.output = Path(tmp.name) / "project.json"

    def cli(self, code, path=DEMO, *flags):
        result = subprocess.run([sys.executable, ROOT / "whole_take.py", path, *flags],
                                cwd=self.output.parent, capture_output=True, encoding="utf-8",
                                timeout=10)
        self.assertEqual(result.returncode, code, result)
        if code == 2:
            self.assertEqual(result.stdout, "")
            self.assertIn("whole-take:", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
        else:
            self.assertEqual(result.stderr, "")
        return result.stdout

    def project(self, clips=(), locked=(), count=6):
        self.output.write_text(json.dumps({
            "lines": [f"Fictional line {i}." for i in range(1, count + 1)],
            "clips": [{"id": name, "first": start, "last": end} for name, start, end in clips],
            "no_seam_after": locked,
        }), encoding="utf-8")
        return self.output

    def test_overlapping_cover_still_needs_two_new_lines(self):
        out = self.cli(1)
        self.assertEqual(out, "PICKUPS REQUIRED | 2 script lines to rerecord\n"
                              "  KEEP opening-a | lines 1–3\n"
                              "  RECORD | lines 4–5\n"
                              "    Cue only (3): A bright point appears in the east.\n"
                              "    4: You are looking at the evening sky.\n"
                              "    5: Now trace the arc to the horizon.\n"
                              "  KEEP winter-c | line 6\n")

    def test_cli_writes_full_utf8_output_under_ascii_stdout(self):
        project = {"lines": ["A café lights up.", "星が見える。", "Look west."],
                   "clips": [{"id": "intro", "first": 1, "last": 1}],
                   "no_seam_after": []}
        self.output.write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")
        env = dict(os.environ, PYTHONIOENCODING="ascii", PYTHONUTF8="0")
        for flags in ((), ("--pickup-sheet",)):
            with self.subTest(flags=flags):
                result = subprocess.run(
                    [sys.executable, ROOT / "whole_take.py", self.output, *flags],
                    env=env, cwd=self.output.parent, capture_output=True, timeout=10,
                )
                self.assertEqual(result.returncode, 1, result)
                self.assertEqual(result.stderr, b"")
                plan = result.stdout.decode("utf-8")
                self.assertIn("RECORD | lines 2–3", plan)
                self.assertIn("Cue only (1): A café lights up.", plan)
                self.assertIn("2: 星が見える。", plan)
                self.assertEqual(plan.splitlines()[-1], "    3: Look west.")

        project["clips"] = [{"id": "full", "first": 1, "last": 3}]
        self.output.write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")
        ready = subprocess.run([sys.executable, ROOT / "whole_take.py", self.output],
                               env=env, capture_output=True, timeout=10)
        self.assertEqual((ready.returncode, ready.stderr), (0, b""))
        self.assertIn("KEEP full | lines 1–3", ready.stdout.decode("utf-8"))

    def test_sheet_keeps_continuous_reads_in_order_without_editor_rows(self):
        path = self.project([("editor-id-a", 2, 2), ("editor-id-b", 5, 6)], locked=[3])
        out = self.cli(1, path, "--pickup-sheet")
        self.assertEqual(out, "PICKUPS REQUIRED | 3 script lines to rerecord\n"
                              "Pickup sheet | Record only the numbered lines; cue lines are read-in only.\n"
                              "\n  RECORD | line 1\n"
                              "    1: Fictional line 1.\n"
                              "\n  RECORD | lines 3–4\n"
                              "    Cue only (2): Fictional line 2.\n"
                              "    3: Fictional line 3.\n"
                              "    4: Fictional line 4.\n")

    def test_sheet_no_pickups_and_invalid_project(self):
        path = self.project([("complete", 1, 6)])
        self.assertEqual(self.cli(0, path, "--pickup-sheet"),
                         "READY | all lines can use existing whole clips\n")
        self.cli(2, self.project(count=0), "--pickup-sheet")

    def test_keep_forces_a_selected_performance_and_reoptimizes_the_gaps(self):
        path = self.project([("whole", 1, 6), ("chosen", 3, 4), ("short", 1, 1),
                             ("tail", 6, 6), ("aaa", 3, 4), ("overlap", 2, 5)])
        self.assertIn("KEEP whole", self.cli(0, path))
        out = self.cli(1, path, "--keep", "chosen")
        self.assertIn("2 script lines to rerecord", out)
        self.assertIn("KEEP chosen | lines 3–4", out)
        self.assertIn("RECORD | line 2", out)
        self.assertIn("RECORD | line 5", out)
        self.assertNotIn("KEEP aaa", out)
        self.assertNotIn("KEEP overlap", out)
        self.assertNotIn("KEEP whole", out)
        self.assertEqual(
            self.cli(1, path, "--keep", "tail", "--keep", "chosen"),
            self.cli(1, path, "--keep", "chosen", "--keep", "tail"),
        )
        self.assertIn("Cue only (4): Fictional line 4.",
                      self.cli(1, path, "--keep", "chosen", "--pickup-sheet"))

    def test_keep_allows_adjacent_clips_and_rejects_invalid_constraints(self):
        path = self.project([("a", 1, 2), ("b", 3, 6), ("c", 2, 5)])
        self.assertIn("KEEP b | lines 3–6", self.cli(0, path, "--keep", "a", "--keep", "b"))
        for flags in (("--keep", "A"), ("--keep", "a", "--keep", "a"),
                      ("--keep", "a", "--keep", "c")):
            self.cli(2, path, *flags)
        path = self.project([("a", 1, 2), ("b", 3, 6), ("across", 1, 6)], locked=[2])
        self.cli(2, path, "--keep", "a")
        self.cli(2, path, "--keep", "b")
        self.assertIn("KEEP across", self.cli(0, path, "--keep", "across"))

    def test_ready_prefers_one_whole_clip_to_two(self):
        path = self.project([("alpha", 1, 2), ("beta", 3, 6), ("whole", 1, 6)])
        self.assertEqual(self.cli(0, path), "READY | all lines can use existing whole clips\n"
                                            "  KEEP whole | lines 1–6\n")

    def test_keep_priority_is_lower_than_avoiding_rerecords(self):
        path = self.project([("longer", 1, 4), ("good", 1, 2), ("middle", 3, 4), ("tail", 5, 6)])
        self.assertIn("KEEP longer | lines 1–4", self.cli(0, path))
        path = self.project([("longer", 1, 4), ("good", 1, 2), ("middle", 3, 5), ("tail", 6, 6)])
        self.assertIn("KEEP good | lines 1–2", self.cli(0, path))

    def test_locked_seam_forces_one_continuous_pickup(self):
        path = self.project([("early", 1, 2), ("late", 3, 6)], locked=[2])
        out = self.cli(1, path)
        self.assertIn("6 script lines to rerecord", out)
        self.assertIn("RECORD | lines 1–6", out)
        self.assertNotIn("KEEP", out)
        self.assertNotIn("Cue only", out)

    def test_compare_open_seam_keeps_real_plan_and_exit_status(self):
        path = self.project([("early", 1, 2), ("late", 3, 6)], locked=[2])
        current = self.cli(1, path)
        out = self.cli(1, path, "--compare-open-seam", "2")
        self.assertEqual(out, current +
                         "HYPOTHETICAL | If a cut were allowed after line 2 only:\n"
                         "  Pickup lines: 6 -> 0; pieces: 1 -> 2.\n"
                         "  The plan above still protects that seam.\n")

    def test_compare_open_seam_can_have_no_effect_and_keeps_other_constraints(self):
        path = self.project([("early", 1, 2), ("middle", 3, 4), ("tail", 5, 6)],
                            locked=[2, 4])
        out = self.cli(1, path, "--compare-open-seam", "2")
        self.assertIn("Pickup lines: 6 -> 4; pieces: 1 -> 2.", out)
        path = self.project([("wide", 1, 6), ("pinned", 2, 4),
                             ("late", 5, 6)], locked=[5])
        out = self.cli(1, path, "--compare-open-seam", "5", "--keep", "pinned")
        self.assertIn("KEEP pinned", out)
        self.assertIn("Pickup lines: 1 -> 1; pieces: 3 -> 3.", out)

    def test_compare_open_seam_rejects_unlocked_or_multiple_numbers(self):
        path = self.project(locked=[2, 4])
        for flags in (("1",), ("6",), ("2", "--compare-open-seam", "4")):
            self.cli(2, path, "--compare-open-seam", *flags)

    def test_protected_boundary_inside_existing_clip_is_allowed(self):
        path = self.project([("early", 1, 2), ("across", 1, 4), ("late", 5, 6)], locked=[2])
        self.assertIn("KEEP across | lines 1–4", self.cli(0, path))

    def test_equal_candidates_choose_stable_id_even_when_source_reordered(self):
        input_clips = [("second", 1, 6), ("first", 1, 6)]
        first = self.cli(0, self.project(input_clips))
        self.assertIn("KEEP first", first)
        self.assertEqual(first, self.cli(0, self.project(reversed(input_clips))))

    def test_bad_input_reports_no_plan(self):
        for kwargs in ({"count": 0}, {"locked": [6]}, {"locked": [2, 2]},
                       {"clips": [("one", True, 3)]}, {"clips": [("one", 1, 7)]},
                       {"clips": [("one", 2, 1)]}, {"clips": [("one", 1, 1), ("one", 2, 2)]}):
            with self.subTest(kwargs=kwargs):
                self.cli(2, self.project(**kwargs))
        self.output.write_text('{"lines":[],"lines":[],"no_seam_after":[],"clips":[]}')
        self.cli(2, self.output)
        self.cli(2, self.output.with_name("absent.json"))


class IndependentOracle(unittest.TestCase):
    def test_single_seam_comparison_matches_exhaustive_partitions(self):
        rng = random.Random(5179)
        for _ in range(100):
            n = rng.randint(2, 6)
            seam = rng.randrange(1, n)
            locks = {seam} | {i for i in range(1, n) if rng.randrange(3) == 0}
            spans = {(a, b) for a in range(n) for b in range(a + 1, n + 1)
                     if rng.randrange(3) == 0}
            clips = [Segment(a, b, f"clip-{a}-{b}") for a, b in sorted(spans)]
            for protected in (locks, locks - {seam}):
                costs = []
                for mask in range(1 << (n - 1)):
                    cuts = [i for i in range(1, n) if mask & (1 << (i - 1))]
                    if protected.intersection(cuts):
                        continue
                    boundaries = [0, *cuts, n]
                    ranges = list(zip(boundaries, boundaries[1:]))
                    costs.append((sum(b-a for a, b in ranges if (a,b) not in spans),
                                  len(ranges)))
                pieces, pickups = plan(n, protected, clips)
                self.assertEqual((pickups, len(pieces)), min(costs))

    def test_required_clips_against_exhaustive_partitions(self):
        rng = random.Random(6601)
        for _ in range(100):
            n = 6
            split = rng.randint(1, 5)
            first = Segment(rng.randrange(split), split, "one")
            second = Segment(split, rng.randrange(split + 1, n + 1), "two")
            fixed = [first, second][:rng.randint(1, 2)]
            locked = {i for i in range(1, n) if rng.randrange(3) == 0}
            locked.difference_update(p for clip in fixed for p in (clip.start, clip.end))
            clips = [Segment(i, j, f"clip-{i}-{j}") for i in range(n)
                     for j in range(i + 1, n + 1) if rng.randrange(3) == 0] + fixed
            spans = {(c.start, c.end) for c in clips}
            required = {(c.start, c.end) for c in fixed}
            scores = []
            for mask in range(1 << (n - 1)):
                boundaries = [0] + [i for i in range(1, n) if mask & (1 << (i - 1))] + [n]
                if locked.intersection(boundaries):
                    continue
                ranges = list(zip(boundaries, boundaries[1:]))
                if required.issubset(ranges):
                    scores.append((sum(b - a for a, b in ranges if (a, b) not in spans),
                                   len(ranges)))
            pieces, pickups = plan(n, locked, clips, keep_ids=[c.clip for c in fixed])
            self.assertEqual((pickups, len(pieces)), min(scores))
            self.assertTrue(set(fixed).issubset(pieces))

    def test_small_random_cases_against_exhaustive_partitions(self):
        rng = random.Random(27178)
        for _ in range(150):
            count = rng.randint(1, 6)
            locked = {n for n in range(1, count) if rng.randrange(3) == 0}
            spans = {(i, j) for i in range(count) for j in range(i + 1, count + 1)
                     if rng.randrange(3) == 0}
            clips = [Segment(i, j, f"clip-{i}-{j}") for i, j in sorted(spans)]
            costs = []
            for mask in range(1 << (count - 1)):
                mid = [n for n in range(1, count) if mask & (1 << (n - 1))]
                if any(n in locked for n in mid):
                    continue
                boundaries = [0, *mid, count]
                ranges = list(zip(boundaries, boundaries[1:]))
                costs.append((sum(j - i for i, j in ranges if (i, j) not in spans), len(ranges)))
            pieces, restored = plan(count, locked, clips)
            self.assertEqual((restored, len(pieces)), min(costs))
            self.assertEqual(pieces[0].start, 0)
            self.assertEqual(pieces[-1].end, count)
            self.assertEqual([p.end for p in pieces[:-1]], [p.start for p in pieces[1:]])
            for p in pieces:
                self.assertNotIn(p.start, locked)
                self.assertNotIn(p.end, locked)
                if p.clip:
                    self.assertIn(p, clips)
