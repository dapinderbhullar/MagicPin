import json
import re

from composer import digest, plan
from policy import active, consent, hindi, instant
from prompts import PLAYBOOK
from storage import blocked, get, recipient, save


def classify(message):
    s = message.casefold().replace("’", "'").strip()

    def has(pattern):
        return re.search(r"\b(?:" + pattern + r")\b", s)

    if has("stop|unsubscribe|remove me|don'?t (?:contact|message)|opt out|band karo"):
        return "stop"
    if has(
        "thank(?:s| you) for (?:contacting|reaching|messaging)|get back to you|message has been received|our team will|auto.?reply|away message"
    ):
        return "auto"
    if has(
        r"not now|later|busy|need time|give me (?:some time|a minute|\d+)|remind me|baad mein"
    ) or s in ("tomorrow", "kal"):
        return "later"
    if has(
        "no|nope|nah|nahi|not interested|not ready|cancel|don'?t|do not|not yet|never mind"
    ):
        return "decline"
    if has(
        "gst|tax|politics|cricket score|joke|bitcoin|weather forecast|recipe|write a poem"
    ):
        return "redirect"
    if has("not sure|maybe"):
        return "later"
    if has("idiot|useless|stupid|spam|shut up|fuck|rubbish|scam"):
        return "hostile"
    if has(
        "go ahead|proceed|let'?s do it|start it|do it|activate|publish|book it|send (?:it|me|the)|confirm|kar do|chalo"
    ):
        return "accept"
    if has("cost|price|how much|fee|charge|kitna"):
        return "price"
    if has("details|more|explain|how|why|what|source|when|where|abstract|tell me"):
        return "details"
    if has("yes|ok(?:ay)?|sure|start|haan|ha|yep|approved|sounds good|interested"):
        return "accept"
    if has("bye|thanks|thank you|done|goodbye"):
        return "decline"
    return "question" if "?" in s else "other"


def end(reason):
    return dict(action="end", rationale=reason)


