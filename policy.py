from datetime import UTC, datetime

SCOPES = dict(
    recall_due="recall_reminders",
    appointment_tomorrow="appointment_reminders",
    chronic_refill_due="refill_reminders",
    wedding_package_followup="bridal_package_followup",
    customer_lapsed_soft="winback_offers",
    customer_lapsed_hard="winback_offers",
    trial_followup="program_updates",
    renewal_due="renewal_reminders",
    promotional_offer="promotional_offers",
    supply_alert="recall_alerts",
)


def instant(s):
    d = datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def consent(c, t, now):
    if (
        not c
        or c.get("merchant_id") != t["merchant_id"]
        or c.get("customer_id") != t.get("customer_id")
    ):
        return False
    a, p = c.get("consent", {}), c.get("preferences", {})
    scopes = a.get("scope")
    try:
        return (
            isinstance(scopes, list)
            and (
                SCOPES.get(t["kind"], "!") in scopes
                or (
                    t["kind"] == "trial_followup"
                    and "kids_program_updates" in scopes
                    and p.get("channel") == "whatsapp_via_parent"
                )
            )
            and t["kind"] in SCOPES
            and (
                not t["kind"].startswith("customer_lapsed")
                or c.get("state") in ("lapsed_soft", "lapsed_hard")
            )
            and not a.get("opted_out_at")
            and not a.get("revoked_at")
            and not a.get("revoked")
            and not a.get("opted_out")
            and a.get("status", "active") in ("active", "granted", "opted_in")
            and str(c["identity"].get("language_pref") or "en").lower()
            in (
                "en",
                "english",
                "hi",
                "hindi",
                "hi-en mix",
                "hi-en",
                "hinglish",
                "ta-en mix",
            )
            and a.get("opted_in", True) is True
            and instant(a["opted_in_at"]) <= now
            and (not a.get("expires_at") or now < instant(a["expires_at"]))
            and p.get("channel")
            in ("whatsapp", "whatsapp_via_parent", "whatsapp_via_son")
            and p.get("reminder_opt_in", True) is True
            and c.get("state") not in ("churned", "opted_out", "blocked")
        )
    except (ValueError, TypeError, KeyError):
        return False


def active(m, now):
    return [
        o["title"]
        for o in m.get("offers", [])
        if o.get("status") == "active"
        and o.get("title")
        and all(
            not o.get(k) or instant(o[k]) > now
            for k in ("ended", "expires_at", "end_date")
        )
        and (not o.get("started") or instant(o["started"]) <= now)
    ]


def hindi(m, c):
    i = (c or m)["identity"]
    lang = i.get("language_pref") or (i.get("languages") or ["en"])[0]
    return str(lang).lower().startswith(("hi", "hin"))
