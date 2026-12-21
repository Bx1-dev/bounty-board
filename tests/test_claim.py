import pytest
from unittest.mock import patch, MagicMock
import claim

# Mock gh module functions
mock_gh = MagicMock()
claim.gh = mock_gh

# Mock notify module function
mock_notify = MagicMock()
claim.notify = mock_notify

# Sample issue data
sample_issue = {
    "number": 124,
    "title": "[BOUNTY $2000] tenstorrent/tt-metal#65437",
    "labels": [{"name": "bounty"}, {"name": "claimed"}],
    "assignee": {"login": "alice"},
    "html_url": "https://github.com/digitopia376-sketch/bounty-board/issues/124"
}

# Sample PR data
sample_pr = {
    "number": 10,
    "user": {"login": "bob"},
    "body": "/claim #124",
    "pull_request": {}
}

# Sample comment data
sample_comment = {
    "user": {"login": "charlie"},
    "body": "/claim #124"
}

# Sample issue comment
sample_issue_comment = {
    "body": "✅ **@alice** claimed this bounty."
}

def test_original_claimant():
    mock_gh.get_json.return_value = [sample_issue_comment]
    claimant = claim.original_claimant(124)
    assert claimant == "alice"

    mock_gh.get_json.return_value = []
    claimant = claim.original_claimant(124)
    assert claimant is None

def test_claim_issue_already_claimed_by_same_user():
    mock_gh.get_json.return_value = [sample_issue_comment]
    claim.claim_issue(sample_issue, "alice")
    mock_gh.post_json.assert_not_called()
    mock_notify.telegram.assert_not_called()

def test_claim_issue_already_claimed_by_different_user():
    mock_gh.get_json.return_value = [sample_issue_comment]
    claim.claim_issue(sample_issue, "bob")
    mock_gh.post_json.assert_called_with(
        f"{claim.API}/repos/{claim.BOARD_REPO}/issues/124/comments",
        claim.HEADERS,
        {"body": "Already claimed by @alice."}
    )
    mock_notify.telegram.assert_not_called()

def test_claim_issue_new_claim():
    mock_gh.get_json.return_value = []
    mock_gh.post_json.side_effect = [
        None,  # assign call
        None,  # label call
        None   # comment call
    ]
    
    with patch("claim.Path") as mock_path:
        mock_path.return_value.exists.return_value = True
        mock_path.return_value.read_text.return_value = '{"commission_rate": 0.10}'
        
        claim.claim_issue(sample_issue, "charlie")
        
        # Check assign call
        mock_gh.post_json.assert_any_call(
            f"{claim.API}/repos/{claim.BOARD_REPO}/issues/124/assignees",
            claim.HEADERS,
            {"assignees": ["charlie"]}
        )
        
        # Check label call
        mock_gh.post_json.assert_any_call(
            f"{claim.API}/repos/{claim.BOARD_REPO}/issues/124/labels",
            claim.HEADERS,
            {"labels": ["claimed"]}
        )
        
        # Check comment call
        expected_comment = (
            "✅ **@charlie** claimed this bounty.\n"
            "Broker fee: **$200** (10%).\n"
            "The bounty is yours once the PR is merged."
        )
        mock_gh.post_json.assert_any_call(
            f"{claim.API}/repos/{claim.BOARD_REPO}/issues/124/comments",
            claim.HEADERS,
            {"body": expected_comment}
        )
        
        # Check telegram notification
        mock_notify.telegram.assert_called_with(
            "Claim #124: @charlie took the $2000 bounty (fee $200)."
        )

def test_reconcile_assignees():
    mock_issues = [sample_issue]
    mock_gh.get_json.side_effect = [
        mock_issues,  # issues call
        sample_issue, # updated issue call
    ]
    
    claim.reconcile_assignees()
    
    # Check assign call
    mock_gh.post_json.assert_called_with(
        f"{claim.API}/repos/{claim.BOARD_REPO}/issues/124/assignees",
        claim.HEADERS,
        {"assignees": ["alice"]}
    )

def test_reconcile_pr_body_claim():
    mock_prs = [sample_pr]
    mock_gh.get_json.side_effect = [
        mock_prs,  # prs call
        sample_issue, # issue call
    ]
    
    claim.reconcile()
    
    # Check claim_issue was called
    mock_gh.post_json.assert_called_with(
        f"{claim.API}/repos/{claim.BOARD_REPO}/issues/124/assignees",
        claim.HEADERS,
        {"assignees": ["bob"]}
    )

def test_reconcile_pr_comment_claim():
    sample_pr_with_comment = {
        "number": 11,
        "user": {"login": "david"},
        "body": "",
        "pull_request": {}
    }
    mock_prs = [sample_pr_with_comment]
    mock_gh.get_json.side_effect = [
        mock_prs,  # prs call
        [sample_issue_comment],  # issue comments call
        sample_issue, # issue call
    ]
    
    claim.reconcile()
    
    # Check claim_issue was called
    mock_gh.post_json.assert_called_with(
        f"{claim.API}/repos/{claim.BOARD_REPO}/issues/124/assignees",
        claim.HEADERS,
        {"assignees": ["david"]}
    )

def test_main_comment_claim():
    event = {
        "comment": {
            "user": {"login": "eve"},
            "body": "/claim #124"
        },
        "issue": sample_issue
    }
    claim.EVENT = event
    mock_gh.get_json.return_value = sample_issue
    
    claim.main()
    
    # Check claim_issue was called
    mock_gh.post_json.assert_called_with(
        f"{claim.API}/repos/{claim.BOARD_REPO}/issues/124/assignees",
        claim.HEADERS,
        {"assignees": ["eve"]}
    )

def test_main_pr_claim():
    event = {
        "pull_request": sample_pr
    }
    claim.EVENT = event
    mock_gh.get_json.return_value = sample_issue
    
    claim.main()
    
    # Check claim_issue was called
    mock_gh.post_json.assert_called_with(
        f"{claim.API}/repos/{claim.BOARD_REPO}/issues/124/assignees",
        claim.HEADERS,
        {"assignees": ["bob"]}
    )
