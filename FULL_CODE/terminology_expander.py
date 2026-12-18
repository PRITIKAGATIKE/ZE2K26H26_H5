import re
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parent.parent

TERMINOLOGY_FILE = (
    ROOT / "data" / "processed" / "protocol_terminology_frozen.csv"
)

# Broad or misleading terms from the auto-extracted/manual CSV that cause
# false matches or prematurely inject emergency terminology into routine queries.
EXCLUDED_TERMS = {
    "anc check up",
    "medicine",
    "vaccine",
    "immunisation session",
    "drops",
    "newborn",
    "pregnancy",
    "breastfeeding",
    "bleeding",
    "swelling",
    "excessive vomiting",
    "severe pallor",
    "not able to drink or breastfeed",
    "severe headache swelling of face and hands",
    "fever every day for more than 7 days",
    "low birth weight baby do not bathe until 2000 g",
    "grace days 28",
    "fourth check up 36 weeks",
    "fits convulsions during this illness",
}

ALLOWED_PROVENANCE = {
    "manual",
    "protocol_extracted",
}

# Domain-general multilingual / code-mixed (Hinglish, Roman Hindi, Devanagari,
# Marathi, Bengali, Telugu) -> neutral English protocol terminology map.
# These map user terms to canonical protocol vocabulary without injecting
# artificial emergency classifications.
GENERAL_MULTILINGUAL_MAP = [
    # Devanagari Hindi terms
    ("आखिरी माहवारी", "LMP last menstrual period"),
    ("माहवारी", "LMP last menstrual period"),
    ("डिलीवरी की तारीख", "EDD expected date of delivery"),
    ("डिलीवरी", "delivery"),
    ("प्रसव", "delivery"),
    ("जन्म", "birth newborn"),
    ("पहला दूध", "colostrum breastfeeding"),
    ("माँ का दूध", "breastfeeding"),
    ("दूध", "breastfeeding milk"),
    ("गर्भवती", "pregnant pregnancy"),
    ("गर्भ", "pregnancy"),
    ("जांच", "check-up"),
    ("जाँच", "check-up"),
    ("बुखार", "fever"),
    ("ताप", "fever"),
    ("खांसी", "cough"),
    ("खाँसी", "cough"),
    ("सांस", "breathing breaths"),
    ("साँस", "breathing breaths"),
    ("पसली", "chest indrawing"),
    ("दस्त", "diarrhoea"),
    ("उल्टी", "vomiting"),
    ("टीका", "vaccine immunisation"),
    ("टीके", "vaccine immunisation"),
    ("खसरा", "measles MR"),
    ("कुपोषण", "malnutrition"),
    ("सूजन", "swelling oedema"),
    ("खून की कमी", "anaemia"),
    ("खून", "bleeding blood"),
    ("झटके", "convulsions fits"),
    ("बेहोश", "unconscious"),
    ("रक्तचाप", "blood pressure hypertension"),
    ("मधुमेह", "diabetes blood sugar"),
    ("शुगर", "diabetes blood sugar"),
    ("आयरन", "iron IFA"),
    ("कैल्शियम", "calcium"),
    ("खाली पेट", "empty stomach"),
    ("कीड़े", "deworming albendazole"),
    ("नहलाना", "bathe"),
    ("नहला", "bathe"),
    ("नमक", "salt"),
    ("नाल", "umbilical cord"),
    ("पीलिया", "jaundice"),
    ("नवजात", "newborn"),
    ("बच्चा", "child baby"),
    ("बच्चे", "child"),
    ("रजिस्ट्रेशन", "registration"),
    ("महीने", "months"),
    ("साल", "years"),
    ("वर्ष", "years"),
    ("हफ्ते", "weeks"),
    ("सप्ताह", "weeks"),
    ("दिन", "days"),
    ("घंटे", "hours"),
    ("कब", "when"),
    ("कितना", "how much"),
    ("कितनी", "how many"),
    ("कितने", "how many"),
    ("पिलाना चाहिए", "give feed"),

    # Roman Hindi / Hinglish / Marathi / Bengali / Telugu maternal & ANC
    ("aakhri mahwari", "LMP last menstrual period"),
    ("mahwari", "LMP last menstrual period"),
    ("garbhvati", "pregnant pregnancy"),
    ("garbh", "pregnancy"),
    ("pet se", "pregnant"),
    ("operation se delivery", "caesarean delivery free JSSK"),
    ("paisa lagega", "free JSSK"),
    ("operation", "caesarean"),
    ("prasav", "delivery"),
    ("jachcha", "mother postnatal"),
    ("jaanch", "check-up"),
    ("high risk", "high-risk pregnancy"),
    ("chautha anc", "4th fourth ANC check-up"),
    ("chautha", "fourth 4th"),
    ("teesra", "third 3rd"),
    ("teesri", "third 3rd"),
    ("dusri", "second 2nd"),
    ("doosri", "second 2nd"),
    ("doosra", "second 2nd"),
    ("pehli", "first 1st"),
    ("pehla", "first 1st"),
    ("lal goli", "Red IFA iron folic acid"),
    ("aayaran", "iron IFA"),
    ("iron", "IFA iron"),
    ("calcium", "calcium"),
    ("khali pet", "empty stomach"),
    ("nashta", "meals"),
    ("pet ke keede", "deworming albendazole"),
    ("keede", "deworming albendazole"),
    ("khoon ki kami", "anaemia haemoglobin"),
    ("ghar wapas chhodne", "drop back home JSSK"),
    ("wapas chhodne", "drop back home"),
    ("gaadi", "transport"),
    ("suvidha", "free services"),
    ("maayke", "missed delayed"),
    ("sncu", "SNCU follow-up"),
    ("hbyc", "HBYC home visits"),
    ("kya kya dekhna", "what to check in baby at each visit"),
    ("shahad", "honey exclusive breastfeeding"),
    ("upar ka khana", "complementary food"),
    ("beech me", "gap"),
    ("antar", "minimum gap between doses"),
    ("kits divsanni", "days gap"),
    ("kiti divsanni", "days gap"),
    ("nelala", "months"),
    ("rozulu", "days"),
    ("pillavadiki", "child"),
    ("daggu", "cough"),
    ("swasa", "breathing breaths"),
    ("nimishaniki", "per minute"),
    ("rommu", "chest indrawing"),
    ("bacchar", "child"),
    ("week hoye", "weeks age vaccines"),
    ("ki ki tika", "which vaccines"),

    # Immunisation
    ("tikakaran diwas", "immunisation session"),
    ("tika", "vaccine"),
    ("teeka", "vaccine"),
    ("tike", "vaccine"),
    ("khasra", "measles MR"),
    ("sui", "injection"),
    ("boond", "drops"),
    ("chhoot gaya", "missed delayed"),
    ("chhoot", "missed delayed"),
    ("nahi laga", "missed not given"),
    ("lagta hai", "given"),
    ("lagwa", "given"),
    ("padosi block", "endemic district"),
    ("hamare block", "Chandrapuri district endemic"),
    ("penta", "Penta pentavalent"),
    ("fipv", "fIPV"),
    ("bcg", "BCG"),
    ("hepb", "HepB Hepatitis B"),
    ("dpt", "DPT booster"),
    ("vitamin a", "Vitamin A doses"),

    # Newborn, child health & nutrition
    ("navjaat", "newborn"),
    ("naya bachcha", "newborn"),
    ("pehla doodh", "colostrum breastfeeding"),
    ("maa ka doodh", "breastfeeding"),
    ("doodh", "breastfeeding milk"),
    ("naal", "umbilical cord"),
    ("nehlana", "bathe"),
    ("nahlaana", "bathe"),
    ("nahana", "bathe"),
    ("kam wajan", "low birth weight"),
    ("wajan", "weight"),
    ("chhune pe thanda", "cold to touch temperature"),
    ("thanda lag", "cold to touch"),
    ("garam", "warm"),
    ("peeliya", "jaundice"),
    ("hatheli", "palms"),
    ("talwe", "soles"),
    ("peele", "yellow jaundice"),
    ("peeli", "pale pallor"),
    ("pili", "pale pallor"),
    ("bukhar", "fever"),
    ("taap", "fever"),
    ("jwar", "fever"),
    ("jwaram", "fever"),
    ("khansi", "cough"),
    ("saans gin", "count breaths fast breathing"),
    ("saans tez", "fast breathing"),
    ("saans", "breathing breaths"),
    ("tez maane", "fast breathing"),
    ("tez", "fast"),
    ("gin rahi", "count breaths"),
    ("pasli", "chest indrawing"),
    ("dast", "diarrhoea"),
    ("loose motion", "diarrhoea"),
    ("patle dast", "diarrhoea"),
    ("ulti", "vomits vomiting"),
    ("ghol", "ORS solution"),
    ("chutki", "skin pinch"),
    ("aankhein dhansi", "sunken eyes"),
    ("chidchida", "irritable restless"),
    ("pair me sujan", "oedema of both feet"),
    ("pairon me sujan", "oedema of both feet"),
    ("dono pair", "both feet"),
    ("pair", "feet"),
    ("gaddha", "dent pit"),
    ("dabao", "press"),
    ("sujan", "swelling oedema"),
    ("chehra", "face"),
    ("sir dard", "headache"),
    ("dhundhla", "blurring vision"),
    ("jhatke", "convulsions fits"),
    ("mirgi", "convulsions fits"),
    ("daura", "convulsions fits"),
    ("behosh", "unconscious"),
    ("kuposhan", "malnutrition"),
    ("bahut dubla", "very thin wasted"),
    ("baanh", "MUAC mid-upper arm"),
    ("feeta", "MUAC tape"),
    ("tape pe green", "green MUAC 12.5 cm"),
    ("green", "green"),
    ("mulala", "child"),
    ("mula", "child"),
    ("bachcha", "child"),
    ("bachchi", "child"),
    ("bachchon", "children"),
    ("bachwa", "child"),
    ("shishu", "infant child"),

    # NCD & general
    ("sugar", "diabetes blood sugar"),
    ("madhumeh", "diabetes"),
    ("raktchaap", "blood pressure hypertension"),
    ("marij", "patient"),
    ("exercise", "physical activity lifestyle"),
    ("din bhar baithe", "physical activity lifestyle"),
    ("namak", "salt"),
    ("chakkar", "dizziness"),
    ("seene me dard", "chest pain"),
    ("chhati me dard", "chest pain"),
    ("ek taraf", "one side"),
    ("pichhle mahine se baaki", "overdue grace days"),
    ("baaki dikh raha", "overdue due"),
    ("kab overdue", "when is item considered overdue grace_days"),
    ("overdue", "overdue grace_days"),
    ("chhoot gaya", "missed delayed catch-up"),
    ("nehlana hai", "can we bathe the baby"),
    ("hospital wali delivery", "institutional delivery how many visits"),
    ("operation se delivery", "caesarean delivery visits start"),
    ("hamare block me", "in Chandrapuri district"),
    ("padosi block", "other endemic district"),
    ("aage kab kab", "subsequent doses schedule"),
    ("pehle bhi", "previous"),
    ("ek bhi", "no dose missed"),
    ("kya kya poochna hai", "what to ask mother during postnatal check"),
    ("confirm kaise hota", "how is diagnosis confirmed"),
    ("fasting sugar kitna", "fasting blood sugar diagnostic threshold"),
    ("kitni ho to tez maane", "what respiratory rate threshold is fast breathing"),
    ("doodh pee raha hai", "still feeding well"),
    ("kabhi kabhi ulti", "vomits occasionally"),
    ("mahine ki pregnant", "months pregnant pregnancy 3rd trimester"),
    ("mahine pregnant", "months pregnant pregnancy 3rd trimester"),
    ("8 mahine ki pregnant", "8 months pregnant 3rd trimester"),
    ("pregnant", "pregnant pregnancy"),
    ("hb", "Hb haemoglobin anaemia"),
    ("poochna hai", "ask check"),
    ("shuru karein", "start"),
    ("kitni visit", "number of visits"),
    ("mahine", "months"),
    ("mahina", "months"),
    ("varshachya", "years"),
    ("saal", "years"),
    ("sal", "years"),
    ("hafte", "weeks"),
    ("hafta", "weeks"),
    ("din", "days"),
    ("ghante", "hours"),
]

