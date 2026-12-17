# 📹 TRACE-Tutor - Recording Guide

## ✅ STATUS
- PowerShell window opened with app starting
- Browser should be open at http://localhost:8501
- Wait for the rainbow header to appear

---

## 🎬 IF APP IS RUNNING (you see the rainbow header)

### **READY TO RECORD! Follow this:**

### **Scene 1: Introduction (30 seconds)**
**Say:**
> "This is TRACE-Tutor - a multimodal RAG tutoring system for primary students. It's curriculum-grounded, which means every answer comes from actual NCERT textbooks, not generic Wikipedia content."

**Show:**
- Rainbow gradient header
- Colorful UI
- Sidebar with AUTO Mode badge

---

### **Scene 2: Simple Query (1 minute)**
**Type:** `What is photosynthesis?`

**Say while typing:**
> "Let's ask a Grade 6 Science question. Notice I'm not selecting any grade or subject - the system will auto-detect."

**Click:** 🚀 GET SMART ANSWERS!

**Say while waiting (30 seconds):**
> "The system is now retrieving evidence from 626 textbook bundles, using hybrid BM25 keyword search and semantic search, fusing the results, and generating a grade-appropriate answer with Ollama's phi3 model running locally."

**When answer appears:**
> "Here we go - auto-detected Grade 6 Science, 3 evidence sources, 87% faithfulness support score. The answer is child-friendly and grounded in actual textbook content."

**Click:** Show sources for Q1

**Say:**
> "Every answer cites its sources - these bundle IDs trace back to specific NCERT chapters."

---

### **Scene 3: Cache Demo (45 seconds)**
**Type:** `Can you explain photosynthesis?`

**Say:**
> "Now watch the semantic cache in action. Same question, different wording."

**Click:** Submit

**When instant answer appears (<1 second):**
> "0.08 seconds! The semantic cache detected this was essentially the same question and returned the cached answer. From 30 seconds to 80 milliseconds - that's a 400x speedup. This is how the system scales for classroom use."

**Point to sidebar:**
> "Cache hits just went up by 1."

---

### **Scene 4: Multiple Questions (1 minute)**
**Paste all three:**
```
What is photosynthesis?
How does the water cycle work?
What is chlorophyll and why is it green?
```

**Say:**
> "Students can ask multiple questions at once. The system splits them and answers each separately."

**When answers appear:**
> "Three different answers, each with its own evidence sources and support score. The first was cached, the other two were freshly generated."

---

### **Scene 5: Image Upload (1 minute)**
**Upload:** Any plant leaf image

**Type:** `What are the parts of a plant leaf?`

**Say:**
> "The system also handles images. When an image is uploaded, CLIP encodes it and the multimodal retriever fuses text and visual evidence."

**When answer appears:**
> "The answer explains leaf parts grounded in both textual descriptions and visual evidence from NCERT diagrams."

---

### **Scene 6: Closing (30 seconds)**
**Say:**
> "To summarize: TRACE-Tutor is curriculum-grounded, semantic-cached, multimodal, and transparent. Every answer is fact-checked, every source is traceable, and the system says 'I don't know' instead of hallucinating. It's built for primary education where honesty matters more than confidence."

---

## ⚠️ IF APP ISN'T SHOWING IN BROWSER

### **Check the PowerShell window that opened**

**Look for these messages:**
```
Loading weights: 100%|██████████| 103/103
Loading weights: 100%|██████████| 105/105
✓ Loaded 2 cached responses
Local URL: http://localhost:8501
```

**Once you see "Local URL: http://localhost:8501":**
1. Go back to browser
2. Refresh the page (F5)
3. App should appear with rainbow header

---

## 🔧 IF NOTHING IS HAPPENING

### **Manual Start Method:**

1. Open NEW PowerShell window
2. Run these commands:
```powershell
cd c:\Users\DELL\Downloads\Ankita\trace-tutor
$env:PYTHONPATH = "src"
streamlit run app_smart.py
```
3. Wait for "Local URL: http://localhost:8501"
4. Open browser: http://localhost:8501

---

## 🎯 WHAT YOU SHOULD SEE WHEN APP IS READY

```
╔══════════════════════════════════════════════════╗
║                                                  ║
║   🎓✨ Smart TRACE-Tutor ✨🎓                    ║
║   (Rainbow gradient text)                        ║
║                                                  ║
║   🧠 I understand what you need!                 ║
║   Just ask naturally! 🌟                         ║
║                                                  ║
╠══════════════════════════════════════════════════╣
║                                                  ║
║  SIDEBAR           │  MAIN AREA                  ║
║  🎯 Smart Settings │  📸 Upload Images           ║
║  💡 AUTO Mode      │  [Choose images button]     ║
║  [ ] Manual        │                             ║
║                    │  💭 Your Questions          ║
║  📊 Stats          │  [Large text area]          ║
║  Cached: 2         │                             ║
║  Hits: 0           │  [🚀 GET SMART ANSWERS!]    ║
║                    │                             ║
╚══════════════════════════════════════════════════╝
```

If you see this layout with colors and gradients, you're ready to record!

---

## 📸 RECORDING SETTINGS

**Recommended:**
- Resolution: 1920x1080
- Frame rate: 30fps
- Audio: Enable microphone
- Zoom: 100% (Ctrl+0 in browser)
- Close other tabs
- Full screen browser (F11)

**Software:**
- OBS Studio (free)
- Loom (easy)
- Windows Game Bar (Win+G)

---

## ✅ QUICK TEST BEFORE RECORDING

**Try this 30-second test:**
1. Type: `What is photosynthesis?`
2. Click: 🚀 GET SMART ANSWERS!
3. Wait ~30 seconds
4. See answer with "Auto-detected: Grade 6"
5. Type same question again
6. Get instant answer (<1s)

If that works, you're 100% ready to record!

---

## 🎬 FINAL CHECKLIST

Before hitting record:
- [ ] App shows rainbow header
- [ ] Can type in text area
- [ ] "AUTO Mode" shows in sidebar
- [ ] Test query works (photosynthesis)
- [ ] Cache demo works (instant 2nd query)
- [ ] Browser zoom at 100%
- [ ] Other windows closed
- [ ] Microphone working

**THEN START RECORDING!**

---

**Good luck with your recording! 🎥**
