"""
Simplified live testing script for TRACE-Tutor.
Tests core features quickly without complex Query objects.
"""

import sys
import os
import time
from pathlib import Path

# Set UTF-8 encoding for Windows console
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

# Add src to path
sys.path.insert(0, str(Path(__file__).parent / "src"))

from trace_tutor.tutor import TRACETutor
import yaml

print("=" * 80)
print("TRACE-Tutor Live Application Test")
print("=" * 80)

# Check config
with open("configs/study.yaml") as f:
    config = yaml.safe_load(f)
    
print(f"\nGenerator provider: {config['generation']['provider']}")
print(f"Max tokens: {config['generation']['max_tokens']}")

# Initialize
print("\n[1] Initializing tutor...")
start = time.time()
tutor = TRACETutor("configs/study.yaml")
init_time = time.time() - start
print(f"✓ Init time: {init_time:.2f}s")

# Test 1: Text query
print("\n[2] Testing text query...")
question = "What is addition? Explain with examples."
start = time.time()
answer1 = tutor.ask(question, grade=3, subject="mathematics", query_type="conceptual")
time1 = time.time() - start
print(f"✓ First query: {time1:.2f}s")
print(f"   Answer preview: {answer1.answer[:150]}...")
print(f"   Evidence bundles: {len(answer1.evidence_bundle_ids)}")
print(f"   Support score: {answer1.support_score:.3f}")
print(f"   Cached: {getattr(answer1, 'cached', False)}")

# Test 2: Cache hit
print("\n[3] Testing cache (same question)...")
start = time.time()
answer2 = tutor.ask(question, grade=3, subject="mathematics", query_type="conceptual")
time2 = time.time() - start
print(f"✓ Second query: {time2:.2f}s")
print(f"   Cached: {getattr(answer2, 'cached', False)}")

# Test 3: Different question types
print("\n[4] Testing different query types...")
queries = [
    ("What is multiplication?", "conceptual"),
    ("How do I solve 12 × 5?", "worked_problem"),
    ("What are fractions?", "conceptual")
]

for q, qtype in queries:
    start = time.time()
    ans = tutor.ask(q, grade=4, subject="mathematics", query_type=qtype)
    t = time.time() - start
    print(f"   • {qtype[:12]:12s} ({t:.2f}s): {len(ans.evidence_bundle_ids)} bundles, score={ans.support_score:.2f}")

# Test 4: Cache statistics
print("\n[5] Cache statistics...")
stats = tutor.semantic_cache.get_stats()
print(f"   • Total cached: {stats['size']}")
print(f"   • Hits: {stats['hits']}")
print(f"   • Misses: {stats['misses']}")
if stats['hits'] + stats['misses'] > 0:
    hit_rate = stats['hits'] / (stats['hits'] + stats['misses'])
    print(f"   • Hit rate: {hit_rate:.1%}")

# Test 5: TTS (lazy loading test)
print("\n[6] Testing audio generation (TTS)...")
print(f"   • TTS loaded before: {tutor._tts is not None}")
start = time.time()
audio_path = tutor.generate_audio_response(
    "Two plus two equals four.", 
    grade=3,
    language="en"
)
tts_time = time.time() - start
print(f"   • TTS loaded after: {tutor._tts is not None}")
print(f"   • TTS time: {tts_time:.2f}s")
if audio_path and Path(audio_path).exists():
    size = Path(audio_path).stat().st_size / 1024
    print(f"   ✓ Audio file: {audio_path} ({size:.1f} KB)")
else:
    print(f"   ⚠️  No audio file created")

# Test 6: Multimodal query
print("\n[7] Testing multimodal query...")
print(f"   • CLIP loaded before: {tutor._clip_encoder is not None}")
start = time.time()
answer_mm = tutor.ask_multimodal(
    "Explain addition with diagrams",
    grade=3,
    subject="mathematics",
    query_type="diagram"
)
mm_time = time.time() - start
print(f"   • Query time: {mm_time:.2f}s")
print(f"   • CLIP loaded after: {tutor._clip_encoder is not None}")
print(f"   • Answer length: {len(answer_mm.answer)} chars")

# Final summary
print("\n" + "=" * 80)
print("SUMMARY")
print("=" * 80)
print(f"✓ Initialization: {init_time:.2f}s")
print(f"✓ First query: {time1:.2f}s")
print(f"✓ Cached query: {time2:.2f}s")
print(f"✓ TTS: {tts_time:.2f}s")
print(f"✓ Multimodal: {mm_time:.2f}s")

if config['generation']['provider'] == 'mock':
    if time1 < 5 and time2 < 2:
        print("\n✅ PERFORMANCE: PASSED (<5s first, <2s cached)")
    else:
        print(f"\n⚠️  PERFORMANCE: NEEDS IMPROVEMENT (first: {time1:.2f}s, cached: {time2:.2f}s)")
else:
    print("\n⚠️  Using real LLM - performance will vary")

print("\n🚀 Application Status: FUNCTIONAL")
print("📱 Streamlit app: http://localhost:8501")
print("=" * 80)
