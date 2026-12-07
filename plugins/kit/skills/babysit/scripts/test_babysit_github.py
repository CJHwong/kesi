import datetime as dt
import unittest

import babysit_github as bg

ME = "robin"
NOW = dt.datetime(2026, 11, 20, 12, 0, tzinfo=dt.UTC)
FIRST_PASS = {"account": ME, "name": "firstbot", "verdict_heading": "Suggested verdict:",
              "level_label_prefix": "team:L", "no_level_labels": ["team:N/A"], "approve_ends_at_levels": [1, 2]}


def review(login, state, when, body="", kind="User"):
    return {"author": {"__typename": kind, "login": login}, "state": state, "submittedAt": when, "body": body}


def pr(number=1, author="sam", draft=False, decision=None, labels=(), requested=(), reviews=(), threads=(),
       committed="2026-11-19T00:00:00Z", ci="SUCCESS", author_kind="User"):
    return {
        "number": number, "title": f"PR {number}", "url": f"https://github.com/org/repo/pull/{number}",
        "isDraft": draft, "createdAt": "2026-11-18T00:00:00Z", "reviewDecision": decision,
        "author": {"__typename": author_kind, "login": author}, "repository": {"nameWithOwner": "org/repo"},
        "labels": {"nodes": [{"name": name} for name in labels]},
        "reviewRequests": {"nodes": [{"requestedReviewer": reviewer} for reviewer in requested]},
        "reviews": {"nodes": list(reviews)},
        "reviewThreads": {"nodes": [{"isResolved": False, "comments": {"nodes": [{"author": {"__typename": kind, "login": login}}]}}
                                    for login, kind in threads]},
        "commits": {"nodes": [{"commit": {"committedDate": committed, "statusCheckRollup": {"state": ci} if ci else None}}]},
    }


def person(login):
    return {"__typename": "User", "login": login}


def mine(node, bots=()):
    return bg.place_mine(bg.facts(node, ME, set(bots)))


def other(node, direct=False, first_pass=None):
    facts = bg.facts(node, ME, set(), first_pass["account"] if first_pass else ME)
    if first_pass:
        return bg.place_other_first_pass(facts, direct, first_pass, NOW)
    return bg.place_other(facts, direct, NOW)


class MineTest(unittest.TestCase):
    def test_draft_is_parked(self):
        self.assertEqual(mine(pr(author=ME, draft=True, ci="FAILURE")).holder, "parked")

    def test_unresolved_thread_wins_over_red_ci(self):
        placed = mine(pr(author=ME, ci="FAILURE", threads=[("sam", "User")]))
        self.assertEqual((placed.holder, placed.row), ("me", "changes requested or unresolved threads"))

    def test_red_ci_wins_over_comment_only_review(self):
        placed = mine(pr(author=ME, ci="FAILURE", reviews=[review("sam", "COMMENTED", "2026-11-19T01:00:00Z")]))
        self.assertEqual((placed.holder, placed.row), ("me", "CI red"))

    def test_approval_comes_from_review_decision(self):
        placed = mine(pr(author=ME, decision="APPROVED", ci="PENDING", labels=["agent-hold"]))
        self.assertEqual((placed.holder, placed.row), ("me", "approved"))
        self.assertIn("CI pending", placed.reason)
        self.assertIn("agent-hold", placed.reason)

    def test_bot_review_does_not_count_as_a_review(self):
        node = pr(author=ME, reviews=[review("copilot", "COMMENTED", "2026-11-19T01:00:00Z", kind="Bot")], requested=[person("sam")])
        self.assertEqual(mine(node).row, "no review, reviewer requested")

    def test_configured_bot_account_does_not_count_as_a_review(self):
        node = pr(author=ME, reviews=[review("agentbot", "COMMENTED", "2026-11-19T01:00:00Z")])
        self.assertEqual(mine(node, bots=["agentbot"]).row, "no review, nobody requested")

    def test_person_comment_goes_to_my_reviewers(self):
        node = pr(author=ME, reviews=[review("sam", "COMMENTED", "2026-11-19T01:00:00Z")])
        self.assertEqual((mine(node).holder, mine(node).row), ("my reviewers", "comments only"))

    def test_no_review_and_nobody_requested_is_mine(self):
        self.assertEqual(mine(pr(author=ME)).holder, "me")


