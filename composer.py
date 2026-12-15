from datetime import UTC, datetime

from policy import active, hindi, instant
from prompts import PLAYBOOK, VERSION

REFERENCE = datetime(2026, 4, 26, 10, tzinfo=UTC)


def words(value):
    return str(value).replace("_", " ")


def digest(cat, t):
    p = t["payload"]
    key = p.get("top_item_id") or p.get("digest_item_id") or p.get("alert_id")
    items = cat.get("digest", [])
    if key:
        return next((i for i in items if i["id"] == key), {})
    if p.get("top_item"):
        return p["top_item"]
    kind = {
        "regulation_change": "compliance",
        "research_digest": "research",
        "cde_opportunity": "cde",
    }.get(t["kind"])
    if not kind:
        return {}
    if p.get("source") and p.get("title"):
        return p
    match = next((i for i in reversed(items) if i.get("kind") == kind), {})
    if not match and kind == "research" and p.get("placeholder"):
        return next(
            (
                i
                for i in reversed(items)
                if i.get("source") and i.get("kind") in ("tech", "trend")
            ),
            {},
        )
    return match


def anchor(cat, m, k, now):
    a = m.get("customer_aggregate", {})
    perf = m.get("performance", {})
    if k == "research_digest" and a.get("high_risk_adult_count"):
        return f"Your practice tracks {a['high_risk_adult_count']} high-risk adults"
    if k == "ipl_match_today" and a.get("delivery_orders_30d"):
        return f"{a['delivery_orders_30d']} deliveries in 30 days — check kitchen capacity before discounting"
    if k in ("category_seasonal", "supply_alert") and a.get("chronic_rx_count"):
        return f"Your chronic Rx count is {a['chronic_rx_count']}"
    if cat["slug"] == "gyms" and a.get("total_active_members"):
        return f"{a['total_active_members']} active members"
    offers = active(m, now)
    if offers and k in (
        "competitor_opened",
        "festival_upcoming",
        "curious_ask_due",
        "dormant_with_vera",
    ):
        return f"On your listing: {offers[0]}"
    peer = cat.get("peer_stats", {}).get("avg_ctr")
    if (
        peer
        and perf.get("ctr") is not None
        and "ctr_below_peer_median" in m.get("signals", [])
    ):
        return f"CTR {perf['ctr']:.1%} vs peer average {peer:.1%}"
    stats = ", ".join(
        f"{perf[s]} {s}" for s in ("views", "calls", "directions") if s in perf
    )
    if stats and perf.get("window_days"):
        stats += f" in {perf['window_days']} days"
    return stats or m["identity"]["name"]


