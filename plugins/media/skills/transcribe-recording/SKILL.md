---
name: transcribe-recording
description: Turn a recording into a timestamped transcript, acoustic speaker turns, and a written document shaped to what the recording actually is. Use this whenever the user points at an audio or video file (.m4a, .mp3, .wav, .mp4, .mov) and asks to transcribe it, diarize it, label who spoke, write up 會議紀錄 or 逐字稿 or 會議摘要, or "整理這段會議". Also use it for interviews, one-to-one calls, lectures and talks, panels, client or support calls, and voice memos or dictation, and whenever someone asks who said what in a recording or wants the figures in existing notes checked against Slack, Drive, or another document. Covers Mandarin (Taiwan), English, and mixed recordings. Not for editing minutes that need no audio work.
---

# Minutes and notes from a recording

A recording is not always a meeting, and the document has to match what the conversation
actually was. A committee-minutes skeleton wrapped around a lecture is worse than no notes,
because it looks authoritative and answers nothing.

So the first decision is the form, and this skill has one: meeting minutes, interview notes,
a talk outline, panel notes, a call summary, or cleaned memo notes. `references/recording-types.md`
carries the signals and the shapes.

Three steps after that, three jobs. A script does the deterministic work (audio, ASR,
diarization, labelling, counts). You do the reading, the judgment, and the writing.

The whole reason this skill exists: machine transcripts are confident and wrong in specific
places (numbers, names, companies), and speaker labels are wrong in a different way. A
document that hides either failure is worse than no document.

## 0. Work out what the recording is

Do this before the pipeline, because it decides the template, the filename, and whether
diarization is worth running at all.

- If the request names the form ("會議", "interview", "this was a lecture", "voice memo"),
  take it. A filename that carries the form counts too, and `references/recording-types.md`
  holds the list of form words; point at that list rather than retyping it. Take it and skip
  the confirmation step.
- If it does not and you can talk to the user, ask once, offering three or four forms from
  `references/recording-types.md` with the likely one as the default.
- If you cannot ask, pick from the container signals (duration, filename) and confirm against
  the structure after transcription. State the assumption in your reply and in `evidence.md`.
- When the form is memo or dictation, stated or assumed, skip diarization and say so. A talk
  is the judgement call: run it when the transcript shows a question-shaped turn, and run it on
  any talk you are about to write, because the talk outline reports a voice count. If you skip
  it, the outline says so in that field.
- If the structure contradicts a form the user or the filename named, keep the form, say the
  gap under the title, and record it. Only a form you assumed may be switched.
  `references/recording-types.md` has the wording.

## What a run produces

| File | Contents |
|---|---|
| `meta.json` | source path, WAV path, duration. Every later step reads it. |
| `meeting.wav` | 16 kHz mono PCM16, untrimmed, absolute offsets preserved |
| `asr.json` | `{"segments":[{start,end,text}]}`, seconds |
| `speakers.json` | diarization receipt: on success, `segments` with `diarization`, `turns`, model and runtime provenance; on a block, only `status`, `reason` and the untouched segments |
| `labeled.txt` | one line per segment: `[h:mm:ss] speaker_or_status: text` |
| `stats.json` | coverage, attribution yield, talk time, overlap |
| `<name>-<form>.md` / `.docx` | the document: `-minutes`, `-interview-notes`, `-talk-outline`, `-panel-notes`, `-call-summary`, or `-notes` |
| `evidence.md` | coverage numbers, per-figure provenance, unverified names, open questions, and the assumed form |

`<name>` is the recording's file stem unless the user names the meeting. If the stem already
carries the form word, do not repeat it: `call-2026-10-31.wav` becomes
`call-2026-10-31-summary.md`, not `call-2026-10-31-call-summary.md`.

For the memo and dictation forms, `diarize` and `label` do not run, so `speakers.json`,
`labeled.txt` and `stats.json` are absent by design. `evidence.md` reports the segment count
from `asr.json` instead, and says that no acoustic check ran.

Keep the raw files. A later correction (a name, a figure) is re-derivable from them; a
minutes file alone is not. When you supersede an attempt, keep both and say which one the
next step consumed: `asr.unclamped.json` beside `asr.json`, `speakers.blocked-attempt1.json`
beside the successful `speakers.json`.

