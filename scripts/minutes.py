"""Refresh informational Premier League minutes and available performance statistics from pl-catalogue; no Sofascore scraping."""
import csv, datetime, io, json, pathlib, urllib.request, re, math
DATA=pathlib.Path(__file__).resolve().parents[1]/"data"
URL="https://raw.githubusercontent.com/oladeeayo/pl-catalogue/main/data/2026-27/players.csv"
SOURCE="https://github.com/oladeeayo/pl-catalogue/blob/main/data/2026-27/players.csv"
POSITION={"GKP":"GK","DEF":"DEF","MID":"MID","FWD":"FWD"}
FPL={"goals":"season_goals","assists":"season_assists","xg":"season_xg","xa":"season_xa","starts":"season_starts","clean_sheets":"season_clean_sheets","saves":"season_saves"}
OPTA={"shots":"opta_shots","shots_on_target":"opta_shots_on_target","passes":"opta_passes","successful_passes":"opta_successful_passes","key_passes":"opta_chances_created","progressive_carries":"opta_progressive_carries","tackles":"opta_tackles","interceptions":"opta_interceptions","recoveries":"opta_recoveries","aerial_duels_won":"opta_aerial_duels_won","ground_duels_won":"opta_ground_duels_won","blocks":"opta_blocks","clearances":"opta_clearances","yellow_cards":"opta_yellows","red_cards":"opta_reds","successful_through_balls":"opta_successful_through_balls","successful_final_third_passes":"opta_successful_final_third_passes","goals_conceded":"opta_goals_conceded"}
RATES={"pass_accuracy":"opta_pass_perc","aerial_duel_win_pct":"opta_aerial_duel_perc","ground_duel_win_pct":"opta_ground_duel_perc","save_pct":"opta_save_perc"}
def numeric(v):
    try:
        if v is None or not str(v).strip(): return None
        n=float(v)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None
def enrich(row, minutes):
    raw={}
    for k,v in row.items():
        if not k.startswith(("season_","opta_","fbref_","understat_")) or k=="opta_code": continue
        n=numeric(v)
        if n is not None: raw[k]=n
    result={}
    for k,c in FPL.items():
        n=numeric(row.get(c))
        if n is not None:
            result[k]=n
            if minutes>0 and k in ("goals","assists","xg","xa","saves"): result[k+"_p90"]=round(n*90/minutes,2)
    om=numeric(row.get("opta_mins_played"))
    if om is not None and om>0:
        for k,c in OPTA.items():
            n=numeric(row.get(c))
            if n is not None:
                result[k]=n
                result[k+"_p90"]=round(n*90/om,2)
        for k,c in RATES.items():
            n=numeric(row.get(c))
            if n is not None: result[k]=n
    result.update(stats_raw=raw,stats_opta_minutes=om,stats_source_url=SOURCE,stats_checked=datetime.date.today().isoformat(),stats_season="2026/27")
    return result
# Role-specific model: equal-weight percentiles, same league/season, all ages.
# A partial score is never a substitute for unavailable observations.
SCORE_METRICS={
    "GK": [("save_pct",1),("goals_prevented_p90",1),("saves_p90",1),("goals_conceded_p90",-1)],
    "DEF": [("tackles_p90",1),("interceptions_p90",1),("recoveries_p90",1),("aerial_duels_won_p90",1),("progressive_carries_p90",1),("pass_accuracy",1),("blocks_p90",1)],
    "MID": [("xa_p90",1),("key_passes_p90",1),("progressive_carries_p90",1),("successful_final_third_passes_p90",1),("recoveries_p90",1),("interceptions_p90",1),("pass_accuracy",1)],
    "FWD": [("goals_p90",1),("xg_p90",1),("assists_p90",1),("xa_p90",1),("shots_on_target_p90",1),("progressive_carries_p90",1)],
}
def score_values(row,minutes):
    p=enrich(row,minutes)
    om=numeric(row.get("opta_mins_played"))
    prevented=numeric(row.get("opta_goals_prevented"))
    if om is not None and om>0 and prevented is not None:
        p["goals_prevented_p90"]=round(prevented*90/om,2)
    return p
