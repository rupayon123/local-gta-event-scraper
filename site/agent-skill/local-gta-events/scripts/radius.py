"""Approximate straight-line distances between Ontario places for outreach planning.

Only the event's municipality is used. A distance of zero means both places
share a reference point. Travel times and venue distances are not computed.
The business location is resolved entirely offline.
"""

from math import asin, cos, radians, sin, sqrt
import re
import unicodedata

# Ontario municipal and populated place points, Natural Resources Canada,
# Canadian Geographical Names Database. Comments are CGNDB record IDs.
# https://open.canada.ca/data/en/dataset/e27c6eba-3c5d-4051-9db2-082dc6411c2c
# Contains information licensed under the Open Government Licence – Canada.
# https://open.canada.ca/en/open-government-licence-canada
_POINTS = {
    "Ajax": (43.85821, -79.03635),  # FACAG
    "Alliston": (44.15361, -79.86417),  # FACOY
    "Alton": (43.85931, -80.06894),  # FACSB
    "Ancaster": (43.20917, -80.01194),  # FACYB
    "Aurora": (43.99763, -79.46988),  # FDJFO
    "Barrie": (44.37124, -79.67697),  # FAFFD
    "Beaverton": (44.43081, -79.15267),  # FAGNA
    "Belleville": (44.25667, -77.36972),  # FEVJS
    "Bolton": (43.88043, -79.73807),  # FDJLH
    "Bowmanville": (43.91139, -78.68750),  # FDGDW
    "Bracebridge": (45.02639, -79.19000),  # FDGDU
    "Bradford": (44.11519, -79.56595),  # FDOCB
    "Bradford West Gwillimbury": (44.13737, -79.61731),  # FERXS
    "Brampton": (43.68833, -79.76083),  # FALIF
    "Brantford": (43.15694, -80.25750),  # FALJI
    "Brock": (44.28917, -79.10833),  # FELLV
    "Brockville": (44.59733, -75.68550),  # FDGDV
    "Brooklin": (43.95833, -78.95972),  # FALWV
    "Burlington": (43.37006, -79.81403),  # FAMXK
    "Caledon": (43.86605, -79.85901),  # FAYKX
    "Caledon East": (43.86944, -79.86667),  # FAYKW
    "Caledonia": (43.07111, -79.95361),  # FANUD
    "Cambridge": (43.39722, -80.31139),  # FANXK
    "Cannington": (44.34944, -79.04083),  # FAOMO
    "Clarington": (43.99472, -78.67500),  # FEUFQ
    "Clinton": (43.61667, -81.53972),  # FARQP
    "Cobourg": (43.96306, -78.16472),  # FARXE
    "Collingwood": (44.50140, -80.24071),  # FASGS
    "Concord": (43.80833, -79.46889),  # FASNC
    "Dundas": (43.27291, -79.94216),  # FBALG
    "East Gwillimbury": (44.13917, -79.42389),  # FEEUC
    "East York": (43.70388, -79.34044),  # FDQBV
    "Etobicoke": (43.69278, -79.55806),  # FDQBW
    "Fergus": (43.70298, -80.37984),  # FBDWO
    "Fort Erie": (42.92261, -79.02200),  # FEBVJ
    "Georgetown": (43.64689, -79.91013),  # FBHBE
    "Georgian Bay": (44.99833, -79.84389),  # FBHBN
    "Georgina": (44.28055, -79.32444),  # FBHBU
    "Gloucester": (45.35000, -75.63333),  # FDNOX
    "Goderich": (43.73813, -81.70455),  # FBIAG
    "Grand Bend": (43.30250, -81.75639),  # FAYJG
    "Gravenhurst": (44.86861, -79.33944),  # FBJKJ
    "Greater Sudbury": (46.57789, -81.06958),  # FEVNQ
    "Grimsby": (43.18584, -79.57266),  # FBKFL
    "Guelph": (43.53571, -80.22900),  # FBKKK
    "Halton Hills": (43.62694, -79.95139),  # FBLIE
    "Hamilton": (43.24278, -79.98944),  # FEVNS
    "Huntsville": (45.31098, -79.27733),  # FBPPE
    "Ingersoll": (43.04062, -80.87399),  # FBQEM
    "Innisfil": (44.27462, -79.61800),  # FELTI
    "Kanata": (45.32906, -75.90147),  # FECTW
    "Kawartha Lakes": (44.58758, -78.83210),  # FEVMU
    "Keswick": (44.24361, -79.47583),  # FEEFR
    "King": (43.97478, -79.59459),  # FBUQA
    "King City": (43.92861, -79.51917),  # FBUQL
    "Kingston": (44.30667, -76.41639),  # FEVJR
    "Kitchener": (43.41861, -80.47278),  # FEBWC
    "Kleinburg": (43.84083, -79.62333),  # FCDKL
    "Lindsay": (44.35528, -78.74389),  # FDGDT
    "London": (42.96750, -81.23250),  # FCAEN
    "Markham": (43.87653, -79.26340),  # FDNFZ
    "Midland": (44.75028, -79.88361),  # FEBJL
    "Milton": (43.50556, -79.91778),  # FDGEM
    "Mississauga": (43.58566, -79.65711),  # FEAKO
    "Nepean": (45.33929, -75.87011),  # FDNAM
    "New Tecumseth": (44.08472, -79.76556),  # FERXH
    "Newcastle Village": (43.91722, -78.58972),  # FERHE
    "Newmarket": (44.05794, -79.45835),  # FDGED
    "Niagara Falls": (43.06012, -79.10671),  # FEDBA
    "Niagara-on-the-Lake": (43.20457, -79.12806),  # FCFTB
    "North Bay": (46.31444, -79.45917),  # FCFUU
    "North York": (43.76205, -79.41026),  # FDQBX
    "Oak Ridges": (43.94545, -79.45694),  # FCGKV
    "Oakville": (43.45649, -79.71378),  # FCGKZ
    "Orangeville": (43.91528, -80.10861),  # FDGEB
    "Orillia": (44.60430, -79.42392),  # FDMLQ
    "Orléans": (45.47278, -75.52167),  # FESEL
    "Oro-Medonte": (44.57805, -79.60417),  # FESEG
    "Oshawa": (43.90056, -78.85722),  # FDMOP
    "Ottawa": (45.33339, -75.58429),  # FEVNT
    "Owen Sound": (44.56981, -80.93067),  # FDGEE
    "Parry Sound": (45.35389, -80.03611),  # FDSUS
    "Peterborough": (44.30111, -78.33333),  # FDGEJ
    "Pickering": (43.90688, -79.13097),  # FAASQ
    "Port Carling": (45.11889, -79.58417),  # FCHYM
    "Port Colborne": (42.91556, -79.19306),  # FCHYP
    "Port Credit": (43.55194, -79.58444),  # FCHYR
    "Port Hope": (44.02833, -78.38750),  # FEZYL
    "Port Perry": (44.10306, -78.94750),  # FCIAS
    "Queensville": (44.13850, -79.45038),  # FCJBR
    "Richmond Hill": (43.87472, -79.43944),  # FCKYR
    "Sarnia": (42.98139, -82.31778),  # FEARV
    "Scarborough": (43.75583, -79.23083),  # FDQBU
    "Scugog": (44.14039, -78.91518),  # FEMAN
    "Seaforth": (43.55454, -81.39430),  # FECZY
    "Sharon": (44.10250, -79.43861),  # FDXVL
    "Shelburne": (44.07639, -80.20444),  # FDJFL
    "St. Catharines": (43.16544, -79.25330),  # FDJFN
    "St. Thomas": (42.78083, -81.18556),  # FDTCR
    "Stoney Creek": (43.20128, -79.70015),  # FCSTR
    "Stouffville": (43.97333, -79.24722),  # FCSZB
    "Stratford": (43.37250, -80.97639),  # FCTBX
    "Sudbury": (46.50111, -80.97750),  # FCTOV
    "Sunderland": (44.26361, -79.06556),  # FCTWV
    "Sutton": (44.30500, -79.35806),  # FCUFV
    "Thornhill": (43.81687, -79.42680),  # FCWAD
    "Thunder Bay": (48.40139, -89.26778),  # FCWFX
    "Toronto": (43.74170, -79.37330),  # FEUZB
    "Unionville": (43.86778, -79.32028),  # FCYXB
    "Uxbridge": (44.14083, -79.18655),  # FEMDB
    "Vaughan": (43.85281, -79.53540),  # FCZRF
    "Wasaga Beach": (44.49917, -80.01694),  # FDBEV
    "Waterloo": (43.47972, -80.54111),  # FDBJZ
    "Welland": (42.99712, -79.22497),  # FDOAX
    "Whitby": (43.93250, -78.95444),  # FDCYE
    "Whitchurch-Stouffville": (44.00861, -79.31750),  # FDOLC
    "Willowdale": (43.78750, -79.42944),  # FDDZI
    "Windsor": (42.30227, -82.99348),  # FDEGT
    "Woodbridge": (43.78209, -79.59706),  # FDEXN
    "Woodstock": (43.13722, -80.73778),  # FDFDY
}