def respond(db, x):
    row = db.execute(
        "SELECT data FROM chats WHERE id=?", (x.conversation_id,)
    ).fetchone()
    r = recipient(x.merchant_id, x.customer_id)
    state = json.loads(row[0]) if row else dict(recipient=r, turns=[], sent=[])
    if state["recipient"] != r or bool(x.customer_id) != (x.from_role == "customer"):
        return end("Recipient mismatch")
    m = get(db, "merchant", x.merchant_id)
    c = get(db, "customer", x.customer_id) if x.customer_id else None
    cat = get(db, "category", m.get("category_slug"))
    t = get(db, "trigger", state.get("trigger"))
    intent = classify(x.message)
    if intent == "stop":
        db.execute("INSERT INTO blocked VALUES(?) ON CONFLICT DO NOTHING", (r,))
    if blocked(db, r) or state.get("closed") or not m or not cat:
        return end("Closed, opted out or missing context")
    if x.customer_id and (not t or not consent(c, t, x.received_at)):
        return end("No current permission")
    if state["turns"] and x.turn_number <= state["turns"][-1]["turn"]:
        return end("Already processed")
    if t and (
        t["merchant_id"] != x.merchant_id or t.get("customer_id") != x.customer_id
    ):
        return end("Trigger reassigned")
    if t and instant(t["expires_at"]) <= x.received_at:
        return end("Event expired")
    if state["turns"] and instant(state["turns"][-1]["at"]) > x.received_at:
        return end("Out-of-order message")
    if t and (
        t["scope"] != x.from_role
        or t.get("payload", {}).get("category", cat["slug"]) != cat["slug"]
        or state.get("kind", t["kind"]) != t["kind"]
    ):
        return end("Conversation purpose changed")
    hi = hindi(m, c)

    def send(en, mix=None):
        body = mix if hi and mix else en
        taboo = cat.get("voice", {}).get("vocab_taboo", []) + cat.get("voice", {}).get(
            "taboos", []
        )
        if (
            not body.strip()
            or body in state["sent"]
            or re.search("https?://", body)
            or any(w.lower() in body.lower() for w in taboo)
        ):
            return end("Avoid repetition or prohibited wording")
        state["sent"].append(body)
        return dict(
            action="send",
            body=body,
            cta="none",
            rationale=f"{intent} · respond within the inbound session",
        )

    if intent in ("decline", "auto"):
        result = end("Respect decline or automated response")
    elif intent == "later":
        match = re.search(r"(\d+)\s*(min|hour|hr)", x.message.lower())
        delay = (
            int(match[1]) * (60 if match[2] == "min" else 3600)
            if match
            else (86400 if "tomorrow" in x.message.lower() else 1800)
        )
        result = dict(
            action="wait",
            wait_seconds=max(60, min(delay, 86400)),
            rationale="Give the requested time",
        )
    elif intent == "hostile":
        result = send(
            "I'm sorry this wasn't useful. I'll pause here.",
            "Maaf kijiye, main yahin rukta hoon.",
        )
    elif intent in ("redirect", "question"):
        result = send(
            "I can help with this visit or request only."
            if c
            else "I can help with your listing, offers and customer follow-ups. That request is outside my role.",
            "Is request mein madad nahi kar sakta. Hum pichhli baat par laut sakte hain.",
        )
    elif not c and re.search(
        r"patient.ed|patient content|catalog|offer ideas", x.message.lower()
    ):
        catalog = "catalog" in x.message.lower() or "offer ideas" in x.message.lower()
        library = cat.get("offer_catalog" if catalog else "patient_content_library", [])
        tokens = set(re.findall(r"\w{4,}", x.message.lower()))
        if library:
            pick = max(
                library,
                key=lambda i: len(tokens & set(re.findall(r"\w{4,}", str(i).lower()))),
            )
            text = (
                "Catalogue example only, not a live offer: "
                if catalog
                else "For review before sharing: "
            ) + pick["title"]
            if not catalog and pick.get("body"):
                text += " — " + pick["body"]
            result = send(text, "Review ke liye: " + text)
        else:
            result = end("No verified content available")
    elif intent == "price":
        offers = active(m, x.received_at)
        price = t.get("payload", {}).get("renewal_amount") if not c else None
        quote = (
            f"₹{price}"
            if price
            else (
                offers[0]
                if offers
                and not c
                and (offers[0] in state["sent"][0] if state["sent"] else False)
                else ""
            )
        )
        result = send(
            "Listed amount: " + quote
            if quote
            else "I don't have a verified price for this request. Please confirm with the team before committing.",
            "Listed rate: " + quote
            if quote
            else "Rate confirm nahi hai. Pehle team se check karein.",
        )
    elif intent == "accept":
        if state.get("acted"):
            result = end("Draft already provided. No external execution available.")
        else:
            step = (
                plan(cat, m, t, c, x.received_at)[1] if t else PLAYBOOK[cat["slug"]][2]
            )
            if c:
                result = send(
                    step,
                    "Team ko yeh request dikhayein: "
                    + step
                    + " Abhi confirm nahi hua hai.",
                )
            else:
                result = send(
                    "Here’s the draft for your review: " + step,
                    "Yeh draft review karein: " + step,
                )
            state["acted"] = True
    elif c and intent == "details" and t:
        current = plan(cat, m, t, c, x.received_at)[0]["template_params"][1]
        result = send(
            current + " The team still needs to confirm availability.",
            current + " Team se availability confirm karein.",
        )
    elif c:
        result = send(
            "Please check availability directly with "
            + m["identity"]["name"]
            + ". Nothing has been booked.",
            "Availability team se check karein. Abhi booking confirm nahi hui hai.",
        )
    else:
        item = digest(cat, t) if t else {}
        perf = m.get("performance", {})
        stats = ", ".join(
            f"{perf[k]} {k}" for k in ("views", "calls", "directions") if k in perf
        )
        detail = (
            (item["source"] + " — " + item.get("summary", item["title"]))
            if item
            else (stats or m["identity"]["name"]) + ". " + PLAYBOOK[cat["slug"]][2]
        )
        if intent == "other" and t.get("kind") == "curious_ask_due":
            detail = (
                "Use that as the lead in your next listing update. "
                + PLAYBOOK[cat["slug"]][2]
            )
        result = send(detail, "Yeh details dekhein: " + detail)
    state["turns"].append(
        dict(
            turn=x.turn_number,
            at=x.received_at.isoformat(),
            text=x.message,
            intent=intent,
            response=result,
        )
    )
    state["closed"] = result["action"] == "end"
    save(db, x.conversation_id, state)
    return result
