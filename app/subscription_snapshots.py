"""Versioned immutable subscription agreement snapshot; legacy terms remain readable."""
from dataclasses import asdict, dataclass
from datetime import date
import hashlib
import json
import re
from .subscription_agreements import AgreementTerms


def canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


@dataclass(frozen=True, slots=True)
class PlanDraft:
    revision: str
    terms: AgreementTerms
    city_id: str
    delivery_snapshots: tuple[str, ...]

    def __post_init__(self):
        if not isinstance(self.revision, str) or not re.fullmatch(r"[a-f0-9]{64}", self.revision):
            raise ValueError("Invalid offer revision")
        if not isinstance(self.terms, AgreementTerms):
            raise ValueError("Invalid agreement terms")
        if not isinstance(self.city_id, str) or not 1 <= len(self.city_id) <= 80:
            raise ValueError("Invalid city")
        if type(self.delivery_snapshots) is not tuple or len(self.delivery_snapshots) != self.terms.deliveries:
            raise ValueError("Invalid delivery count")
        for raw in self.delivery_snapshots:
            if type(raw) is not str:
                raise ValueError("Invalid delivery snapshot")
            menu = json.loads(raw)
            if (not isinstance(menu, list) or not menu
                    or any(not isinstance(line, dict) or not line for line in menu)
                    or canonical_json(menu) != raw):
                raise ValueError("Invalid delivery snapshot")

    def serialize(self) -> str:
        return canonical_json({
            "version": 1, "revision": self.revision, "terms": asdict(self.terms),
            "city_id": self.city_id, "delivery_snapshots": self.delivery_snapshots,
        })

    def fingerprint(self, anchor: date) -> str:
        if type(anchor) is not date:
            raise ValueError("Invalid anchor")
        return hashlib.sha256(canonical_json({
            "anchor": anchor.isoformat(), "agreement": self.serialize(),
        }).encode("utf-8")).hexdigest()


def decode_agreement(raw: str) -> AgreementTerms | PlanDraft:
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("Invalid stored agreement")
    if "version" not in value:
        return AgreementTerms(**value)
    if type(value["version"]) is not int or value["version"] != 1 or set(value) != {
            "version", "revision", "terms", "city_id", "delivery_snapshots"}:
        raise ValueError("Unknown agreement snapshot")
    if not isinstance(value["delivery_snapshots"], list):
        raise ValueError("Invalid delivery snapshots")
    return PlanDraft(value["revision"], AgreementTerms(**value["terms"]),
                     value["city_id"], tuple(value["delivery_snapshots"]))
