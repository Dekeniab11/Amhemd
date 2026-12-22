# amazon-now-radar

Amazon Now (Alexandria, Cairo, Giza) and Carrefour quick-delivery deal radars.
The scanners are the owner's own scripts; this repository is only the runner
layer that executes them on GitHub Actions.

## Workflows

| Workflow | What it runs | Trigger |
| --- | --- | --- |
| `radar.yml` | Amazon Now, Alexandria session, three scan groups | `workflow_dispatch` |
| `now-cairo.yml` | Amazon Now, Cairo session (runs from `addr2/`) | `workflow_dispatch` |
| `now-giza.yml` | Amazon Now, Giza session (runs from `addr3/`) | `workflow_dispatch` |
| `carrefour.yml` | Carrefour, all eight zone groups then the round report | `workflow_dispatch` |

Nothing runs on GitHub's own scheduler: every run is dispatched from
cron-job.org, one job per workflow.

## How a round works

- Each Amazon Now area runs `radar/now_runner.py` in three parallel groups
  (`SCAN_GROUP` a, b, c). The runner drives the owner's bot unchanged, sends
  every offer the moment it is found, and writes its "already sent" state to
  `sent_now_<group>.json` (`addr2/`, `addr3/` for the other two areas).
- A summary job then reads the three state files of that run and sends one
  round message to the owner chats.
- The area guard stops a round before it sends anything if the cookie session
  is on another city: Alexandria must read as Alexandria, Giza must name Giza
  and must not name Cairo.
- Carrefour runs its eight zone groups one after another in a single job so all
  zones share one sent-state, then `carrefour_runner.py report` sends the round
  summary.

## Secrets

Set these as repository secrets; the workflows pass them to the scripts as
environment variables of the same name.

| Secret | Used by |
| --- | --- |
| `NOW_TELEGRAM_TOKEN` | Amazon Now bot token (all three areas, and the round summary) |
| `NOW_CHAT_ID` | owner chats for Amazon Now, comma separated |
| `AMAZON_COOKIES` | amazon.eg session saved on the Alexandria address |
| `AMAZON_COOKIES_CAIRO` | amazon.eg session saved on the Cairo address |
| `AMAZON_COOKIES_GIZA` | amazon.eg guest session on Giza |
| `CARREFOUR_TELEGRAM_TOKEN` | Carrefour bot token |
| `CARREFOUR_CHAT_ID` | Carrefour send targets (channel + chats) |
| `CARREFOUR_OWNER_CHAT_ID` | Carrefour owner-only summary |

No token, cookie or chat id is stored in a file here. The repository is public,
so nothing that identifies a chat or a bot may ever be committed.
