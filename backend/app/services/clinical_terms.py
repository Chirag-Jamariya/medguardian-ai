import re

_STAGE = {"1": "1", "i": "1", "2": "2", "ii": "2", "3": "3", "3a": "3", "3b": "3", "iii": "3", "4": "4", "iv": "4"}
_T2 = r"(type\s*(2|ii)\s*(diabetes|dm)|t2dm|diabetes\s*mellitus\s*type\s*(2|ii)|dm\s*(type\s*)?(2|ii))"

_CONDITION_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("awaiting_kidney_transplant", re.compile(r"(awaiting|waiting|wait-?list).*(kidney|renal)\s*transplant", re.I)),
    ("cf_related_diabetes", re.compile(r"cystic\s*fibrosis.*diabetes|cfrd", re.I)),
    ("t2dm_microalbuminuria", re.compile(rf"microalbuminuria.*({_T2}|diabet)", re.I)),
    ("t2dm_proteinuria", re.compile(rf"proteinuria.*({_T2}|diabet)", re.I)),
    ("t2dm_neuropathy", re.compile(rf"(diabetic\s*neuropathy|neuropathy.*({_T2}|diabet))", re.I)),
    ("t2dm_nonproliferative_retinopathy", re.compile(r"non-?\s*proliferative\s*diabetic\s*retinopathy|npdr", re.I)),
    ("diabetic_kidney_disease", re.compile(r"diabetic\s*(nephropathy|kidney\s*disease)|kidney.*due\s*to\s*diabetes", re.I)),
    ("type_2_diabetes", re.compile(_T2, re.I)),
    ("essential_hypertension", re.compile(r"\b(essential|primary)\s*hypertension\b|\bhypertension\b|\bhtn\b", re.I)),
]
_CKD = re.compile(r"(chronic\s*kidney\s*disease|\bckd\b)[^\n]*?stage\s*(?P<stage>3a|3b|iv|iii|ii|i|[1-4])\b", re.I)

_ALLERGY_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("sulfamethoxazole_trimethoprim", re.compile(r"sulfamethoxazole|trimethoprim|co-?trimoxazole|bactrim|septra|\bsulfa\b", re.I)),
    ("penicillin_v", re.compile(r"penicillin", re.I)),
    ("aspirin", re.compile(r"\baspirin\b|acetylsalicylic", re.I)),
    ("lisinopril", re.compile(r"lisinopril", re.I)),
    ("latex", re.compile(r"\blatex\b", re.I)),
    ("peanut", re.compile(r"peanut", re.I)),
    ("tree_nut", re.compile(r"tree\s*nut|almond|cashew|walnut|hazelnut|pecan|pistachio", re.I)),
    ("shellfish", re.compile(r"shellfish|shrimp|prawn|crab|lobster", re.I)),
    ("eggs", re.compile(r"\beggs?\b", re.I)),
    ("cows_milk", re.compile(r"cow'?s?\s*milk|\bmilk\b|dairy|lactose", re.I)),
    ("soy", re.compile(r"\bsoy|glycine\s*max", re.I)),
    ("wheat", re.compile(r"\bwheat\b", re.I)),
    ("bee_venom", re.compile(r"bee\s*(venom|sting)", re.I)),
    ("mold", re.compile(r"\bmou?ld\b", re.I)),
    ("house_dust_mite", re.compile(r"dust\s*mite", re.I)),
    ("animal_dander", re.compile(r"dander|\bcat\b|\bdog\b", re.I)),
    ("grass_pollen", re.compile(r"grass\s*pollen", re.I)),
    ("tree_pollen", re.compile(r"tree\s*pollen", re.I)),
    ("allergic_disposition", re.compile(r"allergic\s*disposition|atopy|atopic", re.I)),
]


def suggest_condition(description: str) -> str | None:
    m = _CKD.search(description)
    if m:
        return f"ckd_stage_{_STAGE[m.group('stage').lower()]}"
    for key, pattern in _CONDITION_RULES:
        if pattern.search(description):
            return key
    return None


def suggest_allergen(description: str) -> str | None:
    for key, pattern in _ALLERGY_RULES:
        if pattern.search(description):
            return key
    return None
