#!/usr/bin/env python3
"""
build_wallets.py -- turns iocs_searcher.sh output into one row per (domain, wallet).

iocs_searcher.sh writes iocs_results as blocks of

    Searching IOCs in <path to a saved page>
    bitcoin	bc1q...
    phoneNumber	+44...

This keeps the cryptocurrency addresses, ties each one to the domain the crawler was
given, and writes wallets.csv next to this script:

    domain           the site as feeder.py gave it to the crawler (no scheme)
    address          the wallet address
    ioc_type         iocsearcher's type: a format, not an asset. "tron" is TRX or
                     USDT-TRC20; "ethereum" is ETH, or USDT/USDC on any EVM chain.
    suggested_type   the ScamBusters form option for this address, or blank if nothing
                     named it. Taken from crawl_method when the crawler recorded one,
                     otherwise guessed from the label.
    crawl_method     the payment option the crawler had selected when the address
                     appeared ("USDT / TRC20", "Bitcoin", ...), straight from the page.
                     This is what settles ethereum and tron, whose address formats
                     name no asset; blank for pages served without a coin choice.
    label            the page text just before the address, e.g. "USDT_TRC20 Wallet
                     Address:", which is what settles the asset and network
    pages_seen       how many saved pages show the address
    page             the saved page the label came from (a deposit page if any)
    screenshot       that page's screenshot, if one was saved under a matching name
    domain_source    source_url.txt (written by the crawler), folder_name (parsed from
                     the folder name and found in urls.txt), or folder_name_unmatched
    first_seen_utc   when the earliest page showing the address was saved
    vm               this host

crimson-crawler.service runs it after iocs_searcher.sh on every pass; it rebuilds the
whole file each time, so it is safe to run by hand too.
"""
import csv
import datetime
import glob
import json
import os
import re
import socket
import sys
from collections import defaultdict

from bs4 import BeautifulSoup, NavigableString

HERE = os.path.dirname(os.path.abspath(__file__))
IOCS_RESULTS = os.path.join(HERE, "iocs_results")
URLS_FILE = os.path.join(HERE, "urls.txt")
OUT = os.path.join(HERE, "wallets.csv")

WALLET_TYPES = {"bitcoin", "bitcoincash", "ethereum", "litecoin", "tron", "ripple",
                "dogecoin", "monero", "cardano", "zcash", "dashcoin", "tezos", "webmoney"}
LABEL_CHARS = 150

# Form options by iocsearcher type, decided by words in the label. Order matters: the
# first rule whose pattern matches wins, and a rule with no pattern is the fallback
# when the type itself names one asset.
FORM_RULES = {
    "bitcoin": [(None, "Bitcoin (BTC) - Bitcoin (btc)")],
    "bitcoincash": [(None, "Bitcoin Cash (BCH) - Bitcoin Cash (bch)")],
    "litecoin": [(None, "Litecoin (LTC) - Litecoin (ltc)")],
    "dogecoin": [(None, "Dogecoin (DOGE) - Dogecoin (doge)")],
    "cardano": [(None, "Cardano (ADA) - Cardano (ada)")],
    "dashcoin": [(None, "Dash (DASH) - Dash (dash)")],
    "ripple": [(None, "Ripple (XRP) - XRP Ledger (xrp)")],
    "tron": [
        (r"usdt|tether|trc-?20", "Tether (USDT) - Tron TRC-20 (trx)"),
        (r"\btrx\b|\btron\b", "Tron (TRX) - Tron (trx)"),
    ],
    "ethereum": [
        (r"(usdt|tether).{0,25}(bep-?20|bsc|bnb|binance)|(bep-?20|bsc).{0,25}(usdt|tether)", "Tether (USDT) - BNB Smart Chain BEP-20 (bsc)"),
        (r"(usdt|tether).{0,25}(polygon|matic)", "Tether (USDT) - Polygon PoS (matic)"),
        (r"(usdt|tether).{0,25}arbitrum", "Tether (USDT) - Arbitrum One (arb)"),
        (r"(usdt|tether).{0,25}optimism", "Tether (USDT) - Optimism (op)"),
        (r"(usdt|tether).{0,25}(avax|avalanche)", "Tether (USDT) - Avalanche C-Chain (avax)"),
        (r"usdt|tether|erc-?20", "Tether (USDT) - Ethereum ERC-20 (eth)"),
        (r"usdc|usd coin", "USD Coin (USDC) - Ethereum ERC-20 (eth)"),
        (r"\bbnb\b|bep-?20|\bbsc\b|binance smart", "BNB (BNB) - BNB Smart Chain BEP-20 (bsc)"),
        (r"\bmatic\b|polygon", "Polygon (MATIC) - Polygon PoS (matic)"),
        (r"\beth\b|ethereum|ether\b", "Ethereum (ETH) - Ethereum (eth)"),
    ],
}


