import pytest

import claim


def make_event(issue_labels, assignee=None, comment_body="/claim", user_login="test_user", number=123):
    issue = {
        "number": number,
        "title": "Bounty $100: fix bug",
        "labels": [{"name": name} for name in issue_labels],
        "assignee": {"login": assignee} if assignee else None,
    }
    return {
        "issue": issue,
        "comment": {"body": comment_body, "user": {"login": user_login}},
    }


class PostMock:
    def __init__(self):
        self.calls = []

    def __call__(self, url, headers=None, payload=None, params=None):
        self.calls.append({"url": url, "json": payload})
        return {}

    def urls(self):
        return [c["url"] for c in self.calls]


@pytest.fixture
def post_mock(monkeypatch):
    mocker = PostMock()
    monkeypatch.setattr(claim.gh, "post_json", mocker)
    monkeypatch.setattr(claim.gh, "get_json", lambda url, headers=None, params=None: [])
    return mocker


def test_successful_claim(monkeypatch, post_mock):
    monkeypatch.setattr(claim, "EVENT", make_event(["bounty"]))
    claim.main()

    urls = post_mock.urls()
    assert any(u.endswith("/issues/123/assignees") for u in urls)
    assert any(u.endswith("/issues/123/labels") for u in urls)
    assert any(u.endswith("/issues/123/comments") for u in urls)

    assign_call = next(c for c in post_mock.calls if c["url"].endswith("/assignees"))
    assert assign_call["json"] == {"assignees": ["test_user"]}
    label_call = next(c for c in post_mock.calls if c["url"].endswith("/labels"))
    assert label_call["json"] == {"labels": ["claimed"]}
    comment_call = next(c for c in post_mock.calls if c["url"].endswith("/comments"))
    assert "claimed this bounty" in comment_call["json"]["body"]
    assert "Broker fee" in comment_call["json"]["body"]


def test_already_claimed(monkeypatch, post_mock):
    monkeypatch.setattr(claim, "EVENT", make_event(["bounty", "claimed"], assignee="other_user"))
    monkeypatch.setattr(
        claim.gh,
        "get_json",
        lambda url, headers=None, params=None: [
            {"body": "✅ **@other_user** claimed this bounty.", "user": {"login": "bot"}}
        ],
    )
    claim.main()

    urls = post_mock.urls()
    assert not any(u.endswith("/assignees") for u in urls)
    assert not any(u.endswith("/labels") for u in urls)
    comment_call = next(c for c in post_mock.calls if c["url"].endswith("/comments"))
    assert "Already claimed by @other_user" in comment_call["json"]["body"]


def test_non_claim_comment_ignored(monkeypatch, post_mock):
    monkeypatch.setattr(claim, "EVENT", make_event(["bounty"], comment_body="looks good"))
    claim.main()
    assert post_mock.calls == []


def test_missing_bounty_label(monkeypatch, post_mock):
    monkeypatch.setattr(claim, "EVENT", make_event([]))
    claim.main()
    assert post_mock.calls == []