## 1. Set up the work directory

Set `SKILL` to the directory that holds this SKILL.md.

```bash
SKILL="<this-skill-directory>"
WORK=<dir>/meeting-$(date +%Y%m%d-%H%M%S)
mkdir -p "$WORK"
uv run --script "$SKILL/scripts/pipeline.py" prep "<recording>" "$WORK"
```

Use the directory the caller names; otherwise put the work directory next to the recording,
never inside a repo the user cares about. Keep the timestamp to the second: `mkdir -p` will
gladly reuse a directory from a run in the same minute and overwrite its transcript.

`prep` prints `{"source", "wav", "duration_s"}`. If ffmpeg or ffprobe is missing it stops
there.

## 2. Transcribe

```bash
uv run --script "$SKILL/scripts/pipeline.py" asr "$WORK" --lang zh
```

Omitting `--lang` auto-detects. Pass it when the user already told you the language; on a
short or noisy recording auto-detect guesses wrong more often than a stated language does.

`asr` validates its own output: the file must parse, hold segments, and end inside the
audio. A transcript with times past the audio is a broken run, not a rounding error. It also
drops zero-length segments and clamps a tail that overshoots the audio by up to a second,
reporting both counts in its output. Read them: `clamped_to_audio` above zero means the last
word ran past the file, which is normal for a transcriber and fatal for the diarizer if it
goes unrecorded.

### Choosing a transcriber

The skill transcribes with MLX Whisper on the Apple GPU, through `scripts/transcribe.py`, which
drives `scripts/mlx_runner.py`. The runner is a PEP 723 script with **pinned** dependencies
(`mlx-whisper==0.4.3`, `mlx==0.32.4`), so a run months from now uses the versions that were
tested. It also carries a small shim: MLX renamed its quantization keyword from `method` to
`mode`, and quantised community ports still write `"method": "affine"` in their config, so the
shim translates the keyword and drops `dtype`. Weights are untouched.

The model is a Hugging Face repo id kept in the cache every other tool already shares. At
equal quantisation MLX measured about 20% faster than whisper.cpp on Mandarin here, and the
8-bit English port is 6% faster than its fp16 sibling at half the size.

The model is chosen by language, and the two Breeze fine-tunes are not interchangeable:

| Language | Model |
|---|---|
| `zh`, `cmn`, `yue` | `Maxkuo/Breeze-ASR-25-mlx-q8` (Mandarin and Cantonese, q8) |
| `zh-min-nan`, `nan`, `hokkien`, `taigi` | `doggy8088/Breeze-ASR-26-MLX-8bit` (Taiwanese Hokkien, 8-bit) |
| anything else | `transcriber-app/whisper-large-v3-turbo-mlx-8bit` (English, 8-bit) |

All three are 8-bit, so a speed comparison between languages is not distorted by the model
size.

Override with `--model <hf-repo-id-or-local-dir>` or `MLX_WHISPER_MODEL`. The provenance line
that `asr` stores in `meta.json` names the engine and the model.

Two consequences worth knowing before a run:

- **Apple Silicon only, and it needs `uvx`.** There is no fallback engine. On other hardware
  the transcription step fails with a clear message, and the honest move is to say so rather
  than produce a document without a transcript.
- **First use downloads the model** (about 1.6 GB each), into the Hugging Face cache. After
  that it is local. `HF_HUB_OFFLINE=1` makes a run refuse to download, which fails if the
  model was never fetched; that is the right setting for a machine that must stay offline.

mlx_whisper accepts only its own language enum. `zh-min-nan` is not in it, so a Hokkien run
passes no language and lets the model detect; `cmn` maps to `zh`.

`ASR_CMD_TEMPLATE` replaces the transcriber entirely:

```bash
ASR_CMD_TEMPLATE="some-transcriber --wav {wav} --out {out} --lang {lang}" \
  uv run --script "$SKILL/scripts/pipeline.py" asr "$WORK" --lang zh
```

It is split with shell rules and formatted with `{wav}`, `{out}`, `{lang}`, and `{lang_opt}`
(which expands to `-l zh` or to nothing). Empty parts are dropped from the argv. The output
must be `{"segments":[{"start":<s>,"end":<s>,"text":"..."}]}` in seconds; anything else stops
at the validation step, which is the point.

