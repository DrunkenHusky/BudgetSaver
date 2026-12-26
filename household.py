"""Local preferences for the shared household. Construct a fresh Context per comparison."""

import json
import re
import unicodedata
from collections import defaultdict
from datetime import timedelta
from functools import lru_cache
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

import ai_provider
import prices
import storage
from config import today

_PROFILE = "household_profile"
_CHOICE = "household_choice:"
_TERM = Annotated[str, Field(min_length=1, max_length=80)]
_WORDS = re.compile(r"[^\W_]+")
_BIO = re.compile(r"\b(?:bio|biosuisse|naturaplan|demeter|organic|biologique|biologico)\b")
_CH = re.compile(r"\b(?:ch|schweiz|schweizer(?:isch(?:e[nrms]?)?)?|swiss|suisse|svizzer[ao])\b")
_PRIVATE = re.compile(
    r"\b(?:m ?budget|m ?classic|migros bio|prix garantie|qualite prix|naturaplan|naturafarm|"
    r"denner bio|denner primess|milsani|milbona|gut bio|freshona|vemondo|lupilu|combino|"
    r"chef select|happy harvest|choceur|barissimo|tandil|cien|lacura)\b"
)


def _key(text: str) -> str:
    text = text.casefold()
    if not text.isascii():
        text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return " ".join(_WORDS.findall(text))


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    enabled: bool = False
    model: str = Field(default="", max_length=200)
    learn: bool = False
    organic: bool = False
    swiss: bool = False
    private_label: bool = False
    max_premium: int = Field(default=25, ge=0, le=100)
    brands: list[_TERM] = Field(default_factory=list, max_length=50)
    avoid: list[_TERM] = Field(default_factory=list, max_length=50)

    @field_validator("brands", "avoid")
    @classmethod
    def unique_terms(cls, values):
        terms = {}
        for value in values:
            key = _key(value)
            if not key:
                raise ValueError("Jeder Begriff muss mindestens einen Buchstaben oder eine Zahl enthalten.")
            terms.setdefault(key, " ".join(value.split()))
        return list(terms.values())


def load_with_consent() -> tuple[Profile, bool]:
    # Never send saved lists to a new destination on the strength of an old opt-in.
    data = storage.settings(_PROFILE, {})
    consent = data.pop("_ai_destination", None)
    profile = Profile.model_validate(data)
    changed = profile.enabled and (not consent or consent != ai_provider.config()["namespace"])
    if changed:
        profile.enabled = False
    return profile, changed


def load() -> Profile:
    return load_with_consent()[0]


def save(profile: Profile) -> None:
    data = profile.model_dump()
    if profile.enabled:
        data["_ai_destination"] = ai_provider.config()["namespace"]
    storage.save(_PROFILE, data)


def _name(text, limit):
    if not isinstance(text, str):
        raise ValueError("Bitte einen Namen eingeben.")
    text = " ".join(text.split())
    if not _key(text) or len(text) > limit:
        raise ValueError(f"Bitte einen Namen mit höchstens {limit} Zeichen eingeben.")
    return text


def remember(query: str, product: str) -> None:
    """Use one settings row per query so simultaneous selections don't overwrite other rows."""
    query, product = _name(query, 120), _name(product, 210)
    storage.save(_CHOICE + _key(query), {"query": query, "product": product})


def memory() -> list[dict]:
    with storage.db() as db:
        rows = db.execute(
            "SELECT value FROM settings WHERE key GLOB ? ORDER BY rowid DESC", (_CHOICE + "*",)
        )
        return [json.loads(row[0]) for row in rows]


def forget(query: str | None = None) -> None:
    with storage.db() as db:
        if query is None:
            db.execute("DELETE FROM settings WHERE key GLOB ?", (_CHOICE + "*",))
        else:
            db.execute("DELETE FROM settings WHERE key=?", (_CHOICE + _key(_name(query, 120)),))


