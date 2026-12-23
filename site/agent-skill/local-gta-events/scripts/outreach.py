"""Local shortlist ranking and first-contact drafts. No mail or CRM access."""

from datetime import date

ROLES = {
    "exhibit": "exhibiting", "vendor": "joining as a vendor", "sponsor": "sponsorship",
    "partner": "partnering", "recruit": "campus recruiting", "volunteer": "volunteering",
    "present": "presenting", "visit": "arranging a group visit", "inquire": "taking part",
}


def relevance(row, preferred, requested_actions, start, today):
    """Rank by explicit interests first. Capacity and averages never boost a lead."""
    option = row["opportunity"] or {}
    invites = option.get("status") == "organizer-invites"
    visit = option.get("status") == "drive-through-visit"
    actionable = bool(option) and (not visit or "visit" in requested_actions)
    has_email = any(item.get("email") for item in row["contacts"])
    has_path = has_email or bool(option.get("actionUrl"))
    reasons = [f"Matches {keyword}" for keyword in preferred]
    if invites:
        reasons.append("Organizer invites participation")
    elif visit:
        reasons.append("Group visit only")
    elif actionable:
        reasons.append("Participation needs confirmation")
    if has_email:
        reasons.append("Public contact email listed")
    if row.get("distanceKm") is not None:
        reasons.append(f"About {row['distanceKm']:g} km between municipal centres")
    if not reasons:
        reasons.append("Matches search filters")
    days = (start - today).days
    row["fitSignals"] = reasons
    row["leadDays"] = max(days, 0)
    row["alreadyUnderway"] = days < 0
    return (-len(preferred), days < 0, not actionable, not invites, not has_path)


def contact_plan(row, requested, business, offer):
    opt = row.get("opportunity") or {}
    actions = opt.get("actions", [])
    visit = opt.get("status") == "drive-through-visit"
    action = next((a for a in requested if a in actions), None)
    if visit and action != "visit":
        row["nextAction"] = "Check group visit terms. No exhibitor permission is listed."
        return
    if row.get("alreadyUnderway"):
        row["nextAction"] = "Check remaining dates and ask about a future edition."
        return
    role = ROLES.get(action or next(iter(actions), ""), "taking part")
    contacts = row.get("contacts", [])
    contact = next((person for person in contacts if person.get("email")), {})
    path = opt.get("actionUrl") or row.get("eventUrl") or row.get("sourceUrl")
    if not (contact or path):
        row["nextAction"] = "Find a current public organizer contact before drafting."
        return
    if opt.get("status") == "organizer-invites":
        row["nextAction"] = f"Verify the deadline, terms and fees for {role}."
    else:
        row["nextAction"] = f"Check whether the organizer accepts inquiries about {role}."
    day = date.fromisoformat(row['localStartDay'])
    when = f"{day:%B} {day.day}, {day.year}"
    business_line = f"I’m reaching out from {business} about" if business else "I’m getting in touch about"
    proposal = f" We’d like to offer {offer.rstrip('.')}." if offer else ""
    body = (f"Hello,\n\n{business_line} {row['title']} on {when}.{proposal}\n\n"
            f"Could you let me know whether you’re still accepting inquiries about {role} "
            "and who handles the next steps?\n\nThank you")
    draft = {"status":"draft", "subject":f"{row['title']} · {role}", "body":body}
    if contact:
        draft["suggestedContact"] = contact
    if path:
        draft["verifyAt"] = path
    row["firstTouch"] = draft