def merchant_plan(cat, m, t, now):
    k, p = t["kind"], t["payload"]
    focus, ask, step = PLAYBOOK[cat["slug"]]
    fact = anchor(cat, m, k, now)
    item = digest(cat, t)
    if item:
        hook = f"{item['title']} ({item['source']})"
        if k == "regulation_change":
            fact = "Review the change with your team at " + m["identity"]["name"]
            if p.get("deadline_iso") and p["deadline_iso"] not in hook:
                hook += " · deadline " + p["deadline_iso"]
        if k == "cde_opportunity":
            fact = words(p.get("fee", "")).capitalize() or fact
        if (
            k == "supply_alert"
            and p.get("manufacturer")
            and p["manufacturer"] not in hook
        ):
            hook = f"{p.get('molecule', 'Stock')} alert ({item['source']})"
            fact = "Manufacturer details differ across records. Verify the original notice before acting"
        if item.get("trial_n"):
            hook += f" · n={item['trial_n']}"
        if item.get("date"):
            hook += " · " + item["date"][:16].replace("T", " ")
        if p.get("credits"):
            hook += f" · {p['credits']} credits"
        if p.get("affected_batches"):
            hook += " · batches " + ", ".join(p["affected_batches"])
        ask = "a brief summary"
        step = f"{item['source']} — {item.get('summary') or item['title']}"
        if k == "supply_alert":
            ask = "a batch verification checklist"
            step = "Compare the manufacturer, product and batch IDs against the original notice with the pharmacist. Resolve discrepancies before contacting customers."
    elif k in (
        "regulation_change",
        "research_digest",
        "supply_alert",
        "cde_opportunity",
    ):
        if not p.get("source") or not p.get("title"):
            raise ValueError("missing source")
        hook = f"{p['title']} ({p['source']})"
    elif k in (
        "perf_spike",
        "perf_dip",
        "seasonal_perf_dip",
        "performance_spike",
        "performance_dip",
    ):
        delta = p.get("delta_pct")
        if delta is None:
            changes = m.get("performance", {}).get("delta_7d", {})
            options = [
                (abs(v), key, v)
                for key, v in changes.items()
                if v and (v > 0) == ("spike" in k)
            ]
            if options:
                _, metric, delta = max(options)
                hook = f"{words(metric.removesuffix('_pct')).capitalize()} {delta:+.0%} over 7 days"
            else:
                hook = f"Check {focus} first. Weekly figures do not confirm the reported {'dip' if 'dip' in k else 'spike'}"
        else:
            hook = f"{words(p['metric']).capitalize()} {delta:+.0%} over {p.get('window', 'the measured period')}"
        if "spike" in k:
            ask = {
                "gyms": "a trial follow-up draft",
                "salons": "a booking enquiry reply",
                "pharmacies": "an availability reply",
                "restaurants": "a pickup enquiry reply",
                "dentists": "a patient enquiry reply",
            }[cat["slug"]]
            step = {
                "gyms": "Which class would you like to try, and what time works for you?",
                "salons": "Which service and day would you prefer? We can check stylist availability.",
                "pharmacies": "Please check availability directly with our pharmacist before visiting.",
                "restaurants": "Please share your order and preferred pickup time so the kitchen can check availability.",
                "dentists": "Please share your preferred visit day so the clinic can check availability.",
            }[cat["slug"]]
        if p.get("is_expected_seasonal"):
            hook += " · expected seasonal slowdown"
            if cat["slug"] == "gyms":
                hook += ". Focus on return visits before spending on acquisition"
        if p.get("likely_driver"):
            hook += f" · possible link to your {words(p['likely_driver'])}"
    elif k == "active_planning_intent":
        topic = words(p["intent_topic"])
        hook = f"Following up on your {topic}"
        ask = "a draft for review"
        fact = (
            "Start with headcount and delivery timing before setting a rate"
            if cat["slug"] == "restaurants"
            else "Check preferred class times before fixing the timetable"
        )
        step = f"Interested in our {topic}? " + (
            "Share your headcount and preferred lunch date for a quote."
            if cat["slug"] == "restaurants"
            else "Tell us your preferred session time to check availability."
        )
    elif k == "curious_ask_due":
        trend = next(iter(cat.get("trend_signals", [])), {})
        hook = (
            f"Search theme: {trend['query']}"
            if trend.get("query")
            else f"Quick check on {focus}"
        )
        ask = {
            "salons": "Which service is filling your chairs this week",
            "restaurants": "Which dish is bringing people back this week",
        }.get(cat["slug"], f"What's changing this week for {focus}")
    elif k == "renewal_due":
        s = m.get("subscription", {}) | p
        hook = f"{s.get('plan', 'Plan')} renewal"
        if s.get("status") == "expired":
            hook += " · subscription expired"
        elif "days_remaining" in s:
            hook += f" · {s['days_remaining']} days left"
        if s.get("renewal_amount"):
            hook += f" · ₹{s['renewal_amount']}"
        ask = "a renewal review"
        step = f"{hook}. Compare enquiries that became paying visits against the renewal cost before approving payment."
    elif k == "festival_upcoming":
        hook = f"Planning {focus} for {p.get('festival', 'the upcoming festival')} {p.get('date', '')}".strip()
        beats = cat.get("seasonal_beats", [])
        if p.get("date"):
            month = instant(p["date"]).strftime("%b")
            beat = next(
                (b for b in beats if month in b.get("month_range", "").split("-")), None
            )
            if beat:
                hook += " · " + beat["note"]
    elif k == "competitor_opened":
        hook = (
            (p["competitor_name"] + " opened")
            if p.get("competitor_name")
            else "With new competition, review your listing"
        )
        if "distance_km" in p:
            hook += f" {p['distance_km']} km away"
        if p.get("their_offer"):
            hook += " advertising " + p["their_offer"]
        hook += ". Compare what’s included before matching prices"
        ask = "a comparison checklist"
        step = "Compare service scope, exclusions and availability. " + (
            "Your current listing: " + fact.removeprefix("On your listing: ")
            if fact.startswith("On your listing:")
            else "Verify your listing before changing it."
        )
    elif k == "milestone_reached":
        hook = (
            f"{p['value_now']} of {p['milestone_value']} {words(p['metric'])}"
            if "value_now" in p
            else f"Milestone check for {focus}"
        )
        if "value_now" not in p:
            hook = "A useful milestone for " + focus + " starts with a baseline"
            ask = "a way to track progress"
            step = "Record calls and directions. Compare the same window next period and check which enquiries led to visits."
        if p.get("metric") == "review_count":
            hook = f"{p['value_now']} reviews, close to {p['milestone_value']}"
            fact = (
                "Ask recent diners for honest feedback"
                if cat["slug"] == "restaurants"
                else "Invite feedback from recent visitors"
            )
            ask = "a short review request"
            step = (
                "How was your visit to "
                + m["identity"]["name"]
                + "? We'd appreciate an honest review."
            )
    elif k == "review_theme_emerged":
        theme = p if p.get("theme") else next(iter(m.get("review_themes", [])), {})
        hook = f"Check reviews for repeated concerns about {focus}"
        ask = "a feedback response"
        step = "Thank you for sharing your experience. Please send your visit details privately so the team can follow up."
        if theme:
            hook = f"{theme.get('occurrences_30d', 'Recent')} mentions of “{words(theme['theme'])}” in 30 days"
            if theme.get("common_quote"):
                fact = "One reviewer wrote “" + theme["common_quote"] + "”"
            ask = "a review response"
            step = f"Draft: Thanks for telling us about {words(theme['theme'])}. Please share your visit details privately so our team can look into it."
    elif k == "dormant_with_vera":
        hook = f"Checking in on {focus}"
        if p.get("last_topic"):
            hook = "Picking up our conversation about " + words(p["last_topic"])
        if p.get("days_since_last_merchant_message"):
            hook += f" after {p['days_since_last_merchant_message']} days"
    elif k == "winback_eligible":
        hook = f"{p['days_since_expiry']} days since expiry · {p['lapsed_customers_added_since_expiry']} more lapsed customers"
    elif k == "ipl_match_today":
        hook = f"{p['match']} at {p['venue']} · {p['match_time_iso'][11:16]}"
    elif k == "category_seasonal":
        hook = (
            words(p["season"]) + " signals: " + ", ".join(map(words, p["trends"][:2]))
        )
    elif k == "gbp_unverified":
        hook = "Your Google Business Profile still needs verification"
        ask = "verification steps"
        step = (
            "Open your Business Profile and check the verification methods shown. "
            + words(p.get("verification_path", "")).capitalize()
        )
    else:
        hook = words(k).capitalize()
        details = [
            words(v)
            for key, v in p.items()
            if key not in ("category", "placeholder")
            and isinstance(v, (str, float, int))
        ]
        if details:
            hook += " · " + " · ".join(details[:3])
        elif "trend" in k and cat.get("trend_signals"):
            hook += " · " + cat["trend_signals"][0]["query"]
        elif cat.get("seasonal_beats"):
            hook += " · " + cat["seasonal_beats"][0]["note"]
        else:
            raise ValueError("no evidence")
    return hook, fact, ask, step


