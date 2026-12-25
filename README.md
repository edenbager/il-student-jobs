# il-student-jobs

Student, intern and junior tech roles in Israel on one page, read straight from 71 company job boards (Workday, Greenhouse, Lever, Ashby, Comeet, Amazon, Plarium) several times a day. A static site on GitHub Pages plus a GitHub Actions job: no server, $0 a month.

## How it works

```
GitHub Actions (scheduled)
  export_site.py --live  ──reads 71 boards──►  docs/jobs.json  ──►  docs/index.html (GitHub Pages)
  notify.py              ──new roles only──►  Telegram chat      state/seen.json remembers what was sent
```

- `export_site.py` reads the boards with the readers in `watch.py` (from Eden's job-watch tool), keeps tech roles in Israel whose title says student, intern, junior, graduate or entry level, or is a QA, NOC, support or automation role without a senior word (senior, lead, team leader, III, Tier 2/3). It tags each role with a category (Backend/SW, QA/Automation, Support/NOC, AI/Data, Other) and a city, and keeps the date a role was first seen. A dead board is listed in `boards_failed` and the scan goes on. Its roles from the last good read stay on the page for up to 7 days, with their first date.
- `docs/index.html` is plain HTML, CSS and JavaScript: search, category and city filters, an Apply link per role. Feed text is written with `textContent` and only `http(s)` links are shown, so a job feed cannot inject code into the page.
- `notify.py` sends each new role once to a Telegram chat with only the Python standard library. Its first run only fills `state/seen.json`, and it sends at most 20 roles per run, so the chat is never flooded.

## Run it

```bash
python3 -m unittest discover -p 'test_*.py' -v        # offline tests
python3 export_site.py --fixture fixtures/sample_roles.json --out /tmp/jobs.json   # offline sample
python3 export_site.py --live                          # real scan, about 1.5 minutes
python3 notify.py --dry-run                            # print the Telegram messages, send nothing
python3 -m http.server -d docs 8000                    # then open http://localhost:8000
```

Telegram alerts: create a bot with @BotFather, add the bot to a channel, then add two repository secrets, `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`. Without them the workflow skips the alert step.

The Pro banner: set `PAYMENT_URL` or `TELEGRAM_URL` at the top of the script in `docs/index.html`. Empty shows "Coming soon".

## Publishing as its own repo

`export_site.py` looks for `watch.py` next to itself first, then in `../job-watch/`. In a standalone repo, copy `job-watch/watch.py` to the repo root before the first push, or the workflow cannot import it. Then turn on Pages (Settings → Pages → branch `main`, folder `/docs`).

## Limits

- The schedule asks for a scan every 6 hours, but GitHub starts scheduled jobs late or skips them: from 1 to 25 December 2026 the usual gap was about 9 hours.
- Not every board answers every time. In the same weeks the Workday boards of NVIDIA, KLA and Broadcom almost never answered from GitHub's servers. The page says how many boards were read.
- Roles are filtered by title only. A "QA Automation Engineer" with no level in the title may still ask for 2+ years; check the posting.
- City comes from the posting's location, then from its title. Workday often says only "Israel", so some roles show "Israel".
- `fixtures/sample_roles.json` holds made-up roles for tests only.