Domain terms get mangled by any checkpoint, including one matched to the meeting's language.
A Mandarin-tuned large-v3 turned `kubectl` into "cube control" and `Prow` into "brow"; the
correctly selected English large-v3-turbo still produced `KEP` as "cap", `kubelet` as
"cubelet", `Validating Admission Policy` as "validating emission policy", and five spellings
of one SIG name. So build a glossary before you write the minutes: a token that recurs with
three spellings is a term, and the right spelling is usually obvious from context. Three rules
follow:

- Record the model and its language tuning in `evidence.md`. A reader looking at a coherent
  transcript has no way to guess it came from a mismatched checkpoint.
- Use the correct technical term in the minutes when the context makes it unambiguous.
  Nobody says "cube control drain"; the recording says it, so write `kubectl drain`.
- Keep the spoken form when it is not unambiguous, and list it under unresolved names.
  Guessing which of "cap", "cups" and "cats" the room meant is not a transcription fix.

The template contract, if you point it at something else: `ASR_CMD_TEMPLATE` is split with
shell rules and formatted with `{wav}`, `{out}`, `{lang}`, and `{lang_opt}`. Empty parts are
dropped from the argv. Use `{lang_opt}` for a CLI whose language flag takes a value: it
expands to `-l zh` or to nothing. Do not write a bare `-l {lang}`, because with an empty
`{lang}` you get a dangling `-l` and the next flag becomes its value. The command gets no
other arguments.

## 3. Diarize

```bash
uv run --script "$SKILL/scripts/pipeline.py" diarize "$WORK"
```

Read `references/nemotron.md` before the first run on a machine and before any attempt to
fix a missing runtime. Provisioning is a download the user must approve.

**If the user states how many people spoke, pass it:**

```bash
uv run --script "$SKILL/scripts/pipeline.py" diarize "$WORK" --expected-speakers 12
```

The model has eight tracks. A count above eight blocks with `speaker_limit_exceeded`
without running inference, and that block is a correct outcome, not a fault to route
around. Never drop the flag or invent a smaller number to get a result: a silent 4-cluster
split of a 12-person meeting is exactly the evidence-free attribution this skill exists to
prevent. Report the block and offer the user the choices that actually apply: give a
speaking count of eight or fewer, or proceed transcript-only, or stop.

What counts as a stated count: a full attendee list for a closed meeting, a head count the
user gives, an approximate head count ("about twelve"). What does not: a calendar invite,
which lists people who did not attend, or a room capacity.

A missing helper, a missing runtime record, or an unusable record also blocks. Those three
are different problems with different exits: the first two are fixed by pointing at an
existing installation or approving provisioning, the last by fixing the transcript. Report
every missing artifact at once, name provisioning as the user's decision, and stop.

## 4. Label and count

```bash
uv run --script "$SKILL/scripts/pipeline.py" label "$WORK"
```

This works on a blocked receipt too: every segment is labelled `?blocked`, and `stats.json`
carries `diarization_status: "blocked"` with the reason. That is how you keep a timestamped
transcript when speaker evidence is unavailable.

Then read `labeled.txt` **in full**, not a sample. Minutes written from a sample invent
conclusions the meeting did not reach.

Also open `speakers.json` and read `turns`. `labeled.txt` shows what the helper concluded per
segment; the turn list shows what the acoustics actually found. When they disagree, the turns
are the better evidence about the shape of the conversation, and the labels are what you may
write down.

| Label | Meaning | What you may do with it |
|---|---|---|
| `speaker_N` | one voice in that segment | attribute the sentence to that anonymous voice |
| `?overlap` | more than one voice, or a speaker change inside the segment | attribute the topic, not the voice |
| `?low_coverage` | under 90% of the segment covered, and no overlap found | same as overlap |
| `?mixed` | evidence disagrees | same as overlap |
| `?unmatched` | no confident match | same as overlap |
| `?none` | the receipt carries no diarization data at all | treat the run as transcript-only |
| `?blocked` | diarization refused to run | treat the run as transcript-only |

