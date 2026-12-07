# Minutes skeleton

Replace every placeholder. Keep the numbering and the section order: a body that files
these by hand reads them against older ones, so a changed shape costs more than a changed
word.

For a body that is not a 管委會, keep the same three sections and swap the role list in item
五 for that body's own roles. For a meeting not held in Chinese, translate the headings,
the field labels, the unknown markers, and the method note; see "Non-Chinese meetings" in
SKILL.md.

```markdown
<組織名稱>會議記錄

會議基本資訊

- 一、 名稱： <組織全名>
- 二、 會議次數： 第 <N> 屆第 <N> 次<例行|臨時>會議
- 三、 會議時間： 民國 <YYY> 年 <M> 月 <D> 日（星期<X>）<上午|下午> <H> 時 <MM> 分
- 四、 會議地點： <venue or （未記載）>
- 五、 出席人員：
  - 主任委員：<name>
  - 副主任委員：<name>
  - 監察委員：<name>
  - 安全委員：<name>
- 六、 列席人員： <name, or （無）>
- 七、 請假人員：<role><name>
- 八、 主席： <name>（<role>）
- 九、 紀錄： <name, or （待填）>

討論事項

案由一： 討論<one-line subject>案。

說明： <What prompted it, and the two or three facts that change the decision. One
paragraph. No retelling of the argument.>

決議： <照案通過 | 經出席委員討論後……，並確認下列事項：>

- <decision, one line>
- <decision, one line>

案由二： 討論<one-line subject>案。

說明： <...>

決議： <...>

補充說明： <Optional. Only when a figure or fact came from outside the recording.>

散會及簽核

- 散會時間： <time, or （未記載）>
- 主席簽名： ________________________（依規定應於會後簽名）
```

## Adjustments the body may need

- **Head count.** When the number of people present matters to a decision, insert
  `- 出席人數： <n> 人` after 五、 出席人員. Use `約 12 人` when the user gave an estimate,
  and cite the source in 補充說明. Do not add the line when nobody counted.
- **No chair, no signature rule.** A working meeting may have neither. Drop item 八 and the
  signature line, and say so in the 名稱 or 會議次數 line rather than inventing a chair.
- **A short excerpt instead of a meeting.** When the audio is a fragment, some items are
  `（不適用）` rather than `（未記載）`: a fragment has no session number and no adjournment.
- **A body with no 屆/次, no chair, and no committee roles.** Use the plain skeleton below
  instead of forcing committee fields onto an internal team meeting.

## Plain skeleton, for a working meeting or a non-Chinese body

Translate the headings into the meeting's language when it is not Chinese. The structure is
the part that carries over: who and when, then each agenda item with its description and its
decisions, then how it closed.

```markdown
<Organisation> meeting minutes

Meeting information

- Date: <date, in the meeting's calendar convention>
- Time: <start, or (not recorded)>
- Location: <venue, (remote call), or (not recorded)>
- Attendees: <the names the room bound to people, or the roles the user gave; never a
  cluster count>
- Also present: <or (none)>
- Apologies: <or (none) / (not recorded)>
- Chair: <a name, or (name not recorded) when someone clearly ran the meeting, or omit the
  line when the meeting had no chair>
- Recorder: <or (not recorded)>

Agenda items

Item 1: <one-line subject>

Description: <What prompted it and the facts that change the decision.>

Decision:

- <decision, one line>
- <decision, one line>

Item 2: <one-line subject>

Description: <...>

Decision:

- <...>

Actions

| Action | Owner | When |
|---|---|---|
| <a follow-up the room assigned, not a decision> | <who> | <when, or (not stated)> |

Adjournment and sign-off

- Adjourned: <time, or (not recorded)>
```

Drop `Chair` and the sign-off block when the meeting had no chair and no signing rule. Use
`(not recorded)` for what the audio lost and `(not applicable)` for what this meeting never
had. The difference matters: the first invites a correction, the second closes the question.
`(name not recorded)` is the third case, and it is the common one: the chair exists, the
recording just never says who.

## Working meeting, standup or sync

Different animal from a committee meeting: no motions, no roll call, and the value is in
what moved, what is stuck, and who does what next. Five lines per topic beats a paragraph.

```markdown
<Team> working meeting notes

- Date: <date, or "(from the file name)" when the recording does not say it>
- Time: <start, or (not recorded)>
- Attendees: <who was there, from the user or the room; never a cluster count>
- Facilitator: <or (not recorded)>
- Recording: <length with its unit>

## <Topic 1>

- Done: <what shipped or finished>
- WIP: <in flight, and how far along>
- Next: <planned next, with an owner if the room named one>
- Blocker: <or (none stated)>

## <Topic 2>

- Done: <...>
- WIP: <...>
- Next: <...>
- Blocker: <...>

## Decisions

- <a decision the room made here, or one it carried in and re-confirmed ("decided yesterday,
  confirmed again today"); leave this section out when there were none>

## Actions

| Action | Owner | When |
|---|---|---|
| <what> | <who the room bound, or (unassigned)> | <when, or (not stated)> |
```

Two adjustments that come up often:

- **A standup that runs by person, not by topic.** Use the person as the heading and keep the
  four lines under it. Do not merge two people into one topic heading to look tidy. When the
  room never binds a name to a block, head it by its topic and say in `evidence.md` that the
  block had no bound speaker.
- **No decisions.** A sync often decides nothing. Delete the section rather than writing
  "no decisions", which reads like a failed meeting.

## Notes that keep the document honest

- A `決議` records what the room agreed. If the room deferred it, write
  `保留至<when>再議`; if the fragment contains no motion at all, write
  `本次未作成決議` and list what remains open.
- Split an agenda item when it carries more than one decision. Six clean 案由 read better
  than three dense ones.
- Put a cost comparison in a small table inside the 說明, with monthly and annual columns.
  Mark any annual figure you derived rather than one the room spoke.
- Leave one `（未記載）` for a field the recording lost. A guessed venue or recorder is the
  first thing a reader checks, and the first thing that gets the whole document doubted.
- Keep the closing `補充說明` to one line. Method detail belongs in `evidence.md`.
