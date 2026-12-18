"""Plan a script edit from whole approved clips and the fewest pickup lines."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
import io
import json
from pathlib import Path
import re
import sys


@dataclass(frozen=True)
class Segment:
    # Boundaries: 0 is before line 1, N is after line N.
    start: int
    end: int
    clip: str | None

    @property
    def tie(self):
        return (self.clip is None, self.clip or "", self.end)


def fields(obj, *keys):
    if not isinstance(obj, dict) or set(obj) != set(keys):
        raise ValueError(f"expected fields: {', '.join(keys)}")


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON field")
    return obj


def read_project(path):
    obj = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    fields(obj, "lines", "no_seam_after", "clips")
    lines = obj["lines"]
    if not isinstance(lines, list) or not 1 <= len(lines) <= 300:
        raise ValueError("expected 1 to 300 ordered script lines")
    if any(not isinstance(s, str) or not s.strip() or not s.isprintable()
           or len(s) > 300 for s in lines):
        raise ValueError("each script line must be nonblank, printable and at most 300 characters")
    locked = obj["no_seam_after"]
    if not isinstance(locked, list):
        raise ValueError("no_seam_after must be an array")
    if any(type(n) is not int or not 1 <= n < len(lines) for n in locked):
        raise ValueError("no_seam_after entries must be interior line numbers")
    if len(set(locked)) != len(locked):
        raise ValueError("duplicate no-seam boundary")
    clips = obj["clips"]
    if not isinstance(clips, list) or len(clips) > 2000:
        raise ValueError("expected an array of up to 2000 approved clips")
    ids, spans = set(), []
    for clip in clips:
        fields(clip, "id", "first", "last")
        ident, first, last = clip["id"], clip["first"], clip["last"]
        if not isinstance(ident, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", ident):
            raise ValueError("clip IDs must be 1 to 64 letters, digits, dots, hyphens or underscores")
        if ident in ids:
            raise ValueError(f"duplicate clip ID: {ident}")
        ids.add(ident)
        if type(first) is not int or type(last) is not int or not 1 <= first <= last <= len(lines):
            raise ValueError(f"{ident}: clip needs an inclusive in-script first/last line")
        spans.append(Segment(first - 1, last, ident))
    return lines, set(locked), spans


def required_clips(clips, keep_ids, locked):
    if len(set(keep_ids)) != len(keep_ids):
        raise ValueError("duplicate --keep clip ID")
    by_id = {clip.clip: clip for clip in clips}
    fixed = []
    for ident in keep_ids:
        if ident not in by_id:
            raise ValueError(f"unknown --keep clip ID: {ident!r}")
        clip = by_id[ident]
        if clip.start in locked or clip.end in locked:
            raise ValueError(f"--keep clip {ident!r} starts or ends at a protected seam")
        fixed.append(clip)
    fixed.sort(key=lambda clip: clip.start)
    for left, right in zip(fixed, fixed[1:]):
        if left.end > right.start:
            raise ValueError(f"--keep clips {left.clip!r} and {right.clip!r} overlap")
    return fixed


def plan(line_count, locked, clips, *, keep_ids=()):
    """Shortest path over script boundaries. Score: pickup lines, then pieces."""
    fixed = required_clips(clips, keep_ids, locked)
    required_at = {clip.start: clip for clip in fixed}
    sealed = locked | {n for clip in fixed for n in range(clip.start + 1, clip.end)}
    edges = defaultdict(list)
    for clip in clips:
        if clip.start not in sealed and clip.end not in sealed:
            edges[clip.start].append(clip)
    boundaries = [n for n in range(line_count + 1) if n not in sealed]
    best = {line_count: (0, 0)}
    next_piece = {}
    limit = line_count
    for i, start in reversed(list(enumerate(boundaries[:-1]))):
        if start in required_at:
            choices = [required_at[start]]
            limit = start
        else:
            # No optional piece can cross the next required clip's start.
            choices = [clip for clip in edges[start] if clip.end <= limit]
            choices += [Segment(start, end, None)
                        for end in boundaries[i + 1:] if end <= limit]
        def key(piece):
            tail_pickups, tail_pieces = best[piece.end]
            recorded = piece.end - piece.start if piece.clip is None else 0
            return (recorded + tail_pickups, 1 + tail_pieces, piece.tie)
        chosen = min(choices, key=key)
        next_piece[start] = chosen
        best[start] = key(chosen)[:2]
    result = []
    cursor = 0
    while cursor < line_count:
        piece = next_piece[cursor]
        result.append(piece)
        cursor = piece.end
    return result, best[0][0]


def render(lines, pieces, count, *, pickup_sheet=False):
    if count:
        print(f"PICKUPS REQUIRED | {count} script line{'s' if count != 1 else ''} to rerecord")
    else:
        print("READY | all lines can use existing whole clips")
    if pickup_sheet and count:
        print("Pickup sheet | Record only the numbered lines; cue lines are read-in only.")
    for piece in pieces:
        if pickup_sheet and piece.clip is not None:
            continue
        span = (f"line {piece.end}" if piece.end == piece.start + 1
                else f"lines {piece.start + 1}–{piece.end}")
        if piece.clip is not None:
            print(f"  KEEP {piece.clip} | {span}")
        else:
            if pickup_sheet:
                print()
            print(f"  RECORD | {span}")
            if piece.start:
                print(f"    Cue only ({piece.start}): {lines[piece.start - 1]}")
            for i in range(piece.start, piece.end):
                print(f"    {i + 1}: {lines[i]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("project", type=Path, help="JSON script and approved whole clips")
    view = parser.add_mutually_exclusive_group()
    view.add_argument("--pickup-sheet", action="store_true",
                      help="print only lines to record and their read-in cues")
    view.add_argument("--compare-open-seam", type=int, action="append", metavar="AFTER_LINE",
                      help="compare plan costs if one currently protected seam were allowed")
    parser.add_argument("--keep", action="append", default=[], metavar="CLIP_ID",
                        help="require this approved clip in the plan (repeatable)")
    args = parser.parse_args()
    try:
        lines, locked, clips = read_project(args.project)
        comparison = None
        if args.compare_open_seam is not None:
            if len(args.compare_open_seam) != 1 or args.compare_open_seam[0] not in locked:
                raise ValueError("--compare-open-seam requires exactly one protected line number")
            seam = args.compare_open_seam[0]
            comparison = plan(len(lines), locked - {seam}, clips, keep_ids=args.keep)
        pieces, count = plan(len(lines), locked, clips, keep_ids=args.keep)
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(2, f"whole-take: {exc}\n")
    render(lines, pieces, count, pickup_sheet=args.pickup_sheet)
    if comparison is not None:
        alternative, pickups = comparison
        print(f"HYPOTHETICAL | If a cut were allowed after line {seam} only:")
        print(f"  Pickup lines: {count} -> {pickups}; pieces: {len(pieces)} -> {len(alternative)}.")
        print("  The plan above still protects that seam.")
    return int(count > 0)


if __name__ == "__main__":
    if isinstance(sys.stdout, io.TextIOWrapper):
        if not sys.stdout.isatty():
            # Preserve every script character in a saved or piped plan.
            sys.stdout.reconfigure(encoding="utf-8")
        elif sys.stdout.errors == "strict":
            # Keep the terminal's encoding; escape unrenderable characters.
            sys.stdout.reconfigure(errors="backslashreplace")
    raise SystemExit(main())
