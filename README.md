# CU Sports Scout

Free European football scouting dashboard: https://pakuk22.github.io/cu-sports-scout/

## Features
- Mobile-friendly dark dashboard, match lists, search filters, Player Comparison, Agency Finder, watchlist and CSV export.
- Daily GitHub Actions refresh using CC0 OpenFootball team match results.
- Per-player CU Scout Score computed only from verifiable individual statistics imported to data/players.csv; no fabricated scores.
- All known data gaps are displayed in the app.

## Publish website
1. Open Settings > Pages in this repository.
2. Under Build and deployment, select Deploy from a branch.
3. Select main and /(root), then Save.
4. Visit https://pakuk22.github.io/cu-sports-scout/ when GitHub confirms deployment.

To run the first update: Actions > Update CU Sports Scout data > Run workflow. Daily scheduled refreshes happen near 05:17 UTC and can be delayed. If automatic commits are refused, check Settings > Actions > General > Workflow permissions and allow Read and write permissions for GITHUB_TOKEN.

## Data provenance
Results: OpenFootball football.json, CC0 1.0 (https://github.com/openfootball/football.json). The feeds selected in scripts/update.py currently cover 2026–27: Germany D1, England D1–D2, Spain D1, France D1, Italy D1, Netherlands D1 and Portugal D1. Feeds can be stale or absent. Check data/fixtures.json for status. Other leagues are not covered by these feeds.

Results of teams DO NOT provide individual player minutes, passes, progressive runs, goals or representative status. Thus the Talent Finder and Agency Finder start empty. Do not claim comprehensive 1st–4th division coverage.

## Import verifiable player data
Create UTF-8 data/players.csv with these headers, and only real licensed-to-publish statistics:

player,birthdate,club,country,league,season,division,position,minutes,source_url,agent_status,agent_source_url,goals_p90,assists_p90,shots_p90,key_passes_p90,progressive_carries_p90,progressive_passes_p90,passes_p90,recoveries_p90,tackles_p90,interceptions_p90,aerials_won_p90,saves_p90,claims_p90,long_passes_completed_p90

birthdate: YYYY-MM-DD. position: GK, DEF, MID, FWD. division: 1, 2, 3, 4. agent_status: unknown, confirmed_none or represented. confirmed_none requires a publicly verifiable agent_source_url. Do not assume no representative from a blank website field.

Scoring script: scripts/update.py.
- Eligible players: at least 450 minutes.
- Cohort: at least 20 players with the same country, league, season and position.
- At least five complete position-specific per-90 metrics for the full cohort.
- Calculate empirical midrank percentiles and average them equally; scores 1–100.
- Missing metrics are not imputed. No interleague difficulty normalization; the score is not a transfer value or talent forecast.

## Local execution
Run python scripts/update.py, then python -m http.server 8000, then visit http://localhost:8000.

The daily ChatGPT report task is independent from this website's GitHub Actions refresh. It does not populate the website.

## Lower-division scouting (11footy)
The daily workflow imports current-season U23 player league totals from Championship, Segunda División, Ligue 2, 2. Bundesliga and Serie B, when available from the [11footy dataset](https://github.com/fm-devlab/11footy-dataset), licensed CC BY-NC 4.0. This site is informational and non-commercial. Data are adapted into per-90 rates and role-specific provisional CU percentiles against all-age league cohorts of at least 20 players per metric. At least three varying metrics and 450 minutes are needed. Defenders remain unscored when defensive metrics are absent; goalkeeper scoring requires three supported metrics. Data freshness is shown by release tag. These provisional scores do not measure potential or directly compare leagues or the separate Premier League model. The default Talent Finder view excludes Premier League players.
