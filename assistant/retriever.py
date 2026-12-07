"""Heading-based handbook parser, BM25 retriever, and extractive fallback."""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "do", "does",
    "for", "from", "get", "got", "has", "have", "how", "i", "if", "in", "into",
    "is", "it", "its", "long", "many", "may", "me", "much", "my", "no", "not",
    "of", "on", "or", "our", "per", "please", "should", "so", "some", "that",
    "the", "their", "them", "there", "these", "they", "this", "to", "up", "us",
    "was", "we", "what", "when", "where", "which", "who", "will", "with",
    "would", "you", "your",
})

SYNONYMS: dict[str, list[str]] = {
    "wfh": ["work", "home", "hybrid", "remote"],
    "remote": ["wfh", "home", "hybrid"],
    "memory": ["ram", "gb"],
    "ram": ["memory", "gb"],
    "laptop": ["computer", "device", "it"],
    "hotel": ["accommodation", "lodging", "stay", "travel"],
    "cab": ["taxi", "local", "travel", "car"],
    "taxi": ["cab", "local", "travel"],
    "bus": ["transport", "shuttle", "commute"],
    "train": ["rail", "railway", "travel"],
    "railway": ["rail", "train"],
    "salary": ["pay", "payroll", "ctc", "compensation"],
    "pay": ["salary", "payroll", "reimburse", "allowance"],
    "leaves": ["leave"],
    "holidays": ["holiday"],
    "parents": ["parent", "mother", "father"],
    "parent": ["parents", "mother", "father"],
    "insurance": ["cover", "insured", "health", "medical"],
    "insured": ["insurance", "cover"],
    "manager": ["managers", "lead"],
    "engineer": ["engineers", "developer", "software"],
    "software": ["developer", "engineer", "dev"],
    "resign": ["notice", "leaving", "exit"],
    "quit": ["notice", "leaving", "exit"],
    "fire": ["fired", "termination", "disciplinary"],
    "maternity": ["pregnancy", "childbirth"],
    "paternity": ["father", "newborn"],
}


@dataclass(frozen=True)
class Section:
    number: str
    title: str
    full_heading: str
    chapter: str
    body: str


def tokenize(text: str, expand_synonyms: bool = False) -> list[str]:
    """Lowercase alphanumeric tokenization with light normalization."""
    raw = re.findall(r"[a-z0-9]+", text.lower())
    tokens: list[str] = []
    for tok in raw:
        if tok in STOPWORDS:
            continue
        norm = tok[:-1] if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss") else tok
        tokens.append(norm)
        if expand_synonyms and tok in SYNONYMS:
            tokens.extend(SYNONYMS[tok])
        elif expand_synonyms and norm in SYNONYMS:
            tokens.extend(SYNONYMS[norm])
    return tokens


def parse_handbook(markdown_text: str) -> list[Section]:
    """Split handbook Markdown into ### sections, excluding Contents and Appendix A."""
    sections: list[Section] = []
    current_chapter = ""
    skip_chapter = False

    heading_re = re.compile(r"^(#{2,3})\s+(.+?)\s*$")
    sec_num_re = re.compile(r"^([A-Z]\.\d+|\d+\.\d+)\s+(.+)$")

    current_num = ""
    current_title = ""
    current_full = ""
    buf: list[str] = []

    def flush() -> None:
        if current_full and buf:
            body = "\n".join(buf).strip()
            if body:
                sections.append(
                    Section(
                        number=current_num,
                        title=current_title,
                        full_heading=current_full,
                        chapter=current_chapter,
                        body=body,
                    )
                )

    for line in markdown_text.splitlines():
        m = heading_re.match(line)
        if m:
            level, text = m.group(1), m.group(2).strip()
            if level == "##":
                flush()
                current_num = current_title = current_full = ""
                buf = []
                current_chapter = text
                lower = text.lower()
                skip_chapter = lower == "contents" or lower.startswith("appendix a")
            elif level == "###" and not skip_chapter:
                flush()
                buf = []
                sm = sec_num_re.match(text)
                if sm:
                    current_num, current_title = sm.group(1), sm.group(2).strip()
                    current_full = text
                else:
                    current_num = ""
                    current_title = text
                    current_full = text
            continue

        if not skip_chapter and current_full:
            buf.append(line)

    flush()
    return sections


