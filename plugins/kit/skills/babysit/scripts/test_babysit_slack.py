"""Tests for the pure parts of babysit_slack.py. Run: python3 -m unittest test_babysit_slack.py"""

import unittest

import babysit_slack as bs

ME = "Robin"

SEARCH_XML = """<results query="to:@hoss after:2026-11-06" total="3" page="1" pages="1" shown="3">
  <match channel="dm:Alex Doe" author="Alex Doe" time="2026-11-09 13:14" ts="1794201296.524199" permalink="https://x.slack.com/archives/D1/p1794201296524199">PR 2249 &lt;&lt;&lt; L3 need human approval</match>
  <match channel="team-example" author="Sam Roe" time="2026-11-10 14:37" ts="1794292628.345969" permalink="https://x.slack.com/archives/C1/p1794292628345969?thread_ts=1793933306.001719&amp;cid=C1">@Robin please update</match>
  <match channel="team-example" author="Jordan Lee" time="2026-11-10 09:00" ts="1794272400.000100" permalink="https://x.slack.com/archives/C1/p1794272400000100">top level post</match>
</results>"""

THREAD_XML = """<message author="Pat Wu" id="U2" time="2026-11-09 18:39" ts="1794220740.000200" target="true">
  <text>I suggest we make it general</text>
  <reactions><reaction emoji="thankyou" count="1" by="Robin"/></reactions>
  <thread>
    <reply author="Robin" time="2026-11-09 11:42" ts="1794195735.185279">
      <text>@Pat Wu need your help on a product rule</text>
    </reply>
    <reply author="Pat Wu" time="2026-11-09 18:39" ts="1794220740.000200" target="true">
      <text>I suggest we make it general</text>
      <reactions><reaction emoji="thankyou" count="1" by="Robin"/></reactions>
    </reply>
    <reply author="Minutes Bot" time="2026-11-09 19:00" ts="1794222000.000300" bot="true">
      <text>@Robin draft posted</text>
      <reactions><reaction emoji="eyes" count="2" by="Ray, Alex Kim"/></reactions>
    </reply>
  </thread>
</message>"""


def message(channel, author, ts, permalink, text="text"):
    return bs.Message(channel=channel, author=author, time="t", ts=ts, ts_raw=f"{ts:.6f}", permalink=permalink, text=text)


class ParseSearchTest(unittest.TestCase):
    def test_reads_page_counts_and_unescapes_fields(self):
        page = bs.parse_search(SEARCH_XML)
        self.assertEqual((page.total, page.pages), (3, 1))
        self.assertEqual(page.messages[0].text, "PR 2249 <<< L3 need human approval")
        self.assertIn("&cid=C1", page.messages[1].permalink)
        self.assertEqual(page.messages[1].ts_raw, "1794292628.345969")


class ConversationKeyTest(unittest.TestCase):
    def test_thread_reply_groups_by_thread_root(self):
        page = bs.parse_search(SEARCH_XML)
        self.assertEqual(bs.conversation_key(page.messages[1]), ("team-example", "1793933306.001719"))

    def test_unthreaded_direct_messages_share_one_conversation(self):
        page = bs.parse_search(SEARCH_XML)
        self.assertEqual(bs.conversation_key(page.messages[0]), ("dm:Alex Doe", "-"))

    def test_top_level_channel_message_is_its_own_thread_root(self):
        page = bs.parse_search(SEARCH_XML)
        self.assertEqual(bs.conversation_key(page.messages[2]), ("team-example", "1794272400.000100"))

    def test_reply_to_my_top_level_post_joins_my_conversation(self):
        mine = message("eng-news", ME, 100.0, "https://x/archives/C9/p100000000")
        reply = message("eng-news", "Ray", 200.0, "https://x/archives/C9/p200000000?thread_ts=100.000000")
        self.assertEqual(bs.conversation_key(mine), bs.conversation_key(reply))


class GroupDirectTest(unittest.TestCase):
    def test_renamed_group_direct_message_joins_one_conversation(self):
        first = message("Accounting in Q4", "Pat Wu", 1.0, "https://x/archives/C8/p1")
        second = message("Accounting in Q4", "Keven", 2.0, "https://x/archives/C8/p2")
        channel_post = message("team-example", "Sam Roe", 3.0, "https://x/archives/C1/p3")
        bs.mark_group_directs([first, second, channel_post], {"Accounting in Q4", "dm:Jo"})
        self.assertEqual(bs.conversation_key(first), bs.conversation_key(second))
        self.assertEqual(bs.conversation_key(first), ("mpdm:Accounting in Q4", "-"))
        self.assertEqual(channel_post.channel, "team-example")


