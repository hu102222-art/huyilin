"""Airway paper radar: public records in, a traceable shortlist out."""
import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, quote
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler

PUBLIC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
NCBI = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
ZOTERO = "http://127.0.0.1:23119/api/users/0/items"
DEFAULT_CONFIG = Path(__file__).with_name("watchlist.json")

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def request_bytes(url, params, local=False):
    request = Request(url + "?" + urlencode(params),
                      headers={"Accept": "application/json", "Zotero-API-Version": "3"} if local else
                      {"Accept": "application/json", "User-Agent": "AirwayPaperRadar/0.1"})
    opener = build_opener(ProxyHandler({}), NoRedirect()) if local else build_opener()
    for attempt in range(3):
        try:
            with opener.open(request, timeout=5 if local else 25) as response:
                return response.read(8_000_000)
        except (OSError, ValueError) as error:
            retryable = not isinstance(error, HTTPError) or error.code in (429, 500, 502, 503, 504)
            if local or not retryable or attempt == 2:
                raise
            time.sleep(2 ** attempt)

def get_json(url, params, local=False):
    return json.loads(request_bytes(url, params, local=local))

def probe_zotero():
    try:
        rows = get_json(ZOTERO, {"limit": 1, "format": "json"}, local=True)
        if not isinstance(rows, list):
            return {"ok": False, "detail": "Unexpected Zotero response"}
        return {"ok": True, "detail": "Local Zotero API answered a read-only sample request; no metadata returned"}
    except HTTPError as e:
        return {"ok": False, "detail": "Zotero HTTP " + str(e.code) + "; check local API permissions"}
    except (OSError, ValueError):
        return {"ok": False, "detail": "Zotero local API unavailable; open Zotero and check Advanced settings"}

def clean(s):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", str(s or ""))).split())

def literal(s):
    return re.sub(r'[^A-Za-z0-9 .-]', ' ', s).strip()

def make_queries(config, start, end, indexed_start):
    window = "(FIRST_PDATE:[%s TO %s] OR FIRST_IDATE:[%s TO %s])" % (
        start, end, indexed_start, end)
    for expert in config["experts"]:
        ids = ['AUTH:"%s"' % literal(name) for name in expert["aliases"]]
        if expert.get("orcid"):
            ids.append('AUTHORID:"%s"' % literal(expert["orcid"]))
        yield expert, "(" + " OR ".join(ids) + ") AND " + config["anchor"] + " AND " + window
    yield None, "(" + config["bridge"] + ") AND " + window

def search(query, maximum=250):
    cursor = "*"
    count = 0
    while True:
        page = get_json(PUBLIC, {"query": query, "format": "json", "resultType": "core",
                                 "cursorMark": cursor, "pageSize": min(100, maximum)})
        if "resultList" not in page or "hitCount" not in page:
            raise ValueError("Europe PMC did not return a valid search result")
        rows = page["resultList"]["result"]
        yield from rows
        count += len(rows)
        if count >= page["hitCount"]:
            return
        nxt = page.get("nextCursorMark")
        if not rows or not nxt or nxt == cursor or count >= maximum:
            raise ValueError("Incomplete Europe PMC results; shorten the date range")
        cursor = nxt

def id_keys(paper):
    doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", (paper.get("doi") or "").strip().lower())
    keys = [k for k in (("doi:" + doi if doi else ""), ("pmid:" + str(paper.get("pmid") or "") if paper.get("pmid") else "")) if k]
    src, pid = paper.get("source"), paper.get("id")
    if src and pid:
        keys.append(str(src) + ":" + str(pid))
    return keys

def identity(paper, expert):
    if not expert:
        return None
    normalize = lambda s: re.sub(r"[^a-z]", "", (s or "").lower())
    names = {normalize(x) for x in expert["aliases"] + [expert["name"]]}
    for person in paper.get("authorList", {}).get("author", []):
        aid = person.get("authorId") or {}
        if expert.get("orcid") and aid.get("value") == expert["orcid"]:
            return "ORCID"
        if not names.intersection({normalize(person.get("fullName")), normalize(
            (person.get("lastName") or "") + (person.get("initials") or ""))}):
            continue
        if aid.get("value") and expert.get("orcid") and str(aid.get("type", "")).upper() == "ORCID":
            continue
        orgs = person.get("authorAffiliationDetailsList", {}).get("authorAffiliation", [])
        if any(hint.lower() in str(org.get("affiliation") or "").lower()
               for hint in expert.get("affiliations", []) for org in orgs):
            return "作者机构匹配"
        return "姓名匹配，身份待核"
    return None