class BM25Index:
    """Pure-Python BM25 index over handbook sections with heading boost."""

    def __init__(self, sections: list[Section], k1: float = 1.5, b: float = 0.75) -> None:
        self.sections = sections
        self.k1 = k1
        self.b = b
        self.doc_tokens: list[Counter[str]] = []
        self.title_tokens: list[set[str]] = []
        self.doc_lens: list[int] = []
        self.df: Counter[str] = Counter()

        for sec in sections:
            combined = f"{sec.full_heading} {sec.full_heading} {sec.full_heading} {sec.chapter} {sec.body}"
            toks = tokenize(combined, expand_synonyms=False)
            counts = Counter(toks)
            self.doc_tokens.append(counts)
            self.title_tokens.append(set(tokenize(sec.title, expand_synonyms=False)))
            self.doc_lens.append(len(toks))
            for t in counts:
                self.df[t] += 1

        self.n_docs = len(sections)
        self.avgdl = sum(self.doc_lens) / self.n_docs if self.n_docs else 1.0

    def search(self, query: str, top_k: int = 3) -> list[tuple[Section, float]]:
        q_tokens = tokenize(query, expand_synonyms=True)
        if not q_tokens or not self.sections:
            return []

        q_unique = list(dict.fromkeys(q_tokens))
        q_set = set(q_unique)
        scores: list[tuple[int, float]] = []

        for idx, counts in enumerate(self.doc_tokens):
            dl = self.doc_lens[idx]
            score = 0.0
            for term in q_unique:
                tf = counts.get(term, 0)
                if tf == 0:
                    continue
                df = self.df.get(term, 0)
                idf = math.log((self.n_docs - df + 0.5) / (df + 0.5) + 1.0)
                denom = tf + self.k1 * (1.0 - self.b + self.b * (dl / self.avgdl))
                score += idf * (tf * (self.k1 + 1.0)) / denom

            # Bonus when query terms match the section title directly
            title_hits = len(q_set & self.title_tokens[idx])
            if title_hits:
                score += title_hits * 2.5

            if score > 0:
                scores.append((idx, score))

        scores.sort(key=lambda x: x[1], reverse=True)
        return [(self.sections[i], s) for i, s in scores[:top_k]]


def _parse_table_rows(lines: list[str]) -> list[tuple[int, str]]:
    """Convert Markdown table blocks into (line_idx, 'Col1: Val1 | Col2: Val2') strings."""
    results: list[tuple[int, str]] = []
    i = 0
    while i < len(lines):
        if lines[i].startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s\-:|]+\|$", lines[i + 1]):
            headers = [h.strip() for h in lines[i].strip("|").split("|")]
            j = i + 2
            while j < len(lines) and lines[j].startswith("|"):
                cells = [c.strip() for c in lines[j].strip("|").split("|")]
                pairs = [f"{h}: {c}" for h, c in zip(headers, cells) if h and c]
                if pairs:
                    results.append((j, " | ".join(pairs)))
                j += 1
            i = j
        else:
            i += 1
    return results


def extract_answer(question: str, section: Section, max_chars: int = 750) -> str:
    """Pick the most relevant sentences or table rows from a section."""
    q_terms = set(tokenize(question, expand_synonyms=True))
    lines = [ln.strip() for ln in section.body.splitlines() if ln.strip()]

    candidates: list[tuple[float, int, str]] = []

    # 1. Extract structured table rows with their column headers
    table_line_indices: set[int] = set()
    i = 0
    while i < len(lines):
        if lines[i].startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s\-:|]+\|$", lines[i + 1]):
            table_line_indices.update({i, i + 1})
            headers = [h.strip() for h in lines[i].strip("|").split("|")]
            j = i + 2
            while j < len(lines) and lines[j].startswith("|"):
                table_line_indices.add(j)
                cells = [c.strip() for c in lines[j].strip("|").split("|")]
                row_text = " | ".join(f"{h}: {c}" for h, c in zip(headers, cells) if h and c)
                row_terms = set(tokenize(row_text, expand_synonyms=False))
                overlap = len(q_terms & row_terms)
                # Extra boost if the first cell (row key, e.g. G2 or Manager) matches the query
                key_terms = set(tokenize(cells[0], expand_synonyms=False)) if cells else set()
                key_bonus = 4.0 if (q_terms & key_terms) else 0.0
                if overlap > 0:
                    candidates.append((overlap * 3.0 + key_bonus + 1.0, j * 100, row_text))
                j += 1
            i = j
        else:
            i += 1

    # 2. Extract prose sentences (excluding table lines)
    for idx, line in enumerate(lines):
        if idx in table_line_indices or line.startswith("|"):
            continue
        clean = re.sub(r"\*\*(.+?)\*\*", r"\1", line)
        parts = re.split(r"(?<=[.!?])\s+", clean)
        for p_idx, part in enumerate(parts):
            part = part.strip()
            if not part:
                continue
            p_terms = set(tokenize(part, expand_synonyms=False))
            overlap = len(q_terms & p_terms)
            has_num = 1.0 if re.search(r"\d", part) else 0.0
            example_penalty = -1.5 if part.lower().startswith("example:") else 0.0
            score = overlap * 3.0 + has_num * 0.5 + example_penalty
            if overlap > 0:
                candidates.append((score, idx * 100 + p_idx, part))

    if not candidates:
        fallback = " ".join(ln for ln in lines[:3] if not ln.startswith("|"))
        return (fallback or " ".join(lines[:3]))[:max_chars].rstrip()

    candidates.sort(key=lambda x: (-x[0], x[1]))
    chosen: list[str] = []
    seen: set[str] = set()
    total = 0
    for _, _, sent in candidates:
        if sent in seen:
            continue
        if total + len(sent) + 1 > max_chars and chosen:
            break
        seen.add(sent)
        chosen.append(sent)
        total += len(sent) + 1
        if len(chosen) >= 3:
            break

    return " ".join(chosen)[:max_chars].strip()
