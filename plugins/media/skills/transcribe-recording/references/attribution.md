# Attribution: from a voice to a person

Speaker labels from acoustic diarization are recording-local anonymous clusters. The
model has no idea who the person is, and it never will. Turning `speaker_2` into a name
is an evidence problem, not a labeling problem.

## What a label is worth

| Evidence | Example | May you name the speaker? |
|---|---|---|
| Acoustic cluster in this recording | `speaker_2` | No. It identifies a voice within this file only. |
| A name said aloud inside the meeting | someone says 「小王去年不同意」 | No. A mentioned person is usually absent. |
| The user says "this is the chair" | after the run | Only for the role or name they named, and note their provenance in `evidence.md`. |
| The user supplies the attendee list | a roster for this meeting | Only after a voice is bound to a role by the user, never by your inference. |
| Cross-recording voice identity | "same voice as last week" | No. Clusters do not transfer between recordings. |
| Content inference | "the one doing arithmetic is the treasurer" | No. Content tells you the topic, not the person. |

The one case that is genuinely safe: the user maps voices to roles. Then write the mapping
in `evidence.md` so a later reader knows the names came from the user, not from the audio.
When the user supplies roles but no mapping, ask once, in one line. Do not offer a guess for
them to approve: a mapping they merely failed to reject is not evidence either.

## Boundary padding can hide a clean conversation

The helper marks a segment `overlap` when it finds any overlap at all, and turns that
merely touch at their edges pad by 0.03 to 0.3 s. A two-speaker meeting can therefore come
back with `matched_share: 0.0` while `turns` alternates perfectly, one turn per segment.

Before concluding that a meeting was unusable, compare `turns` against the segment
boundaries in `speakers.json`. If the alternation is clean, say so in `evidence.md`: the
room took turns, the labels are still unusable, and nothing gets a name. Reporting
"everyone talked over everyone" when they did not is its own false claim.

## What to write when attribution fails

Cross-talk meetings are the normal case, not the exception. A lively 64-minute committee
discussion in one real run produced 6 voices, 1433 turns, and a single-voice label on only
28% of 1747 transcript segments; turn durations summed to 4916 s against 3872 s of audio.

When `stats.json` shows a low `matched_share`, or an `overlap_ratio` above 1.0 (turn
durations exceeding the audio length, which means simultaneous speech), write the minutes
by agenda item. Each 案由 needs no attribution; the committee already knows what was
discussed.

1. Write the minutes by agenda item. Each 案由 needs no attribution; the committee already
   knows what was discussed.
2. Record who raised an item only when the evidence is a name in the room, an explicitly
   assigned role, or the user's own statement.
3. In `evidence.md`, state the yield and the reason in plain numbers. "Single voice on 489
   of 1747 segments; the rest carried more than one voice" tells a reader exactly how far
   to trust the attribution.
4. Never write "X 表示" from a cluster, and never split a sentence at a speaker boundary
   without word-level timings. A sentence carrying two voices is one sentence.

## Roles the meeting itself names

Meetings refer to absent officers constantly (「財委不在」, 「主委說」). Those are facts
about the meeting, and the minutes should carry them as facts about the meeting, not as
speaker labels. The distinction that matters: 主委 said something is a claim about a
person; the room discussed the treasurer's absence is a claim about the discussion.

## When the user corrects a name afterwards

Treat every correction as new evidence with a source. Update both the minutes and
`evidence.md`, and record the correction's provenance. If a correction changes a figure,
re-derive every number that depended on it before you say the document is updated.