def customer_plan(cat, m, t, c, now):
    p, k = t["payload"], t["kind"]
    rel, pref = c.get("relationship", {}), c.get("preferences", {})
    service = words(
        p.get("service_due") or (rel.get("services_received") or ["follow-up"])[-1]
    )
    when = p.get("last_service_date") or rel.get("last_visit")
    if when and instant(when) > now:
        when = None
    ask = "check availability"
    if k == "chronic_refill_due" and cat["slug"] != "pharmacies":
        # Offline review draft only. Routing rejects the mismatched clinical purpose.
        hook = "A quick check about your visit" + (" on " + when if when else "")
        ask = "review your follow-up details"
    elif k == "chronic_refill_due":
        hook = "Refill reminder"
        if p.get("last_refill"):
            hook += f" · last refill {p['last_refill']}"
        if p.get("stock_runs_out_iso"):
            hook += " · estimated refill date " + p["stock_runs_out_iso"][:10]
        ask = "check with the pharmacist"
    elif k == "appointment_tomorrow":
        hook = "Tomorrow’s appointment " + str(
            p.get("appointment_time", p.get("time", ""))
        )
        ask = "request confirmation"
    elif k == "wedding_package_followup":
        hook = f"Bridal trial {p['trial_completed']} · wedding {p['wedding_date']}"
        ask = "discuss your bridal prep schedule"
    elif k == "trial_followup":
        hook = f"Checking in after your {service}" + (
            f" on {p.get('trial_date') or when}" if p.get("trial_date") or when else ""
        )
    elif k.startswith("customer_lapsed"):
        hook = (
            f"Welcome back whenever you're ready · last visit {when}"
            if when
            else "Ready to return at your own pace"
        )
        if p.get("days_since_last_visit"):
            hook = f"It’s been {p['days_since_last_visit']} days since your visit"
        if cat["slug"] == "gyms":
            if rel.get("visits_total"):
                hook += f" · {rel['visits_total']} visits with us"
            ask = (
                "explore a gentle restart"
                if c.get("state") == "lapsed_hard"
                else "check class times"
            )
    elif k == "recall_due":
        hook = service.capitalize() + " reminder"
        if when:
            hook += f" · last visit {when}"
        if p.get("due_date"):
            hook += f" · due {p['due_date']}"
    elif k == "promotional_offer":
        hook = active(m, now)[0]
        ask = "request offer details"
    elif k == "renewal_due":
        hook = "Membership renewal reminder"
        ask = "review renewal options"
    else:
        raise ValueError("unsupported customer purpose")
    fact = words(pref.get("preferred_slots", ""))
    slots = p.get("available_slots") or p.get("next_session_options") or []
    future = [s["iso"] for s in slots if instant(s["iso"]) > now]
    if future:
        future.sort(
            key=lambda s: ("evening" in fact and instant(s).hour < 16, instant(s))
        )
        fact = "Option: " + future[0][:16].replace("T", " ")
    elif fact:
        fact = "Your preference: " + fact
    return (
        hook,
        fact,
        ask,
        "Request: "
        + ask.capitalize()
        + (" · " + fact if fact else "")
        + ". Please share this with the team for confirmation.",
    )


