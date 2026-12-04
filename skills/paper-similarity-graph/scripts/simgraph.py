#!/usr/bin/env python3
"""Similarity graph around one seed paper (co-citation + bibliographic coupling).

  build  SEED [--size 0] [--min-text 0.4] [--citers 400] [--out DIR] [--focus TEXT]
  render DIR [--out DIR/similarity-map.html]

Data: OpenAlex (backbone; OPENALEX_API_KEY recommended), Semantic Scholar
(fallback where OpenAlex is thin; --s2 merge|off), arXiv / Crossref / CORE
(reference backfill and full text). Text similarity: Haiku through the
`claude` CLI (--no-read to skip). Keys: env vars or ~/.config/simgraph/keys.
Standard library only (pdftotext optional).
"""
import argparse, hashlib, html, json, math, os, random, re, shutil, subprocess, sys, tempfile, threading, time
import concurrent.futures as cf
import urllib.error, urllib.parse, urllib.request
from collections import Counter, defaultdict

OA = "https://api.openalex.org"
S2 = "https://api.semanticscholar.org/graph/v1"
KEYFILE = os.path.expanduser(os.environ.get("SIMGRAPH_KEYS", "~/.config/simgraph/keys"))


def _key(name):
    """Env var first, then a line like `export NAME=value` in ~/.config/simgraph/keys."""
    v = os.environ.get(name, "").strip()
    if v or not os.path.exists(KEYFILE):
        return v
    for line in open(KEYFILE, encoding="utf-8"):
        m = re.match(r"\s*(?:export\s+)?%s\s*=\s*(\S+)" % name, line)
        if m:
            v = m.group(1).strip("'\"")
            if v and "your-key" not in v:
                return v
    return ""


S2KEY = _key("S2_API_KEY")
OAKEY = _key("OPENALEX_API_KEY")
COREKEY = _key("CORE_API_KEY")
CORE_STATE = {"left": 60, "ok": True}
ELSKEY = _key("ELSEVIER_API_KEY")
ELS_STATE = {"ok": True, "full": 0, "abstract": 0}  # CORE allows about 150 requests per window: budget it per build
CACHE = os.path.expanduser(os.environ.get("SIMGRAPH_CACHE", "~/.cache/simgraph"))
TTL = 7 * 86400
GAP = {"api.openalex.org": 0.12, "api.semanticscholar.org": 1.2, "arxiv.org": 1.0, "api.crossref.org": 0.3, "api.core.ac.uk": 0.5, "api.elsevier.com": 0.15}
AXID = r"(\d{4}\.\d{4,5}|[a-z][a-z\-]+(?:\.[A-Z]{2})?/\d{7})"
HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "..", "assets", "template.html")
STATS, NOTES, _last = Counter(), [], {}
_plock = threading.Lock()
S2_STATE = {"ok": True, "fails": 0}
S2_USED = Counter()  # which OpenAlex gaps Semantic Scholar filled
# OpenAlex counts as "enough" at or above these; below them Semantic Scholar is asked.
ENOUGH = {"seed_refs": 25, "citers": 50, "extra": 20}
S2_MODE = {"mode": "fallback"}  # fallback: S2 only below ENOUGH (default); merge: always; off


def want_s2(what, have):
    """Ask Semantic Scholar? Always in merge mode, only when OpenAlex is thin in fallback mode."""
    if S2_MODE["mode"] == "off" or not S2_STATE["ok"]:
        return False
    return S2_MODE["mode"] == "merge" or have < ENOUGH.get(what, 1)
LIGHT = "id,doi,display_name,publication_year,cited_by_count,referenced_works"
FULL = LIGHT + ",authorships,primary_location,locations,abstract_inverted_index,type,related_works"


class RateLimited(Exception):
    pass


class BudgetExhausted(Exception):
    """OpenAlex free daily budget used up (long Retry-After) or key required."""


def log(*a):
    print(*a, file=sys.stderr, flush=True)


# ------------------------------------------------------------------ HTTP

def _cpath(key):
    h = hashlib.sha1(key.encode()).hexdigest()
    return os.path.join(CACHE, h[:2], h)


def fetch(url, body=None, tries=5, allow_404=False):
    ckey = re.sub(r"([?&])api_key=[^&]*&?", r"\1", url).rstrip("?&")  # same cache with or without a key
    key = ckey + "\n" + (json.dumps(body, sort_keys=True) if body is not None else "")
    p = _cpath(key)
    if os.path.exists(p) and time.time() - os.path.getmtime(p) < TTL:
        STATS["cached"] += 1
        data = open(p, "rb").read()
        return None if data == b"__404__" else data
    host = urllib.parse.urlparse(url).hostname
    headers = {"User-Agent": "paper-similarity-graph-skill/1.0"}
    if host == "api.semanticscholar.org" and S2KEY:
        headers["x-api-key"] = S2KEY
    if host == "api.core.ac.uk" and COREKEY:
        headers["Authorization"] = "Bearer " + COREKEY
    if host == "api.elsevier.com" and ELSKEY:
        headers["X-ELS-APIKey"] = ELSKEY
        headers["Accept"] = "text/xml"
    payload = None
    if body is not None:
        payload = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    # S2 without a key: give up quickly instead of stalling the build.
    if host == "api.semanticscholar.org" and not S2KEY:
        tries = 2
    delay = 3.0
    for attempt in range(tries):
        with _plock:  # reserve the next slot for this host (fetch runs in worker threads too)
            now = time.time()
            slot = max(now, _last.get(host, 0) + GAP.get(host, 1.0))
            _last[host] = slot
        if slot > now:
            time.sleep(slot - now)
        STATS[host] += 1
        try:
            req = urllib.request.Request(url, data=payload, headers=headers)
            with urllib.request.urlopen(req, timeout=60) as r:
                out = r.read()
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "wb").write(out)
            return out
        except urllib.error.HTTPError as e:
            if e.code == 404 and allow_404:
                os.makedirs(os.path.dirname(p), exist_ok=True)
                open(p, "wb").write(b"__404__")
                return None
            if e.code not in (429, 500, 502, 503, 504) or attempt + 1 == tries:
                if e.code in (429, 500, 502, 503, 504):
                    break
                raise
            ra = e.headers.get("Retry-After") or ""
            if e.code == 429 and host == "api.openalex.org" and ra.isdigit() and float(ra) > 120:
                raise BudgetExhausted("OpenAlex rate limit: retry after %.1f h" % (float(ra) / 3600))
            w = float(ra) if ra.isdigit() else delay + random.uniform(0, 1)
            log("  [%d from %s] waiting %.0fs" % (e.code, host, w))
        except (urllib.error.URLError, OSError) as e:
            if attempt + 1 == tries:
                break
            w = delay
            log("  [network] %s; retry in %.0fs" % (e, w))
        STATS["retries"] += 1
        time.sleep(w)
        delay = min(delay * 2, 40)
    raise RateLimited(host)


def oa(path, **params):
    global OAKEY
    if OAKEY:
        params["api_key"] = OAKEY
    q = urllib.parse.urlencode(params, safe=":|,")
    try:
        return json.loads(fetch("%s/%s%s" % (OA, path, "?" + q if q else ""), allow_404=True) or b"null")
    except urllib.error.HTTPError as e:
        if e.code == 401 and OAKEY:  # key not activated or mistyped: carry on with the free budget
            OAKEY = ""
            NOTES.append("OpenAlex rejected OPENALEX_API_KEY (401: key not found or not yet activated); "
                         "continued without a key.")
            log("  OpenAlex rejected the API key; continuing without it")
            params.pop("api_key", None)
            return oa(path, **params)
        raise


def s2(path, body=None, **params):
    """Semantic Scholar call (path under graph/v1, or a full URL). Disables itself after repeated
    rate-limit failures: two without a key, four with one."""
    if not S2_STATE["ok"]:
        return None
    q = urllib.parse.urlencode(params, safe=",")
    url = path if path.startswith("http") else "%s/%s" % (S2, path)
    try:
        raw = fetch("%s%s" % (url, "?" + q if q else ""), body=body, allow_404=True, tries=8 if S2KEY else 2)
        S2_STATE["fails"] = 0
        return json.loads(raw) if raw else None
    except (RateLimited, urllib.error.HTTPError) as e:
        S2_STATE["fails"] += 1
        if S2_STATE["fails"] >= (4 if S2KEY else 2):
            S2_STATE["ok"] = False
            NOTES.append("Semantic Scholar skipped for the rest of the build (HTTP 429 %s)." %
                         ("even with S2_API_KEY set: the key is being throttled" if S2KEY
                          else "without a key; set S2_API_KEY to include it"))
        return None


# ------------------------------------------------------------- OpenAlex

def short(wid):
    return wid.rsplit("/", 1)[-1] if wid else wid


def norm_title(t):
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def oa_batch(ids, select=LIGHT):
    """Fetch works by OpenAlex id, 50 per request."""
    out, ids = {}, [short(i) for i in ids if i]
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        r = oa("works", filter="openalex_id:" + "|".join(chunk), select=select, **{"per-page": 50})
        for w in (r or {}).get("results", []):
            out[short(w["id"])] = w
    return out


