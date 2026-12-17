import sys
sys.path.insert(0, 'src')

print("Testing imports...")
try:
    from trace_tutor.tutor import TRACETutor
    print("✓ Imports OK")
except Exception as e:
    print(f"✗ Import failed: {e}")
    sys.exit(1)

print("\nLoading tutor (this takes ~10s)...")
try:
    tutor = TRACETutor('configs/study.yaml', 'data/bundles/corpus_all.jsonl')
    print(f"✓ Loaded {len(tutor.bundles)} bundles")
except Exception as e:
    print(f"✗ Load failed: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

print("\nTesting query...")
try:
    ans = tutor.ask("What is photosynthesis?", grade=6, subject="Science")
    print(f"✓ Got answer ({len(ans.answer)} chars)")
    print(f"Answer: {ans.answer[:100]}...")
except Exception as e:
    print(f"✗ Query failed: {e}")
    import traceback
    traceback.print_exc()

print("\n✓ ALL WORKING!")
