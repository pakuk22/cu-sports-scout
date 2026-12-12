"""11footy CC BY-NC 4.0; lower-division scouting, no guessed values."""
import csv, datetime as dt, io, json, math, pathlib, urllib.request, zipfile
from collections import defaultdict
DATA=pathlib.Path(__file__).resolve().parents[1]/"data"
REPO="https://github.com/fm-devlab/11footy-dataset"
API="https://api.github.com/repos/fm-devlab/11footy-dataset/releases/latest"
LEAGUES={"spain.la-liga":("La Liga","España"),"france.ligue-1":("Ligue 1","Francia"),"germany.bundesliga":("Bundesliga","Alemania"),"italy.serie-a":("Serie A","Italia"),"england.championship":("Championship","Inglaterra"),"spain.segunda":("Segunda División","España"),"france.ligue-2":("Ligue 2","Francia"),"germany.2-bundesliga":("2. Bundesliga","Alemania"),"italy.serie-b":("Serie B","Italia")}
def get(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"CU-Sports-Scout/2.0","Accept":"application/json" if "api.github" in url else "*/*"}),timeout=90) as r: return r.read()
def tables(asset):
    z=zipfile.ZipFile(io.BytesIO(get(asset)))
    def read(name):
        path=next((n for n in z.namelist() if pathlib.PurePosixPath(n).name==name+".csv"),None)
        if path is None: return []
        with z.open(path) as f: return list(csv.DictReader(io.TextIOWrapper(f,encoding="utf-8-sig")))
    return read
def num(v):
    try:
        n=float(v)
        return n if math.isfinite(n) else None
    except (ValueError,TypeError): return None
def role(p):
    s=(p or "").strip().upper()
    return {"G":"GK","GK":"GK","GOALKEEPER":"GK","D":"DEF","DEF":"DEF","DEFENDER":"DEF","DEFENCE":"DEF","M":"MID","MID":"MID","MIDFIELDER":"MID","F":"FWD","FW":"FWD","FWD":"FWD","FORWARD":"FWD","ATTACKER":"FWD","ATTACK":"FWD"}.get(s)
def score(rows):
    models={
        "FWD":[("goals_p90",1),("assists_p90",1),("shots_p90",1),("key_passes_p90",1),("shots_on_target_p90",1)],
        "MID":[("assists_p90",1),("key_passes_p90",1),("goals_p90",1),("shots_p90",1),("fouls_suffered_p90",1)],
        "GK":[("saves_p90",1),("goals_conceded_p90",-1),("clearances_p90",1),("recoveries_p90",1),("key_passes_p90",1)],
        "DEF":[("tackles_p90",1),("interceptions_p90",1),("recoveries_p90",1),("aerial_duels_won_p90",1),("blocks_p90",1),("clearances_p90",1)]}
    for p in rows:
        p.update(score=None,validated=False,score_status="unavailable")
        metrics=models.get(p["position"],[])
        if p["minutes"]<450 or len(metrics)<5: continue
        cohort=[q for q in rows if q["position"]==p["position"] and q["league"]==p["league"] and q["season"]==p["season"] and q["minutes"]>=450 and all(num(q.get(k)) is not None for k,d in metrics)]
        if len(cohort)<20 or not all(num(p.get(k)) is not None for k,d in metrics): continue
        values=[]
        for k,d in metrics:
            ref=[q[k]*d for q in cohort]
            if min(ref)==max(ref): continue
            x=p[k]*d
            pct=1+99*(sum(y<x for y in ref)+0.5*sum(y==x for y in ref))/len(ref)
            values.append({"metric":k,"percentile":pct,"cohort":len(ref),"direction":d})
        if len(values)<5: continue
        for v in values: v["weight"]=1/len(values)
        p.update(score=round(sum(v["percentile"] for v in values)/len(values),1),score_status="provisional",validated=False,score_metrics=values,score_coverage=len(values),score_expected=len(metrics),score_reference=p["league"]+" "+p["season"]+"; same position; complete-case cohort 450+ minutes",score_model="CU strict v3")
