import json
import re

from composer import digest
from policy import active, hindi


def numbers(s):
    return set(re.findall(r"\d+(?:\.\d+)?", s))


def evaluate(a, cat, m, t, c, now, previous=()):
    body = a["body"]
    issues = []
    voice = cat.get("voice", {})
    taboo = voice.get("vocab_taboo", []) + voice.get("taboos", [])
    if any(x.lower().split(" (")[0] in body.lower() for x in taboo):
        issues.append("taboo vocabulary")
    if (
        not body.strip()
        or "http://" in body.lower()
        or "https://" in body.lower()
        or "placeholder" in body
    ):
        issues.append("unsafe or generic text")
    if body in previous or any(
        h.get("body") == body for h in m.get("conversation_history", [])
    ):
        issues.append("repeat")
    names = [m["identity"].get(k) for k in ("owner_first_name", "name")]
    if (
        not any(n and n in body for n in names)
        or c
        and c["identity"]["name"] not in body
    ):
        issues.append("missing personalization")
    if a["cta"] not in ("binary_yes_no", "open_ended", "none") or (
        a["cta"] == "binary_yes_no" and "YES / STOP" not in body
    ):
        issues.append("weak CTA")
    if hindi(m, c) and not any(s in body for s in ("badhein", "hafte", "Namaste")):
        issues.append("language")
    if any(
        o.get("title") and o["title"] in body and o["title"] not in active(m, now)
        for o in m.get("offers", [])
    ):
        issues.append("invalid offer")
    item = digest(cat, t)
    if t["kind"] in (
        "research_digest",
        "regulation_change",
        "supply_alert",
        "cde_opportunity",
    ):
        source = item.get("source") or t["payload"].get("source")
        if not source or source not in body:
            issues.append("missing source")
    evidence = [cat, m, t["payload"], c]
    for part in [
        t["payload"],
        m.get("performance", {}),
        m.get("performance", {}).get("delta_7d", {}),
        cat.get("peer_stats", {}),
    ]:
        for key, v in part.items():
            if isinstance(v, (int, float)) and ("pct" in key or "ctr" in key):
                evidence.extend([f"{v:.0%}", f"{v:.1%}"])
    if numbers(body) - numbers(json.dumps(evidence, ensure_ascii=False)):
        issues.append("unsupported number")
    if a["send_as"] != ("merchant_on_behalf" if c else "vera"):
        issues.append("wrong sender")
    if (
        body
        != a["template_params"][0]
        + " — "
        + a["template_params"][1]
        + " "
        + a["template_params"][2]
    ):
        issues.append("template mismatch")
    if not a["template_params"][1] or a["template_params"][1] not in body:
        issues.append("missing trigger")
    allowed = voice.get("vocab_allowed", [])
    scores = dict(
        specificity=min(10, 4 + len(numbers(body))),
        category_fit=6 + 2 * any(w.lower() in body.lower() for w in allowed),
        merchant_fit=6
        + 2 * bool(c or (m["identity"].get("locality") or "~~~") in body),
        trigger_relevance=5 if t["payload"].get("placeholder") else 8,
        engagement=6 + int("?" in body) + int(len(body) < 260),
    )
    for issue in issues:
        key = {
            "missing personalization": "merchant_fit",
            "language": "merchant_fit",
            "weak CTA": "engagement",
            "taboo vocabulary": "category_fit",
            "missing trigger": "trigger_relevance",
        }.get(issue, "specificity")
        scores[key] = 0
    return scores, issues
