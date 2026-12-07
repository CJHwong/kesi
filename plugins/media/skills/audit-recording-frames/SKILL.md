---
name: audit-recording-frames
description: Audit what a recording actually displays against its slide deck and transcript, and surface on-screen content that neither source contains. Use this whenever someone asks what a webinar, lecture, demo, or screen recording showed, whether the transcript is complete, whether the deck matches the talk, or wants figures read off the screen. Also use it when collecting materials from a recorded talk, when a spoken number disagrees with the slide, or when a deck and a recording must be reconciled.
---

# Recording frame audit

A transcript records what was said. A deck records what was prepared. Neither records
what was shown: chart labels, diagram text, poll screens, live demo output, terminal
state. Those are often the most factual things in the talk, and they are the first to
be lost when someone works from the transcript alone.

This skill samples the recording, separates slide text from the burned-in caption, and
ranks screens by content that neither the deck nor the transcript contains.

## When this is worth running

- Someone will quote figures from a recording and no human has looked at the screen.
- A deck and a recording are supposed to describe the same talk and must be reconciled.
- The material is being collected for later reuse and the summary must not miss what was
  displayed.
- A speaker states a number and the underlying slide may say something else.

It is not worth running for a recording with no slides and no demo, where the transcript
already carries everything.

## Inputs

| Input | Required | Accepted |
|---|---|---|
| Recording | yes | any video ffmpeg reads |
| Deck | no | `.pptx`, `.pdf`, `.txt`, `.md` |
| Transcript | no | `.vtt`, `.srt`, `.docx`, `.md`, `.txt` |

Missing sources do not stop the run, but they change the meaning of the output. With no
deck or no transcript, every screen counts as novel and the ranking becomes a table of
contents rather than a list of findings. Say so when you report.

**If there is no transcript, ask before generating one.** Transcription changes the
question from "what is displayed" to "what is displayed and said", and it costs real time.
Offer it, name the tool you would use (for example `whisper` or `ffmpeg` plus a local
model), and wait for an answer. Do not run it silently, and do not pretend a visual-only
survey answers a question about what was said.

## Running it

```sh
python3 scripts/frame_survey.py \
  --video talk.mp4 \
  --deck slides.pptx \
  --transcript captions.vtt
```

Useful flags:

- `--step 2` seconds between sampled frames. Lower to 1 only if content changes faster
  than every two seconds.
- `--lang eng` tesseract language pack. Set it to the recording language.
- `--caption-top 634` override caption detection in pixels when the recording uses side
  captions, burned-in subtitles elsewhere, or no captions at all.
- `--work DIR` keep frames and OCR sidecars so a second run is cheap.
- `--out DIR` where the report and manifest go. Defaults to the recording's folder.

Outputs, written next to the recording:

- `frame_survey_report.md` the findings
- `frame_survey_manifest.csv` every distinct screen with timestamp and text

Requires `ffmpeg` and `tesseract` on PATH. Both are common; check before blaming the
script.

## Reading the report

The report opens with a coverage check. If the transcript runs long past the recording,
the report says so, because the spoken-versus-shown comparison is then comparing against
parts of the talk this file does not contain. Trim the transcript to the recording before
trusting that section.

Then come four finding sections, and they answer different questions.

**Screens with no readable text.** These changed on screen but OCR found little or
nothing: illustration slides, full-bleed photographs, wordless diagrams. They are listed
so they are not silently dropped. Open them. The tool cannot tell a decorative picture
from a meaningful chart, and only you can.

Screens are detected on picture change as well as text change, so a slide made of one
image still registers. A picture held for less than the sampling interval can still be
missed, and a transient flash will appear as a one-frame screen.

**Screens with wording absent from both sources.** Content that exists only on screen.
Read the surrounding text before concluding it is a new fact: OCR noise and stylised
typefaces produce fragments. When a row looks important, open that timestamp in the video
and confirm with your own eyes. The survey ranks; it does not certify.

**Numbers shown but never spoken.** Usually the most valuable section. Compare these
against the transcript. A figure that appears on screen but never in speech is often a
chart label the speaker referred to only as "this".

**Figures stated in the transcript but absent from the screen.** These are claims a
reader of the transcript alone would take at face value. Two outcomes are possible, and
they are very different: the speaker misremembered, or the figure was spoken and never
displayed. Investigate before reporting either. A speaker saying "148 tests" while the
terminal shows "291" is a real conflict, not a rounding difference.

## How the method works, and where it breaks

