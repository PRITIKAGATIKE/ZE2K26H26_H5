from FULL_CODE.retriever import OurRetriever

r = OurRetriever()

original = "2 varshachya mulala taap aahe, ani aata tyala jhatke yet aahet"

queries = [
    original + " fits fever convulsions",
    original + " child fever fits convulsions",
    original + " fits convulsions during this illness"
]

for q in queries:
    results = r.retrieve(
        original,
        top_k=5,
        keyword_question=q
    )
    ids = [x["section_id"] for x in results]

    print("\nExpanded keyword query:", q)
    print("Retrieved:", ids)
    print("ESC-5.1 rank:", ids.index("ESC-5.1") + 1 if "ESC-5.1" in ids else "Not in top 5")
