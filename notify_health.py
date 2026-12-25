import json
import os
import subprocess
import sys
from pathlib import Path


def _gh(*args):
    res = subprocess.run(["gh", *args], capture_output=True, text=True)
    return res.returncode, res.stdout.strip(), res.stderr.strip()


def main():
    report_path = Path(sys.argv[1] if len(sys.argv) > 1 else "health_report.json")
    md_path = Path(sys.argv[2] if len(sys.argv) > 2 else "health_report.md")

    report = json.loads(report_path.read_text(encoding="utf-8"))
    md_body = md_path.read_text(encoding="utf-8")
    mode = report["mode"]
    failed_count = int(report.get("failed_channels_count") or 0)
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    server_url = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    run_url = f"{server_url}/{repo}/actions/runs/{run_id}" if (repo and run_id) else ""

    title_prefix = f"[EPG Alert] ({mode})"
    issue_title = f"{title_prefix} {failed_count} kanal(er) fejlede"

    # Ensure label exists (ignore error if already exists)
    _gh("label", "create", "epg-alert", "--color", "D93F0B", "--description", "Automatisk EPG kanal-fejl", "--force")

    rc, out, err = _gh("issue", "list", "--state", "open", "--label", "epg-alert", "--json", "number,title")
    open_issue_num = None
    if rc == 0 and out:
        for item in json.loads(out):
            if str(item.get("title", "")).startswith(title_prefix):
                open_issue_num = str(item["number"])
                break

    if failed_count > 0:
        full_body = md_body
        if run_url:
            full_body += f"\n\n🔗 [Se workflow-log på GitHub Actions]({run_url})\n"

        owner = repo.split("/")[0] if "/" in repo else ""
        if open_issue_num:
            _gh("issue", "edit", open_issue_num, "--title", issue_title, "--body", full_body)
            _gh("issue", "comment", open_issue_num, "--body", full_body)
            print(f"Updated open alert issue #{open_issue_num}")
        else:
            cmd = ["issue", "create", "--title", issue_title, "--label", "epg-alert", "--body", full_body]
            if owner:
                cmd.extend(["--assignee", owner])
            rc2, out2, err2 = _gh(*cmd)
            print(f"Created alert issue: {out2 or err2}")

        print(f"Exiting with code 1 so GitHub sends email alert ({failed_count} failed channel(s)).")
        sys.exit(1)
    else:
        if open_issue_num:
            msg = f"✅ Alle {report['ok_channels']} kanaler i `{mode}` virker igen ({report['generated_utc']}). Lukker fejl-issue automatisk."
            _gh("issue", "comment", open_issue_num, "--body", msg)
            _gh("issue", "close", open_issue_num)
            print(f"Closed resolved alert issue #{open_issue_num}")
        print(f"All {report['ok_channels']} channels OK.")


if __name__ == "__main__":
    main()
