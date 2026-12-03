---
name: shorts-viral
description: >-
  Guided, step-by-step research of the YouTube Shorts that are actually working
  in any sector, ranked by how far each beat its own channel's median, with the
  spoken hook from the auto-captions, then turned into hooks the user can
  shoot. Works for any niche and language (default Italian). Use for "cosa
  funziona nella mia nicchia", "trova i video virali", "ricerca competitor",
  "swipe file", "what's working on Shorts/Reels in my niche", or before
  planning short-form content with no evidence.
---

# shorts-viral

A research run done **with** the user, one step at a time, on public YouTube
Shorts data (no login, no API, no download). Every Short is ranked by its
**multiple over its own channel's median**: raw views are not evidence.

The procedure lives in `run.py`, which keeps the state in `DATA/run.json`,
holds the standard questions (`steps.json`), refuses to skip steps and writes
`DATA/run.md` by itself. **You drive run.py; you never call the other scripts
directly.**

`RUN` below means `python "<base directory of this skill>/run.py"` (on
macOS/Linux `python3`). Run it from the user's working directory. Requirement:
`python -m pip install --user yt-dlp`.

## Start

1. `RUN status`.
   - If a run exists, tell the user which one and the next action, and ask
     whether to continue it or start a new one.
   - If none exists (or they want a new one): ask **the sector**, then
     `RUN init --sector "<sector>"`. If init says a previous run of the same
     sector exists, its answers are proposed as defaults.
2. Follow `RUN status` → "Prossima azione". Always.

## Every step, the same loop

1. `RUN ask N`, then tell the user in two lines what the step does and how
   long it takes (from the output).
2. **Ask the questions printed**, in the user's language:
   - choices and numbers: AskUserQuestion, with the printed default or the
     previous run's value as the first option;
   - "PROPONI TU": propose values for this sector and language (never reuse
     another sector's), and let the user edit them;
   - lists the user must type (seeds, topics): plain text.
   If the user says "fai tu", use the defaults, but still show the summary.
3. `RUN set N key=value ...` with the user's answers (lists comma-separated,
   values with spaces in quotes).
4. `RUN summary N` and show it to the user **as it is**. Wait for an explicit OK.
5. `RUN confirm N`, then `RUN exec N`. Steps marked "Esecuzione lunga" (1, 3,
   4) go in the background: give the estimate and wait for the completion
   notice, without polling.
6. Report briefly what the step's `report` asks (in `steps.json`, printed by
   `ask`), never dump files. Then **stop** and ask: go on, adjust, or redo.

If a step fails, read the end of `DATA/logs/stepN.log`, explain, and ask. To
change a finished step: `RUN reset N` (later steps become "da rifare").
If a background exec was interrupted and the status stays "in esecuzione",
`RUN confirm N` then `RUN exec N`.

## Judgement steps (2 Selezione, 5 Formule)

`exec` prepares a TSV; nothing is counted until `check` passes.

1. `RUN exec N` prepares `keep_candidates.tsv` (2) or `formulas.tsv` (5).
   Rows already decided in an earlier pass keep their decision; `--force`
   starts empty.
2. **You fill it**, following the "Come compilarlo" printed. For step 5 run
   `RUN catalog` first and use only catalog names (or `nuova: <nome>` with the
   definition in `note`). Read only the columns you need.
3. Show the user a compact summary of your decisions (counts per group or per
   formula, the uncertain ones) and say plainly that it is **your judgement**,
   based on names and text, not on opening the videos. The user corrects;
   you edit the file.
4. `RUN check N`. Fix every error it lists and rerun until it passes. It
   writes `keep.txt` (step 2) and normalises formula names (step 5).

## Findings (step 6)

`exec 6` runs the ranking twice: without and with the off-topic rows. Report
only:
1. formulas marked **RICORRE NEI MIGLIORI** and **RICORRE NEI PEGGIORI**, with
   counts and channels;
2. the measured features with a clear gap (marked `<--`);
3. below-threshold hints ("indicazione"), labelled as such;
4. any verdict that changes when off-topic rows are included;
5. sample size and limits in plain words: discovery depends on hashtags,
   queries and seeds; selection and formulas are judgement; views are rounded.

Never add a finding the script did not print, and never count in your head.
Then record them: `RUN note 6 "<the findings, 3-6 lines>"`.

## Step 7 (optional)

Ask whether the user wants it. Questions from `RUN ask 7`. For each formula
that "ricorre nei migliori", write 3 hooks of **the user's own**: their topic,
example and number, ready to say. Never "make a video like this one". Offer
`/ig-reel` or `/yt-script` if installed. Close with `RUN done 7 --note "..."`.

## Rules

- One step at a time, always with the user's explicit go-ahead.
- If run.py prints a yt-dlp warning (missing, too old, or different from the
  previous run or from the start of this run), tell the user; update only
  with their OK, using the command it prints.
- Only `run.py` decides state. Do not edit `run.json` or `run.md` by hand.
- Never read or print the JSON files; use the summaries run.py prints.
- Read, do not scrape: public data, a few dozen channels, pauses between
  requests, never in a loop, never logged in.
- Copy the formula, never the video. Every swipe-file row names its source.
- Never invent numbers. Say what was measured by the scripts and what was
  judged by you.
- Nothing here posts, likes, follows or comments.
