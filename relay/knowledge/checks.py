"""Run six known policy queries as a startup and CLI retrieval smoke check."""

def check(index):
    cases = [
        ("account lock upgrade eligibility", "UPG-101"),
        ("eSIM activation error", "ACT-502"),
        ("duplicate orders", "ORD-203"),
        ("trade-in receipt missing credit", "BILL-302"),
        ("resume paused transaction", "ORD-204"),
        ("changed quote", "ORD-201"),
    ]
    hits = 0
    for query, correct in cases:
        rows = index.search(query, limit=3)["results"]
        ids = [r["code"] for r in rows]
        print(f"  {query} → {ids}")
        hits += correct in ids
    print(f"Expected article in top 3 for {hits}/{len(cases)} synthetic queries")
    rows = index.search("recover an order after a timeout", limit=10)["results"]
    hit = next((r for r in rows if r["code"] == "ORD-202"), {})
    if not hit.get("keyword_rank") or (index.encoder and not hit.get("semantic_rank")):
        raise RuntimeError("Expected timeout article from every enabled search channel")
    if hits < 5 or index.search("PROMO-1025", region="EAST", on="2026-12-27")["results"]:
        raise RuntimeError("Retrieval smoke check failed")
    print("Retrieval smoke check passed:", index.mode)
