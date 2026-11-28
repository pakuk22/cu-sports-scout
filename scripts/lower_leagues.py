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
    models={"FWD":[("goals_p90",1),("assists_p90",1),("shots_p90",1),("key_passes_p90",1),("shots_on_target_p90",1)],"MID":[("assists_p90",1),("key_passes_p90",1),("goals_p90",1),("shots_p90",1)],"GK":[("save_pct",1),("saves_p90",1),("goals_conceded_p90",-1)],"DEF":[]}
    for p in rows:
        if p["minutes"]<450: continue
        metrics=models.get(p["position"],[])
        values=[]
        for k,d in metrics:
            v=p.get(k)
            ref=[q[k]*d for q in rows if q["position"]==p["position"] and q["minutes"]>=450 and q.get(k) is not None]
            if v is None or len(ref)<20: continue
            # constant distributions offer no discriminatory information
            if min(ref)==max(ref): continue
            a=v*d
            pct=1+99*(sum(x<a for x in ref)+0.5*sum(x==a for x in ref))/len(ref)
            values.append({"metric":k,"percentile":round(pct,1),"cohort":len(ref)})
        if len(values)<3: continue
        p.update(score=round(sum(x["percentile"] for x in values)/len(values),1),score_status="provisional",validated=False,score_metrics=values,score_coverage=len(values),score_expected=len(metrics),score_reference=p["league"]+" 2026/27; all ages; same position; 450+ minutes; limited available performance metrics",score_model="CU 11footy partial v1")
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
    output=[]; status=[]; today=dt.date.today()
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
            match_ids={x["match_id"] for x in read("matches") if x["season_id"] in active}
            apps_by_player=defaultdict(list)
            for x in read("match_players"):
                if x["match_id"] in match_ids and (num(x.get("minutes_played")) or 0)>0: apps_by_player[x["player_id"]].append(x)
            def keyed(table):
                return {(x["match_id"],x["team_id"],x["player_id"]):x for x in read(table) if x["match_id"] in match_ids}
            match_stats=keyed("player_match_statistics")
            events=keyed("player_match_event_counts")
            shots_by_player=defaultdict(list);tracked_matches=set()
            for x in read("shots"):
                if x["match_id"] not in match_ids:continue
                if x.get("layer")=="tracked":tracked_matches.add(x["match_id"])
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
                derived(p)
                rows.append(p)
            score(rows)
            young=[p for p in rows if p["age"] is not None and 15<=p["age"]<=23]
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
        output.extend(dict(p,stale_source=True) for p in old.get("players",[]) if p["league"] in failed)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"source":REPO,"license":"CC BY-NC 4.0","release":release["tag_name"],"league_status":status,"players":output},ensure_ascii=False,indent=1)+"\n",encoding="utf-8")
    tmp.replace(path)
    print("Saved",len(output),"U23 lower-division players")
if __name__=="__main__": main()