def plan(cat, m, t, c=None, now=REFERENCE):
    i = m["identity"]
    hi = hindi(m, c)
    if c:
        sal = c["identity"]["name"]
        if c.get("preferences", {}).get("channel") == "whatsapp_via_son":
            sal += " ji ke parivaar"
        greeting = "Namaste " if hi else "Hi "
        if c["identity"].get("language_pref", "").startswith("ta"):
            greeting = "Vanakkam "
        sal = greeting + sal + " · " + i["name"]
        hook, fact, ask, step = customer_plan(cat, m, t, c, now)
    else:
        sal = i.get("owner_first_name") or i["name"]
        if (
            cat["slug"] == "dentists"
            and i.get("owner_first_name")
            and not sal.startswith("Dr")
        ):
            sal = "Dr. " + sal
        if i.get("locality"):
            sal += " · " + i["locality"]
        hook, fact, ask, step = merchant_plan(cat, m, t, now)
    curious = t["kind"] == "curious_ask_due"
    if curious:
        closing = (
            f"{ask}?" if not hi else "Is hafte sabse zyada demand kis cheez ki hai?"
        )
    elif hi:
        closing = {
            "check availability": "Slot check karein?",
            "check with the pharmacist": "Pharmacist se refill ke baare mein poochhein?",
            "request confirmation": "Appointment confirm karna hai?",
        }.get(ask, ask.capitalize() + " — aage badhein?") + " YES / STOP"
    else:
        closing = (f"Shall we {ask}?" if c else f"Want {ask}?") + " YES / STOP"
    parts = [
        sal,
        ". ".join(x.strip().rstrip(".") for x in (hook, fact) if x) + ".",
        closing,
    ]
    action = dict(
        body=sal + " — " + parts[1] + " " + closing,
        cta="open_ended" if curious else "binary_yes_no",
        send_as="merchant_on_behalf" if c else "vera",
        suppression_key=t["suppression_key"],
        rationale=f"{words(t['kind'])} for {cat['slug']}. "
        + (
            "Ask about current demand using the listing and search context."
            if curious
            else f"Use {fact or hook} to offer a next step: {ask}."
        ),
        template_name=f"{'merchant' if c else 'vera'}_{t['kind']}_{VERSION}",
        template_params=parts,
    )
    return action, step


def compose(category, merchant, trigger, customer=None):
    """Offline draft only. Routing and permission checks live in engine.tick."""
    return plan(category, merchant, trigger, customer)[0]
