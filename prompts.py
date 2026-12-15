"""Versioned editorial instructions consumed by the local planner."""

VERSION = "v2"
EDITOR = {
    "dentists": "Use collegial clinical wording and preserve attribution.",
    "salons": "Keep service and rebooking questions warm and practical.",
    "restaurants": "Lead with kitchen capacity, covers or ordering decisions.",
    "gyms": "Respect member autonomy and suggest a manageable next step.",
    "pharmacies": "Prefer precise stock checks and pharmacist confirmation.",
}
# Focus, decision to offer, concrete action for an accepted proposal.
PLAYBOOK = {
    "dentists": (
        "patient enquiries",
        "a patient follow-up plan",
        "Separate new enquiries from recalls. Review the service requested before suggesting a visit.",
    ),
    "salons": (
        "salon bookings",
        "a rebooking plan",
        "Check stylist availability first. Offer returning clients their preferred service and ask for a suitable day.",
    ),
    "restaurants": (
        "covers and delivery",
        "an order plan",
        "Check kitchen capacity, set a pickup cutoff and confirm the delivery area before quoting a time.",
    ),
    "gyms": (
        "member retention",
        "a retention plan",
        "Compare trial visits with return visits. Ask members which class time would make it easier to return.",
    ),
    "pharmacies": (
        "refill enquiries",
        "a stock review",
        "Check stock by batch and expiry. Have the pharmacist verify requests before confirming availability.",
    ),
}