`stats.json` writes the bare status (`matched`, `overlap`, ...); `labeled.txt` prefixes the
non-matched ones with `?`. Same facts, two presentations.

Two traps in the numbers:

- **Padded boundaries can mark most segments `overlap`.** The helper counts any overlap above
  zero, and turns that merely touch at their edges pad by 0.03 to 0.4 s. The tell is the size,
  not the rate: if the `overlap_s` block in `stats.json` shows a maximum under 0.5 s, and the
  `turns` list alternates cleanly, the cause is padding rather than cross-talk, whatever
  `matched_share` says. One real 53 s two-party call came back at 0.214 with 11 of 14
  segments flagged, all of them edge pads. Say so in `evidence.md`. You may attribute such a
  segment to the turn it sits inside, but only when those turns separate voices you already
  trust; a padded boundary inside a merged turn tells you nothing, and using it is the error
  this skill exists to prevent.
- **`overlap_ratio` above 1.0 is normal.** It means turn durations sum past the audio length.
  Before calling it simultaneous speech, check whether the excess equals the sum of the
  adjacent-turn overlaps: 1.02 from 1.2 s of boundary padding is not people talking over each
  other. The `overlap_s` block also settles this.
- **`speaker_count` equal to the model's eight tracks means the model ran out of tracks.**
  Report it as a floor ("at least eight voices"), never as "eight speakers", and never as an
  attendee count. The mirror case is the common one on short audio: two clusters against
  three voices means the model merged people, not that the room was quiet. The tell is a
  cluster that spans a direct address and the answer to it.
- **More turns than segments is real turn-taking, not padding.** Padding produces turns that
  touch segment boundaries; 516 turns against 421 segments means the acoustics heard people
  swap inside segments, which supports the cross-talk reading rather than contradicting it.
- **A blocked run writes `null`, not `0`.** `matched_share` and `overlap_ratio` are `null`
  when diarization measured nothing, because `0.0` reads as "we looked and found none".
  `overlap_s: null` on a *completed* run is different: one speaker produced no overlap to
  measure, which is the normal single-voice case, not a broken run.

## 5. Attribution discipline

Read `references/attribution.md`. The short version:

- A voice label is recording-local and anonymous. It never becomes a person by itself.
- A cluster count equal to the attendee count is not a mapping. Neither is a count below
  it: missing clusters do not mean the rest were silent.
- A name heard in the transcript is a name **mentioned**, not the speaker.
- A role is not a voice either. Calling a cluster "the treasurer" because it did arithmetic
  is the same error in different clothes.
- When the user supplied roles but no mapping from voices to roles, ask once, in one line,
  whether they can map them. If they cannot or do not answer, write roles and anonymous
  voices without a link, and say in `evidence.md` that action owners could not be assigned.
- When the room names people aloud but nobody gave you a roster, list the names the room
  actually bound to a person ("Ryan reported back…", a self-introduction, a direct address).
  That is evidence of its own kind, not a cluster count. Do not turn those names into an
  attendee list, and do not reconcile them with the cluster count: a roll of six names and
  eight clusters is normal, and the gap is not a finding.

## 6. Numbers

Machine ASR mangles digits, company names, and contract terms first, and the speakers talk
over each other exactly when a figure matters.

- Mark each figure with its source: spoken in the recording, a document the user pointed at,
  or a message thread.
- If the user says a numbers source exists (a Slack channel, a Drive doc, a spreadsheet),
  read it and reconcile. Do not merge two sources into one silent number; when they differ,
  the difference is the finding. Three "contradictory" annual figures in one real run turned
  out to be three quotes for three service scopes.
- Do your own arithmetic only when it helps the reader, and label it as yours.
  "Derived check: (90,000 − 60,000) × 12 = 360,000" is honest. A bare number the meeting
  never said is a fabrication. Derived annual figures belong in the cost table only when the
  table marks them as derived.
- Re-check totals against their components before writing them down. A 1,000 raise on a
  40,000 salary plus a 4,000 bonus change is 16,000 a year, not "about 25,000".
- A figure that no second decode supports, or that contradicts the room's own arithmetic,
  gets dropped, and the drop is recorded in `evidence.md` with the reason.
