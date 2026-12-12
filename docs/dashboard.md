# Dashboard setup

`.github/workflows/dashboard.yml` runs every 6 hours (and on demand) and regenerates the SVGs in `assets/`.

Repository secrets (Settings > Secrets and variables > Actions):

| Secret | Value |
| --- | --- |
| `GH_STATS_TOKEN` | Classic PAT with `repo` and `read:user` (private commits, and rotating the Strava secret) |
| `STRAVA_CLIENT_ID` | Strava API application id |
| `STRAVA_CLIENT_SECRET` | Strava API application secret |
| `STRAVA_REFRESH_TOKEN` | Refresh token authorised with `activity:read_all` (renewed automatically by the workflow) |

Also enable "Private contributions" in the GitHub profile settings so private activity appears in the calendar.

If any API fails the run fails and the last valid charts stay untouched. Only daily aggregates are stored (`data/dashboard.json`).
Until the first successful run the SVGs show "AWAITING FIRST SYNC" (no data is simulated).
