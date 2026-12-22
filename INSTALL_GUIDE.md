# TRACE-Tutor — Installation and Running Guide

This guide installs TRACE-Tutor on a fresh computer and runs it end to end: the student app, the
research dashboard, and (optionally) the experiments behind every number in the dashboard.
Everything runs **on your own computer**. After setup no internet connection or account is needed.

- **Time needed:** about 30–60 minutes, mostly waiting for downloads.
- **Written for:** Windows 10/11. macOS/Linux steps are at the end.

---

## 0. Before you start

| You need | Minimum | Recommended |
|---|---|---|
| Operating system | Windows 10 (64-bit) | Windows 11 |
| Memory (RAM) | 8 GB | 16 GB |
| Free disk space | 12 GB | 15 GB |
| Internet | Only during setup | — |
| Graphics card | Not needed (runs on CPU) | — |

You will get the project from its private GitHub repository (step 4). You need a free GitHub account
that has been added as a collaborator.

> **Tip:** put the project in a short path **without spaces**, for example `C:\TRACE-Tutor`.
> Avoid putting it directly inside a OneDrive-synced folder: syncing can slow down or lock files.

---

## 1. Install Python 3.12

1. Go to **https://www.python.org/downloads/windows/** and download the **Python 3.12.x**
   "Windows installer (64-bit)". Use 3.12, not 3.14: some packages do not support 3.14 yet.
2. Run the installer. **On the first screen, tick "Add python.exe to PATH"**, then click
   **Install Now**.
3. Check it worked. Press the **Windows key**, type `cmd`, press Enter, and type:
   ```
   py -3.12 --version
   ```
   You should see `Python 3.12.x`.

## 2. Install Ollama (runs the AI models locally)

1. Download from **https://ollama.com/download** → *Download for Windows* and run the installer.
2. When it finishes, a llama icon appears in the system tray (bottom-right, near the clock).
   Ollama must be running whenever you use TRACE-Tutor. It starts automatically with Windows.
3. Check: in a **new** Command Prompt window type
   ```
   ollama --version
   ```

## 3. (Recommended) Install Tesseract, for photo questions

Without this, the app works fully but cannot read questions from photos.

1. Open **https://github.com/UB-Mannheim/tesseract/wiki** and download the latest
   `tesseract-ocr-w64-setup-5.x.x.exe`.
2. Install it with the **default folder** (`C:\Program Files\Tesseract-OCR`). The app looks there.

## 4. Put the project in place

The project is a private GitHub repository: **https://github.com/yash0238/trace-tutor**

