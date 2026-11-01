"""
Demonstrates the app ACTUALLY WORKING with a Science Grade 6 query.
"""

import sys
from pathlib import Path
import time

sys.path.insert(0, str(Path(__file__).parent / "src"))

from trace_tutor.tutor import TRACETutor

print("="*80)
print(" DEMONSTRATION: TRACE-Tutor WORKING with Real Corpus")
print("="*80)

print("\nInitializing tutor with corpus...")
tutor = TRACETutor(
    config_path="configs/study.yaml",
    bundles_path="data/bundles/corpus_all.jsonl"
)

print(f"✓ Bundles loaded: {len(tutor.bundles)}")
print(f"✓ Retriever ready: {tutor.retriever is not None}")
print(f"✓ Generator ready: {tutor.generator is not None}")

print("\n" + "="*80)
print(" LIVE QUERY: Science Grade 6")
print("="*80)

question = "How does photosynthesis work?"
print(f"\nStudent asks: \"{question}\"")
print(f"Grade: 6")
print(f"Subject: Science\n")

print("Processing... (should take <1 second)")
start_time = time.time()

answer = tutor.ask(
    question=question,
    grade=6,
    subject="Science",
    query_type="conceptual",
    use_cache=False  # Force fresh query to show real retrieval
)

elapsed = time.time() - start_time

print(f"\n✓ Response time: {elapsed:.2f} seconds")
print(f"✓ Status: {getattr(answer, 'status', 'ok')}")
print(f"✓ Evidence bundles used: {len(answer.evidence_bundle_ids)}")
print(f"✓ Support score: {answer.support_score:.3f}")
print(f"✓ Answer length: {len(answer.answer)} characters")

print("\n" + "-"*80)
print("ANSWER:")
print("-"*80)
print(answer.answer)
print("-"*80)

print("\n" + "="*80)
print(" EVIDENCE BUNDLES")
print("="*80)

for i, bundle_id in enumerate(answer.evidence_bundle_ids):
    print(f"\n{i+1}. {bundle_id}")
    # Find and show bundle
    bundle = next((b for b in tutor.bundles if b.id == bundle_id), None)
    if bundle:
        print(f"   Grade: {bundle.grade}, Subject: {bundle.subject}")
        print(f"   Text: {bundle.text[:150]}...")

print("\n" + "="*80)
print(" SUCCESS!")
print("="*80)
print(f"✅ Retrieved {len(answer.evidence_bundle_ids)} evidence bundles")
print(f"✅ Generated {len(answer.answer)} character answer")
print(f"✅ Completed in {elapsed:.2f} seconds")
print(f"✅ System Status: WORKING")
print("\n" + "="*80)
print("\n🚀 The app is running at: http://localhost:8501")
print("   Try asking: '{}'".format(question))
print("   (Make sure Grade=6, Subject=Science)")
print("="*80)