class ParseThreadTest(unittest.TestCase):
    def test_reads_replies_with_their_own_reactions_and_bot_flag(self):
        replies = bs.parse_thread(THREAD_XML)
        self.assertEqual([reply.author for reply in replies], ["Robin", "Pat Wu", "Minutes Bot"])
        self.assertEqual(replies[1].reacted_by, {"Robin"})
        self.assertEqual(replies[2].reacted_by, {"Ray", "Alex Kim"})
        self.assertTrue(replies[2].bot)
        self.assertEqual(replies[0].reacted_by, set())

    def test_linked_root_is_kept_when_the_thread_element_leaves_it_out(self):
        xml = (
            '<message author="Robin" id="U1" time="t" ts="1.000000" replies="1" target="true"><text>my ask</text>'
            '<thread><reply author="Pat Wu" time="t" ts="2.000000"><text>answer</text></reply></thread></message>'
        )
        replies = bs.parse_thread(xml)
        self.assertEqual([reply.author for reply in replies], ["Robin", "Pat Wu"])
        self.assertEqual(bs.settle(replies, ME).my_last.text, "my ask")

    def test_single_message_without_thread_keeps_its_reactions(self):
        xml = '<message author="Alex Doe" id="U3" time="t" ts="5.000000" target="true"><text>hi</text><reactions><reaction emoji="ok" count="1" by="Robin"/></reactions></message>'
        replies = bs.parse_thread(xml)
        self.assertEqual(len(replies), 1)
        self.assertEqual(replies[0].reacted_by, {"Robin"})


class SettleTest(unittest.TestCase):
    def test_reaction_from_me_closes_a_reply_that_has_no_mention(self):
        replies = bs.parse_thread(THREAD_XML)[:2]
        settled = bs.settle(replies, ME)
        self.assertEqual(settled.status, "answered_by_reaction")
        self.assertEqual(settled.open_messages, [])

    def test_later_message_without_my_reaction_stays_open(self):
        settled = bs.settle(bs.parse_thread(THREAD_XML), ME)
        self.assertEqual(settled.status, "candidate")
        self.assertEqual([reply.author for reply in settled.open_messages], ["Minutes Bot"])

    def test_my_message_last_means_i_spoke_last(self):
        replies = [bs.Reply("Sam Roe", "t", 1.0, "ask", False, set()), bs.Reply(ME, "t", 2.0, "done", False, set())]
        self.assertEqual(bs.settle(replies, ME).status, "i_spoke_last")

    def test_thread_i_never_posted_in_is_a_candidate(self):
        replies = [bs.Reply("Sam Roe", "t", 1.0, "@Robin ask", False, set())]
        settled = bs.settle(replies, ME)
        self.assertEqual(settled.status, "candidate")
        self.assertEqual(len(settled.open_messages), 1)

    def test_messages_that_name_me_are_listed_from_the_whole_thread(self):
        replies = [
            bs.Reply("Sam Roe", "t", 1.0, "@Robin rename O1 to O2", False, set()),
            bs.Reply("Sam Roe", "t", 2.0, "@Lee fix severity", False, set()),
            bs.Reply("Sam Roe", "t", 3.0, "@Kim @Lee @Robin reminder", False, set()),
        ]
        named = bs.settle(replies, ME).names_me
        self.assertEqual([reply.ts for reply in named], [1.0, 3.0])


class FeedThreadTest(unittest.TestCase):
    def test_agent_started_thread_where_only_a_bot_names_me_is_a_feed(self):
        replies = [bs.Reply("Example Person", "t", 1.0, "job report", False, set()), bs.Reply("AutoRecovery", "t", 2.0, "@Robin job failed", True, set())]
        self.assertTrue(bs.is_feed_thread("feed-ci-automation", replies, ME))

    def test_thread_i_wrote_in_is_a_conversation(self):
        replies = [bs.Reply("AutoRecovery", "t", 1.0, "@Robin job failed", True, set()), bs.Reply(ME, "t", 2.0, "proceed", False, set())]
        self.assertFalse(bs.is_feed_thread("feed-ci-automation", replies, ME))

    def test_thread_where_a_person_names_me_is_a_conversation(self):
        replies = [bs.Reply("Sam Roe", "t", 1.0, "@Robin ask", False, set()), bs.Reply("Minutes Bot", "t", 2.0, "noted", True, set())]
        self.assertFalse(bs.is_feed_thread("team-example", replies, ME))

    def test_direct_message_is_never_a_feed(self):
        replies = [bs.Reply("Example Person", "t", 1.0, "please upload the essays", False, set())]
        self.assertFalse(bs.is_feed_thread("dm:Example Person", replies, ME))


