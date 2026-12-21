"""item_clusters.py - the independence cluster of an evidence item.

check.py counts a sub-question's independent sources by cluster. A paper clusters by its
arXiv id or DOI, a page by its origin, and figure items that name one originator share one
cluster, so a reprinted estimate counts once.
"""

import re

import citation_verifier as cv
import triage_sources as ts
from collector_item import has_figure_reading, is_figure

HOSTNAME = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+$")


def item_cluster(item):
    """The item's independence cluster: a paper by its arXiv id or DOI; a cluster the collector
    left at the URL's domain refined to the account on platform hosts; a bare host name
    reduced to its registrable domain; any other value kept.
    """
    arxiv = str(item.get("arxiv_id") or "").strip().lower()
    doi = str(item.get("doi") or "").strip().lower()
    if not arxiv and doi.startswith(
        "10.48550/arxiv."
    ):  # the DOI DataCite gives an arXiv preprint
        arxiv = doi[len("10.48550/arxiv.") :]
    if arxiv:
        return "arxiv:" + re.sub(r"v\d+$", "", arxiv)
    if doi:
        return "doi:" + doi
    cluster = item.get("cluster")
    if not isinstance(cluster, str):
        return cluster
    if cluster == ts.registrable_domain(item["url"]):
        return ts.origin(item["url"])
    host = re.sub(r"^https?://", "", cluster.strip().lower()).rstrip("/")
    if HOSTNAME.match(host):  # "www.fsa.go.jp" and "fsa.go.jp" are one origin
        return ts.origin("https://" + host)
    return cluster


CORPORATE_WORDS = re.compile(
    r"\b(inc|incorporated|corp|corporation|co|company|ltd|limited|llc|plc|gmbh|ag|sa|kk|"
    r"holdings|group)\b|株式会社|有限会社|合同会社|ホールディングス|グループ"
)


def originator_key(name):
    """A name reduced to what identifies the organisation: case, spacing, punctuation and the
    corporate form dropped."""
    text = cv.normalize_text(str(name)).lower()
    text = CORPORATE_WORDS.sub(" ", text)
    return re.sub(r"[\W_]+", "", text)


NO_ORIGINATOR = frozenset(("notstated", "unknown", "unnamed", "none", "na"))
# A bracket beside an originator's name holds its other name or a remark on how it was read.
NOT_A_NAME = re.compile(
    r"\s*(reported|via|read|said|cited|quoted|as|per|from|according|based|in|for|the|its|"
    r"self|see|not|an?)\b|.*\d",
    re.I,
)


def originator_keys(name):
    """The keys an originator answers to: its name up to the first comma, and each name given
    in brackets beside it ("Fuji Keizai (富士経済)" and "富士経済 (Fuji Keizai)" share both); a
    bracket that holds a remark ("reported by ...") is no name. "not stated" is no originator
    and gives none."""
    text = cv.normalize_text(str(name))
    parts = [re.split(r"[(（]", text)[0].split(",")[0]]
    parts += [
        part
        for part in re.findall(r"[(（]([^()（）]*)[)）]", text)
        if not NOT_A_NAME.match(part)
    ]
    keys = {originator_key(part) for part in parts}
    if keys & NO_ORIGINATOR:
        return set()
    return {key for key in keys if key}


def unify_originators(items):
    """Give the figure items that name one originator one cluster.

    The cluster is that of the item the originator published itself (publisher and originator
    agree), else that of the first item, so reprints of one estimate count once.
    """
    figures = [
        (it, originator_keys(it["originator"]))
        for it in items
        if is_figure(it)
        and has_figure_reading(it)
        and isinstance(it.get("cluster"), str)
    ]
    groups = []
    for it, keys in figures:
        if not keys:
            continue
        joined = [group for group in groups if group["keys"] & keys]
        merged = {"keys": set(keys), "items": [it]}
        for group in joined:
            merged["keys"] |= group["keys"]
            merged["items"] = group["items"] + merged["items"]
            groups.remove(group)
        groups.append(merged)
    for group in groups:
        members = sorted(group["items"], key=items.index)
        if len({it["cluster"] for it in members}) < 2:
            continue
        own = [
            it
            for it in members
            if originator_keys(it.get("publisher", "")) & group["keys"]
        ]
        cluster = (own or members)[0]["cluster"]
        for it in members:
            it["cluster"] = cluster
