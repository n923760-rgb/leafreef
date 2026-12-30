"""Owner-editable subscription commercial policy.

No price or policy is invented here: purchase stays closed until the owner
saves explicit terms text and chooses how a skipped delivery is settled
(``credit`` balance or ``extend`` with a replacement delivery).  The credit
limit is the owner's explicit allowance for renewal/preparation before a
cycle is fully paid; the default zero means full payment first.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from . import config_documents

KEY = "subscription_policy_v1"


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    terms_text: str = Field(default="", max_length=4000)
    skip_policy: Literal["", "credit", "extend"] = ""
    credit_limit_halalas: int = Field(default=0, strict=True, ge=0, le=1000000)

    @property
    def purchase_ready(self):
        return bool(self.terms_text.strip()) and self.skip_policy in ("credit", "extend")


def read(conn):
    doc = config_documents.read(conn, KEY)
    items = doc["items"]
    if not isinstance(items, list) or len(items) > 1:
        raise ValueError("Invalid subscription policy document")
    policy = Policy.model_validate(items[0]) if items else Policy()
    return {"revision": doc["revision"], "policy": policy}


def update(conn, revision, policy):
    before = read(conn)
    if before["revision"] != revision:
        raise ValueError("Subscription policy changed; refresh before saving")
    if not config_documents.replace_items(conn, KEY, [policy.model_dump()], revision):
        raise ValueError("Subscription policy changed; refresh before saving")
    return before, read(conn)
