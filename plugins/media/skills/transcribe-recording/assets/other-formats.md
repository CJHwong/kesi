# Skeletons for recordings that are not meetings

Pick the one that matches the form from `references/recording-types.md`. The rules from
SKILL.md still apply: unknown fields marked, no invented names, figures with provenance, no
process vocabulary in the document itself.

Two habits that apply to every skeleton here:

- Write the recording length with its unit (`52 seconds`, `48 min 06 s`), not as a decimal
  number of minutes.
- A name owns a commitment only when the room bound it. Otherwise write the party by function
  (`the caller`, `the provider`, `the questioner`) and say in `evidence.md` that the split
  follows the content, not a voice cluster.

## Interview or one-to-one call

Use the interviewer's questions as the headings when they exist; otherwise name the topic.
Quote directly where the exact words matter, paraphrase where they do not. Keep both sides:
what the subject said, and what the other side committed to.

Lead with the firm commitment when there is one. The table repeats it.

```markdown
# <Subject or topic> interview notes

<One line if this is an excerpt: "This is a 52-second excerpt of an interview, not a whole
session.">

- Date: <date, (not recorded), or "(from the file name)" when the audio does not state it>
- Participants: <two sides, from the user or the room, or a functional description such as
  "one side asked questions; the other answered as the project owner">
- Recording: <length with its unit>, <language>, <excerpt or full>

## <Question or topic 1>

<The answer, in the order it was given. Split a question and its answer at the sentence
boundary when they share one ASR segment; never split inside a sentence.>

> "<direct quote, if the wording matters>"

## <Question or topic 2>

<...>

## Commitments

| Who | What | When |
|---|---|---|
| <side or name the recording bound> | <commitment> | <when, or (not stated)> |

<A condition owned by someone who was not in the recording does not belong in the table.
Write it here and name the absent party: "Conditional on finance approving the extension by
the 10th. Finance was not present and made no commitment.">

## Open questions

- <what the interview did not resolve>
```

## Talk, lecture or presentation

Follow the speaker's order. A talk is an argument, so keep the argument's shape rather than
reordering it into themes. Put audience questions after the talk, not inside it.

```markdown
# <Talk title or topic>

- Date: <date, or (not recorded), or "(from the file name)">
- Speaker: <name if stated, else (not recorded)>
- Venue or event: <if stated, else (from the file name), else (not recorded)>
- Voices: <how many were separated and whether anyone was named, or "(diarization not run)">
- Recording: <length with its unit>, <excerpt or full>

## Summary

<Three to five sentences: the claim, the evidence offered, the conclusion.>

## Outline

1. <Section as the speaker delivered it, with the claim in one line>
2. <...>

## Key claims and figures

| Claim or figure | Where in the recording |
|---|---|
| <claim> | <mm:ss> |

## Questions

- <question asked> → <the answer, one or two lines>
- (none; the recording has no audience turn) when the talk had no Q&A.

## References named

- <book, paper, tool, URL the speaker named>
```

## Voice memo, dictation, notes to self

No attribution, no sections the recording did not have. Clean up the speech, keep the order,
and put the actions at the end where the speaker can act on them.

```markdown
# <Short title in the speaker's own words>

<Cleaned text. Paragraphs follow the speaker's own breaks, not a scheme you imposed. Keep
hedges ("maybe", "I think") where they carry meaning; drop only the filler.>

## Actions

- <what the speaker said they would do>
- <...>

## Unclear

- <the passage where the recording is genuinely ambiguous, with the timestamp>
```

## Panel or open discussion

Disagreement is the content. A panel summary that reports a consensus the room never reached
is the worst output this skill can produce.

```markdown
# <Panel topic>

- Date: <or (not recorded)>
- Voices: <how many were separated, and how many the room named. If the count is below three,
  say "two voices, so these are notes on a debate rather than a panel" and keep this shape.>
- Recording: <length with its unit>

## <Topic 1>

- <Position A, one line. Speaker only if the room bound a name.>
- <Position B, one line.>
- Disagreement: <what actually differed: facts, priorities, or values.>
- Next step: <what the room agreed to do next, or (not stated)>. A next step is not a
  decision; it goes here, not in Disagreement.

## <Topic 2>

<...>

## Left open

- <question the panel did not settle>
```

## Client, support or vendor call

The other organisation will read this, or a colleague will act on it. State the issue as the
customer stated it, then the agreement, then who owes what.

```markdown
# <Customer or issue> call summary

- Date: <or (not recorded), or "(from the file name)">
- Parties: <organisations, names only where bound, or "the caller" and "the provider">
- Recording: <length with its unit>, <excerpt or full>

## Issue as stated

<The customer's account, close to their words. Mark anything you inferred.>

## What was agreed

- <agreement, one line>

## Owed

| Who | What | When |
|---|---|---|
| <party> | <action> | <when, or (not stated)> |

## Not resolved

- <...>
```

## Short fragments

When the recording is an excerpt rather than a whole session, put the statement on the line
under the title, not in the first line of the document. Structural fields that a fragment
never had get `(not applicable)`: a meeting number, a roll call, an adjournment. What the
fragment does contain is the document.
