from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints, model_validator

ID = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=256,
        pattern=r"^[^\s\x00-\x1f\x7f]+$",
    ),
]
KEYS = dict(
    category="slug", merchant="merchant_id", customer="customer_id", trigger="id"
)


class Push(BaseModel):
    scope: Literal["category", "merchant", "customer", "trigger"]
    context_id: ID
    version: int = Field(strict=True, ge=0, le=2**63 - 1)
    payload: dict
    delivered_at: AwareDatetime

    @model_validator(mode="after")
    def check(self):
        p = self.payload
        if p.get(KEYS[self.scope]) != self.context_id:
            raise ValueError("identity mismatch")
        for k in dict(
            category=[],
            merchant=["category_slug"],
            customer=["merchant_id"],
            trigger=["merchant_id", "kind", "suppression_key", "expires_at"],
        )[self.scope]:
            if not isinstance(p.get(k), str) or not p[k].strip():
                raise ValueError(k)
        for key in ("merchant_id", "customer_id", "category_slug"):
            if p.get(key) is not None and (
                not isinstance(p[key], str)
                or not 0 < len(p[key]) <= 256
                or any(ch.isspace() or not ch.isprintable() for ch in p[key])
            ):
                raise ValueError("invalid reference")
        if self.scope == "trigger":
            from datetime import datetime

            if not isinstance(p.get("payload"), dict) or len(p["kind"]) > 90:
                raise ValueError("trigger payload")
            if not datetime.fromisoformat(p["expires_at"]).tzinfo:
                raise ValueError("expiry")
            if p.get("scope") not in ("merchant", "customer") or (
                p["scope"] == "customer"
            ) != bool(p.get("customer_id")):
                raise ValueError("recipient")
            if p.get("customer_id") is not None and not isinstance(
                p["customer_id"], str
            ):
                raise ValueError("customer")
            if type(p.get("urgency", 1)) != int or not 1 <= p.get("urgency", 1) <= 5:
                raise ValueError("urgency")
        for k in (
            "identity",
            "performance",
            "consent",
            "relationship",
            "preferences",
            "voice",
            "payload",
            "subscription",
            "customer_aggregate",
        ):
            if k in p and not isinstance(p[k], dict):
                raise ValueError(k)
        for k in ("offers", "digest", "conversation_history", "review_themes"):
            if k in p and (
                not isinstance(p[k], list) or not all(isinstance(i, dict) for i in p[k])
            ):
                raise ValueError(k)
        if self.scope in ("merchant", "customer") and not isinstance(
            p.get("identity", {}).get("name"), str
        ):
            raise ValueError("name")
        if self.scope in ("customer", "merchant") and not p["identity"]["name"].strip():
            raise ValueError("blank identity")
        return self


class Tick(BaseModel):
    now: AwareDatetime
    available_triggers: list[ID] = Field(max_length=2000)


class Reply(BaseModel):
    conversation_id: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1024)
    ]
    merchant_id: ID
    customer_id: ID | None = None
    from_role: Literal["customer", "merchant"]
    message: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8192)
    ]
    received_at: AwareDatetime
    turn_number: int = Field(strict=True, ge=1)
