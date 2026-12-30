"""Load the synthetic policy corpus and rank eligible articles by keyword and semantic match."""

import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from .embeddings import BGE, MODEL, PREFIX

ROOT = Path(__file__).resolve().parent
REGIONS = ("EAST", "WEST")
MIN_SEMANTIC_SIMILARITY = 0.50
CODE = re.compile(r"\b([A-Z]{2,12})[-\u2010-\u2014](\d{2,8})\b", re.IGNORECASE)
STOP = set(
    "a an and are as at be by can do does for from how i if in is it me my of on or our should that the this to was what when where which why with you".split()
)


def load_docs(path=ROOT / "articles.json"):
    """Validate policy IDs and fill in global availability and effective dates."""
    docs = {}
    for row in json.loads(path.read_text(encoding="utf-8")):
        article = {"start": "2000-01-01", "end": "9999-12-31", "region": "ALL", **row}
        code = article["code"]
        if not CODE.fullmatch(code) or code != code.upper() or code in docs:
            raise ValueError("Invalid or duplicate article ID")
        if article["region"] not in (*REGIONS, "ALL") or (
            dt.date.fromisoformat(article["start"]) > dt.date.fromisoformat(article["end"])
        ):
            raise ValueError(f"Invalid scope for {code}")
        if not all(article[field].strip() for field in ("topic", "title", "body")):
            raise ValueError("Empty article")
        if len(f"{article['title']} {article['body']}".split()) > 220:
            raise ValueError("Split long documents into short, individually coded passages")
        docs[code] = article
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
    """Filter policy articles, then rank eligible matches using the selected backend."""

    def __init__(self, mode="postgres", encoder=None, path=ROOT / "articles.json", dsn=None):
        if mode not in ("postgres", "lite", "preview"):
            raise ValueError("Unknown backend")
        self.mode = mode
        self.docs = load_docs(path)
        self.topics = sorted({article["topic"] for article in self.docs.values()})
        self.encoder = None if mode == "preview" else (encoder or BGE())
        self.dsn = dsn or os.getenv("RETAIL_DATABASE_URL", "dbname=retail_lab")
        self.digest = hashlib.sha256(
            json.dumps([MODEL, PREFIX, "v1", self.docs], sort_keys=True).encode()
        ).hexdigest()
        if mode == "postgres":
            self._sync_postgres()
        elif self.encoder:
            self.vectors = self._encode_articles()

    def _encode_articles(self):
        texts = [f"{article['title']}. {article['body']}" for article in self.docs.values()]
        return dict(zip(self.docs, self.encoder.documents(texts), strict=True))

    def _connect(self):
        import psycopg

        return psycopg.connect(self.dsn, connect_timeout=5)

    def check_ready(self):
        if self.mode == "postgres":
            with self._connect() as con:
                con.execute("SELECT generation, embedding FROM retail_bge_v1 LIMIT 0")

    def _sync_postgres(self):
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
            vectors = self._encode_articles()
            for code, article in self.docs.items():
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
                        article["topic"],
                        article["region"],
                        article["start"],
                        article["end"],
                        article["title"],
                        article["body"],
                        json.dumps(vectors[code]),
                    ),
                )

    def _rank_postgres(self, allowed, terms, vector):
        # Pre-filter both candidate sets before limiting or ranking them.
        where = "generation=%s AND code=ANY(%s::text[])"
        with self._connect() as con:
            keyword = con.execute(
                """
                SELECT code FROM retail_bge_v1,
                websearch_to_tsquery('english', %s) AS term(q)
                WHERE """
                + where
                + """ AND words @@ q
                ORDER BY ts_rank_cd(words,q) DESC, code LIMIT 10""",
                (" OR ".join(terms), self.digest, allowed),
            ).fetchall()
            semantic = con.execute(
                """
                SELECT code, 1 - (embedding <=> %s::vector) AS similarity
                FROM retail_bge_v1 WHERE """
                + where
                + """
                ORDER BY similarity DESC, code LIMIT 10""",
                (json.dumps(vector), self.digest, allowed),
            ).fetchall()
        return [code for (code,) in keyword], dict(semantic)

    def _rank_sqlite(self, allowed, terms, vector):
        # For this tiny corpus an in-memory FTS table per request avoids file locks.
        phrase = " OR ".join(f'"{term}"' for term in terms)
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.execute(
                "CREATE VIRTUAL TABLE kb USING fts5(code UNINDEXED,title,body, tokenize='porter unicode61')"
            )
            connection.executemany(
                "INSERT INTO kb VALUES(?,?,?)",
                [(code, self.docs[code]["title"], self.docs[code]["body"]) for code in allowed],
            )
            keyword = [
                code for (code,) in connection.execute(
                    "SELECT code FROM kb WHERE kb MATCH ? ORDER BY bm25(kb,0,3,1),code LIMIT 10",
                    (phrase,),
                )
            ]

        semantic = {}
        if vector is not None:
            scores = {
                code: sum(x * y for x, y in zip(self.vectors[code], vector, strict=True))
                for code in allowed
            }
            semantic = dict(sorted(scores.items(), key=lambda hit: (-hit[1], hit[0]))[:10])
        return keyword, semantic

    def search(self, query, region="EAST", topic="", on=None, limit=4):
        query = query.strip()
        date = dt.date.fromisoformat(on) if on else dt.date.today()
        if not 1 <= len(query) <= 500 or not 1 <= limit <= 10:
            raise ValueError("Enter a question up to 500 characters and request 1–10 results.")
        if region not in REGIONS or topic not in ["", *self.topics]:
            raise ValueError("Invalid region or topic")

        on_date = date.isoformat()
        allowed = [
            code for code, article in self.docs.items()
            if article["region"] in ("ALL", region)
            and (not topic or topic == article["topic"])
            and article["start"] <= on_date <= article["end"]
        ]
        result = {
            "query": query, "region": region, "topic": topic, "on": on_date, "mode": self.mode,
            "results": [], "unavailable": [],
        }
        cited = list(dict.fromkeys(f"{prefix.upper()}-{number}" for prefix, number in CODE.findall(query)))
        if cited:
            # Exact citations stay visible even when a filter makes the article unavailable.
            result["results"] = [dict(self.docs[code], exact=True) for code in cited if code in allowed][:limit]
            result["unavailable"] = [code for code in cited if code not in allowed]
        elif allowed:
            result["results"] = self._rank_matches(query, allowed, limit)
        return result

    def _rank_matches(self, query, allowed, limit):
        terms = list(dict.fromkeys(
            word for word in re.findall(r"[a-z0-9]+", query.lower()) if word not in STOP
        ))
        if not terms:
            return []
        # Expand only lexical search. BGE receives the customer's original wording.
        if trade_in_question(query):
            terms = list(dict.fromkeys([*terms, "trade", "credit"]))

        vector = self.encoder.query(query) if self.encoder else None
        rank = self._rank_postgres if self.mode == "postgres" else self._rank_sqlite
        keyword, scores = rank(allowed, terms, vector)
        semantic = [code for code, score in scores.items() if score >= MIN_SEMANTIC_SIMILARITY]
        return [
            {**self.docs[match["code"]], **match, "cosine": scores.get(match["code"])}
            for match in fuse(keyword, semantic)[:limit]
        ]
