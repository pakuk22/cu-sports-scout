"""CC0 Wikidata discovery, not verified match performance."""
import datetime as dt,json,pathlib,urllib.request,urllib.parse
from concurrent.futures import ThreadPoolExecutor
DATA=pathlib.Path(__file__).resolve().parents[1]/"data"
# English Wikipedia article titles resolve the exact Wikidata league IDs.
GROUPS=[
[("Allsvenskan","Allsvenskan","Suecia",1),("Superettan","Superettan","Suecia",2),("Ettan Fotboll","Ettan","Suecia",3),("Division 2 (Swedish football)","Division 2","Suecia",4),("Eliteserien","Eliteserien","Noruega",1),("Norwegian First Division","OBOS-ligaen","Noruega",2),("Norwegian Second Division","2. divisjon","Noruega",3),("Norwegian Third Division","3. divisjon","Noruega",4)],
[("Danish Superliga","Superliga","Dinamarca",1),("Danish 1st Division","1. Division","Dinamarca",2),("Danish 2nd Division","2. Division","Dinamarca",3),("Danish 3rd Division","3. Division","Dinamarca",4),("Veikkausliiga","Veikkausliiga","Finlandia",1),("Ykkösliiga","Ykkösliiga","Finlandia",2),("Ykkönen","Ykkönen","Finlandia",3)],
[("Belgian Pro League","Belgian Pro League","Bélgica",1),("Challenger Pro League","Challenger Pro League","Bélgica",2),("Eredivisie","Eredivisie","Países Bajos",1),("Eerste Divisie","Eerste Divisie","Países Bajos",2),("Tweede Divisie","Tweede Divisie","Países Bajos",3),("Derde Divisie","Derde Divisie","Países Bajos",4)],
[("Primeira Liga","Primeira Liga","Portugal",1),("Liga Portugal 2","Liga Portugal 2","Portugal",2),("Liga 3 (Portugal)","Liga 3","Portugal",3),("Campeonato de Portugal (league)","Campeonato de Portugal","Portugal",4),("Scottish Premiership","Scottish Premiership","Escocia",1),("Scottish Championship","Scottish Championship","Escocia",2),("Scottish League One","Scottish League One","Escocia",3),("Scottish League Two","Scottish League Two","Escocia",4)],
[("Ekstraklasa","Ekstraklasa","Polonia",1),("I liga","I liga","Polonia",2),("II liga","II liga","Polonia",3),("III liga","III liga","Polonia",4),("Czech First League","Czech First League","Chequia",1),("Czech National Football League","Czech National Football League","Chequia",2),("Croatian Football League","HNL","Croacia",1),("First Football League (Croatia)","Prva NL","Croacia",2)],
[("EFL League One","League One","Inglaterra",3),("EFL League Two","League Two","Inglaterra",4),("Primera Federación","Primera Federación","España",3),("Segunda Federación","Segunda Federación","España",4),("3. Liga","3. Liga","Alemania",3),("Serie C","Serie C","Italia",3),("Serie D","Serie D","Italia",4),("Championnat National","Championnat National","Francia",3),("Championnat National 2","National 2","Francia",4)]
]
def query(group):
    params={"action":"wbgetentities","sites":"enwiki","titles":"|".join(x[0] for x in group),"redirects":"yes","props":"sitelinks","format":"json"}
    api="https://www.wikidata.org/w/api.php?"+urllib.parse.urlencode(params)
    try:
        req=urllib.request.Request(api,headers={"User-Agent":"CUSportsScout/2.0 (https://github.com/pakuk22/cu-sports-scout)"})
        with urllib.request.urlopen(req,timeout=30) as f: entities=json.load(f)["entities"]
        titles={e.get("sitelinks",{}).get("enwiki",{}).get("title"):qid for qid,e in entities.items() if qid.startswith("Q")}
    except Exception as e: return group,[],str(e)[:180]
    resolved=[(titles[t],l,c,d) for t,l,c,d in group if t in titles]
    if not resolved:return group,[],"No league IDs resolved"
    values=" ".join("(wd:"+t+" "+json.dumps(l,ensure_ascii=False)+" "+json.dumps(c,ensure_ascii=False)+" "+str(d)+")" for t,l,c,d in resolved)
    sparql="""SELECT DISTINCT ?player ?playerLabel ?birth ?clubLabel ?label ?country ?tier ?start ?tm ?sofa WHERE {
 VALUES (?league ?label ?country ?tier) { VALUES_HERE }
 ?club wdt:P118 ?league .
 ?player wdt:P106 wd:Q937857; wdt:P569 ?birth; p:P54 ?membership .
 ?membership ps:P54 ?club; pq:P580 ?start .
 FILTER NOT EXISTS { ?membership pq:P582 ?end }
 FILTER(?birth >= "2002-11-29T00:00:00Z"^^xsd:dateTime)
 FILTER(?start >= "2024-01-01T00:00:00Z"^^xsd:dateTime)
 OPTIONAL { ?player wdt:P2446 ?tm . }
 OPTIONAL { ?player wdt:P12302 ?sofa . }
 SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
 } LIMIT 3500""".replace("VALUES_HERE",values)
    url="https://query.wikidata.org/sparql?"+urllib.parse.urlencode({"query":sparql,"format":"json"})
    try:
        req=urllib.request.Request(url,headers={"User-Agent":"CUSportsScout/2.0 (https://github.com/pakuk22/cu-sports-scout)","Accept":"application/sparql-results+json"})
        with urllib.request.urlopen(req,timeout=65) as f: rows=json.load(f)["results"]["bindings"]
        out=[]; today=dt.date.today()
        for r in rows:
            v=lambda k:r.get(k,{}).get("value")
            try:
                b=dt.date.fromisoformat(v("birth")[:10]); age=today.year-b.year-((today.month,today.day)<(b.month,b.day))
            except (ValueError,TypeError): continue
            if not 15<=age<=23: continue
            out.append({"player":v("playerLabel"),"age":age,"club":v("clubLabel"),"league":v("label"),"country":v("country"),"division":int(v("tier")),"source_url":v("player"),"minutes":None,"score":None,"validated":False,"directory_only":True,"agent_status":"unknown","transfermarkt_id":v("tm"),"sofascore_id":v("sofa"),"membership_start":v("start"),"identity_note":"Wikidata: afiliación declarada sin fecha de fin; comprobar club actual."})
        return group,out,None
    except Exception as e: return group,[],str(e)[:180]
def main():
    path=DATA/"extended_directory.json"; old={}
    if path.exists(): old=json.loads(path.read_text(encoding="utf-8"))
    rows=[]; statuses=[]
    with ThreadPoolExecutor(max_workers=3) as pool:
        for group,found,error in pool.map(query,GROUPS):
            labels={x[1] for x in group}
            if error: found=[dict(p,stale_source=True) for p in old.get("players",[]) if p["league"] in labels]
            rows.extend(found)
            statuses.append({"requested":sorted(labels),"status":"error" if error else "ok","error":error,"records":len(found)})
            print(statuses[-1],flush=True)
    seen=set(); unique=[]
    for p in sorted(rows,key=lambda p:p.get("membership_start") or "",reverse=True):
        key=p["source_url"]
        if key in seen: continue
        seen.add(key); unique.append(p)
    if not unique: raise RuntimeError("No discovery rows returned; retain previous snapshot")
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"source":"Wikidata CC0","updated_at":dt.date.today().isoformat(),"status":statuses,"players":unique},ensure_ascii=False,indent=1)+"\n",encoding="utf-8")
    tmp.replace(path)
    print("Extended directory:",len(unique),"candidates",flush=True)
if __name__=="__main__": main()
