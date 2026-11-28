"""Refresh informational Premier League minutes from pl-catalogue; no Sofascore scraping."""
import csv, datetime, io, json, pathlib, urllib.request, re
DATA=pathlib.Path(__file__).resolve().parents[1]/"data"
URL="https://raw.githubusercontent.com/oladeeayo/pl-catalogue/main/data/2026-27/players.csv"
SOURCE="https://github.com/oladeeayo/pl-catalogue/blob/main/data/2026-27/players.csv"
POSITION={"GKP":"GK","DEF":"DEF","MID":"MID","FWD":"FWD"}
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
        count+=1
    if count<10: raise ValueError("Too few matches; preserving previous snapshot")
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    tmp.replace(path)
    print(f"Updated {count} identity-matched Premier League minute records")
if __name__=="__main__": run()
