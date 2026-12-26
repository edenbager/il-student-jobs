"""Send new roles from docs/jobs.json to a Telegram chat.

Usage:
    python3 notify.py --dry-run   # print the messages, send nothing, change nothing
    TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=... python3 notify.py

state/seen.json holds every url already sent. On the first run it is only filled in,
so the chat does not get the whole board at once.
"""
import argparse
import json
import os
import urllib.parse
import urllib.request

from export_site import role_id

HERE = os.path.dirname(os.path.abspath(__file__))
JOBS = os.path.join(HERE, "docs", "jobs.json")
SEEN = os.path.join(HERE, "state", "seen.json")
MAX_PER_RUN = 20  # a feed glitch must not flood the chat


def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_seen(path, urls):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(sorted(urls), f, indent=1)


def new_jobs(jobs, seen):
    seen = {role_id(url) for url in seen}
    return [j for j in jobs if role_id(j["url"]) not in seen]


def message(job):
    # Telegram refuses a message over 4,096 characters, and one refused message would hold up the ones behind it.
    return (f"New: {job['title'][:300]}\n{job['company']} | {job['city']} | {job['category']}\n"
            f"Apply: {job['url']}")


def send(token, chat_id, text):
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text, "disable_web_page_preview": "true"})
    try:
        request = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data.encode())
        with urllib.request.urlopen(request, timeout=20) as response:
            accepted = json.load(response).get("ok")
    except Exception as error:
        # The address holds the token and Python's own errors can show it, so only safe parts are printed.
        parts = (type(error).__name__, getattr(error, "code", ""), getattr(error, "reason", ""))
        raise RuntimeError("Telegram message not sent: " + " ".join(str(p) for p in parts if p)) from None
    if not accepted:
        raise RuntimeError("Telegram did not accept the message")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Send new roles to Telegram.")
    parser.add_argument("--dry-run", action="store_true", help="print messages, send nothing")
    parser.add_argument("--jobs", default=JOBS)
    parser.add_argument("--seen", default=SEEN)
    args = parser.parse_args(argv)

    jobs = load_json(args.jobs, {"jobs": []})["jobs"]
    first_run = not os.path.exists(args.seen)
    seen = load_json(args.seen, [])
    fresh = new_jobs(jobs, seen)

    if args.dry_run:
        print(f"{len(fresh)} new roles" + (" (first run: would only fill state/seen.json)" if first_run else ""))
        for job in fresh[:MAX_PER_RUN]:
            print("---\n" + message(job))
        return

    if not first_run:
        # strip: a secret pasted with a line break after it would break the web address.
        token, chat_id = (os.environ.get(name, "").strip() for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"))
        if not token or not chat_id:
            raise SystemExit("Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID, or use --dry-run")
        for job in fresh[:MAX_PER_RUN]:
            send(token, chat_id, message(job))
            seen.append(job["url"])
            save_seen(args.seen, seen)  # at once: if a later message fails, this one is not sent again
    # Roles past the cap count as seen too, so they are not sent late in a burst.
    save_seen(args.seen, set(seen) | {j["url"] for j in jobs})
    print(f"{min(len(fresh), MAX_PER_RUN) if not first_run else 0} sent, {len(fresh)} new")


if __name__ == "__main__":
    main()
