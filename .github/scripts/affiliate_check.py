#!/usr/bin/env python3
"""Weekly affiliate link checker for darlingwhatif.com.

Checks every live .html page for:
  CJ links     - right publisher ID, offer still live, advertiser still active
  Amazon links - associate tag present and correct (incl. amzn.to short links)
  All links    - rel="sponsored", and the page links to the disclosure
Writes affiliate-report.md and exits 1 if anything needs fixing.

Usage: python3 affiliate_check.py [site_dir] [--offline]
Optional env: CJ_API_TOKEN (CJ personal access token) - checks advertiser
status live from CJ instead of the domain list in affiliate_config.json.
"""
import json, os, re, sys, glob
from collections import defaultdict
from html.parser import HTMLParser
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, "affiliate_config.json")))
CJ_HOSTS = {"kqzyfj.com", "jdoqocy.com", "dpbolvw.net", "anrdoezrs.net", "tkqlhce.com",
            "emjcd.com", "qksrv.net", "afcyhf.com", "lduhtrp.net", "ftjcfx.com", "awltovhc.com",
            "tqlkg.com", "lduhtrp.net", "yceml.net", "apmebf.com"}
CJ_RE = re.compile(r"/(click|image)-(\d+)-(\d+)")
UA = "DarlingWhatIf-LinkChecker/1.0 (+https://darlingwhatif.com)"
DEAD_MARKERS = ("no longer available", "offer has expired", "link is no longer active")


def host(u):
    h = (urlparse(u).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def base_domain(h):
    parts = h.split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else h


class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.has_disclosure = [], False
        self.line = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            href = a["href"].strip()
            if "disclosure" in href:
                self.has_disclosure = True
            self.links.append(("a", href, (a.get("rel") or "").lower(), self.getpos()[0]))
        elif tag == "img" and a.get("src"):
            self.links.append(("img", a["src"].strip(), "", self.getpos()[0]))

    def handle_data(self, d):
        if "affiliate" in d.lower() and ("link" in d.lower() or "commission" in d.lower()):
            self.has_disclosure = True


def scan(site):
    found = []  # (page, kind, url, rel, line)
    pages_with_aff, disclosed = set(), set()
    for path in sorted(glob.glob(os.path.join(site, "*.html"))):
        page = os.path.basename(path)
        if page in CFG.get("skip_pages", []):
            continue
        p = LinkParser()
        p.feed(open(path, encoding="utf-8", errors="ignore").read())
        if p.has_disclosure:
            disclosed.add(page)
        for kind, url, rel, line in p.links:
            h = host(url)
            if h in CJ_HOSTS or h.endswith("amazon.com") or h in ("amzn.to", "link.amazon"):
                found.append((page, kind, url, rel, line))
                pages_with_aff.add(page)
    return found, pages_with_aff, disclosed


def cj_active_domains():
    """Live list of joined advertisers from CJ, if a token is set."""
    tok = os.environ.get("CJ_API_TOKEN")
    if not tok:
        return None, "domain list in affiliate_config.json"
    import requests
    try:
        r = requests.get("https://advertiser-lookup.api.cj.com/v2/advertiser-lookup",
                         params={"requestor-cid": CFG["cj_company_id"], "advertiser-ids": "joined",
                                 "records-per-page": 100},
                         headers={"Authorization": "Bearer " + tok}, timeout=30)
        r.raise_for_status()
        names = re.findall(r"<advertiser-name>(.*?)</advertiser-name>", r.text)
        urls = re.findall(r"<program-url>(.*?)</program-url>", r.text)
        doms = {base_domain(host(u if "//" in u else "https://" + u)): n for n, u in zip(names, urls)}
        return doms, "live from CJ API (%d joined advertisers)" % len(doms)
    except Exception as e:  # fall back quietly, but say so in the report
        return None, "config list (CJ API failed: %s)" % e


def follow(url, max_hops=10):
    import requests
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=25, allow_redirects=True)
        return r.url, r.status_code, r.text[:20000].lower()
    except Exception as e:
        return None, 0, str(e)