1. **Accept the invitation.** Open the collaborator invitation email from GitHub (or go to
   https://github.com/yash0238/trace-tutor while signed in) and click **Accept invitation**.
2. **Download the code.** Choose one way:
   - **Easiest, no extra software:** on the repository page click the green **Code** button →
     **Download ZIP**. Right-click the downloaded file → **Extract All…** → choose `C:\`.
     Rename the extracted folder (e.g. `trace-tutor-master`) to `TRACE-Tutor`.
   - **With Git** (from https://git-scm.com/download/win):
     ```
     cd C:\
     git clone https://github.com/yash0238/trace-tutor.git TRACE-Tutor
     ```
     Git asks you to sign in to GitHub in the browser the first time.
3. You should now have `C:\TRACE-Tutor\` containing `app_smart.py`, `setup_windows.bat`,
   `start_app.bat`, `src\`, `data\`, and other files.

## 5. Run the one-time setup

1. Open the folder `C:\TRACE-Tutor` in File Explorer.
2. **Double-click `setup_windows.bat`.** If Windows shows "Windows protected your PC", click
   **More info → Run anyway** (it is a plain text script; you can open it in Notepad to read it).
3. It does four things. Leave the window open until it says **Setup finished**:
   1. Creates a private Python environment (`.venv`) inside the project folder. Nothing is
      installed system-wide.
   2. Installs the Python packages (~3 GB). This is the longest step: 10–20 minutes.
   3. Downloads two local AI models with Ollama: **phi3** (answers, 2.2 GB) and
      **llama3.2:3b** (checks quiz questions, 2.0 GB).
   4. Checks for Tesseract.

<details>
<summary><b>Prefer typing the commands yourself? (same result)</b></summary>

```
cd C:\TRACE-Tutor
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
ollama pull phi3
ollama pull llama3.2:3b
```
</details>

## 6. Start the app

1. Make sure Ollama is running (llama icon in the tray).
2. **Double-click `start_app.bat`.** A black window opens. Keep it open: that is the app's server.
3. The browser opens **http://localhost:8501** by itself. If it doesn't, open that address
   yourself in Chrome or Edge.
4. **The first start takes 1–3 minutes.** It loads 4,206 textbook passages and downloads two small
   search models (~200 MB, once only). After that, starts take about 30 seconds.
5. **To stop:** close the black window (or press `Ctrl + C` in it).

---

## 7. Using TRACE-Tutor: a 10-minute walkthrough

1. **Sign in:** type any name, pick a grade (3–8) and a buddy avatar → **Let's learn!**
   Progress is saved on this computer only (`data\profiles\`).
2. **💬 Ask:** type a question such as *"Why do plants need sunlight?"*.
   - **First answer:** the first answer after starting can take ~30–60 s on a laptop CPU, because
     the model loads into memory. Later answers are faster.
   - **Grounded answers:** answers come only from the NCERT pages found. Click
     **📚 See the textbook pages** to check the sources. The ✅ chip shows how much of the answer the
     pages support.
   - **Declines off-syllabus questions:** try *"Who won the cricket world cup?"* and it politely
     refuses.
   - **Photo:** the 📎 icon in the message box attaches a photo of a printed question.
   - **Voice:** the 🎤 icon records a spoken question.
   - **After an answer:** 🎯 **Quiz me!**, simpler / example follow-ups, 🔊 read aloud, and
     🖼️ **Picture**, which draws the answer as a diagram.
   - **Answer style (sidebar):** 🧠 *Explain* (AI explains using only the textbook) or
     📖 *Textbook only* (exact NCERT sentences, no AI writing at all).
3. **🧠 Brain Check:** the adaptive cognitive-level test. Press **Ask me!**
   - Right answer → a deeper **counter-question** at the next level
     (Remember → Understand → Apply → Analyse).
   - Wrong answer → an explanation from the textbook, then another question at the same level.
   - Wrong twice → it steps back to a prerequisite topic.
   - Each question takes ~1 minute to prepare on a laptop CPU, because two AI models write and
     cross-check it.
4. **🗺️ My Map:** the knowledge graph of topics, coloured by this student's mastery, plus
   thinking-level bars.
5. **📊 Research** (also the button at the top of the sidebar): the research dashboard.
   It shows the research questions, architecture, plan, literature review (downloadable), RAG
   ablations, the cognitive-testing experiments (real student data, simulator vs GAN, adaptive loop
   vs baselines), model comparison, and findings and limitations.
   The **🧭 Retrieval v2** tab holds the retrieval ablations, the conformal-routing coverage per grade,
   and the CLIP figure results.
6. **Sidebar → 🔬 Research features** (switches for this session):
   - **🧭 Chapter check (conformal):** when a question could belong to several chapters, the answer
     ends with "Did you mean…?" chapter buttons. Pressing one re-answers from that chapter only.
     Try *"What are the states of water?"*.
   - **🖼️ Textbook figures:** shows the real textbook picture from the page the answer came from.
     A photo of a textbook figure is recognised and matched to its chapter (needs section 10).
   - **🕸️ Knowledge-graph rerank** and **🔀 MMR diversity:** optional retrieval stages, off by
     default because the evaluation found no significant accuracy gain.
   - **My Map → 🕸️ Textbook concept web:** type a topic (e.g. *evaporation*) to see linked concepts
     and the chapters that teach it, from the 5,684-concept knowledge graph.

---

## 8. (Optional) Faster answers with a hosted model

On a slow computer you can let a free hosted open model write the explanations. The textbook
search, evidence selection and faithfulness check still run locally, and the model only sees the
selected NCERT passages.

1. Create a free API key at **https://console.groq.com/keys**.
2. Instead of double-clicking `start_app.bat`, open Command Prompt in the project folder and run:
   ```
   set LLM_PROVIDER=groq
   set LLM_MODEL=qwen/qwen3.8-27b
   set LLM_VERIFIER_MODEL=openai/gpt-oss-20b
   set GROQ_API_KEY=paste-your-key-here
   .venv\Scripts\python.exe launch_app.py
   ```
3. The free tier allows ~100 requests per model per day. When the limit is reached the app
   automatically tries other models, then falls back to textbook-only answers.

---

## 9. (Optional) Reproduce the research results

Every number in the Research dashboard comes from these scripts. Run them from the project folder
in Command Prompt, with Ollama running.

| What | Command | Time | Output |
|---|---|---|---|
| Knowledge tracing on real data, Bloom-level parameters, simulator vs GAN, adaptive-loop simulation | `.venv\Scripts\python.exe scripts\run_cognitive_experiments.py` | ~25 min | `reports\cognitive_experiments.md`, `data\cognitive\results.json` |
| RAG ablations (6 pipeline variants × 36 questions, answer-key scoring) | `.venv\Scripts\python.exe scripts\run_rag_ablations.py` | ~1.5–2 h | `reports\rag_ablations.md`, `data\research\ablations.json` |
| System self-test | `.venv\Scripts\python.exe test_complete_system.py` | ~2 min | pass/fail list |
| Retrieval ablations, MMR, corpus knowledge graph, grade-conditional conformal routing (720 silver questions) | `.venv\Scripts\python.exe scripts\run_retrieval_eval.py` | ~25 min | `reports\retrieval_eval.md`, `data\research\retrieval_eval.json`, `data\kg\`, `data\conformal\` |
| CLIP adapter for textbook figures (needs the figures, see section 10) | `.venv\Scripts\python.exe scripts\run_clip_adapter.py` | ~5–10 min | `reports\clip_adapter.md`, `data\research\clip_eval.json` |
| New-feature checks (conformal, MMR, KG, figures) | `.venv\Scripts\python.exe tests\test_v2_features.py` | ~1 min | pass/fail list |
| Whole-app click-through test (every page and button, headless) | `.venv\Scripts\python.exe tests\test_app_ui.py` | ~5 min | pass/fail list |

- **Real student data:** `data\external\` holds the public ASSISTments 2009/2015 releases.
- **Answer key for the ablations:** `data\gold\eval_v2_rubric.json`.
- **Resuming:** the ablation script saves after every question. If it stops, run it again and it
  continues where it left off. To start fresh, delete `data\research\ablation_rows.jsonl`.
- **Refreshing the dashboard:** refresh the browser page to see new results.

## 10. (Optional) Rebuild the textbook corpus from NCERT PDFs

The project already includes the processed corpus (`data\bundles\corpus_all.jsonl`, 4,206 passages),
so this is only needed to change or extend it:
```
.venv\Scripts\python.exe scripts\download_ncert.py
.venv\Scripts\python.exe scripts\build_corpus_chapters.py --help
```
NCERT content is used for research and evaluation only (see `docs\data_rights.md`).

**Textbook pictures (optional).** The figure images are not in GitHub (size and NCERT rights). Without
them the app works normally and simply does not show textbook pictures. To turn them on:
1. Download the chapter-wise ZIPs for the six books from https://ncert.nic.in/textbook.php
   (Maths Grade 3, 4, 5 and Science Grade 6, 7, 8). Unzip each into `data\raw\<code>\<code>\`, for
   example `data\raw\cemm1dd\cemm1dd\cemm101.pdf`. Codes: `cemm1dd`, `demm1dd`, `eemm1dd`,
   `fecu1dd`, `gecu1dd`, `hecu1dd`.
2. Run `.venv\Scripts\python.exe scripts\extract_figures.py` (about 10 minutes, about 370 MB of images).
3. Restart the app. The figure search index and adapter are already in the repository.

---

## 11. Troubleshooting

| Problem | Fix |
|---|---|
| `'py' is not recognized` / `Python was not found` | Reinstall Python 3.12 and tick **Add python.exe to PATH**. Close and reopen Command Prompt. |
| Setup stops at "Installing Python packages" | Check the internet connection and run `setup_windows.bat` again; it continues where it stopped. On a university network, try a mobile hotspot (some block large downloads). |
| `ollama` not recognized | Restart the computer after installing Ollama. |
| App shows "Explain mode is off… Start the Ollama app" | Start Ollama from the Start menu, wait 10 s, refresh the browser. |
| Browser shows "This site can't be reached" | The black window must still be open. Wait for the first start (1–3 min), then refresh **http://localhost:8501**. |
| Port 8501 already in use | Close other running copies of the app, or in Command Prompt: `set TRACE_TUTOR_PORT=8502` then `.venv\Scripts\python.exe launch_app.py`, and open http://localhost:8502. |
| Answers are slow (30–60 s) | Normal on a CPU-only laptop. Close other heavy programs, or use the hosted option (step 8). |
| Photo question says "couldn't find any words" | Install Tesseract (step 3); use a sharp, well-lit, close photo. |
| Voice button missing | It appears only when `openai-whisper` is installed (part of the setup). Rerun `setup_windows.bat`. |
| Brain Check says it needs Explain mode | Switch the sidebar "Answer style" to 🧠 Explain (needs Ollama running). |
| Window closes instantly / crash on start | Run `.venv\Scripts\python.exe launch_app.py` in Command Prompt to read the error message. Always start with `launch_app.py`, not `streamlit run`: the launcher includes a fix for a Python 3.13 crash on Windows. |

---

## macOS / Linux

```bash
# 1. Python 3.12 (macOS: python.org installer or `brew install python@3.12`; Ubuntu: `sudo apt install python3.12 python3.12-venv`)
# 2. Ollama: https://ollama.com/download   (Linux: curl -fsSL https://ollama.com/install.sh | sh)
# 3. Tesseract: macOS `brew install tesseract` ; Ubuntu `sudo apt install tesseract-ocr`
cd TRACE-Tutor
python3.12 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
ollama pull phi3 && ollama pull llama3.2:3b
.venv/bin/python launch_app.py          # then open http://localhost:8501
```
On macOS with Apple Silicon, if `torch==2.9.0+cpu` fails, remove the first line and the `+cpu`
from `requirements.txt`, then install again.

---

## What is inside the folder

| Path | What it is |
|---|---|
| `app_smart.py` | The student app and research dashboard (Streamlit) |
| `launch_app.py`, `start_app.bat`, `setup_windows.bat` | Launcher and one-click scripts |
| `src/trace_tutor/` | The TRACE pipeline: retrieval, rerank, evidence selection, generation, faithfulness gate |
| `src/trace_tutor/cognitive/` | Cognitive-level testing: knowledge tracing, Bloom-level mastery, simulator and GAN |
| `configs/study.yaml` | Pipeline settings |
| `data/bundles/` | Processed NCERT corpus (Grades 3–8, Maths and Science) |
| `data/graph/` | Prerequisite knowledge graph |
| `data/external/` | Public ASSISTments student-response data |
| `data/gold/` | Evaluation questions and answer key |
| `data/cognitive/`, `data/research/` | Experiment results shown in the dashboard |
| `scripts/` | Experiment and corpus-building scripts |
| `reports/` | Written results: ablations, cognitive experiments, literature review |