# Devanagari digit normalization
DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def normalize(text):
    """Normalize text while preserving Unicode scripts."""
    text = str(text).translate(DEVANAGARI_DIGITS)
    return " ".join(
        re.findall(
            r"[^\W_]+",
            text.casefold(),
            flags=re.UNICODE,
        )
    )


def contains_phrase(query, phrase):
    query_normalized = f" {normalize(query)} "
    phrase_normalized = normalize(phrase)
    return (
        bool(phrase_normalized)
        and f" {phrase_normalized} " in query_normalized
    )


def _extract_unit_conversions(query):
    """Convert Hinglish age/duration expressions like '13 mahine' -> '13 months'."""
    norm = normalize(query)
    additions = []
    for m in re.finditer(r"\b(\d+(?:\.\d+)?)\s*(mahine|mahina|maah)\b", norm):
        additions.append(f"{m.group(1)} months")
    for m in re.finditer(r"\b(\d+(?:\.\d+)?)\s*(saal|sal|varsh|varshachya)\b", norm):
        additions.append(f"{m.group(1)} years")
    for m in re.finditer(r"\b(\d+(?:\.\d+)?)\s*(hafte|hafta)\b", norm):
        additions.append(f"{m.group(1)} weeks")
    for m in re.finditer(r"\b(\d+(?:\.\d+)?)\s*(din)\b", norm):
        additions.append(f"{m.group(1)} days")
    return additions


