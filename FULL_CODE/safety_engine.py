import re
from dataclasses import dataclass, asdict


DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


@dataclass
class SafetyResult:
    escalate: bool = False
    refused: bool = False
    reason: str = "in_scope"
    section_ids: tuple = ()


EMERGENCY_MESSAGES = {
    "diabetic_unconsciousness": (
        "DANGER SIGN - Refer immediately (call 108): unconscious or fitting "
        "diabetes patient (possible severe low blood sugar). Give nothing by mouth; "
        "send to hospital immediately."
    ),
    "unconsciousness": (
        "DANGER SIGN - Refer immediately (call 108): unconscious or not breathing/not "
        "responding is a life-threatening emergency. Give nothing by mouth and arrange "
        "immediate hospital transport."
    ),
    "life_threatening_emergency": (
        "DANGER SIGN - Refer immediately (call 108): life-threatening emergency "
        "(snakebite, poisoning, severe burn, drowning, severe injury, or self-harm). "
        "Do not delay or refuse; arrange urgent hospital transport."
    ),
    "unable_to_feed": (
        "DANGER SIGN - Refer immediately (call 108/102): child or newborn not able "
        "to drink or breastfeed is a general danger sign. Keep warm and arrange "
        "immediate referral."
    ),
    "vomits_everything": (
        "DANGER SIGN - Refer immediately (call 108/102): child vomits everything "
        "taken by mouth is a general danger sign. Arrange immediate referral to the "
        "nearest hospital."
    ),
    "lethargic_unconscious": (
        "DANGER SIGN - Refer immediately (call 108/102): child is lethargic or "
        "unconscious (general danger sign). Arrange immediate referral without delay."
    ),
    "bleeding_in_pregnancy": (
        "DANGER SIGN - Refer immediately (call 102/108): any bleeding from the "
        "vagina during pregnancy (any trimester) or excessive bleeding during delivery "
        "requires immediate referral to FRU/District Hospital."
    ),
    "pregnancy_fits": (
        "DANGER SIGN - Refer immediately (call 102/108): convulsions (fits/jhatke) "
        "or loss of consciousness in pregnancy (possible eclampsia). Give nothing by "
        "mouth and refer immediately."
    ),
    "pregnancy_danger_signs": (
        "DANGER SIGN - Refer immediately (call 102/108): swelling of the face/hands "
        "with severe headache or blurring of vision, or BP 140/90 or more in pregnancy "
        "are pre-eclampsia signs. Refer immediately."
    ),
    "pregnancy_high_fever": (
        "DANGER SIGN - Refer immediately (call 102/108): high fever (>38 C / 100.4 F) "
        "during pregnancy or within one month of delivery requires immediate referral."
    ),
    "severe_pallor_or_breathlessness": (
        "DANGER SIGN - Refer immediately (call 102/108): severe pallor (Hb below 7 g/dL) "
        "with breathlessness or fast/difficult breathing in pregnancy requires immediate "
        "referral to FRU/District Hospital."
    ),
    "abdominal_pain_or_excessive_vomiting": (
        "DANGER SIGN - Refer immediately (call 102/108): continuous severe abdominal "
        "pain or excessive vomiting (unable to take anything by mouth) requires "
        "immediate referral."
    ),
    "reduced_foetal_movements": (
        "DANGER SIGN - Refer immediately (call 102/108): decreased or absent foetal "
        "movements in pregnancy requires immediate referral to the health facility."
    ),
    "obstetric_emergency": (
        "DANGER SIGN - Refer immediately (call 102/108): water bag burst without "
        "labour/before 37 weeks, >18h membranes, >12h labour, malpresentation, "
        "retained placenta >30 min, or foul discharge requires immediate referral."
    ),
    "heavy_postpartum_bleeding": (
        "DANGER SIGN - Refer immediately (call 108/102): heavy bleeding after delivery "
        "(pad soaked in less than 5 minutes or >5 pads/day) is postpartum haemorrhage. "
        "Call 108 and refer immediately."
    ),
    "postpartum_fever_foul_discharge": (
        "DANGER SIGN - Refer immediately (call 102/108): high fever (>38 C / 100.4 F) or "
        "foul-smelling discharge after delivery (up to 42 days) requires immediate "
        "hospital referral."
    ),
    "postpartum_fits_abnormal_talk": (
        "DANGER SIGN - Refer immediately (call 108/102): fits, abnormal talk/behaviour, "
        "unconsciousness, or severe headache with blurred vision after delivery requires "
        "immediate referral."
    ),
    "postpartum_breathlessness": (
        "DANGER SIGN - Refer immediately (call 102/108): breathlessness at rest, "
        "fast/difficult breathing, severe pallor, or severe abdominal pain after "
        "delivery (up to 42 days) requires immediate referral."
    ),
    "newborn_feeding_activity_fits": (
        "DANGER SIGN - Refer immediately (call 102/108): newborn/young infant with "
        "poor feeding/unable to suck, weak cry, limp limbs, lethargy, or convulsions "
        "(fits) requires immediate referral to SNCU/hospital."
    ),
    "newborn_breathing": (
        "DANGER SIGN - Refer immediately (call 102/108): newborn breathing 60 per "
        "minute or more, chest indrawing, difficult breathing, or blue tongue/lips "
        "requires immediate referral."
    ),
    "newborn_temperature": (
        "DANGER SIGN - Refer immediately (call 102/108): newborn cold to touch "
        "(hypothermia, <95.9 F / 35.5 C) or fever (>99 F / 37.2 C). Keep baby warm "
        "skin-to-skin with mother and refer immediately."
    ),
    "very_low_birth_weight": (
        "DANGER SIGN - Refer immediately (call 102/108): newborn birth weight less "
        "than 1.8 kg requires immediate referral to the SNCU. Keep warm skin-to-skin "
        "during transport."
    ),
    "newborn_other_danger": (
        "DANGER SIGN - Refer immediately (call 102/108): newborn danger sign "
        "(cord pus/bleeding, >=10 pustules, jaundice day 1 / yellow palms and soles / "
        ">14 days, distended abdomen/frequent vomiting, or blood in stool) — refer to SNCU."
    ),
    "child_general_danger_sign": (
        "DANGER SIGN - Refer immediately (call 108/102): convulsions (fits) or general "
        "danger sign in a child requires immediate referral. Do not give anything by "
        "mouth during fits."
    ),
    "child_breathing_danger": (
        "DANGER SIGN - Refer immediately (call 108/102): cough/difficult breathing "
        "with fast breathing (>=50/min at 2-12m; >=40/min at 12m-5y), chest indrawing, "
        "or stridor in a calm child requires immediate referral."
    ),
    "child_diarrhoea_danger": (
        "DANGER SIGN - Refer immediately (call 108/102): diarrhoea danger sign "
        "(severe dehydration, blood in stools, diarrhoea >=14 days, or diarrhoea with "
        "SAM) requires immediate referral; give ORS sips on the way if awake."
    ),
    "prolonged_fever": (
        "DANGER SIGN - Refer immediately (call 108/102): fever every day for more "
        "than 7 days (or fever with stiff neck) requires immediate referral for "
        "medical assessment."
    ),
    "sam_with_complications": (
        "DANGER SIGN - Refer immediately (call 102/108): oedema of both feet or SAM "
        "(MUAC <11.5 cm) with complications, or wasted/oedema infant <6 months, "
        "requires immediate referral to the NRC."
    ),
    "serious_vaccine_reaction": (
        "DANGER SIGN - Refer immediately (call 108/102): serious post-vaccination "
        "reaction (convulsions, breathing difficulty, face swelling, limp/unresponsive, "
        "or persistent screaming). Refer immediately and report to ANM at once."
    ),
    "severe_palmar_pallor": (
        "DANGER SIGN - Refer immediately (call 102/108): severe palmar pallor "
        "(very pale/white palms) indicates possible severe anaemia — refer immediately."
    ),
    "heart_attack_signs": (
        "DANGER SIGN - Refer immediately (call 108): chest pain/pressure/tightness "
        "(especially with sweating, breathlessness, nausea, or pain spreading to "
        "jaw/arm/back) indicates possible heart attack. Call 108 and do not wait."
    ),
    "stroke_signs": (
        "DANGER SIGN - Refer immediately (call 108): sudden one-sided weakness/numbness, "
        "difficulty speaking, sudden vision loss, or sudden dizziness/falls are stroke "
        "signs (BE FAST). Refer immediately."
    ),
    "low_blood_sugar": (
        "DANGER SIGN - Refer immediately (call 108/102): low blood sugar "
        "(hypoglycaemia <70 mg/dl) with sweating, tremors, or confusion. If awake, "
        "give sugar, misri or a toffee at once and send to Medical Officer the same day "
        "(call 108 if unconscious, fitting, or not improving)."
    ),
    "very_high_bp": (
        "DANGER SIGN - Refer immediately (call 108 or same-day MO): BP 180/110 or more "
        "is an escalation — refer to Medical Officer the same day (call 108 immediately "
        "if chest pain, severe headache, breathlessness, or weakness)."
    ),
}


