"""
Debug the complete pipeline for Mathematics queries.
"""

import sys
from pathlib import Path
import time

sys.path.insert(0, str(Path(__file__).parent / "src"))

from trace_tutor.tutor import TRACETutor
from trace_tutor.schema import Query

print("Initializing...")
tutor = TRACETutor(
    config_path="configs/study.yaml",
    bundles_path="data/bundles/corpus_all.jsonl"
)

print(f"Bundles: {len(tutor.bundles)}")

# Create query
query = Query(
    id="test_math",
    text="What is addition?",
    grade=4,
    subject="Mathematics",
    query_type="conceptual"
)

print(f"\nQuery: {query.text}")
print(f"Grade: {query.grade}, Subject: {query.subject}")

# Step 1: Filter
print("\n[STEP 1] Filtering...")
allowed_ids = tutor.retriever.filter_by_curriculum(query, True, None)
print(f"Allowed IDs: {len(allowed_ids)}")

if len(allowed_ids) == 0:
    print("❌ FILTER FAILED - No bundles allowed!")
    # Check what bundles exist
    math_bundles = [b for b in tutor.bundles if b.subject == "Mathematics"]
    print(f"Total Math bundles: {len(math_bundles)}")
    g4_bundles = [b for b in math_bundles if b.grade == 4]
    print(f"Grade 4 Math bundles: {len(g4_bundles)}")
    
    # Check first Math bundle
    if len(math_bundles) > 0:
        b = math_bundles[0]
        print(f"\nFirst Math bundle:")
        print(f"  ID: {b.id}")
        print(f"  Grade: {b.grade}, Subject: '{b.subject}'")
        print(f"  Text: {b.text[:100]}...")
else:
    # Step 2: Retrieve
    print("\n[STEP 2] Hybrid retrieval...")
    candidates = tutor.retriever.search_hybrid(
        query.text,
        allowed_ids=allowed_ids,
        top_k_each=20,
        rrf_k=60
    )
    print(f"Candidates: {len(candidates)}")
    
    if len(candidates) > 0:
        print("\nTop 3 candidates:")
        print(f"Candidate format: {type(candidates[0])}")
        print(f"First candidate: {candidates[0]}")
        
        for i, (bundle_id, score) in enumerate(candidates[:3]):
            print(f"\n  {i+1}. ID: {bundle_id}, Score: {score:.3f}")
            # Check if ID exists
            matching = [b for b in tutor.bundles if b.id == bundle_id]
            if matching:
                bundle = matching[0]
                print(f"     Text: {bundle.text[:80]}...")
            else:
                print(f"     ❌ ID NOT FOUND IN BUNDLES!")
        
        # Step 3: Rerank
        if tutor.reranker:
            print("\n[STEP 3] Reranking...")
            reranked = tutor.reranker.rerank(query.text, candidates, top_k=12)
            print(f"After rerank: {len(reranked)}")
        else:
            print("\n[STEP 3] Reranker disabled")
            reranked = candidates
        
        # Step 4: Select
        print("\n[STEP 4] PS-Evidence selection...")
        selection_result = tutor.selector.select(query, reranked)
        print(f"Selection status: {selection_result.status}")
        print(f"Selected bundles: {len(selection_result.selected_bundles)}")
        
        if len(selection_result.selected_bundles) > 0:
            print("✅ SELECTION SUCCESS!")
            for i, b in enumerate(selection_result.selected_bundles):
                print(f"  {i+1}. {b.id}")
                print(f"     {b.text[:60]}...")
        else:
            print("❌ SELECTION FAILED - No bundles selected!")
            print(f"Reason: {selection_result.status}")
    else:
        print("❌ RETRIEVAL FAILED - No candidates found!")

print("\n" + "="*60)