def add_match_metrics(p, appearances, match_stats, events, shots_by_player, tracked_matches):
    # Use complete match-level coverage only; do not turn missing events into zero.
    keys=[(r["match_id"],r["team_id"],r["player_id"]) for r in appearances]
    if not keys or len(set(keys))!=len(keys) or len(keys)!=p.get("appearances") or sum(num(r.get("minutes_played")) or 0 for r in appearances)!=p["minutes"]: return
    for field,source in [("offsides",match_stats),("attempts_inside_box",events),("attempts_outside_box",events),("headed_attempts",events),("attempts_blocked",events),("attempts_woodwork",events),("big_chances",events),("penalties_won",events)]:
        vals=[num(source.get(k,{}).get(field)) for k in keys]
        if all(v is not None and v>=0 for v in vals):
            p[field]=sum(vals);p[field+"_p90"]=round(sum(vals)*90/p["minutes"],2)
    if p["position"]=="GK":
        for field in ["shots_faced","saves","goals_conceded"]:
            vals=[num(match_stats.get(k,{}).get(field)) for k in keys]
            if all(v is not None and v>=0 for v in vals):
                p[field]=sum(vals);p[field+"_p90"]=round(sum(vals)*90/p["minutes"],2)
        # Define denominator explicitly as saves + goals conceded, not all attempts faced.
        if p.get("saves") is not None and p.get("goals_conceded") is not None and p["saves"]+p["goals_conceded"]>0:
            p["save_pct"]=round(100*p["saves"]/(p["saves"]+p["goals_conceded"]),2)
    if all(k[0] in tracked_matches for k in keys):
        shots=[r for k in keys for r in shots_by_player.get(k,[])]
        vals=[num(r.get("xg")) for r in shots]
        # The count must match the season shot total before reporting season xG.
        if p.get("shots")==len(shots) and all(v is not None and 0<=v<=1 for v in vals):
            p["xg"]=round(sum(vals),3);p["xg_p90"]=round(sum(vals)*90/p["minutes"],3)
            p["xg_model"]="11footy; all appearances tracked and shot count reconciled"
            if shots:p["xg_per_shot"]=round(sum(vals)/len(shots),3)
            if p.get("goals") is not None:p["goals_minus_xg"]=round(p["goals"]-p["xg"],3)
