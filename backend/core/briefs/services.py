import re
from datetime import date

from django.db import transaction

from backend.core.briefs.contracts import BriefData
from backend.core.briefs.models import BriefRevision
from backend.core.common.types import Actor, Identifier, JsonObject
from backend.core.common.validation import clean_list, integer, invalid
from backend.core.creators.budget import enforce_budget
from backend.core.projects.services import owned

ISO_COUNTRIES = set(
    """
AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO
BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE
DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM
GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO
JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF
MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR
NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE
SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR
TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW
""".split()
)


def validate_brief(data: JsonObject) -> BriefData:
    """Validate and normalize structured brief fields without performing I/O."""
    data = dict(data)
    for key in ("freeText", "genre", "targetRegion", "startDate"):
        if not isinstance(data.get(key), str):
            invalid()
    data["genre"] = data["genre"].strip()
    data["keywords"] = clean_list(data.get("keywords"), 20)
    data["languages"] = clean_list(data.get("languages"), 100)
    data["targetCountries"] = clean_list(data.get("targetCountries"), 249)
    if any(
        not re.fullmatch(r"[A-Z]{2}", c) or c not in ISO_COUNTRIES for c in data["targetCountries"]
    ):
        invalid("Countries must use uppercase ISO alpha-2 codes.")
    if not data["genre"] or not any(data[k] for k in ("keywords", "languages", "targetCountries")):
        invalid("A genre and at least one keyword, language, or target country are required.")
    integer(data.get("budgetMinor"))
    integer(data.get("reserveBps"), 10000)
    try:
        if date.fromisoformat(data["startDate"]).isoformat() != data["startDate"]:
            invalid()
    except ValueError:
        invalid("The date must use YYYY-MM-DD.")
    return data


@transaction.atomic
def save_brief(user: Actor, project_id: Identifier, data: BriefData) -> BriefRevision:
    """Lock the project and append a validated brief revision within the current budget."""
    project = owned(user, project_id, lock=True)
    data = validate_brief(data)
    latest = project.briefs.first()
    brief = BriefRevision(project=project, version=latest.version + 1 if latest else 1, data=data)
    enforce_budget(brief, list(project.shortlist.values_list("rate_minor", flat=True)))
    brief.save(force_insert=True)
    return brief