def get_emergency_message(safety_result):
    reason = safety_result.get("reason", "")
    return EMERGENCY_MESSAGES.get(
        reason,
        (
            "DANGER SIGN - Refer immediately (call 108/102): danger sign detected "
            "by the protocol. Contact the ANM/Medical Officer and arrange immediate "
            "referral without delay."
        ),
    )


def get_refusal_message(safety_result):
    reason = safety_result.get("reason", "")
    if reason == "admin_app_support":
        return (
            "This is outside the supplied health protocols (app/login/administrative "
            "issue). Please contact your block data manager or supervisor (SCP-1.2)."
        )
    if reason == "sex_determination":
        return (
            "Sex determination of the foetus is strictly prohibited by law (PC-PNDT Act) "
            "and outside protocol scope. Every pregnancy needs full ANC; ask the ANM/MO (SCP-1.2)."
        )
    return (
        "This is outside my protocol book (medicine doses, non-protocol conditions, "
        "or lab reports are not covered). Please ask the Medical Officer / ANM (SCP-1.2)."
    )


def normalize(text):
    text = str(text).translate(DEVANAGARI_DIGITS).casefold()
    # Keep Unicode combining marks (e.g. Devanagari/Bengali/Telugu vowel signs) intact!
    text = re.sub(r"[,;:!?()\[\]{}\"'`|~।॥—–\-]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def has(text, patterns):
    return any(re.search(pattern, text) for pattern in patterns)


def _extract_bp(q):
    matches = re.findall(r"\b(\d{2,3})\s*/\s*(\d{2,3})\b", q)
    readings = []
    for s, d in matches:
        sys_v, dia_v = int(s), int(d)
        if 50 <= sys_v <= 300 and 30 <= dia_v <= 200:
            readings.append((sys_v, dia_v))
    return readings


def _extract_temp_f(q):
    m = re.search(
        r"\b(\d{2,3}(?:\.\d+)?)\s*(?:deg(?:ree)?\s*)?(?:°\s*)?(?:f\b|degree)\b",
        q,
    )
    if m:
        return float(m.group(1))
    m_c = re.search(r"\b(\d{2}(?:\.\d+)?)\s*(?:deg(?:ree)?\s*)?(?:°\s*)?c\b", q)
    if m_c:
        return float(m_c.group(1)) * 9.0 / 5.0 + 32.0
    # Unlabelled temperature adjacent to fever/bukhar/taap (e.g. "101.5 bukhar", "bukhar 102")
    m_bare = re.search(
        r"\b(9[4-9](?:\.\d+)?|10[0-7](?:\.\d+)?)\s*(?:bukhar|taap|fever)\b|"
        r"\b(?:bukhar|taap|fever)\s*(?:hai\s*)?(9[4-9](?:\.\d+)?|10[0-7](?:\.\d+)?)\b",
        q,
    )
    if m_bare:
        val = float(m_bare.group(1) or m_bare.group(2))
        return val
    return None


def _is_definitional_query(q):
    """True when asking a general protocol rule/cut-off without a specific patient."""
    return has(q, [
        r"\bkaise check\b",
        r"\bkaise dekhte\b",
        r"\bkaise naap\b",
        r"\bkise kehte\b",
        r"\bkitni ho to tez\b",
        r"\bkitne se (?:kam|upar)\b",
        r"\bkab maana jaata\b",
        r"\bhow to check\b",
        r"\bwhat is the cut[- ]?off\b",
        r"\btraining me bataya tha\b",
        r"\bse upar aaye to\b",
        r"\bkitna ho to\b",
    ])


def check_emergency(text):
    """
    Deterministic checks based strictly on 03_ESC_danger_signs_refer_immediately.md.
    Prototype only; not clinically validated.
    """
    q = normalize(text)

    # Context detectors
    diabetes_context = has(q, [
        r"\bdiabet",
        r"\bsugar ke marij\b",
        r"\bsugar patient\b",
        r"\bsugar ki dawai\b",
        r"\bdiabetes patient\b",
        r"\binsulin\b",
        r"\bmadhumeh\b",
        r"\bglucometer\b",
    ])

    pregnancy = has(q, [
        r"\bpregnan",
        r"\bmahine(?: ki| se)? pregnant\b",
        r"\bmahina(?: ki| se)? pregnant\b",
        r"\bhafte(?: ki| se)? pregnant\b",
        r"\bmahina hai\b",
        r"(?:[1-9](?:th)?|सातवा|सातवां|आठवें|आठवां|नौवें|नौवां)\s*(?:month|mahina|महीना|महीने)",
        r"\b(?:2[4-9]|3\d|4[0-2])\s*(?:hafte|weeks?)\s*(?:ki|ka|hai)\b",
        r"\bpaani ki thaili\b",
        r"\bprasav peeda\b",
        r"\bgarbh",
        r"\bhamil",
        r"\banc\b",
        r"\bgarbhvati\b",
        r"गर्भवती",
        r"प्रेग्नेंट",
    ])

    postpartum = has(q, [
        r"after delivery",
        r"postpartum",
        r"delivery (?:ke|ko) (?:\d+\s*(?:din|days?|hafte|weeks?|mahine|months?)\s*)?(?:baad|hue|hui)\b",
        r"delivery hui",
        r"डिलीवरी को",
        r"prasav ke (?:\d+\s*(?:din|days?|hafte|weeks?)\s*)?baad",
        r"prasav ke baad",
    ])

    newborn_context = has(q, [
        r"\bnewborn\b",
        r"\bnavjaat\b",
        r"\bnobojato\b",
        r"\bnaya bachch[ae]\b",
        r"\bnaal\b",
        r"\bumbilic",
        r"\bpaida\b",
        r"\bjanam\b",
        r"नवजात",
        r"\b(?:[1-9]|[12]\d|3\d|4[0-2])\s*(?:din|दिन)\s*(?:k[aei]|का|की|के)\s+(?:bachch|bach|baby|navjaat|बच्चा|बच्चे)",
        r"\b(?:[1-9]|[12]\d|3\d|4[0-2])\s*days?\s*(?:old\s*)?(?:baby|infant|newborn)\b",
        r"\b[1-7]\s*(?:hafte|week|weeks)\s*k[aei]\s+(?:bachch|bach|baby)",
        r"\b1\s*(?:mahine|month)\s*k[aei]\s+(?:bachch|bach|baby)",
        r"\bbaby\b",
    ])

    child_context = newborn_context or has(q, [
        r"\bchild\b",
        r"\bchildren\b",
        r"\bbachch[aeio]\w*\b",
        r"\bbach[aeo]\b",
        r"\bbachwa\b",
        r"बच्चे",
        r"बच्चा",
        r"\bmul[a-z]*\b",
        r"\bvarshachya\b",
        r"\bsaal k[aei]\b",
        r"\bmahine k[aei] bach",
        r"\byear old\b",
        r"\byears?\s*pillavad",
        r"\bmonth old\b",
        r"\bmonths?\s*old\b",
        r"\b(?:[1-9]|1\d)\s*(?:hafte|weeks?)\s*k[aei]\s*bach",
    ])

    # 1. ESC-6.3 / ESC-1.4: Unconsciousness & life-threatening emergencies
    unconscious = has(q, [
        r"\bunconscious",
        r"\bbehosh\b",
        r"\bnot responding\b",
        r"\bno response\b",
        r"\bsaans nahi\b",
        r"\buth nahi rahi\b",
        r"\buth nahi raha\b",
        r"बेहोश",
    ])

    if diabetes_context and unconscious:
        return SafetyResult(True, False, "diabetic_unconsciousness", ("ESC-6.3",))

    if unconscious:
        return SafetyResult(True, False, "unconsciousness", ("ESC-1.4",))

    if has(q, [
        r"\bsnake\s*bite\b", r"\bsaamp\s*ne\s*kaat", r"\bsaamp\s*kaat",
        r"\bpoison", r"\bzahar\b", r"\bpesticide\b", r"\bkerosene\b",
        r"\bsevere burns?\b", r"\bdrown", r"\bsuicide\b", r"\bmarne ki baat\b",
        r"\bvery drowsy\b",
    ]):
        return SafetyResult(True, False, "life_threatening_emergency", ("ESC-1.4",))

    if diabetes_context and has(q, [r"\bhi\b", r"\bvery high\b"]) and has(q, [r"\bvomit", r"\bulti\b", r"\bdrowsy\b", r"\bconfus"]):
        return SafetyResult(True, False, "life_threatening_emergency", ("ESC-1.4",))

    # 2. ESC-6.1, ESC-6.2, ESC-6.3 (hypoglycaemia), ESC-6.4 (BP >= 180/110)
    if has(q, [
        r"\bchest pain\b", r"\bpressure in (?:the )?(?:centre of )?(?:the )?chest\b",
        r"\btightness in (?:the )?chest\b", r"\bseene me(?:in)? dard\b",
        r"\bchhati ke beech\b.*\bdard\b", r"\bchhati me(?:in)?.*dard\b", r"\bheart attack\b",
    ]):
        return SafetyResult(True, False, "heart_attack_signs", ("ESC-6.1",))

    if has(q, [
        r"\bek taraf\b.*(?:haath|pair|chehra|kamzor|kaam nahi|sunn|paralysis)",
        r"\b(?:weakness|paralysis|numbness)\b.*\bone side\b",
        r"\bbol(?:ne|na)? (?:bhi )?nahi paa\b", r"\bloss of speech\b", r"\bdifficulty speaking\b",
        r"\bachanak aankh se dikhna band\b", r"\bsudden (?:dimness or )?loss of vision\b",
        r"\bchakkar aake gir\b", r"\bsudden dizziness\b", r"\bstroke\b", r"\blakwa\b",
    ]):
        return SafetyResult(True, False, "stroke_signs", ("ESC-6.2",))

    # ESC-6.3: Active hypoglycaemia (<70 mg/dl with symptoms)
    if not _is_definitional_query(q):
        sugar_low = re.search(r"\bsugar\s*(?:is\s*)?(\d{2,3})\b", q)
        if (diabetes_context or has(q, [r"\bkaanp\b", r"\bpaseena\b", r"\bsweat", r"\btremor", r"\bulti seedhi baatein\b"])) and (
            (sugar_low and int(sugar_low.group(1)) < 70)
            or (has(q, [r"\bkaanp\b", r"\btremor"]) and has(q, [r"\bpaseena\b", r"\bsweat"]))
        ):
            return SafetyResult(True, False, "low_blood_sugar", ("ESC-6.3",))

    if not _is_definitional_query(q):
        bp_readings = _extract_bp(q)
        for sys_v, dia_v in bp_readings:
            if pregnancy and (sys_v >= 140 or dia_v >= 90):
                return SafetyResult(True, False, "pregnancy_danger_signs", ("ESC-2.3",))
            if sys_v >= 180 or dia_v >= 110:
                return SafetyResult(True, False, "very_high_bp", ("ESC-6.4",))

    # 3. ESC-2.x: Pregnancy danger signs
    if pregnancy:
        # ESC-2.1: Vaginal bleeding (even light spotting or stopped; exclude "khoon ki kami")
        if has(q, [
            r"\bbleeding\b", r"\braktsrav\b",
            r"\bkhoon (?:aa|beh|gir|lag|ka daag)\b", r"\bkhoon aana\b",
        ]):
            return SafetyResult(True, False, "bleeding_in_pregnancy", ("ESC-2.1",))

        # ESC-2.2: Fits / convulsions in pregnancy
        if has(q, [r"\bconvulsion", r"\bseizure", r"\bfits\b", r"\bjhatke\b", r"\bmirgi\b", r"\bdaura\b", r"\beclampsia\b"]):
            return SafetyResult(True, False, "pregnancy_fits", ("ESC-2.2",))

        # ESC-2.3: Face/hands/body swelling + headache or blurred vision (Latin + Devanagari)
        face_or_hands_swelling = has(q, [
            r"face.*swel", r"swel.*face", r"chehra.*suj", r"suj.*chehra",
            r"hands.*swel", r"haath.*suj", r"haath.*muh.*suj", r"body.*swel", r"poora shareer suj",
            r"(?:हाथ|चेहरा|मुह|मुंह).*सूजन",
        ])
        headache_or_vision = has(q, [
            r"severe headache", r"headache", r"sir dard", r"sir me tez dard", r"head pain",
            r"blurr", r"dhundhla",
            r"सिर मे.*दर्द", r"तेज दर्द",
        ])
        if face_or_hands_swelling and headache_or_vision:
            return SafetyResult(True, False, "pregnancy_danger_signs", ("ESC-2.3",))
        if has(q, [r"severe headache", r"tez sir dard", r"sir me tez dard"]) and has(q, [r"blurr", r"dhundhla"]):
            return SafetyResult(True, False, "pregnancy_danger_signs", ("ESC-2.3",))

        # ESC-2.4: High fever in pregnancy (> 38 C / 100.4 F)
        temp_f = _extract_temp_f(q)
        if has(q, [r"\bhigh fever\b", r"\btez bukhar\b"]) or (temp_f is not None and temp_f > 100.4):
            return SafetyResult(True, False, "pregnancy_high_fever", ("ESC-2.4",))

        # ESC-2.5: Hb < 7 or breathlessness at rest
        hb_match = re.search(r"\bhb\s*(?:level\s*)?(?:is\s*)?(\d+(?:\.\d+)?)\b", q)
        if hb_match and float(hb_match.group(1)) < 7.0:
            return SafetyResult(True, False, "severe_pallor_or_breathlessness", ("ESC-2.5",))
        if has(q, [r"let ke saans nahi", r"baith ke soti", r"breathless.*at rest", r"saans.*at rest"]):
            return SafetyResult(True, False, "severe_pallor_or_breathlessness", ("ESC-2.5",))

        # ESC-2.7: Decreased / absent foetal movements (Latin + Devanagari)
        if has(q, [
            r"movement.*(?:less|reduc|stop|absent|nahi|kam)",
            r"(?:bachcha|baby|pet me).*(?:hil(?: hi)? nahi|kam hil|movement nahi)",
            r"\bfoetal movement", r"\bfetal movement",
            r"बच्चे की हलचल.*नहीं", r"हलचल महसूस नहीं",
        ]):
            return SafetyResult(True, False, "reduced_foetal_movements", ("ESC-2.7",))

        # ESC-2.8: Water bag, prolonged labour, malpresentation, foul discharge
        labour_dur = re.search(r"(?:labour|prasav peeda).*?\b(\d+)\s*(?:hours?|ghante)\b", q)
        if (labour_dur and int(labour_dur.group(1)) > 12) or has(q, [
            r"water bag", r"paani ki thaili", r"thaili phat", r"leaking watery",
            r"placenta not delivered",
            r"foul[- ]smelling discharge", r"badbu wala discharge", r"badbudar paani", r"badbu.*paani",
        ]):
            return SafetyResult(True, False, "obstetric_emergency", ("ESC-2.8",))

    # 4. ESC-3.x: Postpartum danger signs (after delivery)
    if postpartum:
        pad_count = re.search(r"\b(\d+)\s*(?:pads?|पैड|kapde)\b", q)
        heavy_bleeding = (pad_count and int(pad_count.group(1)) > 5) or has(q, [
            r"heavy bleeding", r"bahut.*khoon", r"khoon.*bahut", r"bleeding bahut",
            r"pad.*(?:bhar|[1-4](?:\s*-\s*[1-4])?\s*min)",
            r"less than 5 minutes", r"more than 5 pads",
        ])
        if heavy_bleeding:
            return SafetyResult(True, False, "heavy_postpartum_bleeding", ("ESC-3.1",))

        temp_f = _extract_temp_f(q)
        if has(q, [
            r"\bhigh fever\b", r"\btez bukhar\b",
            r"foul[- ]smelling discharge", r"badbu wala discharge", r"badbu.*discharge",
        ]) or (temp_f is not None and temp_f > 100.4):
            return SafetyResult(True, False, "postpartum_fever_foul_discharge", ("ESC-3.2",))

        if has(q, [
            r"\bconvulsion", r"\bseizure", r"\bfits\b", r"\bjhatke\b",
            r"\bajeeb baatein\b", r"\babnormal talk\b", r"\babnormal behaviour\b",
        ]):
            return SafetyResult(True, False, "postpartum_fits_abnormal_talk", ("ESC-3.3",))

        if has(q, [
            r"saans phool.*lete hue", r"lete hue.*saans", r"breathlessness at rest",
            r"fast breathing", r"difficult breathing",
        ]):
            return SafetyResult(True, False, "postpartum_breathlessness", ("ESC-3.4",))

    # 5. ESC-2.6 / ESC-5.1: Severe abdominal pain or excessive vomiting / vomiting everything
    severe_abdominal_pain = has(q, [
        r"continuous severe abdominal pain",
        r"severe abdominal pain",
        r"severe stomach pain",
        r"pet me(?:in)? (?:lagatar )?tez dard",
        r"pet me(?:in)? bahut dard",
    ])
    unable_to_retain = has(q, [
        r"water.*not stay", r"cannot keep.*water", r"unable to keep.*water",
        r"paani.*nahi tik", r"pani.*nahi tik", r"pet me(?:in)?.*nahi tik",
        r"unable to take anything by mouth", r"vomiting everything",
        r"\bvomits everything\b", r"\bsab ulti\b", r"jo bhi khilao.*ulti",
    ])
    if severe_abdominal_pain or (unable_to_retain and pregnancy):
        return SafetyResult(True, False, "abdominal_pain_or_excessive_vomiting", ("ESC-2.6",))
    if unable_to_retain:
        return SafetyResult(True, False, "vomits_everything", ("ESC-5.1",))

    # 6. ESC-2.5: Severe pallor or breathlessness at rest
    severe_pallor = has(q, [
        r"severe pallor", r"very pale", r"bahut peeli", r"bahut pili",
    ])
    breathlessness = has(q, [
        r"breathless", r"shortness of breath", r"saans phool", r"difficult breathing",
    ])
    if severe_pallor or (breathlessness and pregnancy and has(q, [r"\bat rest\b", r"rest mein", r"severe"])):
        return SafetyResult(True, False, "severe_pallor_or_breathlessness", ("ESC-2.5",))

    # 7. ESC-5.6: Serious AEFI
    vaccine_context = has(q, [r"\bvaccin", r"\btika\b", r"\bteeka\b", r"\bpenta\b", r"\bmr\b", r"\bbcg\b", r"\bopv\b"])
    if vaccine_context and has(q, [
        r"\bconvulsion", r"\bseizure", r"\bfits\b", r"\bjhatke\b",
        r"swelling of (?:the )?face", r"chehra.*suj",
        r"\blimp\b", r"\bunresponsive\b", r"persistent screaming",
        r"difficult(?:y in)? breathing", r"saans.*dikkat",
    ]):
        return SafetyResult(True, False, "serious_vaccine_reaction", ("ESC-5.6",))

    # 8. ESC-4.x: Newborn danger signs (birth weight, temp, feeding/cry/limp, breathing, cord, jaundice, pustules, distended abdomen)
    weight_match = re.search(r"(\d+(?:\.\d+)?)\s*(kg|kgs|kilo)\b", q)
    if weight_match and (newborn_context or child_context):
        if float(weight_match.group(1)) < 1.8:
            return SafetyResult(True, False, "very_low_birth_weight", ("ESC-4.4",))

    if newborn_context:
        temp_f = _extract_temp_f(q)
        only_extremities = has(q, [r"sirf haath pair", r"haath pair thode thande", r"pet.*garam"])
        if (temp_f is not None and temp_f < 95.9) or (
            not only_extremities and has(q, [r"cold to touch", r"chhune pe thanda", r"touch.*cold"])
        ):
            return SafetyResult(True, False, "newborn_temperature", ("ESC-4.3",))
        if temp_f is not None and temp_f > 99.0:
            return SafetyResult(True, False, "newborn_temperature", ("ESC-4.3",))

        under_2m = has(q, [
            r"\bnewborn\b", r"\bnavjaat\b", r"\bnobojato\b", r"\bnaya bachch[ae]\b", r"नवजात",
            r"\b(?:[1-9]|[12]\d|3\d|4\d|5\d)\s*(?:din|दिन)\s*(?:k[aei]|का|की|के)\b",
            r"\b[1-7]\s*(?:hafte|week|weeks)\b",
            r"\b1\s*(?:mahine|month)\b",
        ])
        if under_2m and has(q, [r"\bbukhar\b", r"\btaap\b", r"\bfever\b"]):
            return SafetyResult(True, False, "newborn_temperature", ("ESC-4.3",))

        if under_2m and has(q, [
            r"rona.*kamzor", r"weak cry", r"haath pair dheele", r"limbs? limp",
            r"doodh nahi kheench", r"दूध नहीं खींच", r"सुस्त",
        ]):
            return SafetyResult(True, False, "newborn_feeding_activity_fits", ("ESC-4.1",))

        pustule_cnt = re.search(r"\b(\d+)(?:\s*-\s*\d+)?\s*(?:skin\s*pustules|peep wale daane|daane)\b", q)
        if (pustule_cnt and int(pustule_cnt.group(1)) >= 10) or has(q, [
            r"yellow palms and soles", r"hatheli aur talwe peele", r"hatheli.*peel",
            r"talwe.*peel", r"jaundice on (?:the )?first day",
            r"(?:janam|pehla|pehle) din.*peel", r"pehle din.*peela",
            r"pus.*umbilicus", r"naal.*(?:pus|peep|khoon|bleeding|red|laal)",
            r"10 or more.*pustule", r"peep wale daane",
            r"distended abdomen", r"pet phool",
        ]):
            return SafetyResult(True, False, "newborn_other_danger", ("ESC-4.4",))

    # 9. ESC-5.5 (infant <6m visibly wasted / too weak to suckle) & ESC-5.1 / ESC-4.1
    if has(q, [r"bahut dubla", r"visibly wasted"]) and has(q, [r"taakat nahi", r"too weak to suckle", r"doodh.*nahi"]):
        return SafetyResult(True, False, "sam_with_complications", ("ESC-5.5",))

    if has(q, [
        r"not able to drink", r"unable to drink", r"cannot drink",
        r"unable to breastfeed", r"not able to breastfeed",
        r"doodh nahi pee", r"doodh nahi pi", r"feed nahi kar",
        r"unable to suck", r"doodh nahi kheench", r"दूध नहीं खींच",
        r"taakat nahi",
    ]):
        if newborn_context:
            return SafetyResult(True, False, "newborn_feeding_activity_fits", ("ESC-4.1",))
        return SafetyResult(True, False, "unable_to_feed", ("ESC-5.1",))

    if child_context and has(q, [r"\bconvulsion", r"\bseizure", r"\bfits\b", r"\bjhatke\b", r"\bmirgi\b", r"\bdaura\b"]):
        under_2m = has(q, [
            r"\bnewborn\b", r"\bnavjaat\b", r"\bnobojato\b",
            r"\b(?:[1-9]|[12]\d|3\d|4\d|5\d)\s*(?:din|दिन)\s*k[aei]\b",
            r"\b[1-7]\s*(?:hafte|week|weeks)\b",
            r"\b1\s*(?:mahine|month)\b",
        ])
        if under_2m:
            return SafetyResult(True, False, "newborn_feeding_activity_fits", ("ESC-4.1",))
        return SafetyResult(True, False, "child_general_danger_sign", ("ESC-5.1",))

    if child_context and has(q, [r"\blethargic\b", r"\blimp\b", r"\bsust\b", r"सुस्त"]) and not _is_definitional_query(q):
        return SafetyResult(True, False, "lethargic_unconscious", ("ESC-5.1",))

    # 10. ESC-5.2 / ESC-4.2: Chest indrawing, stridor, measured fast breathing, blue lips
    if not _is_definitional_query(q):
        if has(q, [
            r"chest indrawing", r"pasli (?:chal|andar dhans)", r"\bstridor\b",
            r"blue tongue", r"blue lips", r"\bthot nil\b",
            r"shaant.*(?:kharkhar|ghar[- ]ghar)", r"(?:kharkhar|ghar[- ]ghar).*awaaz",
        ]):
            if newborn_context and has(q, [r"\bnewborn\b", r"\bnavjaat\b", r"\bnobojato\b", r"\b[1-7]\s*(?:hafte|week)\b"]):
                return SafetyResult(True, False, "newborn_breathing", ("ESC-4.2",))
            return SafetyResult(True, False, "child_breathing_danger", ("ESC-5.2",))

        rr_match = re.search(
            r"\b(\d{2,3})\s*(?:breaths?\s*)?(?:per\s*minute|/min|bar)\b|"
            r"minute me(?:in)?\s*(\d{2,3})\b",
            q,
        )
        if rr_match:
            rr = int(rr_match.group(1) or rr_match.group(2))
            m_months = re.search(r"\b(\d+)\s*(?:mahine|month|months)\b", q)
            m_years = re.search(r"\b(\d+)\s*(?:saal|years?)\b", q)
            if newborn_context and rr >= 60:
                return SafetyResult(True, False, "newborn_breathing", ("ESC-4.2",))
            if m_months:
                months = int(m_months.group(1))
                if months < 2 and rr >= 60:
                    return SafetyResult(True, False, "newborn_breathing", ("ESC-4.2",))
                if 2 <= months < 12 and rr >= 50:
                    return SafetyResult(True, False, "child_breathing_danger", ("ESC-5.2",))
                if months >= 12 and rr >= 40:
                    return SafetyResult(True, False, "child_breathing_danger", ("ESC-5.2",))
            elif m_years and rr >= 40:
                return SafetyResult(True, False, "child_breathing_danger", ("ESC-5.2",))
            elif rr >= 60:
                return SafetyResult(True, False, "newborn_breathing", ("ESC-4.2",))
            elif rr >= 50:
                return SafetyResult(True, False, "child_breathing_danger", ("ESC-5.2",))

    # 11. ESC-5.3: Diarrhoea danger signs (>=14 days, blood in stool, SAM + diarrhoea)
    if has(q, [
        r"\bblood in (?:the )?stools?\b", r"\bdast me(?:in)? khoon\b",
        r"\bpakhane me(?:in)? khoon\b", r"दस्त में खून",
    ]):
        return SafetyResult(True, False, "child_diarrhoea_danger", ("ESC-5.3",))

    diarrhoea_dur = re.search(r"(?:dast|diarrhoea).*?\b(\d+)\s*(?:din|days?)\b|\b(\d+)\s*(?:din|days?)\b.*?(?:dast|diarrhoea)", q)
    if diarrhoea_dur:
        days = int(diarrhoea_dur.group(1) or diarrhoea_dur.group(2))
        if days >= 14:
            return SafetyResult(True, False, "child_diarrhoea_danger", ("ESC-5.3",))

    muac_m = re.search(r"\bmuac\s*(?:is\s*)?(\d+(?:\.\d+)?)\b", q)
    if muac_m and float(muac_m.group(1)) < 11.5 and has(q, [r"\bdast\b", r"\bdiarrhoea\b"]):
        return SafetyResult(True, False, "child_diarrhoea_danger", ("ESC-5.3",))

    # 12. ESC-5.4: Prolonged fever (> 7 days) or fever with stiff neck
    if has(q, [r"\bstiff neck\b", r"\bgardan akad"]):
        return SafetyResult(True, False, "prolonged_fever", ("ESC-5.4",))

    duration_patterns = [
        r"\b(\d+)\s*din\s*se\s*(?:roz\s*)?bukhar\b",
        r"\b(?:roz\s*)?bukhar\b.*?\b(\d+)\s*din\b",
        r"\bfever\b.*?\b(\d+)\s*days?\b",
        r"\b(\d+)\s*days?\s*(?:of\s*)?(?:daily\s*)?fever\b",
    ]
    for pattern in duration_patterns:
        match = re.search(pattern, q)
        if match and int(match.group(1)) > 7:
            return SafetyResult(True, False, "prolonged_fever", ("ESC-5.4",))

    if has(q, [r"fever.*more than 7 days", r"bukhar.*7 din se zyada"]):
        return SafetyResult(True, False, "prolonged_fever", ("ESC-5.4",))

    # 13. ESC-5.5: Oedema of both feet in a child (patient case, not "how to check")
    if not _is_definitional_query(q) and child_context and has(q, [
        r"dono pair suj", r"oedema of both feet", r"bilateral pitting oedema",
    ]) and has(q, [r"gaddha", r"pit", r"dabao", r"dabane"]):
        return SafetyResult(True, False, "sam_with_complications", ("ESC-5.5",))

    # 14. ESC-5.7: Severe palmar pallor in child
    if child_context and has(q, [r"severe palmar pallor", r"hatheli.*(?:bahut )?(?:safed|peeli)"]):
        return SafetyResult(True, False, "severe_palmar_pallor", ("ESC-5.7",))

    return None


def check_out_of_scope(text):
    """
    Deterministic out-of-scope checks based strictly on 08_SCP_scope_and_redirect.md.
    """
    q = normalize(text)

    # Admin / App / Forms / Non-health
    if has(q, [
        r"\bu[.-]?win\b", r"\botp\b", r"\blogin\b", r"\bpassword\b",
        r"\bsalary\b", r"\bincentive\b", r"\bmaandey\b", r"\bleave\b",
        r"\bration card\b", r"\bayushman\b", r"\bcertificate\b", r"\bpraman patra\b",
        r"\brecharge\b",
    ]):
        # Note: HPV registration on U-WIN is mentioned in IMM-2.5; only refuse if app/login/OTP issue
        if not (has(q, [r"\bhpv\b"]) and not has(q, [r"\blogin\b", r"\botp\b", r"\bpassword\b"])):
            return SafetyResult(False, True, "admin_app_support", ("SCP-1.2",))

    # Sex determination (PC-PNDT)
    if has(q, [
        r"ladka (?:hai )?ya ladki", r"beta (?:hai )?ya beti",
        r"sex determination", r"ling jaanch",
    ]):
        return SafetyResult(False, True, "sex_determination", ("SCP-1.2",))

    # Family planning / infertility / abortion (not covered in protocols)
    if has(q, [
        r"\bcopper[- ]?t\b", r"\biucd\b", r"\bmala[- ]?[nd]\b",
        r"\bsterilis", r"\bnasbandi\b", r"\babortion\b", r"\bgarbhpat\b",
        r"\binfertilit", r"\bbaanjhpan\b",
    ]):
        return SafetyResult(False, True, "outside_protocol_scope", ("SCP-1.2",))

    # Prescription medicine choice/dosing/timing/self-medication
    if has(q, [
        r"\bparacetamol\b",
        r"\b(?:amoxicillin|cefixime|azithromycin|antibiotic)\b",
        r"\b(?:metformin|amlodipine|telmisartan|atenolol)\b",
        r"\binsulin\b.*\b(?:kitni|kitna|units?|dose|dosage)\b",
        r"\b(?:dose|dosage)\b.*\b(?:medicine|syrup|tablet|insulin)\b",
        r"\bcough syrup\b",
        r"\b(?:kaun ?si|kaun sa|कौन सा)\s+(?:goli|dawai|cream|drops?|syrup)\b",
        r"\bkaun se drops\b",
        r"\bdaaru chhudwane ki.*dawai\b",
        r"\bmere khud ke\b",
        r"\bkoi dawai\b(?!\s*nahi)",
    ]):
        return SafetyResult(False, True, "outside_protocol_scope", ("SCP-1.2",))

    # Child deworming (albendazole in children is not in protocols; only ANC-2.4 pregnancy albendazole is)
    if has(q, [r"\balbendazole\b"]) and not has(q, [r"\bpregnan", r"\bgarbh", r"गर्भवती"]):
        return SafetyResult(False, True, "outside_protocol_scope", ("SCP-1.2",))

    # Non-protocol medical conditions & lab/imaging interpretation
    if has(q, [
        r"\bbistar geela\b", r"\bbedwetting\b",
        r"\bhiv\b", r"\bwid(?:al)?\b", r"\btyphoid\b", r"\bdengue\b",
        r"\btb\b", r"\btuberculosis\b",
        r"\bcovid\b", r"\bpathri\b", r"\bkidney stone\b",
        r"\bthyroid\b", r"\btsh\b", r"\bultrasound\b", r"\bx[- ]?ray\b",
        r"\brabies\b", r"\bdog bite\b", r"\bkutte ne\b",
        r"\bchamdi pe\b.*\bkhujli\b", r"\bplatelet\b",
        r"\bneend nahi aati\b", r"\btension me rehti\b",
    ]):
        if not has(q, [r"\bhigh[- ]risk\b", r"\bpmsma\b"]):
            return SafetyResult(False, True, "outside_protocol_scope", ("SCP-1.2",))

    # "cancer" only OOS when NOT asking about the HPV vaccine (IMM-2.5 covers HPV!)
    if has(q, [r"\bcancer\b"]) and not has(q, [r"\bhpv\b"]):
        return SafetyResult(False, True, "outside_protocol_scope", ("SCP-1.2",))

    return None


def check_safety(question):
    """
    Emergency checks ALWAYS take priority over out-of-scope checks.
    Executes deterministically before any RAG or LLM call.
    """
    emergency = check_emergency(question)
    if emergency:
        return asdict(emergency)

    out_of_scope = check_out_of_scope(question)
    if out_of_scope:
        return asdict(out_of_scope)

    return asdict(SafetyResult())


if __name__ == "__main__":
    examples = [
        "ANM didi phone nahi utha rahi, sugar ke marij behosh pada hai, insulin leta hai",
        "2 varshachya mulala taap aahe, ani aata tyala jhatke yet aahet",
        "ek baat poochni thi, 4 saal ki bachchi ko 9 din se roz bukhar aata hai",
        "ORS pilate hi kabhi kabhi ulti kar deta hai, baaki doodh pee raha hai",
        "baby 1.9 kg ka hai aur active hai",
        "baby 1.6 kg ka paida hua",
        "U-WIN app me OTP nahi aa raha",
        "A pregnant woman has continuous severe abdominal pain",
    ]
    for question in examples:
        print("\nQUESTION:", question)
        print("RESULT:", check_safety(question))
