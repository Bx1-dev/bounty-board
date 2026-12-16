import os
import json
import time
from datetime import datetime, timezone
from github import Github, Auth
from github.Issue import Issue
import requests

class BountyBroker:
    def __init__(self):
        self.config = self._load_json('config.json')
        self.seen = self._load_json('state/seen.json')
        self.repos_cache = self._load_json('state/repos.json')
        
        # Auth
        auth = Auth.Token(os.getenv("GITHUB_TOKEN"))
        self.gh = Github(auth=auth)
        self.target_repo = self.gh.get_repo("digitopia376-sketch/bounty-board")
        self.discord_webhook = os.getenv("DISCORD_WEBHOOK_URL")

    def _load_json(self, path):
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {}

    def _save_json(self, path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=4)

    def calculate_score(self, amount, competition, created_at):
        # Score = montant / (1 + concurrence) × fraîcheur
        now = datetime.now(timezone.utc)
        hours_old = (now - created_at).total_seconds() / 3600
        freshness = 1 / (1 + (hours_old / 24))  # Decay per day
        return (amount / (1 + competition)) * freshness

    def extract_amount(self, body):
        # Simple heuristic to find $ amounts in issue body
        import re
        matches = re.findall(r'\$(\d+(?:\.\d+)?)', body)
        if matches:
            return float(matches[0])
        return 0.0

    def scan_bounties(self):
        print("Starting scan...")
        query = 'label:bounty, "💎 Bounty", bounty-available is:open is:issue'
        issues = self.gh.search_issues(query=query, sort='created', order='desc')
        
        for issue in issues[:50]:  # Process top 50 recent
            if str(issue.id) in self.seen:
                continue

            amount = self.extract_amount(issue.body or "")
            if amount < self.config.get("min_amount", 50):
                continue

            # Check language niche
            labels = [l.name.lower() for l in issue.labels]
            lang_match = any(lang.lower() in (issue.body or "").lower() or lang.lower() in labels 
                            for lang in self.config.get("languages", ["python"]))
            
            if not lang_match:
                continue

            score = self.calculate_score(amount, issue.comments, issue.created_at)
            self.publish_bounty(issue, amount, score)
            self.seen[str(issue.id)] = {
                "board_no": None,
                "source_url": issue.html_url,
                "score": score,
                "timestamp": datetime.now().isoformat()
            }

        self._save_json('state/seen.json', self.seen)

    def publish_bounty(self, source_issue, amount, score):
        title = f"[BOUNTY ${amount}] {source_issue.repository.full_name}#{source_issue.number}"
        body = (
            f"**Prime :** ${amount}\n"
            f"**Langage :** Python\n"
            f"**Score :** {score:.2f}\n"
            f"**Lien :** {source_issue.html_url}\n\n"
            "---\n"
            "Réclamer : commente `/claim` sur cette issue.\n"
            "Commission courtier : 10 %."
        )
        
        new_issue = self.target_repo.create_issue(
            title=title,
            body=body,
            labels=["bounty", "lang:python", "open"]
        )
        
        # Update seen with the board issue number
        self.seen[str(source_issue.id)]["board_no"] = new_issue.number
        
        # Discord Notification
        if self.discord_webhook:
            payload = {"content": f"🚀 **New Bounty Found!**\n{title}\nScore: {score:.2f}\n{new_issue.html_url}"}
            requests.post(self.discord_webhook, json=payload)

    def sync_claimed(self):
        print("Syncing claimed issues...")
        issues = self.target_repo.get_issues(labels=["claimed"], state="open")
        for issue in issues:
            # Logic to check if source issue is closed
            # This would require parsing the source URL from the body
            pass

    def run(self):
        self.scan_bounties()
        self.sync_claimed()
        print("Heartbeat complete.")

if __name__ == "__main__":
    broker = BountyBroker()
    broker.run()