def suggest_type(ioc_type, label):
    text = label.lower()
    for pattern, option in FORM_RULES.get(ioc_type, []):
        if pattern is None or re.search(pattern, text):
            return option
    return ""


def crawl_methods(pattern=None):
    """{domain: {address: method}} from the crawler's hyip_evidence_*.json files.

    The crawler records the payment option it had selected when each address appeared
    (SiteEvidence.add_wallets). That is the page's own statement of what to send, and it is
    strictly better than label_before(): on "ethereum" and "tron" the address format cannot
    name the asset at all, and on a logged-in dashboard the text around the address is usually
    the sidebar nav rather than a coin label.

    Missing or unreadable files are not an error -- the caller just falls back to the label.
    """
    out = {}
    for path in glob.glob(pattern or os.path.join(HERE, "hyip_evidence*.json")):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                ev = json.load(f)
        except (OSError, ValueError) as e:
            print(f"[wallets] WARN: could not read {path}: {e}", file=sys.stderr)
            continue
        dom = (ev.get("domain") or "").strip().lower()
        methods = ev.get("wallet_methods") or {}
        if not dom or not isinstance(methods, dict):
            continue
        # Several evidence files can name the same domain (a re-crawl); keep the first
        # non-empty method recorded for each address.
        bucket = out.setdefault(dom, {})
        for addr, method in methods.items():
            if method and not bucket.get(addr):
                bucket[addr] = method
    return out


def parse_iocs_results(path):
    """Yield (page_path, ioc_type, address) for every wallet line in iocs_results."""
    page = None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.rstrip("\n")
            if line.startswith("Searching IOCs in "):
                page = line[len("Searching IOCs in "):].strip()
                continue
            parts = line.split("\t")
            if page and len(parts) == 2 and parts[0] in WALLET_TYPES:
                yield page, parts[0], parts[1].strip()


def load_urls():
    """Bare host (lowercase, no www.) -> the urls.txt entry it came from."""
    hosts = {}
    if os.path.exists(URLS_FILE):
        for line in open(URLS_FILE, encoding="utf-8", errors="replace"):
            url = line.strip()
            host = re.sub(r"^[a-z]+://", "", url, flags=re.I).split("/")[0].lower()
            if host:
                hosts.setdefault(host[4:] if host.startswith("www.") else host, url)
    return hosts


def bare_domain(url):
    return re.sub(r"^[a-z]+://", "", url.strip(), flags=re.I).split("/")[0].lower()


def site_domain(folder, urls_by_host):
    """(domain, domain_source) for a crawler site folder."""
    src = os.path.join(HERE, folder, "source_url.txt")
    if os.path.exists(src):
        url = open(src, encoding="utf-8").read().strip()
        if url:
            return bare_domain(url), "source_url.txt"
    # Folder = login URL with "://" and "/" replaced by "_": https_<host>_<path>
    host = re.sub(r"^https?_", "", folder).split("_")[0].lower()
    key = host[4:] if host.startswith("www.") else host
    if key in urls_by_host:
        return bare_domain(urls_by_host[key]), "folder_name"
    return host, "folder_name_unmatched"


