import json, urllib.request, urllib.parse, datetime, pathlib
ROOT=pathlib.Path(__file__).resolve().parents[1]
query="""SELECT DISTINCT ?player ?playerLabel ?birth ?club ?clubLabel ?leagueLabel ?start ?sofa WHERE {
 VALUES ?league { wd:Q9448 wd:Q15804 wd:Q324867 wd:Q13394 wd:Q82595 wd:Q1543 wd:Q152700 wd:Q147718 wd:Q186120 }
 ?club wdt:P118 ?league .
 ?player wdt:P106 wd:Q937857; wdt:P569 ?birth; p:P54 ?membership.
 ?membership ps:P54 ?club; pq:P580 ?start.
 FILTER NOT EXISTS { ?membership pq:P582 ?end }
 FILTER(?birth >= "2003-01-01T00:00:00Z"^^xsd:dateTime)
 FILTER(?start >= "2024-01-01T00:00:00Z"^^xsd:dateTime)
 OPTIONAL { ?player wdt:P12302 ?sofa. }
 SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
} LIMIT 2500"""
def refresh():
 url="https://query.wikidata.org/sparql?"+urllib.parse.urlencode({"query":query,"format":"json"})
 req=urllib.request.Request(url,headers={"User-Agent":"CUSportsScout/1.0 (https://github.com/pakuk22/cu-sports-scout)","Accept":"application/sparql-results+json"})
 with urllib.request.urlopen(req,timeout=90) as response: rows=json.load(response)["results"]["bindings"]
 today=datetime.date.today()
 out=[]
 seen=set()
 for r in sorted(rows,key=lambda r:r["start"]["value"],reverse=True):
  b=datetime.date.fromisoformat(r["birth"]["value"][:10])
  age=today.year-b.year-((today.month,today.day)<(b.month,b.day))
  if not 15<=age<=23: continue
  key=r["player"]["value"]
  if key in seen: continue
  seen.add(key)
  out.append({"player":r["playerLabel"]["value"],"age":age,"club":r["clubLabel"]["value"],"league":r["leagueLabel"]["value"],"source_url":r["player"]["value"],"minutes":None,"score":None,"sofascore_id":r.get("sofa",{}).get("value")})
 if not out: raise RuntimeError("No Wikidata candidates; preserve previous snapshot")
 path=ROOT/"data"/"directory.json"
 path.write_text(json.dumps({"updated_at":today.isoformat(),"players":out},ensure_ascii=False),encoding="utf-8")
 print("Wikidata candidates:",len(out))
if __name__=="__main__": refresh()
