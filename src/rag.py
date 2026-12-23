"""Small TF-IDF retriever for the synthetic policy corpus."""

from pathlib import Path
import re
from typing import Dict, List

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


POLICY_PATH = Path(__file__).resolve().parents[1] / "data" / "risk_policies.md"
_HEADING = re.compile(r"^##\s+(POL-[A-Z0-9-]+):\s*(.+)$")


def load_policy_chunks(path: Path = POLICY_PATH) -> List[Dict[str, str]]:
    chunks: List[Dict[str, str]] = []
    current = None
    body: List[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = _HEADING.match(line)
        if match:
            if current:
                chunks.append({**current, "text": " ".join(body).strip()})
            current = {"policy_id": match.group(1), "title": match.group(2).strip()}
            body = []
        elif current and line.strip() and not line.startswith("#"):
            body.append(line.strip())
    if current:
        chunks.append({**current, "text": " ".join(body).strip()})
    return chunks


def retrieve_risk_policies(query: str, top_k: int = 3) -> List[Dict[str, object]]:
    """Return the most relevant policy chunks with stable policy IDs."""
    chunks = load_policy_chunks()
    if not chunks or top_k <= 0:
        return []
    corpus = [f"{chunk['title']} {chunk['text']}" for chunk in chunks]
    matrix = TfidfVectorizer(stop_words="english").fit_transform(corpus + [query])
    scores = cosine_similarity(matrix[-1], matrix[:-1]).ravel()
    ranked = sorted(range(len(chunks)), key=lambda index: (-scores[index], chunks[index]["policy_id"]))
    return [
        {**chunks[index], "score": round(float(scores[index]), 4)}
        for index in ranked[: min(top_k, len(chunks))]
    ]