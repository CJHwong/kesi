# What kind of recording is this?

A recording is not always a meeting. The form of the document follows the form of the
conversation, and a committee-minutes skeleton applied to a lecture produces a document that
nobody can use.

## Classify before you transcribe, confirm after

Three inputs, in order of reliability:

1. **What the user said, or a filename that carries the form.** `memo`, `dictation`,
   `interview`, `talk`, `lecture`, `presentation`, `panel`, `call`, `sync`, `standup`. A
   filename is a naming act: take it. The words in this paragraph are the whole list; SKILL.md
   points here instead of retyping it, so adding a form here is enough.
2. **Container signals.** Duration and title. A two-minute file with one voice is rarely a
   meeting. A three-hour file with a chair is rarely a lecture.
3. **Structure after transcription.** Turn count, who dominates, whether anyone announces an
   agenda, whether the room reaches decisions. A talk has its own tells: slide or demo
   references, one voice across long stretches, and a closing thank-you.

If the ask is vague and you can talk to the user, **ask once**, with three or four concrete
options and a recommended default:

> What is this recording? (a) a meeting with decisions, (b) an interview or one-to-one call,
> (c) a talk or lecture, (d) a voice memo or dictation. I will write it as (a) if you are not
> sure.

Do not ask more than once.

### When the structure contradicts the form

Two cases, and they are not the same:

- **The form came from the user, or from a form-carrying filename.** Keep it. Say the gap in
  one line under the title ("the filename says panel; two voices spoke, so these are notes on
  a debate"), and record it in `evidence.md`. Never silently rename a form the user chose.
- **The form was your assumption.** Switch it, and say why in one line at the top.

A form also has a floor. A panel is three or more peers; with two voices it is a debate, and
the document says so rather than inventing a third position. An interview is two sides; with
one voice it is a memo.

If you cannot ask (a headless run), pick from the signals and open your reply with one of:

- `Assumed form: <x>. Say the word and I will redo it as <y>.` when you chose it, where `<y>`
  is the nearest other form in the table below.
- `Form: <x>, from the filename.` when the filename named it. Nothing was assumed, so nothing
  needs confirming.

Record the choice and its evidence in `evidence.md` either way.

## The forms

| Form | Signals | Write | Drop | Filename |
|---|---|---|---|---|
| **Standing or committee meeting** | Chair, agenda, motions, votes, roll call, named officers | Numbered 案由 / items, each with 說明 and 決議; attendance block; actions | Argument narrative, cross-talk | `<name>-minutes.md` |
| **Working meeting, standup, sync** | Short, 3 to 10 people, status updates, blockers | Topic blocks with Done / WIP / Next; actions with owners | Roll call, formalities | `<name>-minutes.md` |
| **Interview, 1:1, hiring or journalistic call** | Two sides, questions and answers, one side leads | Question-shaped headings, direct quotes, commitments on both sides | Formal attendance, motions | `<name>-interview-notes.md` |
| **Talk, lecture, presentation** | One speaker for long stretches, maybe audience questions at the end | Outline in the speaker's order, key claims, Q&A separate, references | Decisions, actions unless assigned | `<name>-talk-outline.md` |
| **Panel or open discussion** | Three or more peers, no chair with authority, disagreement is the content | One block per topic: who argued what, where they differed, what stayed open | Consensus that does not exist | `<name>-panel-notes.md` |
| **Client, support or vendor call** | Two organisations, an issue, commitments | Issue as stated, agreement, what is owed and by whom, customer words verbatim | Internal speculation | `<name>-call-summary.md` |
| **Voice memo, dictation, notes to self** | One voice, no interlocutor, thinking aloud | Cleaned text in the speaker's order, then an action list | Attribution, formal sections | `<name>-notes.md` |

The filename column assumes the stem carries no form word. A recording already called
`call-2026-10-31.wav` becomes `call-2026-10-31-summary.md`, not `call-2026-10-31-call-summary.md`.

## Rules that hold across forms

- **The evidence file keeps the same shape.** Coverage, provenance, names, timestamps. A talk
  still needs a timestamp index so a listener can jump to a claim.
- **Attribution rules do not relax.** An interview is the one form where "who said it" is the
  content, so the pressure to guess a name is highest there. Hold the line: a name the room
  bound to a person is evidence; a cluster is not. Describing the two sides by function ("the
  caller", "the provider") is allowed; it is a structural fact, not an identity claim, and
  `evidence.md` says so.
- **A single-voice recording does not need diarization.** For the memo form, say that it is
  being skipped and why. A talk is the judgement call: run it when the transcript shows a
  question-shaped turn, and run it on any talk you are about to write, because the outline
  reports a voice count.
- **Short recordings still need the caveat.** A 90 s fragment cannot tell you a meeting
  number, a chair, or an adjournment. Use `(not applicable)` for what a fragment never had,
  and `(not recorded)` only where the recording did have the thing and lost it.
- **Never let the template outvote the content.** If a meeting reaches no decisions, the
  document says so. If an interview produces one firm commitment, that is the headline, not a
  bullet at the bottom.
- **Derived arithmetic stays out of the document** unless it changes a decision, and it is
  labelled as derived when it does.