Sampling covers every two seconds. The caption band is found by measuring which rows
change most across the recording, since the caption is the only region that changes
almost continuously. That estimate is then sharpened with OCR word positions and made
conservative, because dropping slide text costs more than keeping some caption text.

Known failure modes, worth stating when they apply:

- **Dense screens pull the boundary up.** A terminal or a code editor fills the lower
  frame with text that changes constantly, which looks like a caption. The result keeps
  caption text in the slide text, adding noise. Prefer `--caption-top` on such recordings.
- **Slide footers below the caption boundary are dropped.** A footer that sits at or below
  where the caption starts is classified as caption and never reported. If the recording
  has a meaningful footer, raise `--caption-top` above it.
- **Spoken-only facts are invisible to it.** The method cannot check what was never shown.
- **Stylised typefaces OCR badly.** Large decorative headings may come through as
  fragments or not at all.
- **A picture with no text is listed but not ranked.** It appears under visual-only
  screens with a timestamp, but nothing can be scored, because there is no text to compare.
  Deciding whether it matters is your job, not the tool's.
- **Two-second sampling misses flashes.** Anything shown for under two seconds may fall
  between samples.

## Match deck slides to recording frames

Use this method when the user needs one recorded image for each cited deck slide.
Read the recording frames before you accept a text match.

1. Extract each slide's text from the deck. Preserve the original slide numbers, including hidden slides.
2. Match that text against the survey manifest's `slide_text` field. Exclude captions and camera tiles from the comparison.
3. Score each candidate by the fraction of distinct deck words present in its recorded text.
4. If the talk follows deck order, maximize the total score while keeping candidate times in ascending order.
5. If the speaker revisits or reorders slides, match each ordered section separately. Do not force the whole talk into deck order.
6. Review weak matches, repeated headings, diagrams, and adjacent slides with similar text. A score is a candidate, not proof.
7. For a slide with incremental builds, select the final visible build. Confirm that the frame includes every displayed element.
8. For a missing brief slide, inspect the interval between known neighboring slides with scene detection.
9. Crop scene detection to the slide area. Exclude captions, chat, and camera tiles because their changes create false candidates.
10. Extract frames around each candidate transition. Confirm the slide visually, then record an exact timestamp override.
11. Mark slides absent from the recording explicitly. Never substitute an image from the prepared deck for recorded evidence.
12. Make labelled contact sheets. Compare every selected image with its slide text and neighboring frames.

A two-second survey can miss a slide shown for less than one second.
For short intervals, sample scene detection more frequently, then inspect frames around each detected transition.
For example, this command reports changes inside a short window:

```sh
ffmpeg -hide_banner -ss 485 -t 15 -i talk.mp4 -an \
  -vf "fps=4,crop=iw*0.85:ih*0.70:iw*0.15:ih*0.06,scale=320:-1,select='gt(scene,0.01)',showinfo" \
  -f null -
```

The crop is an example. Check its bounds against the actual recording layout.
Add the seek offset to reported frame times when they start at zero.
If a slide remains missing, inspect original frames within the interval. Four samples per second can still miss a flash.

Manifest timestamps can mark merged segment starts, before the desired slide settles.
Check any extraction offset against the recording. Apply exact manual timestamps without an added offset.
Keep the initial mapping, final timestamps, overrides, and placement anchors beside the scripts.
Record why each exception exists. These files preserve decisions that text matching cannot recover.

If a chat popup exposes an attendee name, obscure that region in the published derivative.
Keep source recordings intact. Confirm that the name is unreadable and the slide evidence remains legible.
Record the affected frame and region. Reapply the edit after extraction, before publication.
Use a separate output folder for reruns because extraction can overwrite these edits.

Insert each image below the first complete block that cites it in the corresponding talk section.
Place divider slides below their section heading. Keep images outside lists and tables.
Use relative image paths and include the slide number and recording timestamp in the image description.
Check each path, slide number, and timestamp after insertion. Refuse duplicate insertion into documents that already contain slide images.

## Reporting to the user

Close with a short limits list that names which of the failure modes above actually
applied to this recording. State plainly that a fact which was only spoken is outside
what the survey can check, because that is the limit a reader is most likely to forget.

Lead with what the recording adds that the deck and transcript do not have. Put the
conflicts next, because they change what the reader should trust. State the limits that
actually apply to this recording rather than a generic disclaimer, and give the timestamps
so the reader can check any claim themselves.

Do not present a ranked screen as a confirmed fact without opening it. The value of this
skill is that it tells you where to look, not that it saves you from looking.