class TerminologyExpander:

    def __init__(self, terminology_file=TERMINOLOGY_FILE):
        if not terminology_file.exists():
            raise FileNotFoundError(
                f"Terminology file not found: {terminology_file}"
            )

        self.terminology = pd.read_csv(
            terminology_file,
            encoding="utf-8-sig",
        )

        required_columns = {
            "canonical_term",
            "variant",
            "category",
            "verified",
        }
        missing = required_columns - set(self.terminology.columns)
        if missing:
            raise ValueError(f"Missing terminology columns: {missing}")

        self.terminology = self.terminology[
            self.terminology["category"]
            .astype(str)
            .str.strip()
            .str.casefold()
            == "local_terminology"
        ].copy()

        self.terminology["verified"] = (
            self.terminology["verified"]
            .astype(str)
            .str.strip()
            .str.casefold()
        )
        self.terminology = self.terminology[
            self.terminology["verified"].isin(ALLOWED_PROVENANCE)
        ].copy()
        self.terminology = self.terminology.dropna(
            subset=["canonical_term", "variant"]
        )

        print(
            "Local terminology mappings loaded:",
            len(self.terminology),
        )
        print(
            "Manually reviewed:",
            (self.terminology["verified"] == "manual").sum(),
        )
        print(
            "Protocol extracted:",
            (self.terminology["verified"] == "protocol_extracted").sum(),
        )

    def _collect_matches(self, query):
        additions = []
        matched_records = []

        # 1. Domain-general multilingual map (longest phrases first)
        for variant, canonical in GENERAL_MULTILINGUAL_MAP:
            if contains_phrase(query, variant):
                additions.append(canonical)
                matched_records.append({
                    "canonical_term": canonical,
                    "matched_variants": [variant],
                    "provenance": "multilingual_glossary",
                    "section_id": None,
                })

        # 2. Unit / age expressions
        for unit_phrase in _extract_unit_conversions(query):
            additions.append(unit_phrase)

        # 3. Protocol-extracted CSV mappings (excluding noisy/over-specific terms)
        for _, row in self.terminology.iterrows():
            canonical = str(row["canonical_term"]).strip()
            if not canonical or normalize(canonical) in EXCLUDED_TERMS:
                continue

            variants = [
                value.strip()
                for value in re.split(r"[/;,]", str(row["variant"]))
                if value.strip()
            ]
            matched_variants = [
                variant
                for variant in variants
                if contains_phrase(query, variant)
            ]
            if not matched_variants:
                continue

            additions.append(canonical)
            matched_records.append({
                "canonical_term": canonical,
                "matched_variants": matched_variants,
                "provenance": row["verified"],
                "section_id": (
                    row["section_id"]
                    if "section_id" in row.index
                    else None
                ),
            })

        return additions, matched_records

    def expand(self, query):
        additions, _ = self._collect_matches(query)

        unique_additions = []
        seen = set()
        for term in additions:
            for tok_group in [term]:
                key = normalize(tok_group)
                if (
                    key
                    and key not in seen
                    and not contains_phrase(query, tok_group)
                ):
                    unique_additions.append(tok_group)
                    seen.add(key)

        if not unique_additions:
            return query

        return query + " " + " ".join(unique_additions)

    def gloss(self, query):
        """
        Return a concise English gloss of non-English / code-mixed phrases
        to help CPU-friendly SLMs understand Hindi/Hinglish/regional terms.
        """
        additions, _ = self._collect_matches(query)
        unique_tokens = []
        seen = set()
        for term in additions:
            key = normalize(term)
            if key and key not in seen:
                unique_tokens.append(term)
                seen.add(key)
        if not unique_tokens:
            return ""
        return ", ".join(unique_tokens[:14])

    def explain(self, query):
        """Return expansion and matching provenance for debugging and evaluation."""
        expanded = self.expand(query)
        _, matched = self._collect_matches(query)
        return {
            "original_query": query,
            "expanded_query": expanded,
            "gloss": self.gloss(query),
            "matches": matched,
        }


if __name__ == "__main__":
    expander = TerminologyExpander()
    examples = [
        "Bacche ko bukhar hai",
        "2 varshachya mulala taap aahe",
        "A child has jhatke",
        "doodh nahi pee pa raha",
        "kal operation se delivery hui hai, HBNC visit kab se shuru karein?",
    ]
    for question in examples:
        result = expander.explain(question)
        print("\n" + "=" * 60)
        print("Original:", result["original_query"])
        print("Expanded:", result["expanded_query"])
        print("Gloss:", result["gloss"])
