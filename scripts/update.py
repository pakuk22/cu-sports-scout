#!/usr/bin/env python3
"""CU Sports Scout: public-domain match feeds + conservative verified player scoring."""
import csv
import datetime as dt
import json
import math
import os
import pathlib
import urllib.request
import urllib.error
import time
from collections import defaultdict
from urllib.parse import urlparse

ROOT = pathlib.Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
TODAY = dt.date.today()
SOURCE_ROOT = "https://raw.githubusercontent.com/openfootball/football.json/master/"
# Explicitly enumerated leagues; open data coverage is not Europe-wide.
FEEDS = {
    "2026-27/de.1.json": ("Alemania", 1),
    "2026-27/en.1.json": ("Inglaterra", 1),
    "2026-27/en.2.json": ("Inglaterra", 2),
    "2026-27/es.1.json": ("España", 1),
    "2026-27/fr.1.json": ("Francia", 1),
    "2026-27/it.1.json": ("Italia", 1),
    "2026-27/nl.1.json": ("Países Bajos", 1),
    "2026-27/pt.1.json": ("Portugal", 1),
    "2026/": ("", 0),  # skipped placeholder, calendar-year leagues added when confirmed
}
# Five to seven coherent per-90 metrics; no missing-value imputation.
METRICS = {
    "GK": ["saves_p90", "claims_p90", "passes_p90", "long_passes_completed_p90", "recoveries_p90", "goals_conceded_p90"],
    "DEF": ["tackles_p90", "interceptions_p90", "recoveries_p90", "progressive_passes_p90", "aerials_won_p90"],
    "MID": ["progressive_passes_p90", "progressive_carries_p90", "passes_p90", "recoveries_p90", "key_passes_p90"],
    "FWD": ["goals_p90", "assists_p90", "shots_p90", "key_passes_p90", "progressive_carries_p90"],
}
REQUIRED = ["player", "birthdate", "club", "country", "league", "season",
            "division", "position", "minutes", "source_url"]
OPTIONAL = ["agent_status", "agent_source_url", "source_data_at", "last_match_date", "last_match_opponent"]
NEGATIVE_METRICS = {"goals_conceded_p90", "errors_leading_to_shot_p90", "dispossessed_p90"}
METRIC_SET = sorted(set(sum(METRICS.values(), [])))
URL_OK = lambda u: urlparse(u).scheme in {"https", "http"} and bool(urlparse(u).netloc)

def atomic_json(filename, obj):
    dest = DATA / filename
    temp = dest.with_suffix(".tmp")
    temp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(dest)

def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "CU-Sports-Scout/1.0 (public GitHub project)"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=22) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code not in (408, 429, 500, 502, 503, 504) or attempt == 2:
                raise
            delay = exc.headers.get("Retry-After", "")
            if delay.isdigit() and int(delay) > 30:
                raise
            time.sleep(max(2 ** attempt, int(delay) if delay.isdigit() else 0))
        except (OSError, ValueError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)