def _exclusion(term: str) -> str:
    # Conservative name filtering only. A short substring such as 'Ei' also occurs in 'Reis'.
    if term in ("ei", "eier"):
        return r"\b(?:ei|eier\w*|eigelb|eiweiss|vollei|huhnerei|freilandei|\w+eier)\b"
    if term.endswith("nusse"):
        term = term[:-1]
    elif term.endswith("mandeln"):
        term = term[:-1]
    if len(term) < 4 or " " in term:
        return r"\b" + re.escape(term) + r"\b"
    return re.escape(term)


def _receipts():
    """Only confirmed, still-existing receipts. Repeated lines count once per document."""
    last = today()
    first = last - timedelta(days=89)
    with storage.db() as db:
        # The chronology index would scan 90 days of web snapshots. Use the much smaller imports index.
        rows = db.execute(
            """SELECT p.name, i.id
               FROM prices p INDEXED BY import_names JOIN imports i ON i.id=p.batch
               WHERE p.source!='web' AND p.source='receipt' AND i.kind='receipt'
                 AND i.observed BETWEEN ? AND ? AND p.observed=i.observed
               ORDER BY i.observed DESC, i.id DESC, p.id DESC""",
            (first.isoformat(), last.isoformat()),
        )
        names, batches = {}, defaultdict(set)
        for name, batch in rows:
            key = _key(name)
            if key:
                names.setdefault(key, name)
                batches[key].add(batch)
    # Stable sort breaks frequency ties in favour of the latest purchase.
    return {k: (names[k], len(batches[k])) for k in sorted(names, key=lambda k: -len(batches[k]))}


class Context:
    """Snapshot shared between candidate filtering, scoring and suggestions within a request."""

    def __init__(self, profile: Profile | None = None):
        self.profile = load() if profile is None else profile.model_copy(deep=True)
        p = self.profile
        self._key = lru_cache(maxsize=8192)(_key)
        self._manual = {_key(m["query"]): m["product"] for m in memory()}
        self._avoid = re.compile("|".join(_exclusion(_key(t)) for t in p.avoid)) if p.avoid else None
        self._preferences = []
        if p.organic:
            self._preferences.append((_BIO, "Bio im Namen"))
        if p.swiss:
            self._preferences.append((_CH, "Schweiz im Namen"))
        if p.private_label:
            self._preferences.append((_PRIVATE, "Eigenmarke"))
        if p.brands:
            brands = "|".join(re.escape(_key(b)) for b in p.brands)
            self._preferences.append((re.compile(r"\b(?:" + brands + r")\b"), "Wunschmarke"))
        self._learned = _receipts() if p.learn else {}
        self._index = defaultdict(list)
        for name, _ in self._learned.values():
            for term in prices._terms(name):
                self._index[term].append(name)

    def blocked(self, product_name: str) -> bool:
        return bool(self._avoid and self._avoid.search(self._key(product_name)))

    def remembered(self, query: str, product_name: str) -> bool:
        """Check the explicit choice using the same normalisation as remember() and forget()."""
        if not self._manual:
            return False
        manual = self._manual.get(self._key(query))
        return manual is not None and self._key(product_name) == self._key(manual)

    def score(self, query: str, product_name: str) -> tuple[int, list[str]]:
        if not (self._manual or self._learned or self._preferences) or self.blocked(product_name):
            return 0, []
        key = self._key(product_name)
        score, reasons = 0, []
        if self.remembered(query, product_name):
            score += 100
            reasons.append("Gemerkt")
        if key in self._learned and prices.matches(query, product_name):
            count = self._learned[key][1]
            score += min(20, 5 * count)
            reasons.append("1 Kassenbon" if count == 1 else f"{count} Kassenbons")
        for pattern, reason in self._preferences:
            if pattern.search(key):
                score += 5
                reasons.append(reason)
        return score, reasons

    def hints(self, query: str) -> list[str]:
        manual = self._manual.get(self._key(query))
        result = {}
        if manual and not self.blocked(manual):
            result[self._key(manual)] = manual
        if self._index:
            tokens = prices._terms(query)
            candidates = min((self._index.get(t, ()) for t in tokens), key=len, default=())
            for product in candidates:
                if not self.blocked(product) and prices.matches(query, product):
                    result.setdefault(self._key(product), product)
                    if len(result) >= 5:
                        break
        return list(result.values())