def _key(name):
    if not isinstance(name, str):
        return ""
    text = unicodedata.normalize("NFKD", name.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[\s,]+(?:on|ontario)(?:[\s,]+canada)?$", "", text.strip())
    return " ".join(re.sub(r"[.\s‐‑–-]+", " ", text).split())


_NAMES = {_key(place): place for place in _POINTS}
_NAMES.update({
    "saint catharines": "St. Catharines",
    "saint thomas": "St. Thomas",
    "newcastle": "Newcastle Village",
})


def locations():
    """List the available origin names without making network requests."""
    return sorted(_POINTS)


def resolve_origin(name):
    """Resolve just a place name. Never geocode an address or guess a region."""
    place = _NAMES.get(_key(name))
    if not place:
        raise ValueError("Unknown Ontario search centre. Choose a listed municipality or community.")
    return place


def distance_km(origin, event):
    """Return approximate km, or None when no reliable physical place is given."""
    if not isinstance(origin, str) or origin not in _POINTS:
        origin = resolve_origin(origin)
    if not isinstance(event, dict):
        return None
    target = _NAMES.get(_key(event.get("municipality")))
    if not target:
        return None
    venue = _key(event.get("venue"))
    # A publisher's municipality on online-only listings is not an event location.
    # Keep hybrid venues with a street address or in-person meeting place.
    if (venue in {"online", "online only", "virtual", "virtual only", "virtual event",
                  "virtual via zoom", "virtual or online", "online webinar", "zoom", "webinar"}
            or venue.startswith(("virtual online program", "virtual branch virtual room"))
            or "virtual only" in venue):
        return None
    lat1, lon1 = map(radians, _POINTS[origin])
    lat2, lon2 = map(radians, _POINTS[target])
    hav = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return round(2 * 6371.0088 * asin(sqrt(min(1.0, hav))), 1)