def label_before(html, address):
    """The visible text just before the address (in text or in an attribute such as
    an <input value=...>), whitespace collapsed, at most LABEL_CHARS characters."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    needle = address.lower()
    node = soup.find(string=lambda s: s and needle in s.lower())
    parts = []
    if node is not None:
        parts.append(str(node)[:str(node).lower().index(needle)])
    else:
        def has_attr_value(tag):
            for v in tag.attrs.values():
                v = " ".join(v) if isinstance(v, list) else str(v)
                if needle in v.lower():
                    return True
            return False
        node = soup.find(has_attr_value)
        if node is None:
            return ""
    for s in node.find_all_previous(string=True):
        if not isinstance(s, NavigableString):
            continue
        t = " ".join(s.split())
        if t:
            parts.append(t)
        if sum(len(p) for p in parts) >= LABEL_CHARS:
            break
    text = " ".join(" ".join(p.split()) for p in reversed(parts) if p.strip())
    return text[-LABEL_CHARS:].strip()


def screenshot_for(page_path):
    """The screenshot the crawler saved for a page, relative to HERE, or ''."""
    folder, name = os.path.split(page_path)
    shot, note = "", ""
    if name.startswith("deposit_page_"):
        shot = os.path.join(folder, "deposit_screenshot_" + name[len("deposit_page_"):-len(".html")] + ".png")
        if not os.path.exists(shot):
            # Crawls before Oct 14 2026 saved deposit_screenshot_<n>.png, a name shared
            # by every deposit page of the site, so it may show another deposit page.
            m = re.search(r"_(\d+)\.html$", name)
            shot = os.path.join(folder, f"deposit_screenshot_{m.group(1)}.png") if m else ""
            note = " (name shared by all deposit pages)"
    elif name.startswith("page_"):
        shot = os.path.join(folder, "screenshot_" + name[len("page_"):-len(".html")] + ".png")
    if not shot or not os.path.exists(shot):
        return ""
    return os.path.relpath(shot, HERE) + note


FIELDS = ["domain", "address", "ioc_type", "suggested_type", "crawl_method", "label", "pages_seen",
          "page", "screenshot", "domain_source", "first_seen_utc", "vm"]


def archived_rows(rebuilt):
    """Rows of the current wallets.csv to keep although no saved page here shows them any more.

    crimson_archive.py moves each finished month of crawler output to the broker's archive, so
    those pages leave this VM and the rebuild above cannot find their addresses again. A row is
    kept when its saved page no longer exists and the rebuild did not produce the same (domain,
    address), so wallets.csv stays the full record of every address the crawler found. A row
    whose page still exists is the rebuild's to decide and is never kept from here.
    """
    if not os.path.exists(OUT):
        return []
    keep = []
    with open(OUT, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            page = r.get("page") or ""
            if not page or (r.get("domain"), r.get("address")) in rebuilt:
                continue
            if not os.path.exists(os.path.join(HERE, page)):
                keep.append({k: r.get(k) or "" for k in FIELDS})
    return keep


def main():
    if not os.path.exists(IOCS_RESULTS):
        print(f"[wallets] no {IOCS_RESULTS} yet; nothing to build.")
        return
    urls_by_host = load_urls()
    # (domain, address) -> details
    rows = {}
    pages = defaultdict(set)
    for page, ioc_type, address in parse_iocs_results(IOCS_RESULTS):
        if not os.path.exists(page):
            continue
        rel = os.path.relpath(page, HERE)
        folder = rel.split(os.sep)[0]
        domain, source = site_domain(folder, urls_by_host) if os.sep in rel else ("", "no_site_folder")
        key = (domain, address)
        pages[key].add(page)
        is_deposit = os.path.basename(page).startswith("deposit_page_")
        current = rows.get(key)
        # Prefer a deposit page's label: that is where sites say what to send.
        if current is None or (is_deposit and not current["is_deposit"]):
            try:
                html = open(page, encoding="utf-8", errors="replace").read()
                label = label_before(html, address)
            except Exception as e:
                print(f"[wallets] WARN: could not read label from {page}: {e}", file=sys.stderr)
                label = ""
            rows[key] = {"domain": domain, "address": address, "ioc_type": ioc_type,
                         "label": label, "page": page, "domain_source": source,
                         "is_deposit": is_deposit}

    vm = socket.gethostname()
    methods = crawl_methods()
    out_rows = []
    from_method = 0
    for key, r in rows.items():
        first = min(os.path.getmtime(p) for p in pages[key])
        # What the crawler had selected on screen when this address appeared, if it recorded it.
        method = methods.get((r["domain"] or "").strip().lower(), {}).get(r["address"], "")
        # The crawl-time method wins; the scraped label is the fallback. For a single-asset chain
        # both agree anyway, because FORM_RULES resolves those from the format alone.
        by_method = suggest_type(r["ioc_type"], method) if method else ""
        suggested = by_method or suggest_type(r["ioc_type"], r["label"])
        if by_method:
            from_method += 1
        out_rows.append({
            "domain": r["domain"],
            "address": r["address"],
            "ioc_type": r["ioc_type"],
            "suggested_type": suggested,
            "crawl_method": method,
            "label": r["label"],
            "pages_seen": len(pages[key]),
            "page": os.path.relpath(r["page"], HERE),
            "screenshot": screenshot_for(r["page"]),
            "domain_source": r["domain_source"],
            "first_seen_utc": datetime.datetime.fromtimestamp(first, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
            "vm": vm,
        })
    blank = sum(1 for r in out_rows if not r["suggested_type"])
    found = len(out_rows)
    kept = archived_rows({(r["domain"], r["address"]) for r in out_rows})
    out_rows += kept
    out_rows.sort(key=lambda r: (r["domain"], r["ioc_type"], r["address"]))

    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(out_rows)
    os.replace(tmp, OUT)
    print(f"[wallets] {len(out_rows)} wallet(s) from {len({r['domain'] for r in out_rows})} site(s) -> {OUT} "
          f"({found} from saved pages, {len(kept)} kept from archived crawler output)")
    print(f"[wallets] coin/network of the {found}: {from_method} named by the crawl-time payment method, "
          f"{found - blank - from_method} from the page label, {blank} still unknown")


if __name__ == "__main__":
    main()
