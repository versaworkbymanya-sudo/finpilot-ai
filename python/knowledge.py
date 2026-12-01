"""Workspace-scoped policy retrieval with local feature embeddings and SQLite vector distance."""
from collections import Counter
from contextlib import closing
import hashlib
from pathlib import Path
import re
import sqlite3
import struct
import sqlite_vec
from worker_io import run_parser

STOP = set("a an the of for with from to in and is are on what how should must can does be all".split())


def tokens(text):
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP]


def embedding(text):
    vector = [0.] * 512
    for word, count in Counter(tokens(text)).items():
        index = int.from_bytes(hashlib.blake2b(word.encode(), digest_size=4).digest(), "little")
        vector[index % len(vector)] += count
    return struct.pack("<512f", *vector)


class Knowledge:
    def __init__(self, path, owner):
        self.path, self.owner = path, owner
        with closing(self.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS policy_chunks (
                owner TEXT, filename TEXT, page INTEGER, part INTEGER, passage TEXT, vector BLOB,
                PRIMARY KEY(owner, filename, page, part))""")

            columns = {row[1] for row in db.execute("PRAGMA table_info(policy_chunks)")}
            if "document_sha256" not in columns:
                db.execute("BEGIN IMMEDIATE")
                if "document_sha256" not in {r[1] for r in db.execute("PRAGMA table_info(policy_chunks)")}:
                    db.execute("ALTER TABLE policy_chunks ADD COLUMN document_sha256 TEXT")

    def connect(self):
        db = sqlite3.connect(self.path)
        db.enable_load_extension(True)
        try:
            sqlite_vec.load(db)
        finally:
            db.enable_load_extension(False)
        return db

    def ingest(self, role, filename, content):
        if role != "administrator":
            raise PermissionError("Only administrators may replace a policy")
        if len(content) > 4 * 1024 * 1024 or len(filename) > 200:
            raise ValueError("Policy exceeds the file limit")
        ext = Path(filename).suffix.lower()
        if ext == ".pdf":
            pages = run_parser("policy", filename, content)
        elif ext in {".txt", ".md"}:
            pages = [content.decode("utf-8-sig")]
        else:
            raise ValueError("Choose a text PDF, TXT or Markdown policy")
        if sum(map(len, pages)) > 500_000:
            raise ValueError("Policy text exceeds the limit")
        digest = hashlib.sha256(content).hexdigest()
        chunks = []
        for page, text in enumerate(pages, 1):
            words = text.split()
            for offset in range(0, len(words), 100):
                passage = " ".join(words[offset:offset + 125])
                if tokens(passage):
                    chunks.append((self.owner, filename, page, offset // 100 + 1, passage, embedding(passage), digest))
        if not chunks:
            raise ValueError("Policy contains no indexable text")
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM policy_chunks WHERE owner=? AND filename=?", (self.owner, filename))
            db.executemany("INSERT INTO policy_chunks(owner,filename,page,part,passage,vector,document_sha256) VALUES(?,?,?,?,?,?,?)", chunks)
        return len(chunks)

    def remove(self, role, filename):
        if role != "administrator":
            raise PermissionError("Only administrators may remove policies")
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM policy_chunks WHERE owner=? AND filename=?", (self.owner, filename))

    def search(self, query):
        words = set(tokens(query[:1000]))
        if not words:
            return []
        with closing(self.connect()) as db:
            rows = db.execute("""SELECT filename,page,part,passage,vec_distance_cosine(vector,?),document_sha256
                              FROM policy_chunks WHERE owner=? ORDER BY 5,filename,page,part LIMIT 15""",
                              (embedding(query[:1000]), self.owner)).fetchall()
        return [dict(filename=name, page=page, chunk=part, passage=quote, document_sha256=digest, similarity=round(1-distance, 3))
                for name, page, part, quote, distance, digest in rows
                if distance < 0.85 and words.intersection(tokens(quote))][:3]
