# Whole Take

A paper-edit planner for narration. Keep approved clips whole, skip cuts at
marked boundaries, and print the smallest pickup list for the script.

Two approved clips can cover every word and still not fit together. If one
clip ends on line 3 and the other starts on line 3, using both whole repeats
that line. Whole Take checks the sequence rather than the coverage union.

## Try it offline

Run from the project folder with Python 3.10+, no dependencies:

```sh
python3 whole_take.py examples/planetarium.json
```

```text
PICKUPS REQUIRED | 2 script lines to rerecord
  KEEP opening-a | lines 1–3
  RECORD | lines 4–5
    Cue only (3): A bright point appears in the east.
    4: You are looking at the evening sky.
    5: Now trace the arc to the horizon.
  KEEP winter-c | line 6
```

The tool keeps the opening and winter clips. It asks for one continuous read
of lines 4 and 5, and leaves their protected seam untouched. The output
includes line 3 for delivery context, not as part of the new clip.

## Print a pickup sheet for the narrator

Keep the default plan for the editor. For a separate plain-text sheet with
just the recording runs and their read-in cues:

```sh
python3 whole_take.py examples/planetarium.json --pickup-sheet > pickups.txt
```

Redirected plans and pickup sheets use UTF-8. Open and print `pickups.txt`
in a text editor using that encoding. Interactive output keeps the terminal's
encoding; it may show escapes for characters that cannot be displayed.
Each RECORD block is one continuous read. Read-in cues are context only; record the numbered lines. The command
still exits 1 when pickups are needed, even though it wrote a valid sheet.
If there are no pickups, the sheet says READY and lists no clips.

## Keep a specific performance

Approved clips are normally candidates, not requirements. To preserve a
specific take even if it means recording more lines elsewhere, use
`--keep CLIP_ID` once for each required take:

```sh
python3 whole_take.py examples/planetarium.json --keep middle-b
```

This keeps `middle-b` (lines 3–5) and records lines 1–2 instead of 4–5.
The tool still minimizes pickup lines, then pieces, among plans that
include every required take. Clip IDs are exact and case-sensitive. Unknown
or repeated IDs, overlapping required clips, and required clips that start
or end at a protected seam exit 2 without a plan. Adjacent required clips
and clips that merely span a protected seam are allowed.

## Check whether one protected seam costs pickups

Run the editor's plan with `--compare-open-seam AFTER_LINE`, using a line
listed in `no_seam_after`. The plan and exit code still enforce every current
constraint. A separate hypothetical summary compares minimum pickup lines
and pieces if you allowed a cut at just that boundary. Required clips and
all other protected seams remain in effect. The command does not modify your
file, claim that the new cut would sound good, or test combinations of cuts.
It cannot be combined with `--pickup-sheet`.

## Describe your script

Provide a UTF-8 JSON file like the supplied example.

- **`lines`**: the current script, one printable, nonblank line per array entry
  (1–300 entries, up to 300 characters each). Line numbers start at 1.
- **`clips`**: up to 2,000 *already approved* whole clips. Each has a unique
  `id`, inclusive `first` and `last` line numbers. Supply only clips for this
  script revision. Clip IDs are case-sensitive, use letters, digits, dots,
  hyphens, or underscores, and start with a letter or digit.
- **`no_seam_after`**: interior line numbers where two pieces may not meet.
  A clip or pickup may span such a boundary, but neither may start or end
  at it. Use an empty array if all line boundaries are open.

The planner uses each line exactly once in script order. It minimizes the
number of lines to rerecord, then the total number of pieces. On a tie,
reading from the beginning, it prefers an existing clip over a pickup,
then the lexically earlier clip ID or the shorter opening pickup.
Input clip order does not affect the output.

| Exit | Meaning |
| --- | --- |
| 0 | Existing whole clips can assemble the script without pickups. |
| 1 | No exact existing-only plan; the smallest pickup plan is shown. |
| 2 | Invalid input; no plan. |

No audio is read, played, edited or generated. The plan assumes you can
make any proposed pickup as a continuous read and that supplied clips are
accurately labeled. It checks neither wording fidelity nor audible joins,
room tone, duration, or performance quality. Review the takes before editing.

## Test

```sh
python3 -m unittest -v
```

Fictional fixtures only. MIT licensed.