class OtherGenericTest(unittest.TestCase):
    def test_direct_request_is_mine(self):
        self.assertEqual(other(pr(), direct=True).row, "review requested")

    def test_commit_after_my_review_needs_a_second_look_and_goes_stale(self):
        node = pr(committed="2026-11-18T06:00:00Z", reviews=[review(ME, "CHANGES_REQUESTED", "2026-11-18T00:00:00Z")])
        placed = other(node)
        self.assertEqual((placed.holder, placed.row), ("me", "commit after my review"))
        self.assertTrue(placed.stale)

    def test_changes_requested_goes_to_author(self):
        node = pr(committed="2026-11-17T00:00:00Z", reviews=[review(ME, "CHANGES_REQUESTED", "2026-11-18T00:00:00Z")])
        self.assertEqual(other(node).holder, "author")

    def test_my_approval_ends_it_when_the_decision_is_approved(self):
        node = pr(decision="APPROVED", committed="2026-11-17T00:00:00Z", reviews=[review(ME, "APPROVED", "2026-11-18T00:00:00Z")])
        self.assertEqual(other(node).holder, "nobody")


class FirstPassTest(unittest.TestCase):
    def place(self, labels=(), body="", state="COMMENTED", committed="2026-11-17T00:00:00Z", direct=False, extra=()):
        reviews = [review(ME, state, "2026-11-18T00:00:00Z", body), *extra]
        return other(pr(labels=labels, reviews=reviews, committed=committed), direct=direct, first_pass=FIRST_PASS)

    def test_commit_after_first_pass_goes_back_to_the_first_pass(self):
        placed = self.place(committed="2026-11-19T00:00:00Z")
        self.assertEqual((placed.holder, placed.row), ("firstbot", "commit after first pass"))

    def test_verdict_comes_from_the_heading_of_a_commented_review(self):
        self.assertEqual(self.place(body="Suggested verdict: REQUEST_CHANGES\nfix it").holder, "author")

    def test_approve_at_low_level_ends_it(self):
        placed = self.place(labels=["team:L2"], body="Suggested verdict: APPROVE")
        self.assertEqual((placed.holder, placed.level), ("nobody", 2))

    def test_approve_at_high_level_needs_my_human_pass(self):
        self.assertEqual(self.place(labels=["team:L3"], body="Suggested verdict: APPROVE").row, "human pass")

    def test_no_level_label_counts_as_high(self):
        self.assertEqual(self.place(labels=["team:N/A"], state="APPROVED").row, "human pass")

    def test_human_approval_ends_the_human_pass(self):
        placed = self.place(labels=["team:L3"], state="APPROVED", extra=[review("sam", "APPROVED", "2026-11-19T00:00:00Z")])
        self.assertEqual(placed.holder, "nobody")

    def test_no_first_pass_is_reported_only_on_a_direct_request(self):
        node = pr()
        self.assertIsNone(other(node, first_pass=FIRST_PASS))
        self.assertEqual(other(node, direct=True, first_pass=FIRST_PASS).row, "no first pass")


class DeltaTest(unittest.TestCase):
    def test_marks_new_and_changed_and_lists_closed(self):
        items = [bg.Item("org/repo#1", "me", "r", "x"), bg.Item("org/repo#2", "author", "r", "x")]
        last = {"org/repo#2": "me", "org/repo#3": "me"}
        closed = bg.mark_delta(items, last)
        self.assertEqual([item.delta for item in items], ["new", "changed"])
        self.assertEqual(closed, ["org/repo#3"])


if __name__ == "__main__":
    unittest.main()