def add_form_metrics(p, appearances, match_stats, matches, teams):
    keys=[(r["match_id"],r["team_id"],r["player_id"]) for r in appearances]
    if not keys or len(keys)!=len(set(keys)) or len(keys)!=p.get("appearances") or sum(num(r.get("minutes_played")) or 0 for r in appearances)!=p["minutes"]:return
    if not all(matches.get(k[0],{}).get("local_date") for k in keys):return
    history=[]
    for r,k in zip(appearances,keys):
        match=matches[k[0]]; st=match_stats.get(k,{})
        home=match.get("home_team_id")==k[1]
        opp=match.get("away_team_id") if home else match.get("home_team_id")
        h={"date":match["local_date"],"opponent":teams.get(opp,""),"venue":"home" if home else "away","minutes":int(num(r["minutes_played"]))}
        for f in ["goals","assists","shots","shots_on_target","key_passes","saves","goals_conceded","fouls_committed","fouls_suffered","yellow_cards","red_cards"]:
            v=num(st.get(f))
            if v is not None and v>=0:h[f]=v
        started=num(r.get("started"))
        if started in (0,1):h["started"]=int(started)
        history.append(h)
    history.sort(key=lambda h:h["date"])
    p["match_history"]=history
    p["last_match_incorporated"]=history[-1]["date"]
    p["last_match_opponent"]=history[-1]["opponent"]
    p["recent_matches"]=min(5,len(history))
    last=history[-5:]
    p["recent_minutes"]=sum(h["minutes"] for h in last)
    p["recent_minutes_per_match"]=round(p["recent_minutes"]/len(last),2)
    p["full_matches"]=sum(h["minutes"]>=90 for h in history)
    p["matches_60plus"]=sum(h["minutes"]>=60 for h in history)
    p["home_appearances"]=sum(h["venue"]=="home" for h in history)
    p["away_appearances"]=len(history)-p["home_appearances"]
    p["home_minutes"]=sum(h["minutes"] for h in history if h["venue"]=="home")
    p["away_minutes"]=p["minutes"]-p["home_minutes"]
    if all("started" in h for h in history):
        p["sub_appearances"]=sum(h["started"]==0 for h in history)
        p["recent_starts"]=sum(h["started"] for h in last)
        p["starter_minutes"]=sum(h["minutes"] for h in history if h["started"])
        p["sub_minutes"]=p["minutes"]-p["starter_minutes"]
    for f in ["goals","assists","shots","shots_on_target","key_passes","fouls_committed","fouls_suffered"]:
        if all(f in h for h in last):
            p["recent_"+f]=sum(h[f] for h in last)
            p["recent_"+f+"_p90"]=round(90*p["recent_"+f]/p["recent_minutes"],2)
        # Match-level conventions can differ from season totals; require reconciliation.
        if all(f in h for h in history) and p.get(f)==sum(h[f] for h in history):
            p["matches_with_"+f]=sum(h[f]>0 for h in history)
            for side in ("home","away"):
                subset=[h for h in history if h["venue"]==side]
                if subset:
                    p[side+"_"+f]=sum(h[f] for h in subset)
                    p[side+"_"+f+"_p90"]=round(90*p[side+"_"+f]/sum(h["minutes"] for h in subset),2)
    if all("goals" in h and "assists" in h for h in history):
        p["matches_with_contribution"]=sum(h["goals"]+h["assists"]>0 for h in history)
        p["contribution_match_pct"]=round(100*p["matches_with_contribution"]/len(history),2)
        p["recent_contributions"]=sum(h["goals"]+h["assists"] for h in last)
        p["recent_contributions_p90"]=round(90*p["recent_contributions"]/p["recent_minutes"],2)
    if p["position"]=="GK" and all("goals_conceded" in h for h in history):
        p["clean_sheets_90"]=sum(h["minutes"]>=90 and h["goals_conceded"]==0 for h in history)
        if all("saves" in h for h in last):
            p["recent_saves"]=sum(h["saves"] for h in last)
            p["recent_saves_p90"]=round(90*p["recent_saves"]/p["recent_minutes"],2)
def add_shot_profile(p, appearances, shots_by_player, tracked_matches, assisted_shots):
    keys=[(r["match_id"],r["team_id"],r["player_id"]) for r in appearances]
    if not keys or len(keys)!=len(set(keys)) or len(keys)!=p.get("appearances") or sum(num(r.get("minutes_played")) or 0 for r in appearances)!=p["minutes"] or not all(k[0] in tracked_matches for k in keys):return
    shots=[r for k in keys for r in shots_by_player.get(k,[])]
    if p.get("shots")!=len(shots) or not all(r.get("layer")=="tracked" for r in shots):return
    if shots:
        dist=[num(r.get("distance_m")) for r in shots]
        if all(v is not None and v>=0 for v in dist):p["avg_shot_distance"]=round(sum(dist)/len(dist),2)
        if all(r.get("is_penalty") in ("0","1") for r in shots):
            nonpen=[r for r in shots if r["is_penalty"]=="0"]
            p["non_penalty_shots"]=len(nonpen)
            p["non_penalty_shots_p90"]=round(90*len(nonpen)/p["minutes"],2)
            vals=[num(r.get("xg")) for r in nonpen]
            if all(v is not None and 0<=v<=1 for v in vals):
                p["non_penalty_xg"]=round(sum(vals),3);p["non_penalty_xg_p90"]=round(90*sum(vals)/p["minutes"],3)
        if all(r.get("body_part") for r in shots):
            body=defaultdict(int)
            for r in shots:body[r["body_part"].lower().strip()]+=1
            p["shot_body_parts"]=dict(body)
        if all(r.get("situation") for r in shots):
            situation=defaultdict(int)
            for r in shots:situation[r["situation"]]+=1
            p["shot_situations"]=dict(situation)
    created=[r for k in keys for r in assisted_shots.get(k,[])]
    # Only explicitly credited assisted shots; not a complete xA model.
    if created:
        p["tracked_assisted_shots"]=len(created)
        p["tracked_assisted_shots_p90"]=round(90*len(created)/p["minutes"],2)
        vals=[num(r.get("xg")) for r in created]
        if all(v is not None and 0<=v<=1 for v in vals):
            p["tracked_assisted_xg"]=round(sum(vals),3);p["tracked_assisted_xg_p90"]=round(90*sum(vals)/p["minutes"],3)
