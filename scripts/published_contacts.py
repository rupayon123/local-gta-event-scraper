"""Attach public contact routes to the correct listing, branch, or publisher."""

import re


def _phone_key(number):
    return re.sub(r"^1(?=\d{10,}$)", "", re.sub(r"\D", "", number or ""))


def _rank(contact, scope):
    role = contact["role"].lower()
    email, phone = bool(contact["email"]), bool(contact["phone"])
    if not (email or phone):
        # A social link, ticket page or hours link is never a direct line.
        if re.search(r"facebook|instagram|daily hours|tickets|twitter|profile", role):
            return 9, 0, 0
        return (6 if "contact the host" in role or "sponsor" in role else 7), 0, 0
    if re.search(r"calendar publisher|listing publisher|box office|switchboard|venue |visitor info|district office|facility |building office|presenting partner", role):
        scope = 5
    elif re.search(r"answerline|general campus|main (?:line|office)|host office|media (?:desk|inquiries)", role):
        scope = 4
    elif scope < 2 and re.search(r"sponsor|exhibit|partnership|vendor|outreach|trade show", role):
        scope -= 2
    return scope, -int(email), -int(phone)


def _routes(contact):
    return {key for key in (contact['email'].lower(), _phone_key(contact['phone'])) if key}


def combine_contacts(event, directory, normalize):
    source = event["sourceId"]
    live = [value for value in event.get("contacts", []) if not value.get("directory")]
    groups = [(directory.get("events", {}).get(event["id"], []), 0),
              (live, 1),
              (directory.get("branches", {}).get(source, {}).get(event.get("venue", ""), []), 2),
              (directory.get("sources", {}).get(source, []), 3)]
    candidates = []
    for group, scope in groups:
        for contact in normalize(group, event['url']):
            if not (contact["email"] or contact["phone"] or contact["url"]):
                continue
            if scope != 1:
                contact["directory"] = True
            candidates.append((contact, scope))

    result, routes, links = [], set(), set()
    for contact, _scope in sorted(candidates, key=lambda item: _rank(*item)):
        direct = _routes(contact)
        url = contact['url'].rstrip('/').casefold()
        # Prefer the fuller record if the very same address or line appears twice.
        if len(direct) == 1 and any(direct < _routes(other) for other, _ in candidates):
            if not (contact["name"] and any(contact["name"] != other["name"] and direct < _routes(other) for other, _ in candidates)):
                continue
        if direct and direct.issubset(routes):
            continue
        if not direct and url in links:
            continue
        result.append(contact)
        routes.update(direct)
        links.add(url)
        if len(result) == 8:
            break
    if result:
        event["contacts"] = result
    else:
        event.pop("contacts", None)


def apply_directory(events, directory, normalize):
    for event in events:
        combine_contacts(event, directory, normalize)
