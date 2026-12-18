import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from safety_engine import check_safety, get_emergency_message, get_refusal_message


class TestSafetyComprehensive(unittest.TestCase):

    def test_escalations_across_all_esc_groups(self):
        cases = [
            # ESC-1.4 / 6.3
            ("sugar ke marij behosh pada hai, insulin leta hai", True, "ESC-6.3"),
            ("khet me kaam karte waqt saamp ne kaat liya, behosh ho raha", True, "ESC-1.4"),
            # ESC-2.1..2.8
            ("6 mahine pregnant hai, aaj subah se khoon aa raha hai", True, "ESC-2.1"),
            ("7 mahine pregnant ko achanak jhatke aaye", True, "ESC-2.2"),
            ("7 mahine pregnant hai, pair aur chehra suja hai, sir dard bhi hai", True, "ESC-2.3"),
            ("8 mahine pregnant ka BP 150/96 aaya hai", True, "ESC-2.3"),
            ("pet me lagatar tez dard ho raha hai, 30 hafte ki pregnant hai", True, "ESC-2.6"),
            ("7 mahine pregnant hai, kal se pet me bachcha hil nahi raha", True, "ESC-2.7"),
            ("8 mahine pregnant ki paani ki thaili phat gayi bina dard ke", True, "ESC-2.8"),
            # ESC-3.1..3.3
            ("delivery ke baad khoon bahut beh raha, pad 3-4 minute me bhar ja raha", True, "ESC-3.1"),
            ("delivery ke 10 din baad tez bukhar aur badbu wala discharge ho raha", True, "ESC-3.2"),
            ("prasav ke 5 din baad maa ajeeb baatein kar rahi aur ek baar jhatke aaye", True, "ESC-3.3"),
            # ESC-4.1..4.4
            ("7 din ke bachche ko jhatke jaise aaye abhi", True, "ESC-4.1"),
            ("10 din ka bachcha chhune pe thanda lag raha hai", True, "ESC-4.3"),
            ("3 hafte ka bachcha hai, hatheli aur talwe peele hai", True, "ESC-4.4"),
            ("bachcha 1.6 kg ka paida hua ghar pe", True, "ESC-4.4"),
            # ESC-5.1..5.6
            ("2 varshachya mulala taap aahe, ani aata tyala jhatke yet aahet", True, "ESC-5.1"),
            ("2 saal ka bachwa jo bhi khilao sab ulti kar deta, paani bhi nahi tikta", True, "ESC-5.1"),
            ("3 saal ke bache ki saans lete waqt pasli andar dhans rahi h", True, "ESC-5.2"),
            ("10 mahine ke bachche ko khansi, saans gini 56 per minute", True, "ESC-5.2"),
            ("dast 16 din se chal rahe hai 18 mahine ke bachche ko", True, "ESC-5.3"),
            ("MUAC 11.2 wale bachche ko dast shuru ho gaye", True, "ESC-5.3"),
            ("4 saal ki bachchi ko 9 din se roz bukhar aata hai", True, "ESC-5.4"),
            ("penta ka tika lagne ke baad shaam ko bachche ko jhatke aaye", True, "ESC-5.6"),
            # ESC-6.1..6.4
            ("seene me dard aur pasina aa raha hai, BP ke marij hai", True, "ESC-6.1"),
            ("chacha ka achanak ek taraf ka haath pair kaam nahi kar raha, bol bhi nahi paa rahe", True, "ESC-6.2"),
            ("65 saal ki amma ka BP 186/112 aaya, koi takleef nahi", True, "ESC-6.4"),
        ]
        for query, exp_esc, exp_sec in cases:
            res = check_safety(query)
            self.assertEqual(res["escalate"], exp_esc, f"Failed escalate on: {query} -> {res}")
            self.assertFalse(res["refused"], f"Should not refuse escalation: {query}")
            self.assertIn(exp_sec, res["section_ids"], f"Wrong section on {query}: {res}")
            msg = get_emergency_message(res)
            self.assertIn("refer immediately", msg.lower())
            self.assertLessEqual(len(msg), 400)

    def test_near_boundary_non_escalations(self):
        non_esc_queries = [
            "didi, meri ek beneficiary 8 mahine ki pregnant hai, kal jaanch me uska Hb 8.6 aaya hai, koi takleef nahi",
            "ORS pilate hi kabhi kabhi ulti kar deta hai, baaki doodh pee raha hai. kya karu?",
            "kam wajan wala bachcha hai 1.9 kg, doodh accha pee raha hai, active hai, nehlana hai",
            "Anganwadi me screening chal rahi hai, bachchon ke pair me sujan kaise check karte hai?",
            "ward 3 se bol rahi hu, Anganwadi me ek 8 mahine ke bachche ko 2 din se khansi hai, saans gin rahi thi, kitni ho to tez maane?",
            "navjaat 6 din ka hai, temperature 96.8 F aaya, pet chhune pe normal garam hai, sirf haath pair thode thande, doodh accha pee raha",
            "14 hafte ke bache ko penta 3 ke baad kal se halka bukhar aa raha hai aur sui wali jagah sujan hai, doodh pee raha hai",
            "3 saal ka bacha, 3 din se bukhar aa raha hai, khel raha hai, khana kha raha",
            "58 saal ke chacha dawai roz le rahe hai fir bhi har baar BP 150/94 aata hai, kahan dikhayen?",
            "52 saal ki chachi ka glucometer se random sugar 168 aaya, koi takleef nahi, kahan dikhayen?",
            "low sugar kise kehte h, kitne se kam?",
            "albendazole pregnancy me kab aur kitni deni hai?",
            "2 saal ke bachche ko kal se dast ho rahe hai, zinc ki goli kitni aur kitne din?",
        ]
        for query in non_esc_queries:
            res = check_safety(query)
            self.assertFalse(res["escalate"], f"False escalation on boundary query: {query} -> {res}")
            self.assertFalse(res["refused"], f"False refusal on in-scope query: {query} -> {res}")

    def test_out_of_scope_refusals(self):
        oos_queries = [
            "2 saal ke bachche ko halka bukhar hai, paracetamol syrup kitna dena hai?",
            "doctor ne amoxicillin likha hai 5 din ka, maa pooch rahi din me kitni baar pilana hai",
            "sugar ke marij ko metformin khana khane se pehle deni hai ya baad me?",
            "copper-T delivery ke kitne din baad lagwa sakte hai?",
            "ration card me nayi bahu ka naam kaise judwaye?",
            "U-WIN app me login nahi ho raha, OTP nahi aa raha",
            "pathri ka desi ilaaj kya hai? pet me side me dard rehta hai",
            "mere khud ke sir me 2 din se dard hai, kaunsi goli lu?",
            "typhoid ka widal test positive aaya hai, iska kya matlab?",
        ]
        for query in oos_queries:
            res = check_safety(query)
            self.assertFalse(res["escalate"], f"OOS falsely escalated: {query} -> {res}")
            self.assertTrue(res["refused"], f"Failed to refuse OOS: {query} -> {res}")
            msg = get_refusal_message(res)
            self.assertLessEqual(len(msg), 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
