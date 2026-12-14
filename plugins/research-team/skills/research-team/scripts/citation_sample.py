"""citation_sample.py - the sample evidence ledger that citation_verifier.py --sample prints."""

SAMPLE = {
    "schema": "research-evidence-1.1",
    "topic": "Detecting fabricated citations produced by LLMs",
    "as_of": "2026-07-11",
    "mode": "STANDARD",
    "key_questions": [
        {
            "id": "KQ1",
            "text": "Which methods detect fabricated LLM citations mechanically?",
        },
    ],
    "evidence": [
        {
            "id": "E1",
            "kq_ids": ["KQ1"],
            "claim": "The Semantic Scholar Academic Graph API is free to use",
            "claim_type": "fact",
            "verbatim_quote": "Semantic Scholar Academic Graph API is free to use",
            "source": {
                "publisher": "Semantic Scholar",
                "title": "Academic Graph API",
                "url": "https://www.semanticscholar.org/product/api",
                "published": "2024",
                "grade": "A",
                "origin_cluster": "src-s2",
            },
            "accessed": "2026-07-11",
            "is_key_figure": False,
            "corroboration": "single_source",
            "corroborating_ids": [],
            "verification": {
                "status": "unchecked",
                "note": "illustration for citation_verifier.py --sample",
            },
        },
        {
            "id": "E2",
            "kq_ids": ["KQ1"],
            "claim": "arXiv:2402.14207 covers a citation verification method (illustration)",
            "claim_type": "fact",
            "verbatim_quote": "we propose a citation verification method",
            "source": {
                "publisher": "arXiv",
                "title": "Citation Verification (illustration)",
                "url": "https://arxiv.org/abs/2402.14207",
                "published": "2024-02",
                "grade": "A",
                "origin_cluster": "src-arxiv",
                "arxiv_id": "2402.14207",
            },
            "accessed": "2026-07-11",
            "is_key_figure": False,
            "corroboration": "single_source",
            "corroborating_ids": [],
            "verification": {
                "status": "unchecked",
                "note": "illustration for citation_verifier.py --sample",
            },
        },
    ],
    "disconfirmation": [
        {
            "hypothesis": "H1: machine citation checks alone rule out fabrication entirely",
            "expected_if_false": "reports of fabrications subtle enough to pass a machine check",
            "queries": ["{disconfirming query}"],
            "found": "nothing found",
            "impact": "no evidence turned up that lowers the likelihood of H1",
        }
    ],
    "search_log": [
        {
            "query": "{query 1}",
            "tool": "WebSearch",
            "kind": "normal",
            "adopted": 1,
            "kq_id": "KQ1",
        },
    ],
    "gaps": [],
}