def update_fixtures():
    existing_path = DATA / "fixtures.json"
    previous = {}
    if existing_path.exists():
        try:
            previous = json.loads(existing_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    old_by_source = defaultdict(list)
    for fixture in previous.get("fixtures", []):
        old_by_source[fixture.get("feed_path")].append(fixture)
    matches = []
    statuses = []
    success_count = 0
    for feed, (country, division) in FEEDS.items():
        if feed.endswith("/"):
            continue
        url = SOURCE_ROOT + feed
        try:
            data = get_json(url)
            if not isinstance(data.get("matches"), list):
                raise ValueError("missing matches array")
            league = data.get("name", feed)
            rows = []
            checked_at = dt.datetime.now(dt.timezone.utc).isoformat()
            cached = {(x["date"], x["home"], x["away"]): x for x in old_by_source.get(feed, [])}
            for m in data["matches"]:
                date = str(m.get("date", ""))
                try:
                    match_day = dt.date.fromisoformat(date)
                except ValueError:
                    continue
                if match_day > TODAY:
                    continue
                home, away = m.get("team1"), m.get("team2")
                if not (isinstance(home, str) and isinstance(away, str) and home and away):
                    continue
                ft = m.get("score", {}).get("ft") if isinstance(m.get("score"), dict) else None
                score = (f"{ft[0]} – {ft[1]}" if isinstance(ft, list) and len(ft) == 2
                         and all(isinstance(v, int) and v >= 0 for v in ft) else None)
                old = cached.get((date, home, away), {})
                retained = score is None and bool(old.get("score"))
                if retained:
                    score = old["score"]
                rows.append({"checked_at": checked_at,
                             "score_observed_at": (old.get("score_observed_at") if retained or score == old.get("score") else checked_at) if score else None,
                             "data_status": "stale_cached" if retained else ("score_available" if score else "unconfirmed"),
                             "date": date, "league": league, "country": country,
                             "division": division, "home": home, "away": away,
                             "score": score, "source_url": url, "feed_path": feed})
            # Preserve fixtures omitted by a partial source response; never mark them freshly checked.
            present = {(x["date"], x["home"], x["away"]) for x in rows}
            omitted = [dict(x, data_status="stale_cached") for key, x in cached.items() if key not in present]
            rows.extend(omitted)
            matches.extend(rows)
            statuses.append({"feed": feed, "status": "partial" if omitted else "ok", "checked_at": checked_at, "matches": len(rows), "omitted_cached": len(omitted), "unconfirmed": sum(not x["score"] for x in rows)})
            success_count += 1
        except Exception as exc:
            matches.extend(dict(x, data_status="stale_cached") for x in old_by_source.get(feed, []))
            statuses.append({"feed": feed, "status": "stale_cached",
                             "error": str(exc)[:180],
                             "matches": len(old_by_source.get(feed, []))})
    if success_count == 0 and not matches:
        raise RuntimeError("No match sources available; refusing to replace match data")
    matches.sort(key=lambda m: (m["date"], m["league"], m["home"], m["away"]))
    atomic_json("fixtures.json", {"updated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                "source": "OpenFootball football.json (CC0 1.0)", "league_status": statuses,
                "fixtures": matches})
    print(f"Saved {len(matches)} matches from {success_count} currently available feeds")

def valid_float(value):
    try:
        x = float(value)
        if math.isfinite(x) and x >= 0:
            return x
    except (TypeError, ValueError):
        pass
    return None

def percentile(sorted_values, v):
    """Midrank empirical percentile, 1–100 scale."""
    below = sum(x < v for x in sorted_values)
    tied = sum(x == v for x in sorted_values)
    return 1 + 99 * (below + 0.5 * tied) / len(sorted_values)

def load_players():
    source = DATA / "players.csv"
    if not source.exists():
        return [], []
    accepted, errors = [], []
    with source.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        missing = set(REQUIRED) - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Missing player CSV fields: {', '.join(sorted(missing))}")
        for line_no, r in enumerate(reader, 2):
            try:
                if not all((r.get(key) or "").strip() for key in REQUIRED):
                    raise ValueError("required cell empty")
                if not URL_OK(r["source_url"]):
                    raise ValueError("invalid source_url")
                birth = dt.date.fromisoformat(r["birthdate"])
                age = TODAY.year - birth.year - ((TODAY.month, TODAY.day) < (birth.month, birth.day))
                if not 15 <= age <= 60:
                    raise ValueError("invalid age")
                division = int(r["division"])
                minutes = int(r["minutes"])
                if division not in (1, 2, 3, 4) or minutes < 0:
                    raise ValueError("invalid division or minutes")
                pos = r["position"].strip().upper()
                if pos not in METRICS:
                    raise ValueError("position must be GK, DEF, MID or FWD")
                agent = r.get("agent_status", "unknown") or "unknown"
                if agent not in ("unknown", "confirmed_none", "represented"):
                    raise ValueError("unknown agent status")
                if agent == "confirmed_none" and not URL_OK(r.get("agent_source_url", "")):
                    raise ValueError("confirmed_none requires agent_source_url")
                item = {key: r[key].strip() for key in REQUIRED}
                item.update({"age": age, "minutes": minutes, "division": division,
                             "position": pos, "agent_status": agent,
                             "agent_source_url": r.get("agent_source_url", "")})
                for metric in METRIC_SET:
                    item[metric] = valid_float(r.get(metric))
                # No source data metric for progressive runs? Then keep missing.
                item.update({"score": None, "validated": False,
                             "source_data_at": r.get("source_data_at") or None,
                             "last_match_date": r.get("last_match_date") or None,
                             "last_match_opponent": r.get("last_match_opponent") or None,
                             "data_status": "unknown"})
                try:
                    stamp = dt.datetime.fromisoformat(item["source_data_at"].replace("Z", "+00:00"))
                    if stamp.tzinfo is None:
                        raise ValueError("timezone required")
                    age_seconds = (dt.datetime.now(dt.timezone.utc) - stamp).total_seconds()
                    item["data_status"] = "fresh" if 0 <= age_seconds <= 7 * 86400 else "stale"
                except (ValueError, TypeError, AttributeError):
                    pass
                accepted.append(item)
            except (ValueError, TypeError) as exc:
                errors.append({"line": line_no, "reason": str(exc)})
    # Reject duplicate player-season-club-league records; do not silently double count.
    seen, deduped = set(), []
    for p in accepted:
        key = (p["player"].casefold(), p["birthdate"], p["club"].casefold(),
               p["league"].casefold(), p["season"])
        if key in seen:
            errors.append({"player": p["player"], "reason": "duplicate player-season-club-league"})
            continue
        seen.add(key)
        deduped.append(p)
    return deduped, errors

def update_players():
    people, errors = load_players()
    # A missing or empty input is not evidence that all players disappeared.
    if not people:
        previous_path = DATA / "players.json"
        if previous_path.exists():
            previous = json.loads(previous_path.read_text(encoding="utf-8"))
            for p in previous.get("players", []):
                p.update(score=None, validated=False, score_status="unavailable", data_status="stale")
            previous.setdefault("meta", {}).update(
                last_attempt_at=dt.datetime.now(dt.timezone.utc).isoformat(),
                ingestion_status="stale_cached", scores_computed=0,
                rows_rejected=errors[:100])
            atomic_json("players.json", previous)
            print("No usable player input; retained previous data without scores")
            return
    cohorts = defaultdict(list)
    for p in people:
        if p["minutes"] >= 450 and p["data_status"] == "fresh" and p["season"] == "2026-27":
            cohorts[(p["country"], p["league"], p["season"], p["position"])].append(p)
    scores = 0
    for key, population in cohorts.items():
        identities = [(p["player"].casefold(), p["birthdate"]) for p in population]
        if len(set(identities)) != len(identities):
            errors.append({"cohort": list(key), "reason": "ambiguous multi-club player totals; scoring withheld"})
            continue
        if len(population) < 20:
            continue
        metrics = METRICS[key[-1]]
        # Need five complete metrics across the entire comparable cohort.
        eligible_metrics = [m for m in metrics if all(p[m] is not None for p in population) and len({p[m] for p in population}) > 1]
        if len(eligible_metrics) < 5:
            continue
        distributions = {m: sorted(p[m] for p in population) for m in eligible_metrics}
        for p in population:
            value = sum((101 - percentile(distributions[m], p[m])) if m in NEGATIVE_METRICS else percentile(distributions[m], p[m]) for m in eligible_metrics) / len(eligible_metrics)
            p["score"] = round(max(1, min(100, value)), 1)
            p["validated"] = False
            p["score_status"] = "provisional"
            p["score_weights"] = {m: 1 / len(eligible_metrics) for m in eligible_metrics}
            p["score_metrics"] = eligible_metrics
            p["score_negative_metrics"] = [m for m in eligible_metrics if m in NEGATIVE_METRICS]
            p["score_metric_coverage"] = len(eligible_metrics) / len(metrics)
            p["cohort_size"] = len(population)
            scores += 1
    meta = {"updated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "players_imported": len(people), "scores_computed": scores,
            "rows_rejected": errors[:100], "min_cohort": 20,
            "min_minutes": 450, "metric_sets": METRICS,
            "scoring": "equal-weight empirical midrank percentiles of 5+ complete position-specific per-90 metrics",
            "scope": "same country, league, season, and position; no cross-league adjustment",
            "note": "No invented data. Absence of a score means insufficient verified comparable statistics."}
    atomic_json("players.json", {"meta": meta, "players": people})
    print(f"Saved {len(people)} players; scored {scores}; rejected {len(errors)}")

if __name__ == "__main__":
    update_fixtures()
    update_players()