def score_players(players,rows):
    reference={role:[] for role in SCORE_METRICS}
    for row in rows:
        role=POSITION.get(row.get("position"))
        minutes=numeric(row.get("season_minutes"))
        if role and minutes is not None and minutes>=450:
            reference[role].append(score_values(row,minutes))
    for p in players:
        role=p.get("position")
        if p["minutes"]<=0 or role not in SCORE_METRICS: continue
        raw=p.get("stats_raw",{})
        om=p.get("stats_opta_minutes")
        if om and raw.get("opta_goals_prevented") is not None:
            p["goals_prevented_p90"]=round(raw["opta_goals_prevented"]*90/om,2)
        values=[]
        for metric,direction in SCORE_METRICS[role]:
            val=p.get(metric)
            population=[q[metric]*direction for q in reference[role] if q.get(metric) is not None]
            if val is None or len(population)<5 or min(population)==max(population): continue
            adjusted=val*direction
            below=sum(x<adjusted for x in population)
            equal=sum(x==adjusted for x in population)
            pct=1+99*(below+0.5*equal)/len(population)
            values.append({"metric":metric,"percentile":round(pct,1),"cohort":len(population)})
        if not values: continue
        reliability=min(1,p["minutes"]/450)*min(1,len(values)/3)*min(1,min(x["cohort"] for x in values)/20)
        full=p["minutes"]>=450 and len(values)>=5 and len(values)==len(SCORE_METRICS[role]) and reliability==1
        raw_score=sum(x["percentile"] for x in values)/len(values)
        p.update(score=round(50+(raw_score-50)*reliability,1),score_confidence="high" if full else "low" if reliability<0.8 else "medium",
                 validated=full,score_status="complete" if full else "provisional",
                 score_metrics=values,score_coverage=len(values),score_expected=len(SCORE_METRICS[role]),
                 score_reference="Premier League 2026/27; all ages; same broad position; 450+ minutes",
                 score_model="CU percentile v3")
    return players

def expand_players(rows, directory):
    today=datetime.date.today()
    ids={str(p["sofascore_id"]):p for p in directory["players"] if p.get("sofascore_id")}
    result=[]
    seen=set()
    for row in rows:
        try:
            birth=datetime.date.fromisoformat(row.get("date_of_birth") or row.get("dob_tm") or "")
            age=today.year-birth.year-((today.month,today.day)<(birth.month,birth.day))
            minutes=int(row.get("season_minutes") or "")
        except (ValueError, TypeError):
            continue
        if not 15<=age<=23 or not 0<minutes<=3420 or row.get("position") not in POSITION or not row.get("team"): continue
        match=ids.get(row.get("key_sofascore"))
        if match and match.get("league")!="Premier League": continue
        fpl_id=row.get("player_id")
        if not fpl_id or fpl_id in seen: continue
        name=row.get("known_name") or row.get("full_name") or " ".join(filter(None,[row.get("first_name"),row.get("second_name")]))
        if not name: continue
        seen.add(fpl_id)
        p={"player":match["player"] if match else name,"age":age,"birthdate":birth.isoformat(),"club":row["team"],"country":"Inglaterra","division":1,"league":"Premier League","position":POSITION[row["position"]],"season":"2026/27","minutes":minutes,"score":None,"validated":False,"agent_status":"unknown","source_url":match["source_url"] if match else SOURCE+"#"+fpl_id,"sofascore_id":row.get("key_sofascore") or None,"fpl_id":fpl_id,"minutes_source_url":SOURCE,"minutes_checked":today.isoformat(),"minutes_season":"2026/27","minutes_scope":"Datos de liga de pl-catalogue; actualización semanal, uso informativo no comercial"}
        p.update(enrich(row,minutes))
        result.append(p)
    if len(result)<30: raise ValueError("Too few eligible Premier League players; preserving previous snapshot")
    score_players(result,rows)
    target=DATA/"premier_players.json"
    tmp=target.with_suffix(".tmp")
    tmp.write_text(json.dumps({"source":SOURCE,"retrieved_at":today.isoformat(),"players":result},ensure_ascii=False,indent=1)+"\n",encoding="utf-8")
    tmp.replace(target)
    print(f"Expanded Premier League dataset: {len(result)} U23 players with minutes")

def run():
    directory=json.loads((DATA/"directory.json").read_text(encoding="utf-8"))
    path=DATA/"verified_minutes.json"
    data=json.loads(path.read_text(encoding="utf-8"))
    ids={str(p["sofascore_id"]):p for p in directory["players"] if p.get("league")=="Premier League" and p.get("sofascore_id")}
    req=urllib.request.Request(URL,headers={"User-Agent":"CU-Sports-Scout/1.0"})
    with urllib.request.urlopen(req,timeout=45) as response:
        rows=list(csv.DictReader(io.StringIO(response.read().decode("utf-8-sig"))))
    if not rows or not {"key_sofascore","season_minutes","position"}.issubset(rows[0]):
        raise ValueError("Unexpected source schema")
    count=0
    for row in rows:
        p=ids.get(row["key_sofascore"])
        if not p or not re.fullmatch(r"\d+",row["season_minutes"] or ""): continue
        minutes=int(row["season_minutes"])
        if not 0<=minutes<=3420: continue
        key=p["source_url"].rsplit("/",1)[-1]
        data["players"][key]={"minutes":minutes,"league":"Premier League","country":"Inglaterra","division":1,"club":p["club"],"position":POSITION.get(row["position"]),"minutes_source_url":SOURCE,"minutes_checked":datetime.date.today().isoformat(),"minutes_season":"2026/27","minutes_scope":"Minutos de liga publicados por pl-catalogue (FPL); actualización semanal, uso informativo no comercial","minutes_provider":"pl-catalogue"}
        data["players"][key].update(enrich(row,minutes))
        count+=1
    if count<10: raise ValueError("Too few matches; preserving previous snapshot")
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    tmp.replace(path)
    print(f"Updated {count} identity-matched Premier League player statistics records")
    expand_players(rows,directory)
if __name__=="__main__": run()
