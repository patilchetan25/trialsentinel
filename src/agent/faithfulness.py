"""Faithfulness: is every cited claim really supported by the sources it cites? (LLM-as-judge)"""

import re
from typing import Literal

from pydantic import BaseModel, Field

# One citation block: [NCT01234567], [MODEL], or several IDs: [NCT01234567, NCT07654321]
CITATION = re.compile(r"\[((?:NCT\d{8}|MODEL)(?:\s*,\s*(?:NCT\d{8}|MODEL))*)\]")

JUDGE_INSTRUCTIONS = (
    "You check claims from a clinical trial risk report against their sources.\n"
    "For each claim, use ONLY the <new_trial> description and the sources given with that claim:\n"
    "- SUPPORTED: the sources state it (paraphrases and rounded numbers are fine).\n"
    "- CONTRADICTED: the sources state the opposite.\n"
    "- NOT_SUPPORTED: the sources don't say it.\n"
    "Return exactly one verdict per claim index."
)


class Verdict(BaseModel):
    index: int = Field(description="The claim's index")
    verdict: Literal["SUPPORTED", "NOT_SUPPORTED", "CONTRADICTED"]


class Verdicts(BaseModel):
    verdicts: list[Verdict]


# A sentence ends right after a citation block: "... [NCT01234567]. Next sentence ..."
SENTENCE_END = re.compile(r"(?<=\])\.?\s+")


def extract_claims(report: str) -> list[dict]:
    """Each cited sentence becomes one claim: its text (citations removed) and cited IDs."""
    claims = []
    for line in report.splitlines():
        for sentence in SENTENCE_END.split(line.strip().lstrip("*-# ").strip()):
            ids = [
                i.strip()
                for block in CITATION.findall(sentence)
                for i in block.split(",")
            ]
            claim = CITATION.sub("", sentence).strip(" .;:")
            if ids and len(claim) > 15:  # skip headings and empty leftovers
                claims.append({"claim": claim, "ids": list(dict.fromkeys(ids))})
    return claims


def judge_claims(judge, claims: list[dict], sources: dict, new_trial: str) -> list[str]:
    """One judge call: a verdict per claim. A missing verdict counts as NOT_SUPPORTED."""
    blocks = [f"<new_trial>{new_trial}</new_trial>"]
    for n, c in enumerate(claims):
        cited = "\n".join(
            f"<source id='{i}'>{sources.get(i, 'MISSING')}</source>" for i in c["ids"]
        )
        blocks.append(f"<claim index='{n}'>{c['claim']}</claim>\n{cited}")
    result = judge.invoke(JUDGE_INSTRUCTIONS + "\n\n" + "\n\n".join(blocks))
    verdicts = {v.index: v.verdict for v in result.verdicts}
    return [verdicts.get(n, "NOT_SUPPORTED") for n in range(len(claims))]


def faithfulness_score(verdicts: list[str]) -> float:
    """Share of claims the judge found SUPPORTED (0.0 if there are no claims)."""
    if not verdicts:
        return 0.0
    return round(sum(v == "SUPPORTED" for v in verdicts) / len(verdicts), 3)
