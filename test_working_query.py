"""
Test with queries that should work based on available corpus.
"""

import sys
from pathlib import Path
import time

sys.path.insert(0, str(Path(__file__).parent / "src"))

from trace_tutor.tutor import TRACETutor

print("="*80)
print("TESTING WITH CORRECT SUBJECT/GRADE COMBINATIONS")
print("="*80)

print("\nInitializing...")
tutor = TRACETutor(
    config_path="configs/study.yaml",
    bundles_path="data/bundles/corpus_all.jsonl",
    graph_path="data/graph/prerequisites.jsonl"
)

print(f"Bundles: {len(tutor.bundles)}")

# Test 1: Mathematics Grade 4 (should work!)
print("\n" + "="*80)
print("[Test 1] Mathematics Grade 4")
print("="*80)

start = time.time()
answer1 = tutor.ask(
    question="What is addition?",
    grade=4,
    subject="Mathematics",
    query_type="conceptual",
    use_cache=False  # Force fresh query
)
t1 = time.time() - start

print(f"\nTime: {t1:.2f}s")
print(f"Status: {getattr(answer1, 'status', 'ok')}")
print(f"Answer ({len(answer1.answer)} chars): {answer1.answer[:300]}...")
print(f"Evidence bundles: {len(answer1.evidence_bundle_ids)}")
print(f"Support score: {answer1.support_score:.3f}")

if len(answer1.evidence_bundle_ids) > 0:
    print("✅ SUCCESS - Retrieved evidence!")
else:
    print("❌ FAILED - No evidence retrieved")

# Test 2: Mathematics Grade 3 (should work!)
print("\n" + "="*80)
print("[Test 2] Mathematics Grade 3")
print("="*80)

start = time.time()
answer2 = tutor.ask(
    question="How do I add numbers?",
    grade=3,
    subject="Mathematics",
    query_type="worked_problem",
    use_cache=False
)
t2 = time.time() - start

print(f"\nTime: {t2:.2f}s")
print(f"Answer ({len(answer2.answer)} chars): {answer2.answer[:300]}...")
print(f"Evidence bundles: {len(answer2.evidence_bundle_ids)}")

if len(answer2.evidence_bundle_ids) > 0:
    print("✅ SUCCESS - Retrieved evidence!")
else:
    print("❌ FAILED - No evidence retrieved")

# Test 3: Science Grade 6 (should work!)
print("\n" + "="*80)
print("[Test 3] Science Grade 6")
print("="*80)

start = time.time()
answer3 = tutor.ask(
    question="What is photosynthesis?",
    grade=6,
    subject="Science",
    query_type="conceptual",
    use_cache=False
)
t3 = time.time() - start

print(f"\nTime: {t3:.2f}s")
print(f"Answer ({len(answer3.answer)} chars): {answer3.answer[:300]}...")
print(f"Evidence bundles: {len(answer3.evidence_bundle_ids)}")

if len(answer3.evidence_bundle_ids) > 0:
    print("✅ SUCCESS - Retrieved evidence!")
else:
    print("❌ FAILED - No evidence retrieved")

# Summary
print("\n" + "="*80)
print("SUMMARY")
print("="*80)
print(f"Test 1 (Math G4): {t1:.2f}s, {len(answer1.evidence_bundle_ids)} bundles")
print(f"Test 2 (Math G3): {t2:.2f}s, {len(answer2.evidence_bundle_ids)} bundles")
print(f"Test 3 (Sci G6):  {t3:.2f}s, {len(answer3.evidence_bundle_ids)} bundles")

total_bundles = len(answer1.evidence_bundle_ids) + len(answer2.evidence_bundle_ids) + len(answer3.evidence_bundle_ids)
if total_bundles > 0:
    print("\n✅ SYSTEM WORKING - Evidence retrieved successfully!")
else:
    print("\n❌ SYSTEM BROKEN - No evidence retrieved at all!")

print("="*80)
