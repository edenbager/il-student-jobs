# il-student-jobs

Student, intern and junior tech roles in Israel on one page, read straight from 71 company job boards (Workday, Greenhouse, Lever, Ashby, Comeet, Amazon, Plarium) several times a day. A static site on GitHub Pages plus a GitHub Actions job: no server, $0 a month.

## How it works

```
GitHub Actions (scheduled)
  export_site.py --live  ──reads 71 boards──►  docs/jobs.json  ──►  docs/index.html (GitHub Pages)
  notify.py              ──new roles only──►  Telegram chat      state/seen.json remembers what was sent
```

- `export_site.py` reads the boards with the readers in `watch.py`, keeps tech roles in Israel whose title says student, intern, junior, graduate or entry level, or is a QA, NOC, support or automation role without a senior word (senior, experienced, lead, team leader, III, Tier 2/3; "Tier 1/Tier 2" stays). Hardware and chip roles for students count as tech roles. A senior person who runs a student program ("Team Lead - Internship Program") is left out. It tags each role with a category (Backend/SW, QA/Automation, Support/NOC, AI/Data, Other) and a city, and keeps the date a role was first seen. A dead board is listed in `boards_failed` and the scan goes on; when no board at all can be read, the run fails and the page keeps its last data. Its roles from the last good read stay on the page for up to 7 days, with their first date, so a role that closed meanwhile can stay a little too long. A role that a good read doesn't show, or that was away longer than that, gets a new date if it returns. A Comeet role that only changes its title keeps its date.
- `docs/index.html` is plain HTML, CSS and JavaScript: search, category and city filters, an Apply link per role. Feed text is written with `textContent` and only `http(s)` links are shown, so a job feed cannot inject code into the page.
- `notify.py` sends each new role once to a Telegram chat with only the Python standard library. Its first run only fills `state/seen.json`, and it sends at most 20 roles per run, so the chat is never flooded; roles past the 20 are only on the page. If Telegram fails halfway, the roles already sent are remembered and the rest go out next time; the page is still updated, and the run shows as failed.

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

## Limits

- The schedule asks for a scan every 6 hours, but GitHub starts scheduled jobs late or skips them: from 1 to 25 December 2026 the usual gap was about 9 hours.
- Not every board answers every time. In the same weeks the Workday boards of NVIDIA, KLA and Broadcom almost never answered from GitHub's servers, those of Motorola Solutions, HP and Applied Materials failed most of the time, and those of Intel and Marvell about half of the time. The page says how many boards were read.
- Roles are filtered by title only. A "QA Automation Engineer" with no level in the title may still ask for 2+ years; check the posting.
- City comes from the posting's location (for Workday also from its web address), then from its title. A role with no known city shows "Israel".
- `fixtures/sample_roles.json` holds made-up roles for tests only.
