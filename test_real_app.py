"""
Real application testing - tests the ACTUAL deployed app with corpus loaded.
"""

import sys
from pathlib import Path
import time

sys.path.insert(0, str(Path(__file__).parent / "src"))

from trace_tutor.tutor import TRACETutor

print("="*80)
print("REAL APPLICATION TEST - WITH ACTUAL CORPUS")
print("="*80)

# Initialize with REAL corpus
print("\n[1] Initializing tutor with corpus...")
start = time.time()
tutor = TRACETutor(
    config_path="configs/study.yaml",
    bundles_path="data/bundles/corpus_all.jsonl",
    graph_path="data/graph/prerequisites.jsonl"
)
init_time = time.time() - start

print(f"✓ Initialized in {init_time:.2f}s")
print(f"✓ Bundles loaded: {len(tutor.bundles)}")
print(f"✓ Retriever initialized: {tutor.retriever is not None}")
print(f"✓ Generator ready: {tutor.generator is not None}")

# Test 1: Real query with corpus
print("\n[2] Testing REAL query with corpus...")
question = "What is chlorophyll?"
print(f"Question: {question}")

start = time.time()
answer = tutor.ask(
    question=question,
    grade=4,
    subject="Science",
    query_type="conceptual",
    use_cache=True
)
query_time = time.time() - start

print(f"\n✓ Query completed in {query_time:.2f}s")
print(f"Status: {getattr(answer, 'status', 'ok')}")
print(f"Answer length: {len(answer.answer)} chars")
print(f"Answer preview: {answer.answer[:300]}...")
print(f"Evidence bundles: {len(answer.evidence_bundle_ids)}")
print(f"Support score: {answer.support_score:.3f}")
print(f"Cached: {getattr(answer, 'cached', False)}")

# Test 2: Same query (should be cached)
print(f"\n[3] Testing cache hit...")
start = time.time()
answer2 = tutor.ask(
    question=question,
    grade=4,
    subject="Science",
    query_type="conceptual",
    use_cache=True
)
cache_time = time.time() - start

print(f"✓ Cache query: {cache_time:.2f}s")
print(f"Cached: {getattr(answer2, 'cached', False)}")

# Test 3: Different query
print(f"\n[4] Testing different question...")
question2 = "How does photosynthesis work?"
start = time.time()
answer3 = tutor.ask(
    question=question2,
    grade=4,
    subject="Science",
    query_type="conceptual"
)
query2_time = time.time() - start

print(f"✓ Query completed in {query2_time:.2f}s")
print(f"Answer preview: {answer3.answer[:200]}...")
print(f"Evidence bundles: {len(answer3.evidence_bundle_ids)}")

# Test 4: Math query
print(f"\n[5] Testing mathematics query...")
question3 = "What is addition?"
start = time.time()
answer4 = tutor.ask(
    question=question3,
    grade=3,
    subject="Mathematics",
    query_type="conceptual"
)
math_time = time.time() - start

print(f"✓ Query completed in {math_time:.2f}s")
print(f"Answer preview: {answer4.answer[:200]}...")
print(f"Evidence bundles: {len(answer4.evidence_bundle_ids)}")

# Test 5: Cache stats
print(f"\n[6] Cache statistics...")
stats = tutor.semantic_cache.get_stats()
print(f"Total cached: {stats['size']}")
print(f"Hits: {stats['hits']}")
print(f"Misses: {stats['misses']}")
if stats['hits'] + stats['misses'] > 0:
    hit_rate = stats['hits'] / (stats['hits'] + stats['misses'])
    print(f"Hit rate: {hit_rate:.1%}")

# Final summary
print("\n" + "="*80)
print("FINAL RESULTS")
print("="*80)
print(f"Initialization: {init_time:.2f}s")
print(f"First query: {query_time:.2f}s")
print(f"Cached query: {cache_time:.2f}s")
print(f"Second query: {query2_time:.2f}s")
print(f"Math query: {math_time:.2f}s")
print(f"Corpus size: {len(tutor.bundles)} bundles")
print(f"Cache entries: {stats['size']}")

if len(tutor.bundles) > 0:
    print("\n✅ SUCCESS: Corpus loaded and working!")
else:
    print("\n❌ ERROR: No corpus loaded!")

if query_time < 70:
    print(f"✅ SUCCESS: Query time acceptable ({query_time:.2f}s)")
else:
    print(f"❌ ERROR: Query too slow ({query_time:.2f}s)")

print("="*80)