def oa_by_doi(dois, select=LIGHT):
    out, dois = {}, [d.lower() for d in dois if d]
    for i in range(0, len(dois), 50):
        r = oa("works", filter="doi:" + "|".join(dois[i:i + 50]), select=select, **{"per-page": 50})
        for w in (r or {}).get("results", []):
            out[(w.get("doi") or "").lower().replace("https://doi.org/", "")] = w
    return out


def oa_search_title(title, select=LIGHT, n=5):
    r = oa("works", search=title[:250], select=select, **{"per-page": n})
    return (r or {}).get("results", [])


def oa_citers(ids, n, select=LIGHT, mid=False):
    """Up to n works citing any of ids: half most-cited, half most-recent (plus, with mid=True,
    the next most-cited half)."""
    out = {}
    ids = [short(i) for i in ids]
    for i in range(0, len(ids), 50):
        f = "cites:" + "|".join(ids[i:i + 50])
        for sort in ("cited_by_count:desc", "publication_date:desc"):
            want, got, page = max(25, n // 2), 0, 1
            while got < want:
                per = min(200, want - got) if page == 1 else 200
                try:
                    r = oa("works", filter=f, sort=sort, select=select, page=page, **{"per-page": per}) or {}
                except urllib.error.HTTPError as e:
                    if e.code in (401, 403) and page > 1:  # deeper paging may need a key
                        NOTES.append("OpenAlex refused page %d without a key; citer sample kept at %d per query." % (page, got))
                        break
                    raise
                res = r.get("results", [])
                for w in res[:want - got]:
                    out[short(w["id"])] = w
                got += len(res)
                if len(res) < per:
                    break
                page += 1
        # mid-cited slice: the next most-cited citers below the most-cited ones, via a filter
        # instead of paging (page 2+ needs a key). Catches well-known follow-ups that are
        # neither top-cited nor brand new.
        top = [w.get("cited_by_count") or 0 for w in out.values()]
        if mid and top:
            cmin = min(sorted(top, reverse=True)[:max(25, n // 2)])
            if cmin > 1:
                r = oa("works", filter=f + ",cited_by_count:<%d" % cmin, sort="cited_by_count:desc",
                       select=select, **{"per-page": min(200, max(25, n // 2))}) or {}
                for w in r.get("results", []):
                    out[short(w["id"])] = w
    return out


def abstract(w):
    inv = w.get("abstract_inverted_index") or {}
    pos = {}
    for word, ps in inv.items():
        for p in ps:
            pos[p] = word
    return " ".join(pos[k] for k in sorted(pos))


def arxiv_of(w):
    doi = (w.get("doi") or "").lower()
    m = re.search(r"10\.48550/arxiv\.(.+)$", doi)
    if m:
        return m.group(1)
    for loc in w.get("locations") or []:
        u = (loc or {}).get("landing_page_url") or ""
        m = re.search(r"arxiv\.org/(?:abs|pdf)/" + AXID, u)
        if m:
            return m.group(1)
    return None


# ---------------------------------------------------------------- seed

def parse_seed(s):
    s = s.strip()
    m = re.search(r"arxiv\.org/(?:abs|pdf|html)/" + AXID, s) or re.fullmatch(r"(?:arxiv:)?" + AXID, s, re.I)
    if m:
        return "arxiv", re.sub(r"v\d+$", "", m.group(1))
    m = re.search(r"(10\.\d{4,9}/[^\s?#]+)", s)
    if m:
        return "doi", m.group(1).rstrip(".")
    m = re.search(r"(?:openalex\.org/)?(W\d{4,})$", s)
    if m:
        return "openalex", m.group(1)
    m = re.search(r"semanticscholar\.org/paper/(?:[^/]+/)?([0-9a-f]{40})", s)
    if m:
        return "s2", m.group(1)
    return "title", s


def resolve_seed(s):
    kind, val = parse_seed(s)
    w, ax = None, None
    if kind == "arxiv":
        ax = val
        w = oa("works/doi:10.48550/arXiv.%s" % val, select=FULL)
        if not w:
            meta = fetch("https://export.arxiv.org/api/query?id_list=%s" % val, allow_404=True) or b""
            t = re.findall(r"<title>(.*?)</title>", meta.decode("utf-8", "replace"), re.S)
            if len(t) > 1:
                kind, val = "title", " ".join(t[1].split())
    elif kind == "doi":
        w = oa("works/doi:%s" % val, select=FULL)
    elif kind == "openalex":
        w = oa("works/%s" % val, select=FULL)
    elif kind == "s2":
        p = s2("paper/%s" % val, fields="title,externalIds")
        if p:
            ext = p.get("externalIds") or {}
            if ext.get("DOI"):
                w = oa("works/doi:%s" % ext["DOI"], select=FULL)
            if not w:
                kind, val = "title", p.get("title", "")
    if not w and kind == "title":
        hits = oa_search_title(val, select=FULL)
        exact = [h for h in hits if norm_title(h["display_name"]) == norm_title(val)]
        w = (exact or hits or [None])[0]
    if not w:
        sys.exit("Could not resolve the seed paper: %s" % s)
    return w, ax or arxiv_of(w)


def versions_of(seed):
    """Other OpenAlex records of the same paper (preprint vs published)."""
    t = norm_title(seed["display_name"])
    if len(t) < 15:
        return []
    out = []
    for h in oa_search_title(seed["display_name"], select=FULL, n=8):
        if short(h["id"]) != short(seed["id"]) and norm_title(h["display_name"]) == t:
            if not seed.get("publication_year") or not h.get("publication_year") or \
                    abs(h["publication_year"] - seed["publication_year"]) <= 2:
                out.append(h)
    return out


def arxiv_bib(aid):
    """arXiv ids, DOIs and titles from the seed's arXiv HTML bibliography."""
    raw = fetch("https://arxiv.org/html/%s" % aid, allow_404=True)
    if not raw:
        return [], [], []
    t = raw.decode("utf-8", "replace")
    axs, dois, titles = set(), set(), []
    for m in re.finditer(r'<li[^>]*id="bib\.bib\d+"[^>]*>(.*?)</li>', t, re.S):
        inner = m.group(1)
        a = re.search(r"(?:arxiv\s*(?:preprint)?\s*:?\s*(?:abs/)?|arxiv\.org/(?:abs|pdf)/)" + AXID, inner, re.I)
        d = re.search(r"(?:doi\.org/|doi:\s*)(10\.\d{4,9}/[^\s\"<>]+)", inner, re.I)
        if a and a.group(1) != aid:
            axs.add(re.sub(r"v\d+$", "", a.group(1)))
        elif d:
            dois.add(d.group(1).rstrip(".,"))
        else:
            blocks = [re.sub(r"<[^>]+>", " ", b) for b in inner.split('<span class="ltx_bibblock">')[1:]]
            if len(blocks) > 1:
                tt = html.unescape(" ".join(blocks[1].split())).strip(" .,")
                if len(tt) > 15:
                    titles.append(tt)
    return sorted(axs), sorted(dois), titles


def s2_dois(papers):
    """DOIs (arXiv ones as 10.48550/arxiv.X) of S2 paper dicts that carry externalIds."""
    dois = []
    for p in papers:
        ext = (p or {}).get("externalIds") or {}
        if ext.get("DOI"):
            dois.append(ext["DOI"])
        elif ext.get("ArXiv"):
            dois.append("10.48550/arxiv." + ext["ArXiv"])
    return dois


def s2_to_oa(papers, select=LIGHT):
    """Map S2 paper dicts (with externalIds) to OpenAlex records via DOI: {id: work}."""
    return {short(w["id"]): w for w in oa_by_doi(s2_dois(papers), select=select).values()}


def s2_ids_to_oa(papers):
    return set(s2_to_oa(papers))


def s2_key_of(w):
    """S2 lookup id for an OpenAlex work: arXiv id first, else DOI."""
    ax = arxiv_of(w)
    doi = (w.get("doi") or "").replace("https://doi.org/", "")
    return ("arXiv:" + ax) if ax else ("DOI:" + doi) if doi else None


def s2_batch(keys, fields, n=100):
    """POST paper/batch in chunks; returns a list aligned with keys (None where unknown)."""
    out = []
    for i in range(0, len(keys), n):
        part = keys[i:i + n]
        r = s2("paper/batch", body={"ids": part}, fields=fields)
        out += r if isinstance(r, list) and len(r) == len(part) else [None] * len(part)
    return out


# ------------------------------------------------- extra candidates

def oa_semantic(text, n=50, select=LIGHT):
    """OpenAlex embedding search ($0.001 per query, works without a key)."""
    q = text[:1400].rsplit(" ", 1)[0] if len(text) > 1400 else text  # API limit: 1500 characters
    try:
        r = oa("works", **{"search.semantic": q, "select": select, "per-page": min(n, 50)})
    except urllib.error.HTTPError as e:
        NOTES.append("OpenAlex semantic search failed (HTTP %d); skipped." % e.code)
        return {}
    return {short(w["id"]): w for w in (r or {}).get("results", [])}


def crossref_refs(doi):
    """DOIs in a work's Crossref reference list (no key needed)."""
    raw = fetch("https://api.crossref.org/works/%s" % urllib.parse.quote(doi), allow_404=True)
    if not raw:
        return []
    try:
        return [x["DOI"] for x in json.loads(raw)["message"].get("reference", []) if x.get("DOI")]
    except (ValueError, KeyError):
        return []


def backfill_refs(w):
    """OpenAlex ids of a work's references from its arXiv HTML bibliography or Crossref."""
    ax, doi = arxiv_of(w), (w.get("doi") or "").replace("https://doi.org/", "")
    dois, how = [], ""
    if ax:
        axs, ds, _ = arxiv_bib(ax)
        dois, how = ["10.48550/arxiv." + x for x in axs] + ds, "arxiv"
    if not dois and doi and not doi.lower().startswith("10.48550/"):
        dois, how = crossref_refs(doi), "crossref"
    if not dois:
        return [], ""
    return sorted({short(x["id"]) for x in oa_by_doi(dois).values()}), how


# ------------------------------------------------- reading with a small model

LLM = {"model": "claude-haiku-5-5", "jobs": 8, "cost": 0.0, "calls": 0, "cached": 0, "failed": 0}
_llock = threading.Lock()
CARD_SYS = ("You read research papers and write short, factual paper cards for a literature map. "
            "Use only what the text says. Reply only with the requested JSON.")
CARD_SCHEMA = {"type": "object", "properties": {
    "one_line": {"type": "string", "description": "what the paper does, at most 25 words"},
    "problem": {"type": "string", "description": "the problem addressed, 1-2 sentences"},
    "approach": {"type": "string", "description": "the method: model, algorithm, key idea, 2-3 sentences"},
    "setting": {"type": "string", "description": "inputs and outputs, domain or embodiment, training data"},
    "evaluation": {"type": "string", "description": "tasks, benchmarks, baselines, main result"},
    "kind": {"type": "string", "enum": ["method", "model", "dataset", "benchmark", "survey", "system",
                                        "analysis", "theory", "tool", "position"]},
    "terms": {"type": "array", "items": {"type": "string"}, "description": "5-10 key technical terms"}},
    "required": ["one_line", "problem", "approach", "setting", "evaluation", "kind", "terms"]}
SIM_SYS = ("You judge how similar research papers are, the way a researcher looking for related work would. "
           "Reply only with the requested JSON.")
SIM_SCHEMA = {"type": "object", "properties": {"scores": {"type": "array", "items": {
    "type": "object", "properties": {"id": {"type": "string"}, "score": {"type": "integer"},
                                     "why": {"type": "string"}}, "required": ["id", "score", "why"]}}},
    "required": ["scores"]}
RUBRIC = """Score each candidate 0-100 for similarity to the reference paper:
90-100 same problem and the same kind of approach (direct competitor, extension or near-duplicate)
70-89  same problem with a different approach, or the same approach on a closely related problem
40-69  same research area; shares a key component, dataset, benchmark or setting
15-39  loosely related, same broad field
0-14   unrelated, or only a generic tool or resource in common
"why": at most 15 words, naming what they share or how they differ."""


def llm_json(system, prompt, schema, timeout=300):
    """One structured call to a small Claude model through the local `claude` CLI (the user's
    Claude Code login; no API key). Results are cached forever by request content."""
    key = "llm\n" + LLM["model"] + "\n" + system + "\n" + json.dumps(schema, sort_keys=True) + "\n" + prompt
    p = _cpath(key)
    if os.path.exists(p):
        with _llock:
            LLM["cached"] += 1
        return json.load(open(p))
    cmd = [LLM["bin"], "-p", "--model", LLM["model"], "--output-format", "json", "--tools", "",
           "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence",
           "--system-prompt", system, "--json-schema", json.dumps(schema)]
    for _ in range(2):
        try:
            r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout)
            out = json.loads(r.stdout or "{}")
        except (subprocess.TimeoutExpired, ValueError, OSError):
            continue
        with _llock:
            LLM["calls"] += 1
            LLM["cost"] += out.get("total_cost_usd") or 0
        so = out.get("structured_output")
        if isinstance(so, dict):
            os.makedirs(os.path.dirname(p), exist_ok=True)
            json.dump(so, open(p, "w"))
            return so
    with _llock:
        LLM["failed"] += 1
    return None


def html_text(raw):
    t = raw.decode("utf-8", "replace")
    if "ltx_document" not in t and "ltx_page_main" not in t:
        return ""  # arXiv's "no HTML for this paper" page, not a rendered paper
    t = re.sub(r"<(script|style|math|nav|header|footer)\b.*?</\1>", " ", t, flags=re.S | re.I)
    t = re.sub(r'<section[^>]*class="ltx_bibliography.*', " ", t, flags=re.S)  # drop references
    t = re.sub(r"<(?:p|div|h\d|li|tr|br)\b[^>]*>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n", t)).strip()


def pdf_text(raw):
    if not raw or not raw[:5] == b"%PDF-" or not shutil.which("pdftotext"):
        return ""
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "p.pdf")
        open(f, "wb").write(raw)
        try:
            r = subprocess.run(["pdftotext", "-q", "-enc", "UTF-8", f, "-"], capture_output=True, timeout=90)
        except subprocess.TimeoutExpired:
            return ""
    t = r.stdout.decode("utf-8", "replace")
    m = list(re.finditer(r"\n\s*(References|REFERENCES|Bibliography)\s*\n", t))
    if m and m[-1].start() > len(t) * 0.5:
        t = t[:m[-1].start()]
    return re.sub(r"[ \t]+", " ", t).strip()


def core_text(doi):
    """CORE (open-access repositories): full text by DOI, or text from its repository PDF."""
    if not COREKEY or not doi or not CORE_STATE["ok"] or CORE_STATE["left"] <= 0:
        return ""
    CORE_STATE["left"] -= 1
    q = urllib.parse.quote('doi:"%s"' % doi)
    try:
        raw = fetch("https://api.core.ac.uk/v3/search/works?q=%s&limit=3" % q, allow_404=True, tries=1)
        res = json.loads(raw or b"{}").get("results") or []
    except Exception:
        if CORE_STATE["ok"]:
            CORE_STATE["ok"] = False
            NOTES.append("CORE stopped answering (rate limit); the remaining papers skipped CORE.")
        return ""
    for r in res:
        t = re.sub(r"[ \t]+", " ", r.get("fullText") or "").strip()
        if len(t) > 4000:
            return t
    for r in res:  # the API's own download (core.ac.uk/download links sit behind a bot check)
        if r.get("id"):
            try:
                t = pdf_text(fetch("https://api.core.ac.uk/v3/outputs/%s/download" % r["id"], allow_404=True, tries=2))
            except Exception:
                continue
            if len(t) > 4000:
                return t
    return ""


ELS_PREFIXES = ("10.1016/", "10.1006/", "10.1053/", "10.1067/", "10.1078/", "10.1054/", "10.1157/")


def elsevier_text(doi):
    """Elsevier Article Retrieval API. Full text when this machine's network is entitled (a subscribing
    campus); otherwise usually metadata with the abstract. Returns (text, "full" | "abstract" | "")."""
    if not ELSKEY or not ELS_STATE["ok"] or not doi.lower().startswith(ELS_PREFIXES):
        return "", ""
    try:
        raw = fetch("https://api.elsevier.com/content/article/doi/%s" % urllib.parse.quote(doi), allow_404=True, tries=2)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            ELS_STATE["ok"] = False
            NOTES.append("Elsevier API refused the key (HTTP %d); skipped." % e.code)
        return "", ""
    except Exception:
        return "", ""
    if not raw:
        return "", ""
    t = raw.decode("utf-8", "replace")
    body = re.search(r"<(?:\w+:)?originalText\b.*?>(.*)</(?:\w+:)?originalText>", t, re.S)
    if body:
        x = re.sub(r"<(?:\w+:)?(?:bibliography|tail)\b.*", " ", body.group(1), flags=re.S)  # drop references
        x = re.sub(r"[ \t]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()
        if len(x) > 4000:
            ELS_STATE["full"] += 1
            return x, "full"
    try:  # not entitled from this network: don't cache, so a later run on campus gets the full text
        os.remove(_cpath("https://api.elsevier.com/content/article/doi/%s\n" % urllib.parse.quote(doi)))
    except OSError:
        pass
    ab = re.search(r"<dc:description>(.*?)</dc:description>", t, re.S)
    if ab:
        x = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", ab.group(1))).split())
        if len(x) > 100:
            ELS_STATE["abstract"] += 1
            return x, "abstract"
    return "", ""


def full_text(w, maxc):
    """The paper's text: arXiv HTML, else an arXiv or open-access PDF, else CORE, else the abstract."""
    ax = arxiv_of(w)
    tries = []
    if ax:
        tries += [("arxiv-html", "https://arxiv.org/html/%s" % ax), ("pdf", "https://arxiv.org/pdf/%s" % ax)]
    if w.get("_s2pdf"):
        tries.append(("pdf", w["_s2pdf"]))
    for l in [w.get("primary_location") or {}] + (w.get("locations") or []):
        u = (l or {}).get("pdf_url")
        if u and "arxiv.org" not in u and len(tries) < 5:
            tries.append(("pdf", u))
    for how, u in tries:
        try:
            raw = fetch(u, allow_404=True, tries=2)
        except Exception:
            continue
        t = html_text(raw) if how == "arxiv-html" and raw else pdf_text(raw)
        if len(t) > 4000:
            return t[:maxc], how
    doi = (w.get("doi") or "").replace("https://doi.org/", "")
    els_abs = ""
    if doi:
        t, kind = elsevier_text(doi)
        if kind == "full":
            return t[:maxc], "elsevier"
        els_abs = t
    if doi and not doi.lower().startswith("10.48550/"):
        t = core_text(doi)
        if t:
            return t[:maxc], "core"
    ab = abstract(w) or els_abs or w.get("_s2abs") or ""
    if ab:
        return ab, "abstract"
    return w.get("display_name") or "", "title"  # no text anywhere (e.g. Elsevier, whose abstracts OpenAlex cannot show)


def card_text(k, c, w):
    c = c or {}
    return "%s (%s) [%s]\nProblem: %s\nApproach: %s\nSetting: %s\nEvaluation: %s\nTerms: %s" % (
        w.get("display_name") or k, w.get("publication_year") or "?", c.get("kind", "?"), c.get("problem", ""),
        c.get("approach", ""), c.get("setting", ""), c.get("evaluation", ""), ", ".join(c.get("terms") or []))


def read_papers(works, maxc):
    """Full text -> paper card, in parallel. works: {id: OpenAlex record with FULL fields}."""
    def one(k):
        w = works[k]
        t, how = full_text(w, maxc)
        if not t:
            return k, None, "none"
        prompt = "Title: %s\nYear: %s\nText source: %s\n\n<paper>\n%s\n</paper>\n\nWrite the paper card." % (
            w.get("display_name"), w.get("publication_year"),
            {"abstract": "abstract only", "title": "title only (no abstract or full text available); keep the card short and do not guess details"}.get(how, "full text"), t)
        return k, llm_json(CARD_SYS, prompt, CARD_SCHEMA), how
    cards, src = {}, {}
    with cf.ThreadPoolExecutor(LLM["jobs"]) as ex:
        for k, c, how in ex.map(one, list(works)):
            if c:
                cards[k], src[k] = c, how
    return cards, src


def score_many(tasks, cards, works, focus="", chunk=20):
    """Small-model similarity from paper cards. tasks: [(ref, [candidates])].
    Returns {(ref, cand): (score 0-1, why)}. All calls run in one thread pool."""
    jobs = []
    for ref, cands in tasks:
        for i in range(0, len(cands), chunk):
            part = cands[i:i + chunk]
            tag = {"c%d" % n: k for n, k in enumerate(part)}
            prompt = "Reference paper:\n%s\n\n%sCandidates:\n%s\n\n%s\nScore every candidate id: %s." % (
                card_text(ref, cards.get(ref), works.get(ref, {})),
                ("The reader cares most about: %s. Weigh similarity on that angle.\n\n" % focus) if focus else "",
                "\n\n".join("[%s] %s" % (t, card_text(k, cards.get(k), works.get(k, {}))) for t, k in tag.items()),
                RUBRIC, ", ".join(tag))
            jobs.append((ref, tag, prompt))
    out = {}
    with cf.ThreadPoolExecutor(LLM["jobs"]) as ex:
        for (ref, tag, _), r in zip(jobs, ex.map(lambda j: llm_json(SIM_SYS, j[2], SIM_SCHEMA), jobs)):
            for x in (r or {}).get("scores", []):
                k = tag.get(str(x.get("id", "")).strip("[] "))
                if k:
                    try:
                        sc = max(0, min(100, int(x.get("score") or 0))) / 100.0
                    except (TypeError, ValueError):
                        continue
                    out[(ref, k)] = (sc, (x.get("why") or "")[:160])
    return out


# -------------------------------------------------------------- graph

def tokens(s):
    stop = set("a an the of for and in on with to from by via is are we our using towards toward "
               "learning model models based approach method methods new study analysis".split())
    return [w for w in re.findall(r"[a-z][a-z0-9\-]{2,}", (s or "").lower()) if w not in stop]


def cosine(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / math.sqrt(len(a) * len(b))


def wcos(a, b):
    """Weighted cosine of two feature->weight dicts."""
    if not a or not b:
        return 0.0
    num = sum(a[f] * b[f] for f in a.keys() & b.keys())
    return num / math.sqrt(sum(v * v for v in a.values()) * sum(v * v for v in b.values()))


def louvain(nodes, w, seed_order=None):
    """Plain Louvain (modularity) on a weighted undirected graph. Deterministic."""
    comm = {n: n for n in nodes}
    adj = {n: dict(w.get(n, {})) for n in nodes}
    members = {n: [n] for n in nodes}
    while True:
        m2 = sum(sum(v.values()) for v in adj.values()) or 1.0
        k = {n: sum(adj[n].values()) for n in adj}
        tot = dict(k)
        c = {n: n for n in adj}
        moved, improved = True, False
        order = sorted(adj, key=str)
        while moved:
            moved = False
            for n in order:
                cn = c[n]
                tot[cn] -= k[n]
                links = defaultdict(float)
                for nb, wt in adj[n].items():
                    if nb != n:
                        links[c[nb]] += wt
                best, gain = cn, links.get(cn, 0) - tot[cn] * k[n] / m2
                for cc, lw in sorted(links.items(), key=lambda x: str(x[0])):
                    g = lw - tot[cc] * k[n] / m2
                    if g > gain + 1e-12:
                        best, gain = cc, g
                tot[best] += k[n]
                if best != cn:
                    c[n], moved, improved = best, True, True
        if not improved:
            break
        nadj = defaultdict(lambda: defaultdict(float))
        nmem = defaultdict(list)
        for n in adj:
            nmem[c[n]].extend(members[n])
            for nb, wt in adj[n].items():
                nadj[c[n]][c[nb]] += wt
        adj = {a: dict(b) for a, b in nadj.items()}
        members = dict(nmem)
    for cid, mem in members.items():
        for n in mem:
            comm[n] = cid
    return comm


def layout(nodes, edges, comm, iters=600):
    """Fruchterman-Reingold, deterministic start (communities on a circle)."""
    n = len(nodes)
    idx = {v: i for i, v in enumerate(nodes)}
    groups = sorted(set(comm.values()), key=str)
    gpos = {g: (math.cos(2 * math.pi * i / len(groups)), math.sin(2 * math.pi * i / len(groups)))
            for i, g in enumerate(groups)}
    rnd = random.Random(7)
    pos = [[gpos[comm[v]][0] * (0.0 if comm[v] == -1 else 0.6) + rnd.uniform(-.15, .15),
            gpos[comm[v]][1] * (0.0 if comm[v] == -1 else 0.6) + rnd.uniform(-.15, .15)] for v in nodes]
    kk = math.sqrt(4.0 / max(n, 1))
    E = [(idx[a], idx[b], wt) for a, b, wt in edges]
    t = 0.2
    for it in range(iters):
        disp = [[0.0, 0.0] for _ in range(n)]
        for i in range(n):
            for j in range(i + 1, n):
                dx, dy = pos[i][0] - pos[j][0], pos[i][1] - pos[j][1]
                d = math.hypot(dx, dy) or 1e-4
                f = kk * kk / d
                disp[i][0] += dx / d * f; disp[i][1] += dy / d * f
                disp[j][0] -= dx / d * f; disp[j][1] -= dy / d * f
        for i, j, wt in E:
            dx, dy = pos[i][0] - pos[j][0], pos[i][1] - pos[j][1]
            d = math.hypot(dx, dy) or 1e-4
            f = d * d / kk * (0.3 + 2.0 * wt)
            disp[i][0] -= dx / d * f; disp[i][1] -= dy / d * f
            disp[j][0] += dx / d * f; disp[j][1] += dy / d * f
        for i in range(n):  # mild gravity keeps components together
            disp[i][0] -= pos[i][0] * 0.05; disp[i][1] -= pos[i][1] * 0.05
            d = math.hypot(*disp[i]) or 1e-9
            pos[i][0] += disp[i][0] / d * min(d, t)
            pos[i][1] += disp[i][1] / d * min(d, t)
        t = max(0.002, t * 0.992)
    xs, ys = [p[0] for p in pos], [p[1] for p in pos]
    sx, sy = (max(xs) - min(xs)) or 1, (max(ys) - min(ys)) or 1
    return {v: (round((pos[idx[v]][0] - min(xs)) / sx, 4), round((pos[idx[v]][1] - min(ys)) / sy, 4))
            for v in nodes}


# -------------------------------------------------------------- build

def cmd_build(a):
    t0 = time.time()
    seed, ax = resolve_seed(a.seed)
    sid = short(seed["id"])
    log("seed: %s (%s, %s) %s" % (seed["display_name"], seed.get("publication_year"), sid,
                                   "arXiv:" + ax if ax else ""))
    vers = versions_of(seed)
    vids = {short(v["id"]) for v in vers}
    if vers:
        log("  merged %d other version(s) of the seed: %s" % (len(vers), ", ".join(sorted(vids))))
    self_ids = {sid} | vids

    # ---- seed references: OpenAlex (all versions); Semantic Scholar, then arXiv HTML, only if that is thin
    refs0 = set(short(r) for r in seed.get("referenced_works") or [])
    for v in vers:
        refs0 |= {short(r) for r in v.get("referenced_works") or []}
    src = Counter({"openalex": len(refs0)})
    s2id = ("arXiv:" + ax) if ax else ("DOI:" + seed["doi"].replace("https://doi.org/", "")) if seed.get("doi") else None
    if s2id and want_s2("seed_refs", len(refs0)):
        r = s2("paper/%s" % s2id, fields="references.externalIds")
        if r:
            add = s2_ids_to_oa(r.get("references") or []) - refs0
            refs0 |= add
            src["semanticscholar"] = len(add)
            S2_USED["seed references"] += len(add)
    if ax and len(refs0) < ENOUGH["seed_refs"]:
        axs, dois, titles = arxiv_bib(ax)
        found = set()
        if axs:
            found |= {short(w["id"]) for w in oa_by_doi(["10.48550/arxiv." + x for x in axs]).values()}
        if dois:
            found |= {short(w["id"]) for w in oa_by_doi(dois).values()}
        for tt in titles[:60]:
            hits = oa_search_title(tt, n=3)
            ex = [h for h in hits if norm_title(h["display_name"]) == norm_title(tt)]
            if ex:
                found.add(short(ex[0]["id"]))
        found -= refs0
        refs0 |= found
        src["arxiv-html"] = len(found)
    refs0 -= self_ids
    log("  seed references: %d (%s)" % (len(refs0), ", ".join("%s %d" % kv for kv in src.items() if kv[1])))

    # ---- local corpus L: works whose reference lists we know
    L = {}
    citers = oa_citers(list(self_ids), a.citers, mid=True)
    if s2id and want_s2("citers", len(citers)):  # OpenAlex often lags on very new papers
        # Page through S2's citer list (it comes with citation counts) and add the most-cited citers
        # OpenAlex's sample missed: the mid-cited follow-ups between its most-cited and newest slices.
        got, off = [], 0
        while len(got) < 5 * a.citers:
            r = s2("paper/%s/citations" % s2id, fields="externalIds,citationCount", limit=1000, offset=off)
            rows = [x.get("citingPaper") for x in (r or {}).get("data") or [] if x.get("citingPaper")]
            got += rows
            if not r or r.get("next") is None or not rows:
                break
            off = r["next"]
        have = {(w.get("doi") or "").lower().replace("https://doi.org/", "") for w in citers.values()}
        got = [p for p in got if (s2_dois([p]) or [""])[0].lower() not in have]
        got.sort(key=lambda p: -(p.get("citationCount") or 0))
        extra = {k: w for k, w in s2_to_oa(got[:a.citers]).items() if k not in citers and k not in self_ids}
        citers.update(extra)
        S2_USED["seed citers"] += len(extra)
    for k in self_ids:
        citers.pop(k, None)
    L.update(citers)
    log("  seed citers sampled: %d (of %d)" % (len(citers), seed.get("cited_by_count") or 0))
    coupled = oa_citers(sorted(refs0), a.citers) if refs0 else {}
    for k in self_ids:
        coupled.pop(k, None)
    L.update(coupled)
    log("  works citing the seed's references: %d" % len(coupled))
    L[sid] = dict(seed, referenced_works=["https://openalex.org/" + r for r in refs0])

    def refs_of(w):
        # a citation of any version of the seed counts as a citation of the seed
        return {sid if short(r) in self_ids else short(r) for r in w.get("referenced_works") or []}

    # ---- candidate pool + cheap pre-score
    cocite = Counter()
    for k, w in citers.items():
        for r in refs_of(w):
            if r not in self_ids:
                cocite[r] += 1
    cheap = Counter()
    for r, c in cocite.items():
        cheap[r] += c
    for k, w in L.items():
        if k in self_ids:
            continue
        cheap[k] += len(refs_of(w) & refs0)
    for r in refs0:
        cheap[r] += 1
    for k in citers:
        cheap[k] += 1
    pool = [k for k, _ in cheap.most_common(a.pool) if k not in self_ids]
    missing = [k for k in pool if k not in L]
    if missing:
        L.update(oa_batch(missing))
    pool = [k for k in pool if k in L]  # ids OpenAlex no longer serves (merged works)
    log("  candidate pool: %d (fetched refs for %d)" % (len(pool), len(missing)))

    # ---- extra candidates that citations alone can miss: OpenAlex embedding search and related works
    found = {}
    if not a.no_semantic:
        q = seed["display_name"] + ". " + abstract(seed)
        for k, w in oa_semantic(q, a.semantic).items():
            if k not in self_ids:
                found.setdefault(k, "semantic search")
                L.setdefault(k, w)
        rel = {short(r) for v in [seed] + vers for r in v.get("related_works") or []} - self_ids
        for k in rel:
            found.setdefault(k, "OpenAlex related")
        need = [k for k in rel if k not in L]
        if need:
            L.update(oa_batch(need))
        if s2id and a.s2rec > 0 and want_s2("extra", len(found)):
            rr = s2("https://api.semanticscholar.org/recommendations/v1/papers/forpaper/%s" % s2id,
                    limit=min(a.s2rec, 500), fields="externalIds")
            for k, w in s2_to_oa((rr or {}).get("recommendedPapers") or []).items():
                if k not in self_ids:
                    found.setdefault(k, "S2 recommended")
                    L.setdefault(k, w)
                    S2_USED["recommended candidates"] += 1
    new_c = [k for k in found if k in L and k not in pool]
    pool += new_c
    if found:
        log("  extra candidates: %d from semantic search / related works (%d new to the pool)" % (len(found), len(new_c)))

    # ---- reference backfill: preprints often have no reference list in OpenAlex
    def refs_raw(k):
        return (L.get(k) or {}).get("referenced_works") or []
    empty = [k for k in pool if not refs_raw(k)][:a.backfill]
    nfill = Counter()
    if empty:
        def fill(k):
            try:
                return k, backfill_refs(L[k])
            except (RateLimited, urllib.error.HTTPError):
                return k, ([], "")
        with cf.ThreadPoolExecutor(4) as ex:
            for k, (ids, how) in ex.map(fill, empty):
                if ids:
                    L[k] = dict(L[k], referenced_works=["https://openalex.org/" + r for r in ids])
                    nfill[how] += 1
        empty = [k for k in empty if not refs_raw(k)]
    if empty and want_s2("refs", 0):  # whatever arXiv and Crossref could not fill
        keyed = [(k, s2_key_of(L[k])) for k in empty]
        keyed = [(k, x) for k, x in keyed if x]
        res = s2_batch([x for _, x in keyed], "references.externalIds", n=50)
        per = {k: s2_dois((r or {}).get("references") or []) for (k, _), r in zip(keyed, res)}
        alld = sorted({d.lower() for v in per.values() for d in v})
        d2o = {d: short(w["id"]) for d, w in oa_by_doi(alld).items()} if alld else {}
        for k, ds in per.items():
            ids = sorted({d2o[d.lower()] for d in ds if d.lower() in d2o})
            if ids:
                L[k] = dict(L[k], referenced_works=["https://openalex.org/" + r for r in ids])
                nfill["semanticscholar"] += 1
                S2_USED["candidate references"] += 1
        empty = [k for k in empty if not refs_raw(k)]
    if nfill or empty:
        log("  reference backfill: %d candidates got references (%s); %d still without" % (
            sum(nfill.values()), ", ".join("%s %d" % kv for kv in nfill.items()) or "none found",
            sum(1 for k in pool if not refs_raw(k))))

    # ---- feature sets: refs as r:, local citers as c:, self as r:
    citers_local = defaultdict(set)
    for k, w in L.items():
        for r in refs_of(w):
            citers_local[r].add(k)
    NL = max(len(L), 1)

    def idf_raw(x):  # a reference everybody cites (PDB, Adam, ResNet) says little
        return math.log(1 + NL / (1 + len(citers_local.get(x, ()))))

    # rescale so an average reference weighs 1, like one shared citer: keeps
    # coupling (shared refs) and co-citation (shared citers) in balance
    allr = {r for w in L.values() for r in refs_of(w)}
    mean_idf = sum(idf_raw(r) for r in allr) / (len(allr) or 1) or 1.0

    def idf(x):
        return idf_raw(x) / mean_idf

    def feats(k):
        w = L.get(k) or {}
        f = {"r" + r: idf(r) for r in refs_of(w)}
        f.update({"c" + c: 1.0 for c in citers_local.get(k, ())})
        f["r" + k] = idf(k)
        return f

    F = {k: feats(k) for k in pool + [sid]}
    prof = Counter(tokens(seed["display_name"] + " " + abstract(seed)))

    # focus / exclude look at title + abstract, so fetch abstracts for the pool
    focus_t = set(tokens(a.focus))
    excl = [x.strip().lower() for x in re.split(r"[,;]", a.exclude or "") if x.strip()]
    text = {k: (L.get(k) or {}).get("display_name") or "" for k in pool}
    if focus_t or excl:
        ab = oa_batch(pool, select="id,display_name,abstract_inverted_index")
        for k in pool:
            text[k] += " " + abstract(ab.get(k) or {})

    def topical(k):  # share of title words that also occur in the seed's title/abstract
        tk = set(tokens((L.get(k) or {}).get("display_name", "")))
        return sum(1 for x in tk if x in prof) / (len(tk) or 1)

    def focus_score(k):
        tk = set(tokens(text[k]))
        return sum(1 for x in focus_t if x in tk) / (len(focus_t) or 1)

    def excluded(k):  # title only: abstracts of on-topic papers often name what they compare against
        t = ((L.get(k) or {}).get("display_name") or "").lower()
        return any(re.search(r"(?<![a-z0-9])" + re.escape(x) + r"(?![a-z0-9])", t) for x in excl)

    cs, linked, nexcl = {}, set(), 0  # citation similarity to the seed
    for k in pool:
        if excl and excluded(k):
            nexcl += 1
            continue
        s = wcos(F[k], F[sid])
        s *= 0.7 + 0.3 * min(1.0, 2 * topical(k))  # mild: off-topic hubs (tools, generic LLMs) sink
        if focus_t:
            s *= 0.4 + 1.2 * focus_score(k)
        cs[k] = s
        if len(F[k].keys() & F[sid].keys()) >= 2:
            linked.add(k)
    if excl:
        log("  excluded %d candidates matching: %s" % (nexcl, ", ".join(excl)))
    by_cit = [k for k in sorted(cs, key=lambda k: -cs[k]) if k in linked]

    def same(t, u):
        return t == u or (min(len(t), len(u)) >= 25 and (t.startswith(u) or u.startswith(t)))

    # ---- read the strongest candidates with a small model and score text similarity from the full papers
    cards, rsrc, ts, sim0, W = {}, {}, {}, {}, {}
    tw = 0.0
    reading = bool(not a.no_read and a.read > 0 and LLM.get("bin"))
    if not a.no_read and a.read > 0 and not LLM.get("bin"):
        NOTES.append("`claude` CLI not found: text similarity skipped, ranking uses citations only.")
    if reading:
        t1 = time.time()
        bysrc = defaultdict(list)
        for k in found:
            if k in cs and k not in linked:
                bysrc[found[k]].append(k)
        extra_order = []
        while any(bysrc.values()) and len(extra_order) < a.read // 3:  # each source gets a fair share
            for v in bysrc.values():
                if v and len(extra_order) < a.read // 3:
                    extra_order.append(v.pop(0))
        R, seen_t = [], [norm_title(seed["display_name"])]
        for k in by_cit[:a.read - len(extra_order)] + extra_order + by_cit[a.read - len(extra_order):]:
            t = norm_title(L[k].get("display_name"))
            if not t or k in R or any(same(t, u) for u in seen_t):
                continue
            seen_t.append(t)
            R.append(k)
            if len(R) >= a.read:
                break
        W = oa_batch(R, select=FULL)
        W[sid] = seed
        bare = [k for k in [sid] + R if k in W and not abstract(W[k]) and not arxiv_of(W[k]) and s2_key_of(W[k])]
        if bare and S2_STATE["ok"] and S2_MODE["mode"] != "off":  # OpenAlex has no abstract: ask Semantic Scholar
            for k, r in zip(bare, s2_batch([s2_key_of(W[k]) for k in bare], "abstract,tldr")):
                t = (r or {}).get("abstract") or ((r or {}).get("tldr") or {}).get("text")
                if t:
                    W[k] = dict(W[k], _s2abs=t)
                    S2_USED["abstracts"] += 1
        if want_s2("pdf", 0):  # Semantic Scholar knows open PDFs OpenAlex lacks
            def has_pdf(w):
                return arxiv_of(w) or any((l or {}).get("pdf_url")
                                          for l in [w.get("primary_location") or {}] + (w.get("locations") or []))
            ks = [k for k in [sid] + R if k in W and not arxiv_of(W[k]) and s2_key_of(W[k])
                  and (S2_MODE["mode"] == "merge" or not has_pdf(W[k]))]
            for k, r in zip(ks, s2_batch([s2_key_of(W[k]) for k in ks], "openAccessPdf")):
                u = ((r or {}).get("openAccessPdf") or {}).get("url")
                if u:
                    W[k] = dict(W[k], _s2pdf=u)
                    S2_USED["open PDFs"] += 1
        log("  reading %d papers + the seed with %s (%d parallel)..." % (len(R), LLM["model"], LLM["jobs"]))
        cards, rsrc = read_papers({k: W[k] for k in [sid] + R if k in W}, a.read_chars)
        if sid not in cards:
            NOTES.append("The model could not read the seed paper; ranking uses citations only.")
            reading = False
    if reading:
        R = [k for k in R if k in cards]
        ts = {k: v for (_, k), v in score_many([(sid, R)], cards, W, a.focus).items()}
        cmax = max([cs[k] for k in R] + [1e-9])
        tw = a.text_weight
        for k in R:
            if k in ts:
                sim0[k] = (1 - tw) * cs[k] / cmax + tw * ts[k][0]
        log("  read %d (full text %d, abstract only %d, title only %d); scored %d against the seed in %.0fs, $%.3f" % (
            len(R), sum(1 for k in R if rsrc.get(k) not in ("abstract", "title")),
            sum(1 for k in R if rsrc.get(k) == "abstract"), sum(1 for k in R if rsrc.get(k) == "title"),
            len(ts), time.time() - t1, LLM["cost"]))
        ranked = sorted(sim0, key=lambda k: -sim0[k])
        cmx = max([cs[k] for k in by_cit] + [1e-9])
        for k in by_cit:  # unread candidates rank after every read one
            if k not in sim0:
                sim0[k] = (1 - tw) * cs[k] / cmx * 0.5
                ranked.append(k)
    else:
        sim0 = {k: cs[k] for k in by_cit}
        ranked = list(by_cit)

    # collapse duplicate records (same title, or one title extends the other), then cut to size.
    # With --min-text, every paper the model read and scored at or above it is kept (the
    # "passes" test); --size then only caps the count, and --size 0 means no cap.
    gate = a.min_text > 0 and reading
    if a.min_text > 0 and not reading and a.size <= 0:
        NOTES.append("--min-text needs model reading; fell back to the top %d by citation similarity." % (a.size or 40))
    cap = a.size if a.size > 0 else (10 ** 9 if gate else 40)
    seen, kept, failed = [norm_title(seed["display_name"])], [], 0
    for k in ranked:
        if gate and (k not in ts or ts[k][0] < a.min_text):
            failed += k in ts
            continue
        t = norm_title(L[k].get("display_name"))
        if t and any(same(t, u) for u in seen):
            continue
        seen.append(t)
        kept.append(k)
        if len(kept) >= cap:
            break
    nodes = [sid] + kept
    if gate:
        log("  kept %d papers whose model score is >= %.2f (%d read papers scored lower)" % (len(kept), a.min_text, failed))
        NOTES.append("Graph = every read paper with text similarity >= %.2f%s: %d passed, %d scored lower." % (
            a.min_text, "" if a.size <= 0 else " (capped at %d)" % a.size, len(kept), failed))
    else:
        log("  kept %d papers by similarity to the seed" % len(kept))

    # ---- edges: pairwise similarity, sparsified to top-k per node
    C = {}
    for i, x in enumerate(nodes):
        for y in nodes[i + 1:]:
            C[(x, y)] = wcos(F[x], F[y])
    PT = {}  # text similarity between graph papers, from their cards
    if reading:
        t1 = time.time()
        rd = [k for k in nodes if k in cards]
        tasks = [(x, rd[i + 1:]) for i, x in enumerate(rd) if x != sid and rd[i + 1:]]
        PT = score_many(tasks, cards, W, a.focus)
        for k, v in ts.items():
            PT[(sid, k)] = v
        log("  scored %d paper pairs in %.0fs (total model cost $%.3f)" % (len(PT), time.time() - t1, LLM["cost"]))
    cmax = max(list(C.values()) + [1e-9])
    S = {}
    for (x, y), c in C.items():
        t = PT.get((x, y)) or PT.get((y, x))
        s = (1 - tw) * c / cmax + tw * t[0] if t else c / cmax * ((1 - tw) if reading else 1)
        if s > 0:
            S[(x, y)] = s
    nbr = defaultdict(list)
    for (x, y), s in S.items():
        nbr[x].append((s, y)); nbr[y].append((s, x))
    E = {}
    for x in nodes:
        for s, y in sorted(nbr[x], reverse=True)[:a.k]:
            E[tuple(sorted((x, y)))] = s
    W = defaultdict(dict)
    for (x, y), s in E.items():
        W[x][y] = W[y][x] = s
    comm = louvain(nodes, W)
    cids = {c: i for i, c in enumerate(sorted(set(comm.values()),
                                              key=lambda c: -sum(1 for v in comm.values() if v == c)))}
    comm = {n: cids[c] for n, c in comm.items()}
    pos = layout(nodes, [(x, y, s) for (x, y), s in E.items()], comm)

    # ---- prior / derivative works
    kset = set(nodes)
    prior_c = Counter()
    for k in nodes:
        for r in refs_of(L.get(k) or {}):
            if r not in kset and r not in self_ids:
                prior_c[r] += 1
    deriv_c = Counter()
    for k, w in L.items():
        if k in kset or k in self_ids:
            continue
        n = len(refs_of(w) & kset)
        if n:
            deriv_c[k] = n
    prior = [(k, c) for k, c in prior_c.most_common(a.side) if c >= 3]
    deriv = [(k, c) for k, c in deriv_c.most_common(a.side) if c >= 3]
    # which graph papers each side work connects to (the map highlights them)
    plinks = {r: [k for k in nodes if r in refs_of(L.get(k) or {})] for r, _ in prior}
    dlinks = {k: sorted(refs_of(L[k]) & kset) for k, _ in deriv}

    # ---- full metadata for everything shown
    show = nodes + [k for k, _ in prior] + [k for k, _ in deriv]
    meta = oa_batch([k for k in show if k != sid], select=FULL)
    meta[sid] = seed
    yrs = [w.get("publication_year") for w in [seed] + vers if w.get("publication_year")]
    m = re.match(r"(\d{2})(\d{2})\.\d{4,5}$", ax or "")
    if m:  # new-style arXiv id: YYMM of first submission
        yrs.append(2000 + int(m.group(1)))
    if yrs:  # show the first appearance (usually the preprint), not the venue year
        meta[sid] = seed = dict(seed, publication_year=min(yrs))

    ntitles = [norm_title((meta.get(k) or L.get(k) or {}).get("display_name")) for k in nodes]
    prior = [(k, c) for k, c in prior
             if not any(same(norm_title((meta.get(k) or {}).get("display_name")), u) for u in ntitles)]
    deriv = [(k, c) for k, c in deriv
             if not any(same(norm_title((meta.get(k) or {}).get("display_name")), u) for u in ntitles)]

    def dedupe(lst):
        out, seen_t = [], []
        for k, c in lst:
            t = norm_title((meta.get(k) or {}).get("display_name"))
            if t and any(same(t, u) for u in seen_t):
                continue
            seen_t.append(t)
            out.append((k, c))
        return out
    prior, deriv = dedupe(prior), dedupe(deriv)
    tldr = {}
    bare = [k for k in show if S2_MODE["mode"] == "merge" or (not abstract(meta.get(k) or {}) and k not in cards)]
    if want_s2("tldr", 0) and bare:
        dois = {k: (meta.get(k, {}).get("doi") or "").replace("https://doi.org/", "") for k in bare}
        ids = [("DOI:" + d) if d else None for d in dois.values()]
        keys = [k for k, i in zip(dois, ids) if i]
        r = s2("paper/batch", body={"ids": [i for i in ids if i]}, fields="tldr")
        if r:
            for k, p in zip(keys, r):
                if p and p.get("tldr"):
                    tldr[k] = p["tldr"].get("text")
                    S2_USED["TLDRs"] += 1

    # citation relation to the seed, by id and (for split OpenAlex records) by title
    reft = {norm_title(w.get("display_name")) for w in oa_batch(sorted(refs0), select="id,display_name").values()}
    seedt = norm_title(seed["display_name"])

    def relation(k):
        w = meta.get(k) or L.get(k) or {}
        t = norm_title(w.get("display_name"))
        by_seed = k in refs0 or (len(t) >= 20 and any(t == u or (min(len(t), len(u)) >= 25 and
                                                     (t.startswith(u) or u.startswith(t))) for u in reft))
        rs = {short(r) for r in (w.get("referenced_works") or (L.get(k) or {}).get("referenced_works") or [])}
        cites = k in citers or bool(rs & self_ids)
        if not cites and not rs and k not in L:
            return "cited by seed" if by_seed else "unknown"
        return "both" if cites and by_seed else "cites seed" if cites else "cited by seed" if by_seed else "none"

    def rec(k, role, extra=None):
        w = meta.get(k) or L.get(k) or {}
        au = [x["author"]["display_name"] for x in (w.get("authorships") or [])[:4] if x.get("author")]
        if len(w.get("authorships") or []) > 4:
            au.append("et al.")
        venue = ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or ""
        pdf = next((l.get("pdf_url") for l in [w.get("primary_location") or {}] + (w.get("locations") or [])
                    if l and l.get("pdf_url")), "")
        full = [x["author"]["display_name"] for x in (w.get("authorships") or [])[:40] if x.get("author")]
        d = {"id": k, "role": role, "title": w.get("display_name") or k,
             "year": w.get("publication_year"), "cites": w.get("cited_by_count") or 0,
             "authors": ", ".join(au), "venue": venue, "pdf": pdf or "", "type": w.get("type") or "",
             "authors_full": full,
             "doi": (w.get("doi") or "").replace("https://doi.org/", ""),
             "arxiv": arxiv_of(w), "abstract": abstract(w)[:1200], "tldr": tldr.get(k, ""),
             "rel": "seed" if k == sid else relation(k), "topic": 1.0 if k == sid else round(sum(1 for x in set(tokens(w.get("display_name"))) if x in prof) / (len(set(tokens(w.get("display_name")))) or 1), 2)}
        d.update(extra or {})
        return d

    graph = {
        "seed": sid, "nodes": [rec(k, "seed" if k == sid else "node",
                                    {"x": pos[k][0], "y": pos[k][1], "group": comm[k],
                                     "sim": 1.0 if k == sid else round(sim0.get(k, 0), 4),
                                     "sim_cit": round(cs.get(k, 0), 4),
                                     "sim_text": ts[k][0] if k in ts else None,
                                     "why": ts[k][1] if k in ts else "",
                                     "card": cards.get(k), "read": rsrc.get(k, ""),
                                     "found": found.get(k, "")})
                               for k in nodes],
        "edges": [{"a": x, "b": y, "w": round(s, 4)} for (x, y), s in E.items()],
        "prior": [rec(k, "prior", {"count": c, "links": plinks.get(k, [])}) for k, c in prior],
        "derivative": [rec(k, "derivative", {"count": c, "links": dlinks.get(k, [])}) for k, c in deriv],
        "stats": {"seed_refs": len(refs0), "citers": len(citers), "coupled": len(coupled),
                  "corpus": len(L), "pool": len(pool), "sources": dict(src),
                  "s2": S2_STATE["ok"], "seconds": round(time.time() - t0, 1),
                  "extra": dict(Counter(found.values())), "backfill": dict(nfill), "s2_used": dict(S2_USED),
                  "elsevier": {"full": ELS_STATE["full"], "abstract": ELS_STATE["abstract"]} if ELSKEY else None,
                  "llm": {"model": LLM["model"], "text_weight": tw, "read": len(rsrc),
                          "full_text": sum(1 for v in rsrc.values() if v not in ("abstract", "title")),
                          "title_only": sum(1 for v in rsrc.values() if v == "title"),
                          "calls": LLM["calls"], "cached": LLM["cached"], "failed": LLM["failed"],
                          "cost_usd": round(LLM["cost"], 4)} if reading else None,
                  "args": {k: getattr(a, k) for k in ("seed", "size", "citers", "pool", "k", "side", "focus", "exclude",
                                                       "read", "text_weight")}},
        "notes": NOTES,
    }
    out = a.out or os.path.join(os.getcwd(), "simgraph-" + sid)
    os.makedirs(out, exist_ok=True)
    json.dump(graph, open(os.path.join(out, "graph.json"), "w"), ensure_ascii=False, indent=1)
    write_tsv(graph, os.path.join(out, "nodes.tsv"), seed)
    log("requests: %s | cache hits %d | %.0fs" % (
        ", ".join("%s %d" % (h, STATS[h]) for h in GAP if STATS[h]) or "none",
        STATS["cached"], time.time() - t0))
    for n in NOTES:
        log("note: " + n)
    print(os.path.join(out, "nodes.tsv"))


def write_tsv(g, path, seed):
    pid = {n["id"]: "p%d" % i for i, n in enumerate(g["nodes"])}
    for j, n in enumerate(g["prior"]):
        pid[n["id"]] = "a%d" % (j + 1)
    for j, n in enumerate(g["derivative"]):
        pid[n["id"]] = "d%d" % (j + 1)
    deg = Counter()
    for e in g["edges"]:
        deg[e["a"]] += 1; deg[e["b"]] += 1
    L = ["# SEED p0: %s (%s)" % (seed["display_name"], seed.get("publication_year")),
         "# ABSTRACT: " + (abstract(seed)[:1500] or "(none)"),
         "# columns: pid  auto_group  year  cites  sim_to_seed  text_sim  degree  relation  topic  title | summary",
         "# sim_to_seed blends citation and model text similarity; text_sim = the small model's 0-1 score from the full paper (- = not read);",
         "# summary = the model's one-line paper card when read (via semantic search / OpenAlex related = found outside the citation graph).",
         "# relation = direct citation link to the seed (none = similar without citing either way);",
         "# topic = share of title words found in the seed's title/abstract (near 0 often means a generic tool or hub).",
         "# auto groups come from Louvain on the similarity graph; rename, merge or move papers freely."]
    by = defaultdict(list)
    for n in g["nodes"]:
        by[n["group"]].append(n)
    for gi in sorted(by):
        L.append("## auto group %d (%d papers)" % (gi, len(by[gi])))
        for n in sorted(by[gi], key=lambda n: -n["sim"]):
            summ = ((n.get("card") or {}).get("one_line") or n["tldr"] or n["abstract"] or "")[:220]
            summ = summ.replace("\t", " ").replace("\n", " ") + (" (via %s)" % n["found"] if n.get("found") else "")
            tx = "-" if n.get("sim_text") is None else "%.2f" % n["sim_text"]
            L.append("%s\tg%d\t%s\t%d\t%.3f\t%s\t%d\t%s\t%.2f\t%s | %s" % (pid[n["id"]], gi, n["year"], n["cites"],
                     n["sim"], tx, deg[n["id"]], n["rel"], n["topic"], n["title"], summ))
    L.append("## prior works (cited by many graph papers; a=ancestor)")
    for n in g["prior"]:
        L.append("%s\t%s\t%d\tcited by %d graph papers\t%s\t%s" % (pid[n["id"]], n["year"], n["cites"], n["count"], n["rel"], n["title"]))
    L.append("## derivative works (cite many graph papers)")
    for n in g["derivative"]:
        L.append("%s\t%s\t%d\tcites %d graph papers\t%s\t%s" % (pid[n["id"]], n["year"], n["cites"], n["count"], n["rel"], n["title"]))
    open(path, "w").write("\n".join(L) + "\n")
    json.dump({v: k for k, v in pid.items()}, open(os.path.join(os.path.dirname(path), "pids.json"), "w"))


# -------------------------------------------------------------- render

def parse_clusters(path):
    """clusters.txt -> dict (see SKILL.md for the format)."""
    out = {"message": "", "narrative": [], "clusters": [], "drop": set(), "name": {},
           "note": {}, "read": []}
    cur = None
    for line in open(path, encoding="utf-8"):
        line = line.rstrip("\n")
        s = line.strip()
        if not s or s.startswith("#") and not s.startswith("##"):
            continue
        if s.startswith("##"):
            parts = [p.strip() for p in s[2:].split("|")]
            cur = {"key": parts[0], "label": parts[1] if len(parts) > 1 else parts[0],
                   "desc": parts[2] if len(parts) > 2 else "", "ids": []}
            out["clusters"].append(cur)
            continue
        m = re.match(r"(message|narrative|drop|name|note|read)\s*:\s*(.*)$", s)
        if m:
            k, v = m.groups()
            if k == "message":
                out["message"] = v
            elif k == "narrative":
                out["narrative"].append(v)
            elif k == "drop":
                out["drop"] |= set(re.findall(r"\b[pad]\d+\b", v))
            elif k == "read":
                out["read"] += re.findall(r"\b[pad]\d+\b", v)
            else:
                for part in v.split(";"):
                    if "=" in part:
                        a, b = part.split("=", 1)
                        out[k][a.strip()] = b.strip()
            continue
        if cur is not None:
            cur["ids"] += re.findall(r"\b[pad]\d+\b", s)
    return out


def cmd_render(a):
    d = a.dir
    g = json.load(open(os.path.join(d, "graph.json")))
    pids = json.load(open(os.path.join(d, "pids.json")))
    inv = {v: k for k, v in pids.items()}
    cpath = os.path.join(d, "clusters.txt")
    cl = parse_clusters(cpath) if os.path.exists(cpath) else None
    if cl:
        drop = {pids[p] for p in cl["drop"] if p in pids and p != "p0"}
        g["nodes"] = [n for n in g["nodes"] if n["id"] not in drop]
        g["edges"] = [e for e in g["edges"] if e["a"] not in drop and e["b"] not in drop]
        g["prior"] = [n for n in g["prior"] if n["id"] not in drop]
        g["derivative"] = [n for n in g["derivative"] if n["id"] not in drop]
        assign = {}
        for ci, c in enumerate(cl["clusters"]):
            for p in c["ids"]:
                if p in pids:
                    assign[pids[p]] = ci
        groups = []
        for ci, c in enumerate(cl["clusters"]):
            groups.append({"label": c["label"], "desc": c["desc"]})
        unassigned = [n for n in g["nodes"] if n["id"] not in assign and n["role"] != "seed"]
        if unassigned:
            groups.append({"label": "Other", "desc": "Not assigned to a cluster."})
        for n in g["nodes"]:
            if n["role"] == "seed" and n["id"] not in assign:
                n["group"] = -1
            else:
                n["group"] = assign.get(n["id"], len(groups) - 1)
        g["groups"] = groups
        # Re-run the layout on the final clusters so each hull is spatially coherent:
        # within-cluster edges pull harder, cross-cluster edges pull less, and
        # unlinked members of one cluster get a weak spring.
        nids = [n["id"] for n in g["nodes"]]
        comm = {n["id"]: n["group"] for n in g["nodes"]}
        E = []
        linked = set()
        for e in g["edges"]:
            same = comm[e["a"]] == comm[e["b"]] or -1 in (comm[e["a"]], comm[e["b"]])
            E.append((e["a"], e["b"], e["w"] * (1.6 if same else 0.35)))
            linked.add(frozenset((e["a"], e["b"])))
        for i, x in enumerate(nids):
            for y in nids[i + 1:]:
                if comm[x] == comm[y] and comm[x] != -1 and frozenset((x, y)) not in linked:
                    E.append((x, y, 0.04))
        pos = layout(nids, E, comm)
        for n in g["nodes"]:
            n["x"], n["y"] = pos[n["id"]]
        for lst in ("nodes", "prior", "derivative"):
            for n in g[lst]:
                p = inv.get(n["id"])
                if p in cl["name"]:
                    n["short"] = cl["name"][p]
                if p in cl["note"]:
                    n["note"] = cl["note"][p]
        idmap = {p: pids[p] for p in pids}
        g["message"] = re.sub(r"\[([pad]\d+)\]", lambda m: "[[%s]]" % idmap.get(m.group(1), m.group(1)), cl["message"])
        g["narrative"] = [re.sub(r"\[([pad]\d+)\]", lambda m: "[[%s]]" % idmap.get(m.group(1), m.group(1)), x)
                          for x in cl["narrative"]]
        g["reading"] = [pids[p] for p in cl["read"] if p in pids and pids[p] not in drop]
    else:
        n_groups = max([n["group"] for n in g["nodes"]] + [0]) + 1
        g["groups"] = [{"label": "Group %d" % (i + 1), "desc": ""} for i in range(n_groups)]
        NOTES.append("No clusters.txt: groups are unlabeled.")
    g["pids"] = inv
    g["generated"] = time.strftime("%Y-%m-%d")
    tpl = open(TEMPLATE, encoding="utf-8").read()
    data = json.dumps(g, ensure_ascii=False).replace("</", "<\\/")
    seed = next(n for n in g["nodes"] if n["role"] == "seed")
    outp = a.out or os.path.join(d, "similarity-map.html")
    open(outp, "w", encoding="utf-8").write(
        tpl.replace("__TITLE__", html.escape(seed.get("short") or seed["title"]))
           .replace("__DATA__", data))
    log("wrote %s (%d papers, %d edges, %d prior, %d derivative)" % (
        outp, len(g["nodes"]), len(g["edges"]), len(g["prior"]), len(g["derivative"])))
    print(outp)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("seed", nargs="+")
    b.add_argument("--size", type=int, default=0,
                   help="cap on papers kept (default 0 = no cap: every paper passing --min-text; 40 without reading)")
    b.add_argument("--min-text", type=float, default=0.4,
                   help="keep every read paper whose model text score vs the seed is at least this (0-1; default "
                        "0.4 = 'same research area'; 0.7 = 'same problem'; 0 = no gate, plain top --size)")
    b.add_argument("--citers", type=int, default=400, help="citing works sampled per query")
    b.add_argument("--pool", type=int, default=200, help="candidates scored exactly")
    b.add_argument("--k", type=int, default=4, help="edges kept per node")
    b.add_argument("--side", type=int, default=15, help="prior/derivative list length")
    b.add_argument("--focus", default="", help="positive terms that sharpen ranking (title+abstract)")
    b.add_argument("--exclude", default="", help="comma-separated phrases; candidates whose title contains one are left out")
    b.add_argument("--read", type=int, default=100, help="candidates read in full by the small model (0 = off)")
    b.add_argument("--no-read", action="store_true", help="citation similarity only, no model calls")
    b.add_argument("--text-weight", type=float, default=0.5, help="share of model text similarity in the score")
    b.add_argument("--read-chars", type=int, default=60000, help="characters of each paper given to the model")
    b.add_argument("--model", default="claude-haiku-5-5", help="small model that reads and compares papers")
    b.add_argument("--jobs", type=int, default=8, help="parallel model calls")
    b.add_argument("--semantic", type=int, default=50, help="OpenAlex semantic-search candidates")
    b.add_argument("--no-semantic", action="store_true", help="skip semantic search and related works")
    b.add_argument("--backfill", type=int, default=40, help="candidates whose missing references are backfilled")
    b.add_argument("--s2rec", type=int, default=100, help="Semantic Scholar recommendations added as candidates")
    b.add_argument("--s2", choices=["fallback", "merge", "off"], default="fallback",
                   help="fallback: ask S2 only where OpenAlex is thin (default); merge: add S2 data everywhere")
    b.add_argument("--out")
    r = sub.add_parser("render")
    r.add_argument("dir")
    r.add_argument("--out")
    a = ap.parse_args()
    if a.cmd == "build":
        a.seed = " ".join(a.seed)
        LLM.update(model=a.model, jobs=max(1, a.jobs), bin=shutil.which("claude"))
        S2_MODE["mode"] = a.s2
        try:
            cmd_build(a)
        except BudgetExhausted as e:
            sys.exit("STOPPED: %s.\nOpenAlex gives unauthenticated requests a small free daily budget shared by "
                     "everyone on this IP (resets 00:00 UTC). Set OPENALEX_API_KEY (free at openalex.org) "
                     "and rerun; cached requests are reused." % e)
    else:
        cmd_render(a)


if __name__ == "__main__":
    main()
