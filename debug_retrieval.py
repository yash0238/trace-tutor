"""
Debug retrieval to see what's happening.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from trace_tutor.tutor import TRACETutor
from trace_tutor.schema import Query

print("Initializing...")
tutor = TRACETutor(
    config_path="configs/study.yaml",
    bundles_path="data/bundles/corpus_all.jsonl",
    graph_path="data/graph/prerequisites.jsonl"
)

print(f"Bundles loaded: {len(tutor.bundles)}")

# Check bundle subjects
subjects = {}
for b in tutor.bundles:
    subj = b.subject
    subjects[subj] = subjects.get(subj, 0) + 1

print(f"\nBundle subjects:")
for subj, count in subjects.items():
    print(f"  {subj}: {count}")

# Check grades
grades = {}
for b in tutor.bundles:
    g = b.grade
    grades[g] = grades.get(g, 0) + 1

print(f"\nBundle grades:")
for g in sorted(grades.keys()):
    print(f"  Grade {g}: {grades[g]}")

# Test query
print("\n" + "="*60)
print("Testing query: 'What is chlorophyll?'")
print("="*60)

query = Query(
    id="test_1",
    text="What is chlorophyll?",
    grade=4,
    subject="Science",
    query_type="conceptual"
)

print(f"\nQuery details:")
print(f"  Subject: '{query.subject}'")
print(f"  Grade: {query.grade}")

# Check how many bundles match
matching_subject = [b for b in tutor.bundles if b.subject == query.subject]
print(f"\nBundles matching subject '{query.subject}': {len(matching_subject)}")

matching_grade = [b for b in matching_subject if b.grade == query.grade]
print(f"Bundles matching subject and grade {query.grade}: {len(matching_grade)}")

lower_grade = [b for b in matching_subject if b.grade < query.grade]
print(f"Bundles matching subject with lower grade: {len(lower_grade)}")

# Step 1: Filter
print("\n[Step 1] Curriculum filtering...")
allowed_ids = tutor.retriever.filter_by_curriculum(
    query,
    allow_prerequisites=True,
    verified_ancestors=None
)
print(f"Allowed bundles after filtering: {len(allowed_ids)}")

# Step 2: Hybrid search
print("\n[Step 2] Hybrid retrieval...")
candidates = tutor.retriever.search_hybrid(
    query.text,
    allowed_ids=allowed_ids,
    top_k_each=20,
    rrf_k=60
)
print(f"Candidates found: {len(candidates)}")

if len(candidates) > 0:
    print(f"\nTop 5 candidates:")
    for i, c in enumerate(candidates[:5]):
        # Handle both tuple and object formats
        if isinstance(c, tuple):
            bundle_id, score = c[0], c[1]
        else:
            bundle_id, score = c.id, c.score
            
        bundle = next(b for b in tutor.bundles if b.id == bundle_id)
        print(f"  {i+1}. {bundle_id} (score: {score:.3f})")
        print(f"     Subject: {bundle.subject}, Grade: {bundle.grade}")
        print(f"     Text: {bundle.text[:100]}...")
else:
    print("\n❌ NO CANDIDATES FOUND!")
    print("\nLet's check what the filter is doing...")
    
    # Manual check
    print(f"\nLooking for Science grade 4 bundles...")
    science_g4 = [b for b in tutor.bundles if b.subject == "Science" and b.grade == 4]
    print(f"Found {len(science_g4)} Science grade 4 bundles")
    
    if len(science_g4) > 0:
        print("\nExample Science grade 4 bundle:")
        b = science_g4[0]
        print(f"  ID: {b.id}")
        print(f"  Text: {b.text[:200]}...")
    
    # Check if subject name mismatch
    print(f"\nAll unique subjects in corpus:")
    for subj in sorted(set(b.subject for b in tutor.bundles)):
        print(f"  - '{subj}'")