class PlanTest(unittest.TestCase):
    def setUp(self):
        self.incoming = [
            message("dm:Uptime Alert", "Uptime Alert", 10.0, "https://x/archives/D2/p10"),
            message("dm:Uptime Alert", "Uptime Alert", 20.0, "https://x/archives/D2/p20"),
            message("program-channel", "Example Person", 30.0, "https://x/archives/C5/p30?thread_ts=5.000000"),
            message("team-example", "Sam Roe", 40.0, "https://x/archives/C1/p40?thread_ts=35.000000"),
            message("dm:Jo", "Jo", 50.0, "https://x/archives/D3/p50"),
        ]
        self.mine = [
            message("dm:Jo", ME, 60.0, "https://x/archives/D3/p60"),
            message("team-value", ME, 70.0, "https://x/archives/C7/p70"),
            message("program-channel", ME, 80.0, "https://x/archives/C5/p80?thread_ts=5.000000"),
        ]
        self.plan = bs.plan_reads(self.incoming, self.mine, count_only={"program-channel"}, recent_cutoff=0.0)

    def test_count_only_channel_is_counted_and_never_read(self):
        self.assertEqual(self.plan.count_only, {"program-channel": {"Example Person": 1}})
        self.assertNotIn(("program-channel", "5.000000"), self.plan.reads)

    def test_direct_message_i_answered_later_is_not_read(self):
        self.assertNotIn(("dm:Jo", "-"), self.plan.reads)

    def test_unanswered_conversations_are_read_once_through_the_latest_message(self):
        self.assertEqual(self.plan.reads[("dm:Uptime Alert", "-")], "https://x/archives/D2/p20")
        self.assertIn(("team-example", "35.000000"), self.plan.reads)

    def test_channel_thread_i_posted_in_is_read_without_any_incoming_message(self):
        self.assertEqual(self.plan.reads[("team-value", "70.000000")], "https://x/archives/C7/p70")

    def test_old_thread_i_posted_in_is_skipped_but_old_candidate_is_kept(self):
        plan = bs.plan_reads(self.incoming, self.mine, count_only=set(), recent_cutoff=75.0)
        self.assertNotIn(("team-value", "70.000000"), plan.reads)
        self.assertIn(("team-example", "35.000000"), plan.reads)

    def test_sender_counts_leave_out_the_count_only_channel(self):
        self.assertEqual(self.plan.senders, {"Uptime Alert": 2, "Sam Roe": 1, "Jo": 1})


class BlockTextTest(unittest.TestCase):
    def test_app_message_text_includes_its_block_text_and_file_names(self):
        xml = (
            '<message author="Jira" id="U5" time="t" ts="7.000000"><text>created PROJ-1</text>'
            '<blocks><option action_id="" label="Watch"/><header text="New issue"/>'
            '<context text="Assignee: *Robin Ito*"/></blocks>'
            '<files><file name="debug_logs.txt" type="text" size="1" url="https://x/f"/></files></message>'
        )
        text = bs.parse_thread(xml)[0].text
        self.assertEqual(text, "created PROJ-1\nNew issue\nAssignee: *Robin Ito*\n[file] debug_logs.txt")

    def test_message_without_blocks_keeps_its_text_as_it_is(self):
        self.assertEqual(bs.parse_thread(THREAD_XML)[0].text, "@Pat Wu need your help on a product rule")

    def test_only_recent_blank_messages_outside_count_only_channels_are_filled(self):
        blank_recent = message("dm:Jira", "Jira", 50.0, "https://x/archives/D4/p50", text="")
        blank_old = message("dm:Jira", "Jira", 5.0, "https://x/archives/D4/p5", text="")
        blank_owned = message("program-channel", "Example Person", 60.0, "https://x/archives/C5/p60", text="")
        with_text = message("dm:Jo", "Jo", 70.0, "https://x/archives/D3/p70")
        chosen = bs.blank_messages([blank_recent, blank_old, blank_owned, with_text], {"program-channel"}, recent_cutoff=10.0)
        self.assertEqual(chosen, [blank_recent])


class WindowTest(unittest.TestCase):
    def test_three_calendar_days_start_at_midnight_two_days_back(self):
        now = bs.dt.datetime(2026, 12, 7, 15, 30).astimezone()
        start = bs.first_day(3, now)
        self.assertEqual((start.date().isoformat(), start.hour, start.minute), ("2026-12-05", 0, 0))

    def test_one_calendar_day_is_today(self):
        now = bs.dt.datetime(2026, 12, 7, 0, 5).astimezone()
        self.assertEqual(bs.first_day(1, now).date().isoformat(), "2026-12-07")


if __name__ == "__main__":
    unittest.main()
