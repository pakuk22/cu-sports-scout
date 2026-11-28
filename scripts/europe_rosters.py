"""OpenFootballBase roster discovery, CC BY-SA 4.0 / Wikidata CC0."""
import datetime as dt, io, json, pathlib, re, tarfile, tempfile, urllib.request
import duckdb
DATA=pathlib.Path(__file__).resolve().parents[1]/"data"
REPO="https://github.com/florentfougeres/OpenFootballBase-Data"
API="https://api.github.com/repos/florentfougeres/OpenFootballBase-Data/releases/latest"
COUNTRIES={"BEL":"Bélgica","PRT":"Portugal","NLD":"Países Bajos","TUR":"Turquía","AUT":"Austria","CHE":"Suiza","DNK":"Dinamarca","NOR":"Noruega","SWE":"Suecia","FIN":"Finlandia","POL":"Polonia","CZE":"Chequia","HRV":"Croacia","SRB":"Serbia","ROU":"Rumanía","SVK":"Eslovaquia","SVN":"Eslovenia","HUN":"Hungría","GRC":"Grecia","SCO":"Escocia","UKR":"Ucrania","BGR":"Bulgaria","ISL":"Islandia","IRL":"Irlanda","EST":"Estonia","LVA":"Letonia","LTU":"Lituania","BIH":"Bosnia y Herzegovina","CYP":"Chipre","ISR":"Israel","ALB":"Albania","MKD":"Macedonia del Norte","MNE":"Montenegro","KOS":"Kosovo","MLT":"Malta","LUX":"Luxemburgo","GEO":"Georgia","ARM":"Armenia","AZE":"Azerbaiyán"}
def get(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"CU-Sports-Scout/2.0 (https://github.com/pakuk22/cu-sports-scout)"}),timeout=120) as r:return r.read()
def main():
    release=json.loads(get(API))
    asset=next(a["browser_download_url"] for a in release["assets"] if a["name"].endswith(".tar.gz"))
    with tempfile.TemporaryDirectory() as tmp:
        root=pathlib.Path(tmp)
        with tarfile.open(fileobj=io.BytesIO(get(asset)),mode="r:gz") as tar:
            members=tar.getmembers()
            def extract(table,season=None):
                matches=[m for m in members if m.isfile() and pathlib.PurePosixPath(m.name).parent.name==table and m.name.endswith(".parquet") and (not season or pathlib.PurePosixPath(m.name).name.startswith(season+"."))]
                if len(matches)!=1: raise ValueError("Unexpected files for "+table+": "+str([m.name for m in matches]))
                dest=root/(table+".parquet")
                with tar.extractfile(matches[0]) as f: dest.write_bytes(f.read())
                return str(dest)
            squad=extract("squad","2026-27"); birth=extract("birth"); comp=extract("competition"); club=extract("club"); stats=extract("stat_club")
        con=duckdb.connect()
        for name,path in [("squad",squad),("birth",birth),("competition",comp),("clubs",club),("stats",stats)]:
            con.execute("CREATE VIEW "+name+" AS SELECT * FROM read_parquet('"+path.replace("'","''")+"')")
        q="""WITH league_stats AS (
        SELECT player_qid, club_qid, max(apps) apps, max(goals) goals, max(assists) assists
        FROM stats WHERE regexp_replace(season, '[–—/]', '-', 'g') IN ('2026-27','2026-2027') AND lower(competition_group)='league'
        GROUP BY player_qid, club_qid HAVING count(*)=1
        )
        SELECT s.player_qid,s.player,s.club,s.position,s.nationality,s.source_lang,s.source_title,s.source_revid,s.stint,
        b.birth_date,c.name_en,c.country_code,c.level,t.apps,t.goals,t.assists
        FROM squad s JOIN birth b ON s.player_qid=b.player_qid AND b.precision=11
        JOIN competition c ON s.competition=c.code
        LEFT JOIN clubs cl ON s.club=cl.wikipedia_title
        LEFT JOIN league_stats t ON s.player_qid=t.player_qid AND cl.wikidata_qid=t.club_qid
        WHERE s.season='2026/27' AND c.level BETWEEN 1 AND 4 AND coalesce(s.stint,'') NOT IN ('left_mid','loan_out')
        """
        rows=con.execute(q).fetchall()
    today=dt.date.today();out=[];seen=set()
    for qid,name,club,pos,nationality,lang,title,rev,stint,birth,league,cc,tier,apps,goals,assists in rows:
        if cc not in COUNTRIES or not qid or not title or not rev or not re.fullmatch(r"[a-z-]+",lang or ""):continue
        try:
            b=dt.date.fromisoformat(birth);age=today.year-b.year-((today.month,today.day)<(b.month,b.day))
        except (ValueError,TypeError):continue
        if not 15<=age<=23:continue
        key=(qid,league,club)
        if key in seen:continue
        seen.add(key)
        p={"player":name,"age":age,"club":club,"league":league,"country":COUNTRIES[cc],"division":tier,"position":{"GK":"GK","DF":"DEF","MF":"MID","FW":"FWD"}.get(pos),"nationality":nationality,"season":"2026/27","source_url":"https://www.wikidata.org/entity/"+qid,"roster_source_url":"https://"+lang+".wikipedia.org/w/index.php?oldid="+str(rev),"stats_provider":"OpenFootballBase","stats_source_updated":release["tag_name"],"minutes":None,"score":None,"validated":False,"directory_only":True,"agent_status":"unknown","identity_note":"Plantilla publicada en Wikipedia; cobertura parcial. No acredita minutos ni club actual."}
        # The published season stats are unverified and not minutes. Keep distinct fields.
        for k,v in [("reported_appearances",apps),("reported_goals",goals),("reported_assists",assists)]:
            if v is not None and v>=0:p[k]=v
        out.append(p)
    if not out:raise RuntimeError("No current-season youth rosters returned")
    counts={}
    for p in out:counts[p["league"]]=counts.get(p["league"],0)+1
    target=DATA/"europe_rosters.json";t=target.with_suffix(".tmp")
    t.write_text(json.dumps({"source":REPO,"license":"CC BY-SA 4.0; adapted from Wikipedia contributors and Wikidata CC0","release":release["tag_name"],"updated_at":today.isoformat(),"coverage":counts,"players":out},ensure_ascii=False,indent=1)+"\n",encoding="utf-8");t.replace(target)
    print("Imported",len(out),"youth roster records",counts,flush=True)
if __name__=="__main__":main()
