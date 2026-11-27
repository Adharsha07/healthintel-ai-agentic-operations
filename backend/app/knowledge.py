"""Offline, hybrid lexical retrieval for local HealthIntel policy material.

This module intentionally has no model or network dependency. It combines a small
BM25-style score with phrase and domain-synonym boosts, then returns stable policy
citation IDs suitable for the copilot's existing response contract.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Sequence


DEFAULT_POLICY_PATH = (
    Path(__file__).resolve().parent.parent
    / "policies"
    / "sample_hospital_operations_policy.md"
)

_HEADING = re.compile(r"(?m)^##\s+\[(POL-[A-Z0-9-]+)\]\s+(.+?)\s*$")
_WORD = re.compile(r"[a-z0-9]+")
_CITATION_ID = re.compile(r"\bPOL-[A-Z0-9-]+\b", re.IGNORECASE)
_STOPWORDS = {
    "a", "about", "an", "and", "are", "as", "at", "be", "by", "can",
    "could", "do", "does", "for", "from", "how", "i", "in", "is", "it",
    "me", "of", "on", "or", "our", "please", "should", "tell", "that",
    "the", "their", "them", "there", "this", "to", "we", "what", "when",
    "where", "which", "who", "why", "with", "would",
}

# Query expansion is intentionally small and domain-specific. It improves recall
# for common operational wording without calling a hosted service or embedding model.
_CONCEPTS: dict[str, set[str]] = {
    "capacity": {
        "bed", "beds", "occupancy", "occupied", "staffed", "shortage",
        "escalation", "pressure", "available",
    },
    "flow": {
        "discharge", "discharges", "handoff", "transport", "paperwork",
        "delay", "delays", "administrative", "patient",
    },
    "governance": {
        "human", "manager", "authorized", "approve", "approval", "review",
        "execute", "action", "automatic", "automatically", "autonomous",
        "system", "change",
    },
    "data": {
        "synthetic", "patient", "confidential", "privacy", "phi", "public",
        "licensed", "records",
    },
}

_CATEGORY_BY_PREFIX = {
    "POL-CAP-": "capacity",
    "POL-FLOW-": "flow",
    "POL-GOV-": "governance",
    "POL-DATA-": "data",
}


@dataclass(frozen=True)
class PolicySection:
    """One policy section and its stable source citation metadata."""

    section_id: str
    title: str
    body: str
    source: str
    category: str
    tags: tuple[str, ...]

    @property
    def citation(self) -> str:
        return f"{self.section_id} — {self.title}"

    @property
    def searchable_text(self) -> str:
        return f"{self.title}\n{self.body}"


def parse_policy_document(text: str, *, source: str = "local policy") -> list[PolicySection]:
    """Parse sections using the stable `## [POL-ID] Title` heading convention."""

    matches = list(_HEADING.finditer(text))
    sections: list[PolicySection] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        section_id = match.group(1).upper()
        title = match.group(2).strip()
        body = text[match.end() : end].strip()
        if not body:
            continue
        category = next(
            (value for prefix, value in _CATEGORY_BY_PREFIX.items() if section_id.startswith(prefix)),
            "general",
        )
        tags = tuple(sorted({category, section_id.lower(), *_WORD.findall(title.lower())}))
        sections.append(
            PolicySection(
                section_id=section_id,
                title=title,
                body=body,
                source=source,
                category=category,
                tags=tags,
            )
        )
    return sections


def load_policy_sections(
    policy_path: str | Path = DEFAULT_POLICY_PATH,
) -> list[PolicySection]:
    """Load and parse a local UTF-8 policy Markdown file."""

    path = Path(policy_path)
    return parse_policy_document(path.read_text(encoding="utf-8"), source=path.name)


def _normalize_token(token: str) -> str:
    token = token.lower()
    irregular = {
        "beds": "bed",
        "policies": "policy",
        "approvals": "approval",
        "discharges": "discharge",
        "delays": "delay",
        "changes": "change",
        "records": "record",
        "automatically": "automatic",
        "autonomously": "autonomous",
        "authorized": "authorize",
        "authorization": "authorize",
        "reviewing": "review",
        "reviewed": "review",
        "staffed": "staff",
        "occupancy": "occupy",
        "occupied": "occupy",
    }
    if token in irregular:
        return irregular[token]
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 4 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _tokens(text: str, *, query: bool = False) -> list[str]:
    result = [_normalize_token(token) for token in _WORD.findall(text.lower())]
    if query:
        result = [token for token in result if token not in _STOPWORDS]
    return result


def _expand_query(tokens: Sequence[str]) -> Counter[str]:
    expanded: Counter[str] = Counter(tokens)
    normalized_concepts = {
        category: {_normalize_token(alias) for alias in aliases | {category}}
        for category, aliases in _CONCEPTS.items()
    }
    for category, aliases in normalized_concepts.items():
        if any(token in aliases for token in tokens):
            # Exact query terms keep full weight; inferred aliases get a smaller
            # weight so they improve recall without overwhelming lexical evidence.
            for alias in aliases:
                if alias not in expanded:
                    expanded[alias] = 0.35
    return expanded


def _passes_filters(
    section: PolicySection,
    metadata_filters: Mapping[str, object] | None,
) -> bool:
    if not metadata_filters:
        return True
    metadata: dict[str, object] = {
        "category": section.category,
        "section_id": section.section_id,
        "source": section.source,
        "title": section.title,
        "tags": section.tags,
    }
    for key, expected in metadata_filters.items():
        if key not in metadata:
            return False
        actual = metadata[key]
        if isinstance(expected, (set, frozenset, list, tuple)):
            wanted = {str(item).casefold() for item in expected}
            if isinstance(actual, (set, frozenset, list, tuple)):
                available = {str(item).casefold() for item in actual}
                if not wanted.intersection(available):
                    return False
            elif str(actual).casefold() not in wanted:
                return False
        elif str(actual).casefold() != str(expected).casefold():
            return False
    return True


def _bm25_score(
    query_terms: Counter[str],
    document_terms: Counter[str],
    document_length: int,
    average_length: float,
    document_frequency: Mapping[str, int],
    document_count: int,
    *,
    k1: float = 1.5,
    b: float = 0.75,
) -> float:
    score = 0.0
    for term, query_weight in query_terms.items():
        frequency = document_terms.get(term, 0)
        if not frequency:
            continue
        df = document_frequency.get(term, 0)
        idf = math.log(1 + (document_count - df + 0.5) / (df + 0.5))
        denominator = frequency + k1 * (
            1 - b + b * document_length / max(1.0, average_length)
        )
        score += query_weight * idf * (frequency * (k1 + 1)) / denominator
    return score


def _phrase_boost(query: str, section: PolicySection) -> float:
    query_tokens = _tokens(query, query=True)
    document_tokens = _tokens(section.searchable_text)
    if len(query_tokens) < 2:
        return 0.0
    query_bigrams = set(zip(query_tokens, query_tokens[1:]))
    document_bigrams = set(zip(document_tokens, document_tokens[1:]))
    overlap = len(query_bigrams & document_bigrams)
    normalized_query = " ".join(query_tokens)
    normalized_document = " ".join(document_tokens)
    exact_phrase = 1.25 if normalized_query and normalized_query in normalized_document else 0.0
    return min(1.5, overlap * 0.3) + exact_phrase


def retrieve_policy(
    query: str,
    limit: int = 2,
    *,
    policy_path: str | Path = DEFAULT_POLICY_PATH,
    sections: Sequence[PolicySection] | None = None,
    metadata_filters: Mapping[str, object] | None = None,
) -> list[dict]:
    """Return relevant local policy excerpts with stable citations.

    The ranking combines BM25-style term relevance, domain query expansion, and
    phrase overlap. Optional metadata filters support category, section ID, source,
    title, and tags. Results keep the response shape used by the API.
    """

    if limit <= 0 or not query.strip():
        return []
    corpus = list(sections) if sections is not None else load_policy_sections(policy_path)
    corpus = [section for section in corpus if _passes_filters(section, metadata_filters)]
    if not corpus:
        return []

    query_tokens = _tokens(query, query=True)
    if not query_tokens:
        return []
    query_terms = _expand_query(query_tokens)

    document_tokens = [_tokens(section.searchable_text) for section in corpus]
    document_counters = [Counter(tokens) for tokens in document_tokens]
    document_frequency: Counter[str] = Counter()
    for counter in document_counters:
        document_frequency.update(counter.keys())
    average_length = sum(map(len, document_tokens)) / max(1, len(document_tokens))

    ranked: list[tuple[float, str, PolicySection]] = []
    for section, tokens, counter in zip(corpus, document_tokens, document_counters):
        score = _bm25_score(
            query_terms,
            counter,
            len(tokens),
            average_length,
            document_frequency,
            len(corpus),
        )
        score += _phrase_boost(query, section)
        if score > 0:
            ranked.append((score, section.section_id, section))

    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [
        {
            "citation": section.citation,
            "excerpt": section.body[:500],
            "relevance": round(score, 4),
        }
        for score, _, section in ranked[:limit]
    ]


def is_valid_policy_citation(
    citation: str | Mapping[str, object],
    *,
    policy_path: str | Path = DEFAULT_POLICY_PATH,
    sections: Sequence[PolicySection] | None = None,
) -> bool:
    """Return whether a citation contains an ID present in the local policy file."""

    if isinstance(citation, Mapping):
        citation_value = citation.get("citation", "")
    else:
        citation_value = citation
    if not isinstance(citation_value, str):
        return False
    citation_ids = {match.upper() for match in _CITATION_ID.findall(citation_value)}
    if not citation_ids:
        return False
    policy_ids = {
        section.section_id
        for section in (sections if sections is not None else load_policy_sections(policy_path))
    }
    return bool(citation_ids & policy_ids)


def invalid_policy_citations(
    citations: Iterable[str | Mapping[str, object]],
    *,
    policy_path: str | Path = DEFAULT_POLICY_PATH,
    sections: Sequence[PolicySection] | None = None,
) -> list[str]:
    """List invalid citation strings from an answer's citation collection."""

    loaded_sections = list(sections) if sections is not None else load_policy_sections(policy_path)
    invalid: list[str] = []
    for citation in citations:
        citation_value = citation.get("citation", "") if isinstance(citation, Mapping) else citation
        label = citation_value if isinstance(citation_value, str) else str(citation_value)
        if not is_valid_policy_citation(
            citation,
            policy_path=policy_path,
            sections=loaded_sections,
        ):
            invalid.append(label)
    return invalid


def validate_policy_citations(
    citations: Iterable[str | Mapping[str, object]],
    *,
    policy_path: str | Path = DEFAULT_POLICY_PATH,
    sections: Sequence[PolicySection] | None = None,
) -> bool:
    """Return True when every provided policy citation resolves to a known ID."""

    return not invalid_policy_citations(
        citations,
        policy_path=policy_path,
        sections=sections,
    )
