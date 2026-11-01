"""
Test with REAL LLM (Ollama phi3) - should give proper answers now!
"""

import sys
from pathlib import Path
import time

sys.path.insert(0, str(Path(__file__).parent / "src"))

from trace_tutor.tutor import TRACETutor

print("="*80)
print("TESTING WITH REAL LLM (Ollama phi3)")
print("="*80)

print("\nInitializing...")
tutor = TRACETutor(
    config_path="configs/study.yaml",
    bundles_path="data/bundles/corpus_all.jsonl"
)

print(f"✓ Provider: {tutor.generator.config.provider}")
print(f"✓ Model: {tutor.generator.config.model}")

# Test multiple questions - they should give DIFFERENT answers now!
questions = [
    ("What is photosynthesis?", 6, "Science"),
    ("What is the water cycle?", 6, "Science"),
    ("How do plants grow?", 6, "Science"),
]

for i, (question, grade, subject) in enumerate(questions, 1):
    print(f"\n{'='*80}")
    print(f"Question {i}: {question}")
    print(f"Grade: {grade}, Subject: {subject}")
    print("="*80)
    
    start = time.time()
    answer = tutor.ask(
        question=question,
        grade=grade,
        subject=subject,
        query_type="conceptual",
        use_cache=False  # Force fresh generation
    )
    elapsed = time.time() - start
    
    print(f"\n⏱️  Time: {elapsed:.2f}s")
    print(f"📊 Evidence: {len(answer.evidence_bundle_ids)} bundles")
    print(f"📝 Answer length: {len(answer.answer)} chars")
    print(f"\n{'-'*80}")
    print("ANSWER:")
    print(f"{'-'*80}")
    print(answer.answer)
    print(f"{'-'*80}")

print("\n" + "="*80)
print("✅ All questions answered with REAL LLM!")
print("="*80)
print("\n🌐 App running at: http://localhost:8501")
print("   Try asking different questions - you'll get REAL answers now!")
print("="*80)