def derived(p):
    def ratio(key,a,b,factor=100):
        if p.get(a) is not None and p.get(b) is not None and p[b]>0:p[key]=round(factor*p[a]/p[b],2)
    ratio("shot_accuracy","shots_on_target","shots")
    ratio("goal_conversion","goals","shots")
    ratio("minutes_per_appearance","minutes","appearances",1)
    ratio("start_pct","starts","appearances")
    ratio("penalty_conversion","penalties_scored","penalties_taken")
    if p.get("goals") is not None and p.get("assists") is not None:
        p["goal_contributions"]=p["goals"]+p["assists"]
        p["goal_contributions_p90"]=round(p["goal_contributions"]*90/p["minutes"],2)
    if p.get("goals",0)>0:p["minutes_per_goal"]=round(p["minutes"]/p["goals"],2)
    if p.get("fouls_committed") is not None and p.get("fouls_suffered") is not None:p["foul_balance"]=p["fouls_suffered"]-p["fouls_committed"]
def main():
    release=json.loads(get(API))
    assets={x["name"]:x["browser_download_url"] for x in release["assets"]}
    players={p["player_id"]:p for p in tables(assets["players.csv.zip"])("players")}
    output=[]; status=[]; today=dt.datetime.now(dt.timezone.utc).date()
    checked_at=dt.datetime.now(dt.timezone.utc).isoformat()
    published_at=release.get("published_at")
    try:
        source_age=(today-dt.datetime.fromisoformat(published_at.replace("Z","+00:00")).date()).days
    except (AttributeError,ValueError,TypeError):
        source_age=None
    stale_release=source_age is None or source_age>7 or source_age<0
    for key,(league,country) in LEAGUES.items():
        try:
            read=tables(assets[key+".csv.zip"])
            seasons=read("seasons")
            # Require a clearly identified 2026/27 season, never substitute past seasons.
            active={x["season_id"] for x in seasons if str(x.get("name","")).replace(" ","").replace("-","/") in ("2026/27","2026/2027","26/27") or (str(x.get("first_match_on","")).startswith("2026-") and str(x.get("last_match_on","")).startswith("2027-"))}
            if not active:
                status.append({"league":league,"status":"no confirmed 2026/27 season","season_examples":seasons[-3:]}); continue
            teams={x["team_id"]:x["name"] for x in read("teams")}
            groups=defaultdict(list)
            for x in read("player_season_totals"):
                if x["season_id"] in active: groups[x["player_id"]].append(x)
            matches={x["match_id"]:x for x in read("matches") if x["season_id"] in active}
            match_ids=set(matches)
            apps_by_player=defaultdict(list)
            for x in read("match_players"):
                if x["match_id"] in match_ids and (num(x.get("minutes_played")) or 0)>0: apps_by_player[x["player_id"]].append(x)
            def keyed(table):
                return {(x["match_id"],x["team_id"],x["player_id"]):x for x in read(table) if x["match_id"] in match_ids}
            match_stats=keyed("player_match_statistics")
            events=keyed("player_match_event_counts")
            shots_by_player=defaultdict(list);assisted_shots=defaultdict(list);tracked_matches=set()
            for x in read("shots"):
                if x["match_id"] not in match_ids:continue
                if x.get("layer")=="tracked":
                    tracked_matches.add(x["match_id"])
                    if x.get("assist_player_id"):assisted_shots[(x["match_id"],x["team_id"],x["assist_player_id"])].append(x)
                shots_by_player[(x["match_id"],x["team_id"],x["player_id"])].append(x)
            rows=[]
            for pid,parts in groups.items():
                identity=players.get(pid,{})
                if not identity.get("name"): continue
                # Use one record per player in the league, aggregate club spells only if complete.
                mins=[num(x.get("minutes")) for x in parts]
                if any(x is None for x in mins) or sum(mins)<=0: continue
                minutes=int(sum(mins))
                last=max(parts,key=lambda x:num(x.get("minutes")) or 0)
                club=teams.get(last["team_id"])
                current=identity.get("current_team_id")
                if current and current in {x["team_id"] for x in parts}: club=teams.get(current,club)
                if not club: continue
                pos=role(identity.get("usual_position_group"))
                if not pos: continue
                age=None
                try:
                    birth=dt.date.fromisoformat(identity.get("birth_date",""))
                    age=today.year-birth.year-((today.month,today.day)<(birth.month,birth.day))
                except (TypeError,ValueError): pass
                p={"player":identity["name"],"age":age,"club":club,"country":country,"league":league,"division":1 if key in {"spain.la-liga","france.ligue-1","germany.bundesliga","italy.serie-a"} else 2,"position":pos,"season":"2026/27","minutes":minutes,"score":None,"validated":False,"agent_status":"unknown","source_url":release["html_url"],"source_player_id":pid,"minutes_season":"2026/27","minutes_source_url":release["html_url"],"minutes_checked":today.isoformat(),"minutes_scope":"11footy CC BY-NC 4.0; total de liga; club de referencia","stats_source_url":release["html_url"],"stats_checked":today.isoformat(),"stats_provider":"11footy","stats_source_updated":release["tag_name"]}
                for field in ["appearances","starts","goals","assists","shots","shots_on_target","key_passes","fouls_committed","fouls_suffered","yellow_cards","red_cards","saves","goals_conceded","own_goals","attempts","attempts_on_target","penalties_taken","penalties_scored"]:
                    vals=[num(x.get(field)) for x in parts]
                    if all(v is not None for v in vals):
                        p[field]=sum(vals)
                        if field not in ("appearances","starts"): p[field+"_p90"]=round(sum(vals)*90/minutes,2)
                add_match_metrics(p,apps_by_player[pid],match_stats,events,shots_by_player,tracked_matches)
                add_form_metrics(p,apps_by_player[pid],match_stats,matches,teams)
                add_shot_profile(p,apps_by_player[pid],shots_by_player,tracked_matches,assisted_shots)
                derived(p)
                rows.append(p)
            score(rows)
            for p in rows:
                p.update(stats_checked_at=checked_at, stats_source_published_at=published_at, source_age_days=source_age, stale_source=stale_release)
                if stale_release:
                    p.update(score=None, validated=False, score_status="unavailable", score_unavailable_reason="source release older than seven days or undated")
                    for field in ("score_metrics","score_coverage","score_expected","score_reference","score_model"):
                        p.pop(field,None)
            young=[p for p in rows if p["age"] is not None and 15<=p["age"]<=23 and p["minutes"]>=450]
            output.extend(young)
            status.append({"league":league,"status":"ok","reference_players":len(rows),"u23":len(young),"scored":sum(p["score"] is not None for p in young)})
            print(league,status[-1],flush=True)
        except Exception as e:
            status.append({"league":league,"status":"error","error":str(e)[:200]})
            print(league,repr(e),flush=True)
    if not output: raise RuntimeError("No current-season youth records: "+json.dumps(status,ensure_ascii=False))
    path=DATA/"lower_leagues.json"
    # Retain previous data for a failed league, clearly labelled stale.
    if path.exists():
        old=json.loads(path.read_text(encoding="utf-8"))
        failed={x["league"] for x in status if x["status"]!="ok"}
        output.extend(dict(p,stale_source=True,score=None,validated=False,score_status="unavailable") for p in old.get("players",[]) if p["league"] in failed)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"source":REPO,"license":"CC BY-NC 4.0","release":release["tag_name"],"source_published_at":published_at,"checked_at":checked_at,"source_age_days":source_age,"stale_source":stale_release,"league_status":status,"players":output},ensure_ascii=False,indent=1)+"\n",encoding="utf-8")
    tmp.replace(path)
    print("Saved",len(output),"U23 lower-division players")
if __name__=="__main__": main()