- A token that can mean two things is not a figure yet. "137" said once for a KEP number and
  once for release 1.37 is the ordinary case in a technical meeting. Write the name, record
  both readings in `evidence.md`, and do not pick one because it reads better. When the
  number is the only identifier and dropping it would leave the item unnamed, use the best
  reading, mark it in the minutes, and explain the choice in the method note.

## 7. Write the document

The skeleton depends on the form you settled in section 0:

| Form | Skeleton |
|---|---|
| Standing or committee meeting | `assets/minutes-template.md`, the 會議基本資訊 / 案由 / 散會 block |
| Working meeting, standup, sync | `assets/minutes-template.md`, the standup skeleton: Done / WIP / Next / Blocker per topic |
| Interview, 1:1, hiring call | `assets/other-formats.md`, interview notes |
| Talk, lecture, presentation | `assets/other-formats.md`, talk outline |
| Panel or open discussion | `assets/other-formats.md`, panel notes |
| Client, support, vendor call | `assets/other-formats.md`, call summary |
| Voice memo, dictation | `assets/other-formats.md`, memo notes, no diarization |

For a committee meeting, the house style is agenda-driven: `會議基本資訊` block, one `案由`
per agenda item with a one-line `說明` and a bulleted `決議`, then `散會及簽核`.

Rules that keep it readable and honest, whatever the form:

- Major points only. One paragraph of 說明 per case, not a narrative of the argument. Keep
  the reasoning that changes a decision; drop the reasoning that only shows the room was
  thinking.
- ASR segments are fragments, not sentences, in Chinese recordings: one spoken sentence
  arrives as three or four lines with a clause repeated. Read consecutive lines together
  before quoting one. The opposite can happen on clean English audio, and the difference is
  large: a real 58-minute run produced 893 segments with a median of 3.0 s and a maximum of
  23.9 s. Check `segment_seconds.median` in `stats.json` before choosing the reading rule.
  A 24 s maximum is not a 24 s median, and applying the fragment rule to 3 s sentences trims
  a complete decision down to its last clause.
- A fragment may contain no motion and no date. Then the 決議 says what the room left open
  (`本次未作成決議`, `留待下次會議`) instead of a decision nobody made.
- A follow-up the room assigned ("Kevin will take it offline", "ask Dan about the flag") is
  not a decision. Put it in an `Actions` list with the owner and the timeframe; inside
  `Decision`, a reader will read it as one more thing the room agreed to.
- A name may own an action, and only under one condition: the room addressed that name in the
  same exchange as the commitment ("Sergey, can we land that PR?" answered "next release").
  A name merely present in the room, or present in the transcript, is not the owner. When the
  condition fails, the owner is a role or `not assigned`.
- Unknown fields are written with one marker for the whole field: `（未記載）` when the
  recording lost it, `（不適用）` when the body has no such thing. Never invent a venue, an
  attendee, a recorder, or an adjournment time, and never leave the skeleton's blanks inside
  a compound field.
- Do not promote a job title from the dialogue. A person who cleans, fixes leaks and opens
  the boiler room is not thereby "the cleaner" or "the manager"; use the user's word
  or the neutral term the meeting used.
- Dates as `民國 115 年 10 月 31 日（星期六）` for Chinese bodies. Money in the currency the
  room spoke, with thousands separators; when the recording never names a currency, write
  the amounts as spoken and say so once. Sentences short, active, one idea each. No
  em-dashes. Taiwan Traditional Chinese for Chinese meetings: 檔案, 程式, 網路, 軟體, 影片;
  full-width punctuation; a half-width space between Chinese and Latin text or digits.
- When the user gives an approximate head count, write `約 12 人`, and cite where the number
  came from in the method note. Do not turn "大概 12 個" into a measured attendance figure.
- No mention of ASR, diarization, coverage, or this skill inside the minutes. The method
  note (`補充說明`) carries two things only: a figure or fact that came from outside the
  recording, and a gap the recording leaves that a reader would otherwise fill wrongly.

### Non-Chinese recordings

Write the document in the recording's language and translate the skeleton with it: section
headings, field labels, unknown markers, and the method note. Do not carry 民國, 元, or the
Chinese markers into an English document; an English meeting gets `(not recorded)` and the
date and currency the room used. Keep the same three sections in the same order.

