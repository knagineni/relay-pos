"""Local retail knowledge tool. All business examples are fictional."""

import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
from pathlib import Path

from .embeddings import BGE, MODEL, PREFIX

ROOT = Path(__file__).resolve().parent
REGIONS = ("EAST", "WEST")
CODE = re.compile(r"\b([A-Z]{2,12})[-\u2010-\u2014](\d{2,8})\b", re.IGNORECASE)
STOP = set(
    "a an and are as at be by can do does for from how i if in is it me my of on or our should that the this to was what when where which why with you".split()
)


def load_docs(path=ROOT / "policies.json"):
    docs = {}
    for row in json.loads(path.read_text(encoding="utf-8")):
        d = {"start": "2000-01-01", "end": "9999-12-31", "region": "ALL"}
        d.update(row)
        if not CODE.fullmatch(d["code"]) or d["code"] != d["code"].upper() or d["code"] in docs:
            raise ValueError("Invalid or duplicate article ID")
        if d["region"] not in (*REGIONS, "ALL") or dt.date.fromisoformat(
            d["start"]
        ) > dt.date.fromisoformat(d["end"]):
            raise ValueError(f"Invalid scope for {d['code']}")
        if not all(d[k].strip() for k in ("topic", "title", "body")):
            raise ValueError("Empty article")
        if len((d["title"] + " " + d["body"]).split()) > 220:
            raise ValueError("Split long documents into short, individually coded passages")
        docs[d["code"]] = d
    return docs


def fuse(lexical, semantic, k=60):
    """Combine independent ranked lists. RRF scores are not probabilities."""
    result = {}
    for field, hits in (("keyword_rank", lexical), ("semantic_rank", semantic)):
        for rank, code in enumerate(dict.fromkeys(hits), 1):
            item = result.setdefault(code, {"code": code, "rrf": 0.0})
            item[field] = rank
            item["rrf"] += 1 / (k + rank)
    return sorted(result.values(), key=lambda item: (-item["rrf"], item["code"]))


def trade_in_question(text):
    return bool(
        re.search(r"\b(?:trade[ -]?in|trade|exchange|swap|hand in|turn in)\b", text, re.I)
        and re.search(r"\b(?:credit|discount|offer|worth|value|rebate)\b", text, re.I)
    )