def first_hop(url):
    import requests
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=20, allow_redirects=False)
        return r.headers.get("Location")
    except Exception:
        return None


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    offline = "--offline" in sys.argv
    site = args[0] if args else "."
    found, pages_aff, disclosed = scan(site)
    errors, warns, ok = [], [], []

    live_doms, source = (None, "skipped (offline)") if offline else cj_active_domains()
    active = live_doms or {base_domain(d): n for d, n in CFG["active_advertiser_domains"].items()}

    # ---- CJ: group by link id so each link is requested once ----
    cj = defaultdict(list)
    for page, kind, url, rel, line in found:
        h = host(url)
        if h not in CJ_HOSTS:
            continue
        m = CJ_RE.search(url)
        if not m:
            warns.append(f"{page}:{line} CJ link in an unusual format: {url}")
            continue
        _, pub, link_id = m.groups()
        if pub != CFG["cj_publisher_id"]:
            errors.append(f"{page}:{line} wrong site ID {pub} (Darling is {CFG['cj_publisher_id']}) - sales get credited to another site: {url}")
        if kind == "a" and "sponsored" not in rel:
            warns.append(f"{page}:{line} CJ link missing rel=\"sponsored\" (Google requires it on paid links)")
        if kind == "a":
            cj[link_id].append(f"{page}:{line}")

    for link_id, where in sorted(cj.items()):
        sample = next(u for p, k, u, r, l in found if k == "a" and link_id in u)
        if offline:
            continue
        final, status, body = follow(sample)
        places = ", ".join(where)
        if not final:
            errors.append(f"CJ link {link_id} didn't load ({body[:80]}) - used on {places}")
            continue
        fh = base_domain(host(final))
        if fh in ("cj.com",) or any(m in body for m in DEAD_MARKERS):
            errors.append(f"CJ link {link_id} is DEAD (offer no longer available) - used on {places}")
        elif fh not in active:
            errors.append(f"CJ link {link_id} goes to {fh}, which is NOT an active advertiser - clicks earn nothing - used on {places}")
        elif status >= 400 and status not in (403, 429, 503):
            errors.append(f"CJ link {link_id} lands on {fh} but returns HTTP {status} - used on {places}")
        else:
            ok.append(f"CJ link {link_id} -> {active[fh]} ({len(where)} placement{'s' if len(where) > 1 else ''})")

    # ---- Amazon ----
    tag = CFG["amazon_tag"]
    short_cache = {}
    for page, kind, url, rel, line in found:
        h = host(url)
        if not (h.endswith("amazon.com") or h in ("amzn.to", "link.amazon")) or kind != "a":
            continue
        if "sponsored" not in rel:
            warns.append(f"{page}:{line} Amazon link missing rel=\"sponsored\"")
        if h in ("amzn.to", "link.amazon"):
            if offline:
                continue
            if url not in short_cache:
                short_cache[url] = first_hop(url)
            loc = short_cache[url]
            if not loc:
                warns.append(f"{page}:{line} couldn't resolve short link {url} - check it by hand")
                continue
            target = loc
        else:
            target = url
        got = parse_qs(urlparse(target).query).get("tag", [None])[0]
        if got is None:
            errors.append(f"{page}:{line} Amazon link has NO associate tag - purchases earn nothing: {url[:90]}")
        elif got != tag:
            errors.append(f"{page}:{line} Amazon link uses tag '{got}', expected '{tag}': {url[:90]}")
        else:
            ok.append(f"{page}: Amazon link tagged correctly ({url[:40]})")

    # ---- Disclosure ----
    for page in sorted(pages_aff - disclosed):
        warns.append(f"{page} has affiliate links but no disclosure link/text (FTC + AdSense expect one)")

    # ---- Report ----
    out = ["# Affiliate link check", "",
           f"Scanned {len(found)} affiliate links on {len(pages_aff)} pages. Advertiser status: {source}.", ""]
    out += [f"## ❌ Fix these ({len(errors)})", ""] + [f"- {e}" for e in errors] + [""] if errors else ["## ✅ No broken affiliate links", ""]
    if warns:
        out += [f"## ⚠️ Worth a look ({len(warns)})", ""] + [f"- {w}" for w in warns] + [""]
    if ok:
        out += [f"<details><summary>Working ({len(ok)})</summary>", ""] + [f"- {o}" for o in ok] + ["", "</details>"]
    report = "\n".join(out)
    open("affiliate-report.md", "w").write(report)
    print(report)
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