Then write `evidence.md`:

```markdown
# Evidence for <document file>

## What this recording was
<form chosen, the signals that decided it, and whether the user named the form or you assumed
it. If you assumed it, say what would change your mind.>

## Coverage and attribution yield
<segments, matched_share, status counts, coverage min/mean, speakers, overlap_ratio, and one
sentence on what that means for attribution>

## Provenance of each artifact
<ASR model, whether it is tuned for this meeting's language, and whether a binary digest
exists: the default transcriber records its model name in `meta.json.asr.model` but no
the MLX model is identified by its Hugging Face repo id and no digest is computed. Diarization model revision and
digests, device, and `review_required` from the receipt>

## Speaker names
<who was named, by whom, from which source; what stayed anonymous and why>

## Unresolved names
<names the recognizer produced that cannot be resolved: a handle, a mishearing, or a token
with two readings. One line each, with the timestamp of the best example>

## Timestamp index
<one line per agenda item, with the recording time where it starts. A reader who doubts a
decision needs a place to listen, not a 58-minute file>

## Figures and where they came from
<one row per figure: value, source, confidence; derived checks labelled as yours; anything
dropped and why>

## What the recording could not settle
<the questions a reader will ask and this audio cannot answer>

## Decisions needed
<every question you would have asked a user, and the options you would have offered; this
section is required when nothing was blocked or nothing could be asked>
```

## 8. Export

```bash
uv run --script "$SKILL/scripts/pipeline.py" docx "$WORK/<name>-minutes.md" \
  --reference-doc "<a prior minutes .docx from the same body>"
```

It converts with pandoc, then re-reads the result and checks that the minutes' first heading
survives. A `.docx` that opens blank is the failure mode nobody checks for.

Pass `--reference-doc` whenever the body has an existing minutes file. Pandoc's default Word
style is not their style, and a document that does not look like the others gets retyped by
hand.

The non-meeting forms have no body and no prior document. Run them without `--reference-doc`.

## 9. Boundaries

- Local files only. Do not upload audio, transcripts, or minutes to any service. Committee
  and internal meetings contain staffing and salary arguments; treat the artifacts as
  private.
- Do not post minutes anywhere, including Slack or Drive, without an explicit approval for
  that specific destination. Drafting is not publishing.
- Do not name a speaker from a voice, from a pronoun, or from who usually says such things.
- Do not delete the raw artifacts to tidy up. If the user asks, say what each is worth first.
- When you cannot ask a user (a headless run), write the question into `evidence.md` and
  deliver the document with the gap stated, rather than guessing an answer.

## Failure modes

| Symptom | Cause | Do this |
|---|---|---|
| `transcript not found` right after a successful transcription | the transcriber wrote a differently named file | run the bundled `transcribe.py`; it owns the naming |
| `diarization rejected its input: invalid_input` | a zero-length or past-the-audio segment in the transcript | rerun `asr`; it drops zero-length segments and clamps the tail. Do not hand-edit the transcript |
| `output already exists; choose a new run artifact` | a retry after a blocked attempt | `diarize` clears its own receipt first; if you see this, the helper was called directly |
| `uvx is not on PATH` or `mlx_whisper failed` | no uv, or a model whose weights will not load | install uv; use an MLX port that loads with mx.load |
| `no text came back` | wrong model for the language, or silent audio | Mandarin needs Breeze-25, Hokkien Breeze-26, English turbo |
| `diarization blocked: speaker_limit_exceeded` | the user stated more speakers than the model's eight tracks | report it, offer the applicable choices, never invent a smaller count |
| `diarization cannot start` listing a missing helper or runtime | this machine was never provisioned | ask before provisioning or installing; do not do either silently |
| `matched_share` 0.0 but turns alternate | padded turn boundaries | use the alternation, name nobody, say so in `evidence.md` |
| `labeled.txt` is `?blocked` on every line and `stats.json` says `diarization_status: blocked` | diarization refused | transcript-only minutes, stated as such |
| Two figures that cannot both be true | two different quotes or drafts | keep both, name the difference, ask; if nobody can answer, record the question |
| Minutes read fluently but cite nothing | you wrote from the sample, not the file | read `labeled.txt` in full |