class Index:
    """Use Postgres for hybrid search, SQLite for an explicit local alternative."""

    def __init__(self, mode="postgres", encoder=None, path=ROOT / "policies.json", dsn=None):
        if mode not in ("postgres", "lite", "preview"):
            raise ValueError("Unknown backend")
        self.mode, self.docs = mode, load_docs(path)
        self.topics = sorted({d["topic"] for d in self.docs.values()})
        self.encoder = None if mode == "preview" else (encoder or BGE())
        self.dsn = dsn or os.getenv("RETAIL_DATABASE_URL", "dbname=retail_lab")
        self.digest = hashlib.sha256(
            json.dumps([MODEL, PREFIX, "v1", self.docs], sort_keys=True).encode()
        ).hexdigest()
        if mode == "postgres":
            self._sync()
        elif self.encoder:
            self.vectors = self._encode()

    def _encode(self):
        texts = [d["title"] + ". " + d["body"] for d in self.docs.values()]
        return dict(zip(self.docs, self.encoder.documents(texts), strict=True))

    def _connect(self):
        import psycopg

        return psycopg.connect(self.dsn, connect_timeout=5)

    def _sync(self):
        # A separate generation avoids mixing same-width MiniLM and BGE vectors.
        with self._connect() as con:
            con.execute("CREATE EXTENSION IF NOT EXISTS vector")
            con.execute("""
                CREATE TABLE IF NOT EXISTS retail_bge_v1(
                    generation text NOT NULL, code text NOT NULL,
                    topic text NOT NULL, region text NOT NULL,
                    starts date NOT NULL, ends date NOT NULL,
                    words tsvector NOT NULL, embedding vector(384) NOT NULL,
                    PRIMARY KEY(generation, code))""")
            con.execute(
                "CREATE INDEX IF NOT EXISTS retail_bge_words ON retail_bge_v1 USING gin(words)"
            )
            count = con.execute(
                "SELECT count(*) FROM retail_bge_v1 WHERE generation=%s", (self.digest,)
            ).fetchone()[0]
            if count == len(self.docs):
                return
            vecs = self._encode()
            for code, d in self.docs.items():
                con.execute(
                    """
                    INSERT INTO retail_bge_v1
                    (generation,code,topic,region,starts,ends,words,embedding)
                    VALUES (%s,%s,%s,%s,%s,%s,
                      setweight(to_tsvector('english',%s),'A') ||
                      setweight(to_tsvector('english',%s),'B'), %s::vector)
                    ON CONFLICT (generation,code) DO NOTHING""",
                    (
                        self.digest,
                        code,
                        d["topic"],
                        d["region"],
                        d["start"],
                        d["end"],
                        d["title"],
                        d["body"],
                        json.dumps(vecs[code]),
                    ),
                )

    def _pg(self, allowed, terms, vector):
        # Pre-filter both candidate sets before limiting or ranking them.
        where = "generation=%s AND code=ANY(%s::text[])"
        with self._connect() as con:
            lex = []
            if terms:
                lex = con.execute(
                    """
                    SELECT code FROM retail_bge_v1,
                    websearch_to_tsquery('english', %s) AS term(q)
                    WHERE """
                    + where
                    + """ AND words @@ q
                    ORDER BY ts_rank_cd(words,q) DESC, code LIMIT 10""",
                    (" OR ".join(terms), self.digest, allowed),
                ).fetchall()
            sem = con.execute(
                """
                SELECT code, 1 - (embedding <=> %s::vector) AS similarity
                FROM retail_bge_v1 WHERE """
                + where
                + """
                ORDER BY similarity DESC, code LIMIT 10""",
                (json.dumps(vector), self.digest, allowed),
            ).fetchall()
        return [r[0] for r in lex], dict(sem)

    def _local(self, allowed, terms, vector):
        # For this tiny corpus an in-memory FTS table per request avoids file locks.
        db = sqlite3.connect(":memory:")
        try:
            db.execute(
                "CREATE VIRTUAL TABLE kb USING fts5(code UNINDEXED,title,body, tokenize='porter unicode61')"
            )
            db.executemany(
                "INSERT INTO kb VALUES(?,?,?)",
                [(c, self.docs[c]["title"], self.docs[c]["body"]) for c in allowed],
            )
            lex = []
            if terms:
                phrase = " OR ".join('"' + t + '"' for t in terms)
                lex = [
                    r[0]
                    for r in db.execute(
                        "SELECT code FROM kb WHERE kb MATCH ? ORDER BY bm25(kb,0,3,1),code LIMIT 10",
                        (phrase,),
                    )
                ]
        finally:
            db.close()
        sem = {}
        if vector is not None:
            scores = {
                c: sum(x * y for x, y in zip(self.vectors[c], vector, strict=True)) for c in allowed
            }
            sem = dict(sorted(scores.items(), key=lambda p: (-p[1], p[0]))[:10])
        return lex, sem

    def search(self, query, region="EAST", topic="", on=None, limit=4):
        query = query.strip()
        date = dt.date.fromisoformat(on) if on else dt.date.today()
        if not 1 <= len(query) <= 500 or not 1 <= limit <= 10:
            raise ValueError("Enter a question up to 500 characters and request 1–10 results.")
        if region not in REGIONS or topic not in ["", *self.topics]:
            raise ValueError("Invalid region or topic")
        allowed = [
            c
            for c, d in self.docs.items()
            if d["region"] in ("ALL", region)
            and (not topic or topic == d["topic"])
            and d["start"] <= date.isoformat() <= d["end"]
        ]
        exact = list(dict.fromkeys(a.upper() + "-" + b for a, b in CODE.findall(query)))
        base = {
            "query": query,
            "region": region,
            "topic": topic,
            "on": date.isoformat(),
            "mode": self.mode,
        }
        if exact:
            hits = [dict(self.docs[c], exact=True) for c in exact if c in allowed]
            return dict(
                base, results=hits[:limit], unavailable=[c for c in exact if c not in allowed]
            )
        terms = list(
            dict.fromkeys(w for w in re.findall(r"[a-z0-9]+", query.lower()) if w not in STOP)
        )
        if not terms or not allowed:
            return dict(base, results=[], unavailable=[])
        # Expand only lexical search. BGE receives the customer's original wording.
        if trade_in_question(query):
            terms = list(dict.fromkeys([*terms, "trade", "credit"]))
        vec = self.encoder.query(query) if self.encoder else None
        backend = self._pg if self.mode == "postgres" else self._local
        lex, scores = backend(allowed, terms, vec)
        # Initial heuristic for this demo. Calibrate on representative questions.
        semantic = [c for c, s in scores.items() if s >= 0.50]
        ranked = fuse(lex, semantic)
        hits = [
            dict(
                self.docs[p["code"]],
                **{k: v for k, v in p.items() if k != "code"},
                cosine=scores.get(p["code"]),
            )
            for p in ranked[:limit]
        ]
        return dict(base, results=hits, unavailable=[])
