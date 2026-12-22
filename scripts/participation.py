"""Classify ways to participate independently of event topics and formats."""
import re
from urllib.parse import unquote, urlsplit


# The labels describe a route to investigate, not a guarantee of availability.
# Keep the order stable for listings that offer more than one route.
ROUTES = {
    "exhibit": r"booths?|exhibit(?:s|ing|ors?)?|(?:vehicle|business) display",
    "vendor": r"vendors?|stalls?|retail(?:ers?| space)|(?:maker|market) applications?",
    "sponsor": r"sponsor(?:s|ships?|ing)?",
    "partner": r"partner(?:s|ships?)?|collaboration",
    "recruit": r"employers?|recruit(?:ers?|ing)",
    "volunteer": r"volunteer(?:s|ing)?|judging",
    "present": r"speakers?|call for (?:conference )?proposals|hosting requirements|presenters?",
    "visit": r"attend(?:ees?)?|drive through|tickets per vehicle",
}
PATTERNS = {key: re.compile(rf"\b(?:{pattern})\b", re.I) for key, pattern in ROUTES.items()}
CLOSED = re.compile(r"\b(?:closed|sold out|fully booked|no longer accepting|deadline has passed)\b", re.I)


def label_actions(event, *, curated):
    opportunity = event.get("opportunity")
    if not opportunity:
        return
    if not curated:
        # Auto-discovered titles and landing pages do not establish an invitation.
        opportunity["actions"] = ["inquire"]
        return

    path = unquote(urlsplit(opportunity.get("actionUrl", "")).path).rstrip("/").split("/")[-1]
    label = re.sub(r"[-_]+", " ", opportunity.get("label", "") + " " + path)
    routes = {key for key, pattern in PATTERNS.items() if pattern.search(label)}
    if opportunity.get("status") == "drive-through-visit":
        routes.add("visit")

    # Supplement the short label with explicitly offered channels, never casual
    # audience mentions (e.g. employers attending a student conference).
    detail = re.sub(r"[-_]+", " ", opportunity.get("detail", ""))
    for clause in re.split(r"[.;!\n]", detail):
        if re.search(r"\b(?:offers|lists|accepts|invites|publishes|welcomes|includes|advertises)\b", clause, re.I) \
                and not re.search(r"\b(?:still (?:lists?|says?)|whether|pending|unverified)\b", clause, re.I):
            routes.update(key for key in ("exhibit", "vendor", "sponsor", "partner", "volunteer")
                          if PATTERNS[key].search(clause))
    for clause in re.split(r"[.;!\n]", opportunity.get("label", "") + ". " + detail):
        if CLOSED.search(clause):
            blocked = {key for key, pattern in PATTERNS.items() if pattern.search(clause)}
            if blocked:
                routes.difference_update(blocked)
            elif re.search(r"\b(?:applications?|registrations?|bookings?|deadline)\b", clause, re.I):
                routes.clear()
    opportunity["actions"] = [key for key in ROUTES if key in routes] or ["inquire"]
