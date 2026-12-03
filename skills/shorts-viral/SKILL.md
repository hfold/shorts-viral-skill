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

## Judgement steps (2 Selezione, 5 Classificazione)

`exec` prepares a TSV; nothing is counted until `check` passes.

1. `RUN exec N` prepares `keep_candidates.tsv` (2) or `classify.tsv` (5, the
   whole sample; with the user's OK it first downloads one public thumbnail
   per video into sheets of 20 in `DATA/sheets/`). Rows already decided in an
   earlier pass keep their decision; `--force` starts empty.
2. **You fill it**, following the "Come compilarlo" printed. Read only the
   columns you need.
   - Step 2 judges each channel by its **content**: `tags` (how it was
     found) and `titoli_recenti` (its latest Shorts), never by its name.
     Titles about something else: drop as off-topic. A channel kept with
     `avviso` "una sola comparsa" is listed by `check 2`: show it to the
     user with two titles.
   - Step 5 classifies each video on three axes: the **hook** (its shape, not
     its topic), the **theme** and the **format**. The categories come **from
     the videos, never decided in advance**; the catalogs only give a common
     name to groups that recur across runs.
   - Phase 1: describe each video freely in `descr_gancio`, `descr_tema` and
     `descr_formato`, looking at the sheets one at a time (box n = row n);
     `incerto` in `note` when a thumbnail is not enough. `off_topic` is about
     the video's subject, not its author: a couple sketch by a nutritionist
     is off-topic. Judge every video, never copy an earlier run's decision;
     `tema dubbio` in `note` when you keep one with a doubt. `RUN check 5`.
   - Phase 2: group the descriptions (8-15 formulas, 8-12 themes, 5-8
     formats), reusing names from the previous run or `RUN catalog` when a
     group matches. Write the **proposal** in `formula`, `tema` and `formato`
     and run `RUN check 5`. It prints the counts, one example per group and
     the **checks to show the user**: groups too large or too small, a count
     outside the range, off-topic and uncertain rows. The proposal does not
     count yet. Show the proposal and every check, fix the file with the user,
     rerun. After their OK run the `RUN set 5 ...` that `check` printed (`;`
     separates names), then `RUN check 5` again.
3. Show the user a compact summary of your decisions (counts per group, the
   uncertain ones) and say plainly that it is **your judgement**, based on
   names, text and thumbnails, not on watching the videos. The user corrects;
   you edit the file.
4. `RUN check N`. Fix every error it lists and rerun until it passes. It
   writes `keep.txt` (step 2) and normalises group names (step 5).
5. Step 5 only: when it passes, `check` prints the **ranking per group**
   for hooks, themes and formats. Each group has its videos, channels,
   typical multiple (geometric mean of the multiples) and index (group /
   whole sample, 1.0 = average). Show it as three compact tables, with the
   "pochi dati" groups kept apart. No combinations yet.

## Ranking (step 6)

`exec 6` runs the ranking twice, without and with the off-topic rows, and
writes `DATA/06-report.md`. The per-group rankings were shown at step 5: recall
them in one line each. This step is about **combinations**:
1. pairs (theme + format, formula + theme, formula + format): the top and the
   bottom, with videos and channels;
2. the **aggregated ranking** of the formula + theme + format combinations in
   the sample. The score is the geometric mean of the three group indices
   (how promising the combination is). Next to it is how many times it was
   actually tried. Keep the ones that were tried (3+ videos from 2+ channels)
   apart from the ones that are only a projection;
3. the measured features with a clear gap (marked `<--`), below-threshold
   hints labelled as such, and any verdict that changes when off-topic rows
   are included;
4. sample size and limits in plain words. Discovery depends on hashtags,
   queries and seeds. Selection and classification are judgement. Views are
   rounded. The sample takes the best, the median and the worst videos of
   each channel on purpose, so typical multiples compare groups to each other
   and do not predict views.

No conclusions or ideas here: they are step 7. Never add a finding the script
did not print, and never count in your head. Record it:
`RUN note 6 "<the aggregated ranking, 3-6 lines>"`.

## Conclusions and ideas (step 7)

Ask the questions from `RUN ask 7` (who the user is, camera or not, videos
per week, audience). Then write `DATA/07-ideas.md` as the "Come farlo" says:
conclusions that start from the aggregated ranking (which hook, theme and
format work together, what to avoid, every claim quoting a number from `06-report.md`), a
positioning, 2-3 recurring series, 10 concrete video ideas (working title,
the first line ready to say, theme, format, formula, length, the report line
it rests on) and what to avoid. Then write `DATA/07-ideas-whatsapp.txt`, the short version to paste into a
WhatsApp message: plain words, numbers in words, only WhatsApp formatting
(`*bold*`, `_italic_`, `-` and `1.` lists; no tables, `#`, `**` or markdown
links), each idea as a small block. Every idea, in both files, gets 1-2
example links from the sample: the highest-multiple videos with the same
formula, theme and format that also talk about the idea's subject
(same labels are not enough); the closest video only when the format or
the hook differs, never the subject. No video on the subject: no link,
write "nessun esempio nel campione" and list it as a bet. Ideas start
from the data, never from an idea looking for support, or the closest one with what differs. They show
the shape, never a video to remake. `done 7` checks both files.
Ideas are your proposals based on the data:
say so. Never "make a video like this one". Show the user a summary, take
corrections, then `RUN done 7 --note "..."`. Offer `/yt-script` or `/ig-reel`
for the scripts and `/yt-plan` for the calendar, if installed.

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