def pubmed_xml(payload):
    for row in ET.fromstring(payload).findall(".//PubmedArticle"):
        def node_text(node):
            return "".join(node.itertext()) if node is not None else ""
        def val(path):
            return node_text(row.find(path))
        art = "MedlineCitation/Article/"
        def date_at(path):
            node = row.find(path)
            if node is None:
                return ""
            year, month, day = (node.findtext(x, "") for x in ("Year", "Month", "Day"))
            if not year.isdigit():
                return ""
            if not month.isdigit():
                month = {m: str(i) for i, m in enumerate(
                    ("Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"), 1)
                         }.get(month[:3], "")
            return year + ("-" + month.zfill(2) if month else "") + ("-" + day.zfill(2) if month and day.isdigit() else "")
        names = []
        for n in row.findall(art + "AuthorList/Author"):
            given, last = n.findtext("ForeName",""), n.findtext("LastName","")
            names.append({"firstName": given, "lastName": last,
                          "collectiveName": n.findtext("CollectiveName", ""),
                          "fullName": (given + " " + last).strip(),
                          "initials": n.findtext("Initials",""),
                          "authorId": {"type":"ORCID", "value": n.findtext("Identifier[@Source='ORCID']", "").split("/")[-1]},
                          "authorAffiliationDetailsList": {"authorAffiliation": [
                              {"affiliation":node_text(x)} for x in n.findall("AffiliationInfo/Affiliation")]}})
        pmid = val("MedlineCitation/PMID")
        pubdates = [date_at(art+"ArticleDate"), date_at("PubmedData/History/PubMedPubDate[@PubStatus='epublish']"),
                    date_at("PubmedData/History/PubMedPubDate[@PubStatus='ppublish']"),
                    date_at(art+"Journal/JournalIssue/PubDate")]
        exact = [d for d in pubdates if len(d) == 10]
        yield {"pmid":pmid,"id":pmid,"source":"MED",
               "doi":val("PubmedData/ArticleIdList/ArticleId[@IdType='doi']"),
               "title":val(art+"ArticleTitle"),
               "abstractText":" ".join(node_text(x) for x in row.findall(art+"Abstract/AbstractText")),
               "firstPublicationDate":min(exact) if exact else next((d for d in pubdates if d),""),
               "firstIndexDate":date_at("PubmedData/History/PubMedPubDate[@PubStatus='entrez']"),
               "journalInfo":{"journal":{"title":val(art+"Journal/Title")}},
               "pubTypeList":{"pubType":[node_text(x) for x in row.findall(art+"PublicationTypeList/PublicationType")]},
               "authorList":{"author":names}}

def pubmed_search(europe_query, maximum=250):
    pattern = r'(FIRST_PDATE|FIRST_IDATE):\[(\d{4}-\d{2}-\d{2}) TO (\d{4}-\d{2}-\d{2})\]'
    query = re.sub(pattern, lambda m: '"%s"[%s] : "%s"[%s]' % (
        m[2].replace("-", "/"), "PDAT" if m[1]=="FIRST_PDATE" else "EDAT",
        m[3].replace("-", "/"), "PDAT" if m[1]=="FIRST_PDATE" else "EDAT"), europe_query)
    query = re.sub(r'AUTH:("[^"]+")', r'\1[au]', query)
    query = re.sub(r'AUTHORID:("[^"]+")', r'\1[auid]', query)
    time.sleep(0.35)
    found = get_json(NCBI+"esearch.fcgi", {"db":"pubmed","term":query,"retmode":"json","retmax":maximum})
    result = found["esearchresult"]
    ids = result["idlist"]
    if int(result["count"]) > len(ids) or any(not x.isdigit() for x in ids):
        raise ValueError("Incomplete PubMed results; shorten the date range")
    for offset in range(0,len(ids),75):
        batch = ids[offset:offset+75]
        time.sleep(0.35)
        rows = list(pubmed_xml(request_bytes(NCBI+"efetch.fcgi", {
            "db":"pubmed","id":",".join(batch),"retmode":"xml"})))
        if {p["pmid"] for p in rows} != set(batch):
            raise ValueError("PubMed returned an incomplete record batch")
        yield from rows

def shortlist(config, days, today=None, backend="auto"):
    today = today or dt.date.today()
    start = today - dt.timedelta(days=days - 1)
    indexed = today - dt.timedelta(days=days + 6)
    index = {}
    entries = []
    use_pubmed = backend == "pubmed"
    for expert, query in make_queries(config, start, today, indexed):
        if not use_pubmed:
            try:
                rows = list(search(query))
            except (OSError, ValueError, KeyError):
                if backend == "europe-pmc":
                    raise
                use_pubmed = True
                print("Europe PMC unavailable or incomplete; using PubMed (no preprints).", file=sys.stderr)
        if use_pubmed:
            rows = list(pubmed_search(query))
        for p in rows:
            published = p.get("firstPublicationDate") or ""
            added = p.get("firstIndexDate") or ""
            def in_window(value, beginning):
                try:
                    return beginning <= dt.date.fromisoformat(value) <= today
                except ValueError:
                    return False
            if not (in_window(published, start) or in_window(added, indexed)):
                continue
            match = identity(p, expert)
            if expert and not match:
                continue
            keys = id_keys(p)
            if not keys:
                continue
            if not clean(p.get("title")):
                continue
            title, abstract = clean(p.get("title")), clean(p.get("abstractText"))
            words = (title + " " + abstract).lower()
            def has(term):
                return bool(re.search(r"\bahr\b", words)) if term == "AhR" else term.lower() in words
            facets = [f for f in config["facets"] if any(has(t) for t in f["terms"])]
            score = sum(f["weight"] for f in facets)
            if score < 2:
                continue
            matches = [index[k] for k in keys if k in index]
            old = next(iter(matches), None)
            if old is None:
                old = {"paper": p, "keys": set(), "authors": {}, "facets": facets, "score": score}
                entries.append(old)
            elif score > old["score"] or (score == old["score"] and abstract and not old["paper"].get("abstractText")):
                old.update(paper=p, facets=facets, score=score)
            for other in matches:
                if other is old or other not in entries:
                    continue
                old["keys"].update(other["keys"])
                old["authors"].update(other["authors"])
                entries.remove(other)
            old["keys"].update(keys)
            for key in old["keys"]:
                index[key] = old
            if expert:
                old["authors"][expert["name"]] = match
    return sorted(entries, key=lambda e: (e["score"], any(x != "姓名匹配，身份待核" for x in
        e["authors"].values()), e["paper"].get("firstPublicationDate") or ""), reverse=True)

def line(s):
    return re.sub(r"([\\\[\]<>\x60*_])", r"\\\1", clean(s))

def paper_url(p):
    if str(p.get("pmid", "")).isdigit():
        return "https://pubmed.ncbi.nlm.nih.gov/" + str(p["pmid"]) + "/"
    if p.get("doi"):
        doi_key = next((k[4:] for k in id_keys(p) if k.startswith("doi:")), "")
        if doi_key:
            return "https://doi.org/" + quote(doi_key, safe="/.:-_")
    return "https://europepmc.org/article/" + quote(str(p["source"]), safe="") + "/" + quote(str(p["id"]), safe="")

def render(entries):
    chunks = ["# 哮喘论文", "", "Europe PMC / PubMed 自动筛选。分数是主题匹配，不是证据等级。"]
    if not entries:
        chunks += ["", "本次没有符合筛选条件、且尚未输出的论文。"]
    for e in entries:
        p = e["paper"]
        flags = "、".join(f["label"] for f in e["facets"])
        authors = "；".join(k + "（" + v + "）" for k, v in e["authors"].items()) or "主题发现"
        kind = "预印本" if p.get("source") == "PPR" else "；".join(p.get("pubTypeList", {}).get("pubType", []))
        level = "摘要可用" if p.get("abstractText") else "仅元数据"
        prompts = []
        if "上皮衰老 / SASP" in flags:
            prompts.append("证据能否把短暂应激、细胞组成差异与持续性衰老分开？")
        if "单细胞 / 空间 / 公共数据" in flags:
            prompts.append("能否找到独立公开队列，并以受试者而非细胞数量为分析单位？")
        if "污染物 / AhR" in flags or "上皮 / 重塑 / 串扰" in flags:
            prompts.append("观察到的是细胞内变化、空间邻近，还是有证据支持细胞间因果传递？")
        chunks += ["", "## [" + line(p["title"]) + "](" + paper_url(p) + ")",
                   "- 首发/收录：" + line(p.get("firstPublicationDate") or "未给出") + " / " +
                   line(p.get("firstIndexDate") or "未给出") + "｜" + line(kind or "类型待核") + "｜" + level,
                   "- " + authors + "｜" + flags + "｜匹配分 " + str(e["score"]),
                   "- 精读问题（不是论文结果）：" + " ".join(prompts or ["免疫信号由何种细胞产生？证据来自人、动物还是体外？"])]
    return "\n".join(chunks) + "\n"

def render_ris(entries):
    result = []
    for e in entries:
        p = e["paper"]
        date = p.get("firstPublicationDate") or ""
        rec = ["TY  - " + ("GEN" if p.get("source") == "PPR" else "JOUR"), "TI  - " + clean(p["title"])]
        for author in p.get("authorList", {}).get("author", []):
            name = clean(author.get("fullName") or author.get("collectiveName"))
            if author.get("lastName") and author.get("firstName"):
                name = clean(author["lastName"]) + ", " + clean(author["firstName"])
            if name:
                rec.append("AU  - " + name)
        if date:
            rec.append("PY  - " + date[:4])
        if p.get("journalInfo", {}).get("journal", {}).get("title"):
            rec.append("JO  - " + clean(p["journalInfo"]["journal"]["title"]))
        rec.extend("DO  - " + x[4:] for x in id_keys(p) if x.startswith("doi:"))
        rec += ["UR  - " + paper_url(p), "ER  - ", ""]
        result.extend(rec)
    return "\n".join(result) + ("\n" if result else "")

def atomic_write(path, content):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--source", choices=["auto","europe-pmc","pubmed"], default="auto")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--ris", type=Path)
    parser.add_argument("--state", type=Path, help="Optional persistent dedup; requires --out")
    parser.add_argument("--zotero", action="store_true", help="Check permissions without listing library items")
    args = parser.parse_args()
    if args.zotero:
        status = probe_zotero()
        print(json.dumps(status))
        return 0 if status["ok"] else 2
    if not (1 <= args.days <= 90 and 1 <= args.limit <= 50) or (args.state and not args.out):
        parser.error("Use --days 1..90, --limit 1..50, and --out if using --state.")
    targets = [p.resolve() for p in (args.out, args.ris, args.state) if p]
    if len(targets) != len(set(targets)) or args.config.resolve() in targets:
        parser.error("Output, RIS, state and config must be different files.")
    prior = set(json.loads(args.state.read_text(encoding="utf-8"))) if args.state and args.state.exists() else set()
    entries = [e for e in shortlist(json.loads(args.config.read_text(encoding="utf-8")), args.days, backend=args.source)
               if e["keys"].isdisjoint(prior)][:args.limit]
    report = render(entries)
    if args.out:
        atomic_write(args.out, report)
    else:
        print(report, end="")
    if args.ris:
        atomic_write(args.ris, render_ris(entries))
    if args.state:
        for e in entries:
            prior.update(e["keys"])
        atomic_write(args.state, json.dumps(sorted(prior), indent=2) + "\n")
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, ET.ParseError) as exc:
        print("Radar could not complete: " + str(exc), file=sys.stderr)
        raise SystemExit(1)
