"""
TRACE-Tutor — a fun, textbook-grounded study buddy for Grades 3-8 (NCERT Maths & Science).

Run with:  python launch_app.py      (applies a required Python 3.13 asyncio workaround)
"""

import json
import random
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "src"))

from trace_tutor.tutor import TRACETutor  # noqa: E402

PROFILE_DIR = ROOT / "data" / "profiles"
DAILY_GOAL = 5

st.set_page_config(page_title="TRACE-Tutor", page_icon="🎓", layout="wide",
                   initial_sidebar_state="expanded")

# ----------------------------------------------------------------------------
# Look & feel
# ----------------------------------------------------------------------------
st.markdown("""
<style>
.block-container {padding-top: 1.6rem; max-width: 1100px;}
.hero {font-size: 2.4rem; font-weight: 900; line-height: 1.1; margin: 0;
       background: linear-gradient(90deg,#ff6b6b,#f7b733,#4ecdc4,#556cd6);
       -webkit-background-clip: text; -webkit-text-fill-color: transparent;}
.sub {color: #6b7280; margin: .2rem 0 1rem 0;}
.chip {display:inline-block; padding:.2rem .7rem; border-radius:999px; font-size:.82rem;
       font-weight:700; margin:0 .35rem .35rem 0; background:#eef2ff; color:#4338ca;}
.chip.ahead {background:#fff7ed; color:#c2410c;}
.chip.ok {background:#ecfdf5; color:#047857;}
.chip.warn {background:#fef2f2; color:#b91c1c;}
.stat {text-align:center; border-radius:16px; padding:.6rem .3rem; background:#f8fafc;
       border:1px solid #e5e7eb;}
.stat b {font-size:1.5rem; display:block;}
.badge {display:inline-block; font-size:.85rem; padding:.25rem .6rem; margin:.15rem;
        border-radius:12px; background:#fef9c3; border:1px solid #fde68a;}
.badge.locked {background:#f3f4f6; border-color:#e5e7eb; color:#9ca3af;}
.src {font-size:.85rem; color:#374151; border-left:3px solid #4ecdc4; padding:.2rem .6rem;
      margin:.4rem 0; background:#f9fafb;}
@media (prefers-color-scheme: dark) {
  .stat, .src {background:#111827; border-color:#374151; color:#e5e7eb;}
  .chip {background:#1e1b4b; color:#c7d2fe;}
  .badge {background:#422006; border-color:#713f12; color:#fde68a;}
  .badge.locked {background:#1f2937; color:#6b7280;}
}
</style>
""", unsafe_allow_html=True)

# ----------------------------------------------------------------------------
# Game rules
# ----------------------------------------------------------------------------
LEVELS = [(0, "🌱 Seedling"), (60, "🌿 Sprout"), (150, "🌳 Sapling"), (300, "🌲 Tree"),
          (500, "🧭 Explorer"), (800, "🔭 Scientist"), (1200, "🧠 Genius"), (1800, "👑 Legend")]

BADGES = {
    "first_q":  ("🌟", "First Question", "Ask your very first question"),
    "curious5": ("🐱", "Curious Cat", "Ask 5 questions"),
    "explorer25": ("🧭", "Explorer", "Ask 25 questions"),
    "sci5":     ("🔬", "Science Star", "Ask 5 Science questions"),
    "math5":    ("➗", "Maths Wizard", "Ask 5 Maths questions"),
    "quiz1":    ("🎯", "Quiz Rookie", "Get a quiz right"),
    "quiz10":   ("🏆", "Quiz Champion", "Get 10 quizzes right"),
    "combo3":   ("⚡", "Hat-trick", "3 quiz answers right in a row"),
    "streak3":  ("🔥", "On Fire", "Learn 3 days in a row"),
    "streak7":  ("💎", "Diamond Week", "Learn 7 days in a row"),
    "goal":     ("✅", "Goal Getter", f"Finish a daily goal of {DAILY_GOAL}"),
    "ahead":    ("🚀", "Learning Ahead", "Explore a topic from a higher grade"),
}

SURPRISE = {
    "Science": ["Why do we need food?", "What are the components of food?",
                "How can we separate salt from water?", "What are magnets attracted to?",
                "What is the difference between a conductor and an insulator?",
                "How are shadows formed?", "What is photosynthesis?", "What causes rusting of iron?",
                "What is friction?", "Why do we sweat?", "What are the parts of a flower?",
                "How do fish breathe in water?"],
    "Mathematics": ["What is a fraction?", "What is a prime number?", "What is an integer?",
                    "How do you find the perimeter of a rectangle?", "What is a factor?",
                    "How do you add fractions?", "What is a right angle?", "What is a decimal?",
                    "How do you find the area of a square?", "What is a pattern in numbers?"],
}

FOLLOWUPS = {
    "simpler": ("🧸 Explain simpler", "Explain this again in very simple words, like to a younger child: {q}"),
    "example": ("🍎 Give an example", "Give me one real-life example that explains: {q}"),
}

# ----------------------------------------------------------------------------
# Resources (loaded once per server)
# ----------------------------------------------------------------------------
@st.cache_resource(show_spinner="📚 Opening the textbooks (first launch takes a minute)...")
def load_tutor():
    tutor = TRACETutor(config_path=str(ROOT / "configs/study.yaml"),
                       bundles_path=str(ROOT / "data/bundles/corpus_all.jsonl"))
    # Warm-up so the first real question doesn't pay model-loading time:
    # load phi3 into RAM (and cache the fixed prompt prefix) + touch the reranker.
    if tutor.generator.config.provider == "ollama":
        try:
            from trace_tutor.generation import PROMPT_RULES
            import ollama
            ollama.Client().generate(model=tutor.generator.config.model, prompt=PROMPT_RULES,
                                     keep_alive="30m", options={"num_predict": 1})
        except Exception:
            pass
    try:
        tutor.detect_context("warm up")
        if tutor.reranker:
            tutor.reranker.rerank("warm up", tutor.retriever.search_hybrid("warm up")[:2], top_k=1)
    except Exception:
        pass
    return tutor


def hosted() -> bool:
    import os
    return os.environ.get("LLM_PROVIDER", "") == "groq"


def textbook_forced() -> bool:
    """TRACE_TUTOR_MODE=textbook: answers are quoted textbook sentences only (no LLM)."""
    import os
    return os.environ.get("TRACE_TUTOR_MODE", "").strip().lower() == "textbook"


def answer_mode() -> str:
    if textbook_forced() or not engine_ok():
        return "textbook"
    return st.session_state.get("answer_mode", "explain")


@st.cache_data(ttl=20, show_spinner=False)
def engine_ok() -> bool:
    """Is the answer engine reachable? (hosted: key present; local: Ollama up)"""
    import os
    if hosted():
        return bool(os.environ.get("GROQ_API_KEY") or os.environ.get("LLM_API_KEY"))
    try:
        import ollama
        ollama.Client().list()
        return True
    except Exception:
        return False


# ----------------------------------------------------------------------------
# Profile persistence (local JSON per student)
# ----------------------------------------------------------------------------
def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "student"


def load_profile(name: str, grade: int, avatar: str) -> dict:
    path = PROFILE_DIR / f"{_slug(name)}.json"
    p = {}
    if path.exists():
        try:
            p = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            p = {}
    base = {"name": name, "grade": grade, "avatar": avatar, "xp": 0, "questions": 0,
            "by_subject": {}, "quiz_right": 0, "quiz_tries": 0, "combo": 0, "badges": [],
            "streak": 0, "last_day": None, "today": None, "today_count": 0}
    base.update(p)
    base.update({"name": name, "grade": grade, "avatar": avatar})
    return base


def save_profile(p: dict):
    try:
        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        (PROFILE_DIR / f"{_slug(p['name'])}.json").write_text(json.dumps(p, indent=1), encoding="utf-8")
    except Exception:
        pass  # progress is a nicety; never break the lesson over it


def level_of(xp: int):
    idx = max(i for i, (t, _) in enumerate(LEVELS) if xp >= t)
    lo = LEVELS[idx][0]
    hi = LEVELS[idx + 1][0] if idx + 1 < len(LEVELS) else None
    frac = 1.0 if hi is None else (xp - lo) / (hi - lo)
    return idx, LEVELS[idx][1], frac, hi


def award(p: dict, xp: int, reason: str):
    """Add XP, toast it, celebrate level-ups, then check badges."""
    before = level_of(p["xp"])[0]
    p["xp"] += xp
    st.toast(f"+{xp} XP · {reason}", icon="✨")
    after_idx, after_name, _, _ = level_of(p["xp"])
    if after_idx > before:
        st.session_state.celebrate = f"LEVEL UP! You're now a {after_name}!"
    check_badges(p)
    save_profile(p)


def check_badges(p: dict):
    s = p["by_subject"]
    earned = {
        "first_q": p["questions"] >= 1, "curious5": p["questions"] >= 5,
        "explorer25": p["questions"] >= 25, "sci5": s.get("Science", 0) >= 5,
        "math5": s.get("Mathematics", 0) >= 5, "quiz1": p["quiz_right"] >= 1,
        "quiz10": p["quiz_right"] >= 10, "combo3": p["combo"] >= 3,
        "streak3": p["streak"] >= 3, "streak7": p["streak"] >= 7,
        "goal": p["today_count"] >= DAILY_GOAL, "ahead": p.get("went_ahead", False),
    }
    for key, ok in earned.items():
        if ok and key not in p["badges"]:
            p["badges"].append(key)
            icon, name, _ = BADGES[key]
            st.session_state.celebrate = f"New badge: {icon} {name}!"


def touch_day(p: dict):
    """Update streak + daily counter; returns True if this is the first question today."""
    today = date.today().isoformat()
    if p.get("today") != today:
        last = p.get("last_day")
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        p["streak"] = p["streak"] + 1 if last == yesterday else 1
        p["today"], p["today_count"], p["last_day"] = today, 0, today
        return True
    return False


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------
def clean(text: str, n: int = 380) -> str:
    t = re.sub(r"\s+", " ", text or "").strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"


def source_label(b) -> str:
    ch = str(b.chapter_id or "").replace("ch", "Chapter ")
    subj = "Maths" if b.subject == "Mathematics" else b.subject
    return f"📘 Grade {b.grade} {subj} · {ch} · page {b.page}"


@st.cache_data(ttl=300, show_spinner=False)
def quiz_verifier(main_model: str) -> str:
    """Use a different model to verify quizzes (hosted: LLM_VERIFIER_MODEL; local: installed one)."""
    import os
    if hosted():
        return os.environ.get("LLM_VERIFIER_MODEL", main_model)
    try:
        import ollama
        names = {m.model for m in ollama.Client().list().models}
        for cand in ("llama3.2:3b", "qwen2.5:3b"):
            if cand in names and cand != main_model:
                return cand
    except Exception:
        pass
    return main_model


_QUIZ_BANNED = re.compile(r"\b(table|figure|fig\.|activity|page|chapter|excerpt|passage|the text|above)\b", re.I)


def make_quiz(answer_text, grade, topic, model, verifier, complete):
    """One verified multiple-choice question about the answer the child just read.

    Built from the tutor's own answer (short, on-topic, already checked against
    the textbook). Each call asks for 2 candidates; a second model must pick
    the marked option (with an escape option for flawed questions) or the
    candidate is discarded. Thread-safe: no Streamlit calls inside.
    `complete` is the engine's one-shot call (local Ollama or hosted API).
    """
    src = clean(answer_text, 700)
    prompt = (
        f"Write TWO different multiple-choice quiz questions for a Grade {grade} student about: {topic}\n"
        f"They must be answerable using only this explanation:\n\"\"\"{src}\"\"\"\n"
        "Rules: test the main idea; exactly ONE option is correct; the 3 wrong options must be "
        "clearly false (not partly true) but believable; options are short (max 6 words); "
        "never mention tables, figures, activities, pages or 'the text'.\n"
        'Reply with JSON only: {"quizzes": [{"question": "...", "correct": "...", '
        '"wrong": ["...", "...", "..."], "why": "one short sentence"}, {...}]}'
    )
    for attempt in range(2):
        try:
            raw = complete(prompt, model=model, json_mode=True,
                           temperature=0.4 + 0.2 * attempt, max_tokens=360)
            data = json.loads(raw)
            cands = data.get("quizzes") if isinstance(data, dict) else None
            if not isinstance(cands, list):
                cands = [data] if isinstance(data, dict) else []
        except Exception:
            continue
        for d in cands:
            if not isinstance(d, dict):
                continue
            q = str(d.get("question", "")).strip()
            correct = str(d.get("correct", "")).strip()
            wrong = [str(w).strip() for w in d.get("wrong", []) if str(w).strip()][:3]
            if (not q or not correct or len(wrong) != 3
                    or correct.lower() in {w.lower() for w in wrong} or _QUIZ_BANNED.search(q)):
                continue
            opts = wrong + [correct]
            random.shuffle(opts)
            ans = opts.index(correct)
            # Independent check by a second model (errors less correlated than
            # self-checking). Option E catches "no option correct" and "two
            # options correct" — both seen in testing. Must pick the marked one.
            try:
                check = complete(
                    ("You are checking a school quiz for mistakes.\n"
                     f"Question: {q}\n"
                     + "\n".join(f"{'ABCD'[i]}) {o}" for i, o in enumerate(opts))
                     + "\nE) No option is fully correct, OR more than one option is correct\n"
                     "Using correct school science and maths, reply with only one letter.\nAnswer:"),
                    model=verifier, temperature=0, max_tokens=3)
            except Exception:
                continue
            m = re.search(r"\b[ABCDE]\b", check.upper()) or re.search(r"[ABCDE]", check.upper())
            if not m or m.group(0) == "E" or "ABCD".index(m.group(0)) != ans:
                continue
            return {"q": q, "options": opts, "answer": ans,
                    "why": str(d.get("why", "")).strip(), "chosen": None}
    return None


@st.cache_resource
def _quiz_pool():
    from concurrent.futures import ThreadPoolExecutor
    return ThreadPoolExecutor(max_workers=1), {}


def prefetch_quiz(key: str, answer_text: str, grade: int, topic: str):
    """Start building the quiz while the child reads the answer."""
    pool, jobs = _quiz_pool()
    gen = load_tutor().generator
    model = gen.config.model
    jobs[key] = pool.submit(make_quiz, answer_text, grade, topic, model, quiz_verifier(model),
                            gen.backend.complete)
    for old in list(jobs)[:-50]:  # keep the job table small
        jobs.pop(old, None)


def get_quiz(key: str, answer_text: str, grade: int, topic: str):
    pool, jobs = _quiz_pool()
    fut = jobs.get(key)
    if fut is None:
        prefetch_quiz(key, answer_text, grade, topic)
        fut = jobs[key]
    try:
        return fut.result(timeout=120)
    except Exception:
        return None


TESSERACT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")


def read_photo(data: bytes) -> str:
    """OCR a photo of a question (Tesseract, fully offline)."""
    import io
    import pytesseract
    from PIL import Image, ImageOps
    if TESSERACT.exists():
        pytesseract.pytesseract.tesseract_cmd = str(TESSERACT)
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("L")
    if max(img.size) < 1400:  # upscale small photos: Tesseract likes ~300dpi text
        s = 1400 / max(img.size)
        img = img.resize((int(img.width * s), int(img.height * s)))
    text = pytesseract.image_to_string(ImageOps.autocontrast(img), config="--psm 6")
    return re.sub(r"[ \t]+", " ", re.sub(r"\n{2,}", "\n", text)).strip()


@st.cache_resource(show_spinner="🎤 Warming up my ears (first time only)...")
def load_whisper():
    import whisper
    return whisper.load_model("base", device="cpu")


def hear(wav_bytes: bytes) -> str:
    """Transcribe a recorded WAV offline with Whisper (no ffmpeg needed)."""
    import io
    import wave
    import numpy as np
    with wave.open(io.BytesIO(wav_bytes)) as w:
        sr, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    dtype = {1: np.uint8, 2: np.int16, 4: np.int32}[width]
    audio = np.frombuffer(raw, dtype=dtype).astype(np.float32)
    audio = (audio - 128) / 128 if width == 1 else audio / float(np.iinfo(dtype).max)
    if ch > 1:
        audio = audio.reshape(-1, ch).mean(axis=1)
    if sr != 16000:
        n = int(len(audio) * 16000 / sr)
        audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
    if len(audio) < 16000 * 0.4:
        return ""
    out = load_whisper().transcribe(audio, fp16=False, language="en")
    return out.get("text", "").strip()


def speak_button(text: str, key: str):
    """Read aloud using the browser's own speech engine (offline, nothing sent anywhere)."""
    try:
        import streamlit.components.v1 as components
        safe = json.dumps(re.sub(r"[*_#`>]", "", text))
        components.html(f"""
        <button id="b" style="border:1px solid #d1d5db;border-radius:10px;padding:4px 12px;
          background:#fff;cursor:pointer;font-size:14px">🔊 Read aloud</button>
        <script>
          const b=document.getElementById('b');
          b.onclick=()=>{{const s=window.speechSynthesis; if(s.speaking){{s.cancel();b.textContent='🔊 Read aloud';return;}}
            const u=new SpeechSynthesisUtterance({safe}); u.rate=0.95; u.lang='en-IN';
            u.onend=()=>b.textContent='🔊 Read aloud'; s.speak(u); b.textContent='⏹ Stop';}};
        </script>""", height=42)
    except Exception:
        pass


# ----------------------------------------------------------------------------
# Onboarding
# ----------------------------------------------------------------------------
def onboarding():
    st.markdown('<p class="hero">🎓 TRACE-Tutor</p>', unsafe_allow_html=True)
    st.markdown('<p class="sub">Your friendly study buddy. Every answer comes straight from your '
                'NCERT textbook — with the page to prove it! 📖</p>', unsafe_allow_html=True)
    with st.form("hello"):
        st.subheader("👋 Hi there! Let's set you up")
        name = st.text_input("What's your name?", max_chars=30, placeholder="e.g. Aarav")
        c1, c2 = st.columns(2)
        grade = c1.selectbox("Which grade are you in?", [3, 4, 5, 6, 7, 8], index=3)
        avatar = c2.selectbox("Pick your buddy", ["🦊", "🐼", "🦁", "🐯", "🐸", "🦄", "🐙", "🚀", "🤖"])
        if st.form_submit_button("Let's learn! 🚀", type="primary", width="stretch"):
            if not name.strip():
                st.warning("Please type your name first 🙂")
            else:
                p = load_profile(name.strip(), grade, avatar)
                save_profile(p)
                st.session_state.profile = p
                st.session_state.messages = []
                st.rerun()
    st.caption("Your progress is saved only on this computer.")


# ----------------------------------------------------------------------------
# Sidebar: progress dashboard
# ----------------------------------------------------------------------------
def sidebar(p: dict):
    with st.sidebar:
        _, lvl_name, frac, nxt = level_of(p["xp"])
        st.markdown(f"## {p['avatar']} {p['name']}")
        st.caption(f"Grade {p['grade']} · {lvl_name}")
        st.progress(min(frac, 1.0), text=f"{p['xp']} XP" + (f" · {nxt - p['xp']} to next level" if nxt else " · max level!"))
        c1, c2, c3 = st.columns(3)
        c1.markdown(f'<div class="stat"><b>🔥{p["streak"]}</b>streak</div>', unsafe_allow_html=True)
        c2.markdown(f'<div class="stat"><b>❓{p["questions"]}</b>asked</div>', unsafe_allow_html=True)
        c3.markdown(f'<div class="stat"><b>🎯{p["quiz_right"]}</b>quiz</div>', unsafe_allow_html=True)

        today = p["today_count"] if p.get("today") == date.today().isoformat() else 0
        st.markdown("#### 🎯 Today's goal")
        st.progress(min(today / DAILY_GOAL, 1.0),
                    text=f"{min(today, DAILY_GOAL)}/{DAILY_GOAL} questions" + (" — done! 🎉" if today >= DAILY_GOAL else ""))

        st.markdown("#### 🏅 Badges")
        html = "".join(
            f'<span class="badge{"" if k in p["badges"] else " locked"}" title="{d}">'
            f'{i if k in p["badges"] else "🔒"} {n}</span>'
            for k, (i, n, d) in BADGES.items())
        st.markdown(html, unsafe_allow_html=True)
        st.caption(f"{len(p['badges'])}/{len(BADGES)} collected — hover a badge to see how to earn it")

        st.divider()
        # Callbacks run before the page is drawn: no mid-run st.rerun(), so the
        # sidebar never shows stale state for a frame.
        st.selectbox("My grade", [3, 4, 5, 6, 7, 8], index=[3, 4, 5, 6, 7, 8].index(p["grade"]),
                     key="my_grade", on_change=_set_grade)
        c1, c2 = st.columns(2)
        c1.button("🧹 New chat", key="new_chat", width="stretch", on_click=_new_chat)
        c2.button("🚪 Switch", key="switch_student", width="stretch", help="Switch student",
                  on_click=_switch_student)
        st.button("📊 Research dashboard", key="open_research", width="stretch", type="primary",
                  help="Research question, ablations, experiments, findings", on_click=_open_research)
        if not textbook_forced() and engine_ok():
            st.radio("Answer style", ["explain", "textbook"], key="answer_mode", horizontal=True,
                     format_func=lambda m: {"explain": "🧠 Explain", "textbook": "📖 Textbook only"}[m],
                     help="Textbook only = exact sentences from NCERT, no AI writing")
        else:
            st.caption("📖 Textbook-only mode: every answer is quoted straight from NCERT.")
        with st.expander("🔬 Research features"):
            cfg = load_tutor().config.get("retrieval", {})
            for key, label, hlp in FEATURES:
                st.session_state.setdefault(f"feat_{key}", bool(cfg.get(key, {}).get("enabled", False)))
                st.toggle(label, key=f"feat_{key}", help=hlp)


FEATURES = [
    ("conformal", "🧭 Chapter check (conformal)", "When a question fits more than one chapter, offer 'Did you mean...?' buttons"),
    ("figures", "🖼️ Textbook figures", "Show the real textbook picture from the page the answer came from"),
    ("kg", "🕸️ Knowledge-graph rerank", "Re-order pages by shared textbook concepts (evaluated: no significant gain, so off by default)"),
    ("mmr", "🔀 MMR diversity", "Prefer pages that say different things (evaluated: no accuracy change, so off by default)"),
]


def feature_flags() -> dict:
    cfg = load_tutor().config.get("retrieval", {})
    return {k: st.session_state.get(f"feat_{k}", bool(cfg.get(k, {}).get("enabled", False))) for k, _, _ in FEATURES}


@st.cache_resource(show_spinner=False)
def load_figures():
    try:
        from trace_tutor.figures import figure_index
        return figure_index()
    except Exception:
        return None


def _open_research():
    st.session_state.page = "📊 Research"


def _set_grade():
    p = st.session_state.get("profile")
    if p and st.session_state.get("my_grade"):
        p["grade"] = st.session_state["my_grade"]
        save_profile(p)


def _new_chat():
    st.session_state.messages = []


def _switch_student():
    for k in ("profile", "messages", "my_grade"):
        st.session_state.pop(k, None)


# ----------------------------------------------------------------------------
# Chat rendering
# ----------------------------------------------------------------------------
def render_quiz(m: dict, idx: int, p: dict):
    qz = m.get("quiz")
    if not qz:
        return
    st.markdown(f"**🎯 Quiz time:** {qz['q']}")
    if qz["chosen"] is None:
        cols = st.columns(2)
        for i, opt in enumerate(qz["options"]):
            if cols[i % 2].button(f"{'ABCD'[i]}. {opt}", key=f"opt_{idx}_{i}", width="stretch"):
                qz["chosen"] = i
                p["quiz_tries"] += 1
                if i == qz["answer"]:
                    p["quiz_right"] += 1
                    p["combo"] += 1
                    bonus = 5 * min(p["combo"] - 1, 3)
                    award(p, 15 + bonus, "Correct!" + (f" 🔥 {p['combo']}x combo" if p["combo"] > 1 else ""))
                    st.session_state.celebrate = st.session_state.get("celebrate") or "balloons"
                else:
                    p["combo"] = 0
                    award(p, 3, "Nice try — you learned something!")
                st.rerun()
    else:
        right = qz["chosen"] == qz["answer"]
        if right:
            st.success(f"✅ Correct! {qz['why']}")
        else:
            st.error(f"Not quite! The answer is **{qz['options'][qz['answer']]}**. {qz['why']}")


def render_assistant_extras(m: dict, idx: int, p: dict, is_last: bool):
    meta = m["meta"]
    chips = [f'<span class="chip">Grade {meta["grade"]} · {meta["subject"]}</span>']
    if meta.get("ahead"):
        chips.append('<span class="chip ahead">🚀 learning ahead!</span>')
    if meta.get("n_sources"):
        sup = meta.get("support", 0)
        cls = "ok" if sup >= 0.7 else "warn"
        label = "✅ checked against textbook" if sup >= 0.7 else "⚠️ partly from outside the textbook — check with your teacher"
        chips.append(f'<span class="chip {cls}" title="{int(sup * 100)}% of sentences backed by the pages below">{label}</span>')
    chips.append(f'<span class="chip">⏱ {meta["secs"]:.1f}s{" · instant (remembered)" if meta.get("cached") else ""}</span>')
    st.markdown("".join(chips), unsafe_allow_html=True)
    render_v2(meta, idx, is_last)

    if meta.get("sources"):
        with st.expander(f"📚 See the textbook pages ({len(meta['sources'])})"):
            for s in meta["sources"]:
                st.markdown(f'<div class="src"><b>{s["label"]}</b><br>{s["text"]}</div>', unsafe_allow_html=True)

    if not meta.get("n_sources"):
        return
    render_quiz(m, idx, p)
    if is_last and meta.get("extractive"):
        speak_button(m["content"].replace("📖 **Straight from your textbook:**", "").replace(">", ""), f"tts_{idx}")
    elif is_last:
        c = st.columns([1.1, 1.1, 1.1, 1, 1])
        if not m.get("quiz") and c[0].button("🎯 Quiz me!", key=f"quiz_{idx}", type="primary", width="stretch"):
            with st.spinner("Making a quiz question just for you..."):
                qz = get_quiz(meta.get("key", f"k{idx}"), m["content"], meta["grade"], meta["question"])
            if qz:
                m["quiz"] = qz
            else:
                st.toast("Couldn't make a quiz from this one — try another question!", icon="🤔")
            st.rerun()
        for col, (key, (label, tmpl)) in zip(c[1:3], FOLLOWUPS.items()):
            if col.button(label, key=f"{key}_{idx}", width="stretch"):
                st.session_state.pending = {"text": tmpl.format(q=meta["question"]), "display": label,
                                            "grade": meta["grade"], "subject": meta["subject"],
                                            "topic": meta["question"], "nocache": True}
                st.rerun()
        with c[3]:
            speak_button(m["content"], f"tts_{idx}")
        if not m.get("diagram") and c[4].button("🖼️ Picture", key=f"pic_{idx}", width="stretch",
                                                  help="Draw this answer as a diagram"):
            with st.spinner("Drawing your picture..."):
                gen = load_tutor().generator
                m["diagram"] = make_diagram(m["content"], meta["question"], gen.backend.complete, gen.config.model)
            if not m["diagram"]:
                st.toast("Couldn't draw that one - try another question!", icon="🖼️")
            st.rerun()


def v2_extras(tutor, flags, text, topic, grade, subject, ev, full, chapter) -> dict:
    """Conformal chapter check + textbook figures. Never changes the answer itself."""
    out = {}
    if not ev or "don't cover that" in full:
        return out
    if chapter:
        out["chapter"] = tutor.chapter_titles.get(chapter, chapter)
    elif flags.get("conformal") and not topic:
        try:
            r = tutor.route_question(text, grade, subject)
        except Exception:
            r = None
        if r:
            used = ev[0].source_id
            out["route"] = {"action": r["action"], "used": tutor.chapter_titles.get(used, used),
                            "options": [(c, t, round(pr, 3)) for c, t, pr in r["options"] if c != used][:3]}
    if flags.get("figures"):
        fi = load_figures()
        if fi is not None:
            try:
                out["figures"] = [{"path": f["abs_path"], "caption": clean(f["caption"], 120),
                                   "label": f"{tutor.chapter_titles.get(f['source_id'], f['source_id'])} · page {f['page']}"}
                                  for f in fi.figures_for_evidence(text, ev, k=2)]
            except Exception:
                pass
    return out


def render_v2(meta: dict, idx: int, is_last: bool):
    if meta.get("chapter"):
        st.caption(f"📘 Answered from the chapter you picked: **{meta['chapter']}**")
    figs = [f for f in meta.get("figures", []) if Path(f["path"]).exists()]
    if figs:
        with st.expander(f"🖼️ Picture from your textbook ({len(figs)})", expanded=True):
            cols = st.columns(len(figs))
            for c, f in zip(cols, figs):
                c.image(f["path"], caption=f"{f['label']}", width="stretch")
    r = meta.get("route")
    if not r:
        return
    if r["action"] == "clarify" and r["options"]:
        st.markdown(f"🧭 I answered from **{r['used']}**, but your question also fits other chapters. Did you mean:")
        cols = st.columns(len(r["options"]))
        for c, (sid, title, _) in zip(cols, r["options"]):
            if c.button(f"📘 {title}", key=f"ch_{idx}_{sid}", width="stretch", disabled=not is_last):
                st.session_state.pending = {"text": meta["question"], "display": f"{meta['question']} *(in: {title})*",
                                            "grade": meta["grade"], "subject": meta["subject"], "chapter": sid,
                                            "nocache": True}
                st.rerun()
    elif r["action"] == "broad":
        st.caption(f"🧭 This topic shows up in several chapters; I used the closest one: **{r['used']}**.")


def answer_question(tutor, p: dict, text: str, display: str, forced=None, topic=None, use_cache=True,
                    image=None, chapter=None):
    """Answer `text`. `topic` = the original question when this is a follow-up,
    so later follow-ups/quizzes build on the topic, not on nested templates."""
    with st.chat_message("user", avatar=p["avatar"]):
        if image:
            st.image(image, width=220)
        st.markdown(display)
    with st.chat_message("assistant", avatar="🎓"):
        t0 = time.time()
        if forced:
            grade, subject = forced["grade"], forced["subject"]
            ahead = grade > p["grade"]
        else:
            with st.spinner("🔎 Finding the right textbook pages..."):
                det_grade, subject, _ = tutor.detect_context(text)
            grade = max(p["grade"], det_grade)
            ahead = det_grade > p["grade"]
        flags = feature_flags()
        tutor.flags = flags
        with st.spinner("📖 Opening your textbook..."):
            result = tutor.ask_stream(text, grade=grade, subject=subject, use_cache=use_cache,
                                      extractive=answer_mode() == "textbook", chapter=chapter)
        hint = st.empty()
        if result["evidence"] and not result.get("cached") and not result.get("extractive"):
            top = result["evidence"][0]
            hint.info(f"📖 **Found it** in {source_label(top)} — writing your answer ✍️\n\n"
                      f"> {clean(top.text, 240)}")
        full = st.write_stream(result["stream"])
        hint.empty()
        if isinstance(full, list):
            full = "".join(str(x) for x in full)
        if "couldn't reach my thinking engine" in full and result["evidence"]:
            # Engine down or daily limit reached: fall back to verbatim textbook sentences.
            full = tutor.extract_answer(text, result["evidence"])
            st.markdown(full)
            result["extractive"] = result["nocache"] = True
        result = tutor.finish(result, full)

    ev = result["evidence"]
    meta = {"question": topic or text, "grade": grade, "subject": subject, "ahead": ahead,
            "secs": time.time() - t0, "cached": result.get("cached", False),
            "support": result.get("support", 0.0), "n_sources": len(ev),
            "sources": [{"label": source_label(b), "text": clean(b.text)} for b in ev],
            "evidence_texts": [b.text for b in ev], "key": f"a{time.time_ns()}",
            "extractive": bool(result.get("extractive"))}
    meta.update(v2_extras(tutor, flags, text, topic, grade, subject, ev, full, chapter))
    st.session_state.messages.append({"role": "user", "content": display, "image": image})
    st.session_state.messages.append({"role": "assistant", "content": full, "meta": meta})
    if ev and "don't cover that" not in full and not meta["extractive"]:
        prefetch_quiz(meta["key"], full, grade, meta["question"])

    if ev:  # only reward real answers
        first_today = touch_day(p)
        p["questions"] += 1
        p["today_count"] += 1
        p["by_subject"][subject] = p["by_subject"].get(subject, 0) + 1
        if ahead:
            p["went_ahead"] = True
        award(p, 10 + (20 if first_today else 0), "Great question!" + (" + daily bonus 🌞" if first_today else ""))
        if p["today_count"] == DAILY_GOAL:
            st.session_state.celebrate = "Daily goal complete! 🎯"
    st.rerun()


# ----------------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------------
# ----------------------------------------------------------------------------
# Multimodal input: text + photo + voice in ONE message
# ----------------------------------------------------------------------------
def voice_available() -> bool:
    import importlib.util
    return importlib.util.find_spec("whisper") is not None or (hosted() and engine_ok())


def hear_any(audio_bytes: bytes) -> str:
    """Speech -> text. Local: offline Whisper. Hosted: Whisper-large-v3-turbo via the same API key."""
    import importlib.util
    import os
    if importlib.util.find_spec("whisper") is not None:
        return hear(audio_bytes)
    import requests
    r = requests.post(
        os.environ.get("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/") + "/audio/transcriptions",
        headers={"Authorization": f"Bearer {os.environ.get('GROQ_API_KEY') or os.environ.get('LLM_API_KEY', '')}"},
        files={"file": ("question.wav", audio_bytes, "audio/wav")},
        data={"model": "whisper-large-v3-turbo", "language": "en", "response_format": "json"}, timeout=60)
    r.raise_for_status()
    return r.json().get("text", "").strip()


PHOTO_MATCH_MIN = 0.85  # CLIP image-image cosine; see reports/clip_adapter.md


def photo_match(image_bytes: bytes):
    """Find the textbook figure a photo shows (CLIP image embedding, nearest neighbour)."""
    if not feature_flags().get("figures"):
        return None
    fi = load_figures()
    if fi is None:
        return None
    try:
        from io import BytesIO
        from PIL import Image
        p = st.session_state.get("profile", {})
        hits = fi.search_by_image(Image.open(BytesIO(image_bytes)), k=1, grade=p.get("grade"))
    except Exception:
        return None
    if not hits or hits[0]["score"] < PHOTO_MATCH_MIN:
        return None
    h = hits[0]
    return {"title": load_tutor().chapter_titles.get(h["source_id"], h["source_id"]), "page": h["page"],
            "caption": clean(h["caption"], 200), "score": h["score"]}


def combine_inputs(val) -> dict | None:
    """Merge typed text, a photo (OCR) and a voice note into one question."""
    typed = (val.text or "").strip() if hasattr(val, "text") else str(val).strip()
    files = list(getattr(val, "files", None) or [])
    audio = getattr(val, "audio", None)
    parts, display, image = [], [], None
    if audio is not None:
        with st.spinner("🎤 Listening..."):
            try:
                said = hear_any(audio.getvalue())
            except Exception as e:
                said = ""
                st.toast(f"Couldn't hear that ({type(e).__name__})", icon="🎤")
        if said:
            parts.append(said)
            display.append(f"🎤 *\"{said}\"*")
    if typed:
        parts.append(typed)
        display.append(typed)
    if files:
        image = files[0].getvalue()
        with st.spinner("📸 Reading your photo..."):
            try:
                seen = read_photo(image)
            except Exception:
                seen = ""
        if seen:
            parts.append(seen)
            display.append(f"📸 *I read:* {clean(seen, 200)}")
        match = photo_match(image)
        if match:
            display.append(f"🖼️ *Looks like the picture in* **{match['title']}** (page {match['page']})")
            if not parts:  # photo only, no readable words: ask about the matched textbook picture
                parts.append(f"Explain this picture: {match['caption']}")
        if not seen and not match:
            st.toast("I couldn't read words in that photo - try a sharper, closer one.", icon="📸")
    text = " ".join(parts).strip()
    if not text:
        return None
    return {"text": text, "display": "  \n".join(display) or text, "image": image}


# ----------------------------------------------------------------------------
# Picture output: a concept diagram of the answer
# ----------------------------------------------------------------------------
def make_diagram(answer_text: str, topic: str, complete, model: str) -> str | None:
    """Ask the engine for the answer's key ideas as a small graph and return Graphviz DOT."""
    prompt = (f"Turn this explanation for a child into a simple concept diagram about: {topic}\n"
              f"\"\"\"{clean(answer_text, 900)}\"\"\"\n"
              "Use only ideas in the explanation. 4-8 nodes, each max 4 words; edges labelled with 1-3 words "
              "(e.g. 'needs', 'makes', 'is a', 'causes').\n"
              'Reply JSON only: {"nodes": ["..."], "edges": [["from", "label", "to"]]}')
    try:
        d = json.loads(complete(prompt, model=model, json_mode=True, temperature=0.2, max_tokens=400))
        nodes = [str(n)[:40] for n in d.get("nodes", [])][:10]
        edges = [e for e in d.get("edges", []) if isinstance(e, list) and len(e) == 3][:14]
    except Exception:
        return None
    if len(nodes) < 2 or not edges:
        return None
    q = lambda s: '"' + str(s).replace('"', "'") + '"'  # noqa: E731
    palette = ["#FFE08A", "#B8E1FF", "#C8F7C5", "#FFC9DE", "#E0D4FF", "#FFD8B5"]
    lines = ['digraph G {', 'rankdir=LR; bgcolor="transparent";',
             'node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=12, color="#555555"];',
             'edge [fontname="Helvetica", fontsize=10, color="#777777"];']
    for i, n in enumerate(nodes):
        lines.append(f'{q(n)} [fillcolor="{palette[i % len(palette)]}"];')
    for a, lab, b in edges:
        lines.append(f"{q(a)} -> {q(b)} [label={q(lab)}];")
    return "\n".join(lines + ["}"])


# ----------------------------------------------------------------------------
# Brain Check: adaptive cognitive-level testing loop
# ----------------------------------------------------------------------------
@st.cache_resource
def cog_assets():
    from trace_tutor.cognitive import ConceptGraph, load_level_params
    return (ConceptGraph.load(ROOT / "data/graph/prerequisites.jsonl"),
            load_level_params(ROOT / "data/cognitive/level_params.json"))


LEVEL_PROMPTS = {
    "remember": "a RECALL question: ask for a fact, name or definition stated in the text",
    "understand": "an UNDERSTAND question: ask WHY or HOW something happens, or which statement explains the idea",
    "apply": "an APPLY question: a short new everyday situation (in India) where the child must use the idea",
    "analyse": "an ANALYSE question: compare two things, find the cause, or spot which statement is wrong and why",
}


def make_level_question(label, level, grade, evidence_text, model, verifier, complete):
    """One verified multiple-choice question at a given Bloom level, grounded in textbook text."""
    prompt = (f"You write school quiz questions for a Grade {grade} student in India.\n"
              f"Topic: {label}\nTextbook text:\n\"\"\"{clean(evidence_text, 1500)}\"\"\"\n"
              f"Write TWO different multiple-choice questions. Each must be {LEVEL_PROMPTS[level]}.\n"
              "Rules: answerable from the textbook text plus common sense; exactly ONE correct option; "
              "3 wrong options clearly false but believable; options max 8 words; simple words; "
              "never mention tables, figures, activities, pages or 'the text'.\n"
              'Reply JSON only: {"quizzes": [{"question": "...", "correct": "...", "wrong": ["...", "...", "..."], '
              '"why": "one short sentence explaining the right answer"}, {...}]}')
    for attempt in range(2):
        try:
            data = json.loads(complete(prompt, model=model, json_mode=True,
                                       temperature=0.5 + 0.2 * attempt, max_tokens=700))
            cands = data.get("quizzes", []) if isinstance(data, dict) else []
        except Exception:
            continue
        for d in cands:
            if not isinstance(d, dict):
                continue
            q, correct = str(d.get("question", "")).strip(), str(d.get("correct", "")).strip()
            wrong = [str(w).strip() for w in d.get("wrong", []) if str(w).strip()][:3]
            if not q or not correct or len(wrong) != 3 or _QUIZ_BANNED.search(q) \
                    or correct.lower() in {w.lower() for w in wrong}:
                continue
            opts = wrong + [correct]
            random.shuffle(opts)
            ans = opts.index(correct)
            try:
                check = complete("You are checking a school quiz for mistakes.\n"
                                 f"Question: {q}\n" + "\n".join(f"{'ABCD'[i]}) {o}" for i, o in enumerate(opts))
                                 + "\nE) No option is fully correct, OR more than one option is correct\n"
                                 "Using correct school science and maths, reply with only one letter.\nAnswer:",
                                 model=verifier, temperature=0, max_tokens=3)
            except Exception:
                continue
            m = re.search(r"[ABCDE]", check.upper())
            if m and m.group(0) != "E" and "ABCD".index(m.group(0)) == ans:
                return {"q": q, "options": opts, "answer": ans, "why": str(d.get("why", "")).strip()}
    return None


def _concept_evidence(tutor, con) -> str:
    from trace_tutor.schema import Query
    try:
        ev, _ = tutor._select_evidence(Query(id=f"bc_{time.time_ns()}", text=con.label, grade=con.grade,
                                             subject=con.subject, query_type="conceptual"))
        return " ".join(b.text for b in ev)
    except Exception:
        return ""


def level_bars(sm):
    from trace_tutor.cognitive import LEVEL_INFO
    cols = st.columns(4)
    for col, (lv, v) in zip(cols, sm.level_scores().items()):
        e, name, desc = LEVEL_INFO[lv]
        col.metric(f"{e} {name}", f"{int(v * 100)}%", help=f"Can {desc}")
        col.progress(min(v, 1.0))


def brain_check(tutor, p: dict):
    from trace_tutor.cognitive import LEVEL_INFO, StudentModel
    graph, lp = cog_assets()
    sm = StudentModel(lp, p.get("cog"))
    st.markdown("### 🧠 Brain Check")
    st.caption("I find your thinking level topic by topic: **Remember → Understand → Apply → Analyse**. "
               "Get it right and I ask a deeper counter-question; miss it and I explain, then try again.")
    lvl = sm.cognitive_level()
    st.markdown(f"**Your thinking level so far:** {LEVEL_INFO[lvl][0] + ' ' + LEVEL_INFO[lvl][1] if lvl else '🌱 just starting'}"
                f" · {len(sm.history)} questions answered")
    level_bars(sm)
    if answer_mode() == "textbook":
        st.info("Brain Check writes new questions, so it needs Explain mode (switch it on in the sidebar).")
        return
    bc = st.session_state.setdefault("bc", {})
    st.divider()

    if not bc.get("item"):
        step = sm.next_step(graph, p["grade"])
        if step is None:
            st.success("🏆 You've mastered every topic I have for your grade!")
            return
        con = graph.concepts[step["concept"]]
        e, name, desc = LEVEL_INFO[step["level"]]
        tag = {"counter": "🔁 Counter-question", "remediate": "🧱 Building a base", "retry": "🔄 One more try",
               "continue": "➡️ Keep going", "new": "✨ New topic"}[step["reason"]]
        st.markdown(f"**{tag}** — {step['why']}")
        st.markdown(f'<span class="chip">{con.subject} · Grade {con.grade}</span>'
                    f'<span class="chip ahead">{con.label}</span><span class="chip">{e} {name}: {desc}</span>',
                    unsafe_allow_html=True)
        if st.button("🎯 Ask me!", type="primary", key="bc_go"):
            with st.spinner(f"Writing a {name.lower()} question about {con.label}..."):
                gen = tutor.generator
                item = make_level_question(con.label, step["level"], max(con.grade, 3), _concept_evidence(tutor, con),
                                           gen.config.model, quiz_verifier(gen.config.model), gen.backend.complete)
            if item:
                bc.update(item=item, step=step, result=None)
            else:
                st.toast("That one didn't pass my quality check - press again for a fresh question.", icon="🔄")
            st.rerun()
        return

    item, step = bc["item"], bc["step"]
    con = graph.concepts[step["concept"]]
    e, name, _ = LEVEL_INFO[step["level"]]
    st.markdown(f'<span class="chip ahead">{con.label}</span><span class="chip">{e} {name}</span>',
                unsafe_allow_html=True)
    st.markdown(f"#### {item['q']}")
    if bc.get("result") is None:
        pick = st.radio("Your answer", item["options"], index=None, key=f"bc_pick_{hash(item['q'])}",
                        label_visibility="collapsed")
        if st.button("✅ Check my answer", type="primary", disabled=pick is None, key="bc_check"):
            ok = item["options"].index(pick) == item["answer"]
            before = sm.p(con.id, step["level"])
            after = sm.update(con.id, step["level"], ok)
            p["cog"] = sm.to_dict()
            bc["result"] = {"ok": ok, "pick": pick, "before": before, "after": after}
            if ok:
                award(p, 10 + 5 * ["remember", "understand", "apply", "analyse"].index(step["level"]),
                      f"{name}-level answer!")
            else:
                save_profile(p)
            st.rerun()
        return

    r = bc["result"]
    if r["ok"]:
        st.success(f"🎉 Correct! **{item['options'][item['answer']]}** — {item['why']}")
    else:
        st.error(f"Not quite — you picked *{r['pick']}*. The answer is **{item['options'][item['answer']]}**.")
        if "explain" not in bc:
            with st.spinner("📖 Let me explain it from your textbook..."):
                res = tutor.ask_stream(f"{item['q']} Why is the answer '{item['options'][item['answer']]}'?",
                                       grade=max(con.grade, 3), subject=con.subject, use_cache=False)
                bc["explain"] = "".join(res["stream"])
        st.markdown(bc["explain"])
    st.caption(f"Mastery of {con.label} · {name}: {int(r['before'] * 100)}% → **{int(r['after'] * 100)}%**")
    if st.button("➡️ Next question", type="primary", key="bc_next"):
        st.session_state.bc = {}
        st.rerun()


# ----------------------------------------------------------------------------
# Learning map + project map
# ----------------------------------------------------------------------------
def learning_map(p: dict):
    from trace_tutor.cognitive import LEVEL_INFO, StudentModel
    graph, lp = cog_assets()
    sm = StudentModel(lp, p.get("cog"))
    st.markdown("### 🗺️ My Learning Map")
    st.caption("Each box is a topic; arrows show what you need first. "
               "⬜ not tried · 🟥 needs work · 🟨 learning · 🟩 mastered")
    touched = sm.touched()
    lines = ['digraph G {', 'rankdir=LR; bgcolor="transparent"; nodesep=0.25; ranksep=0.5;',
             'node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11];']
    for cid, c in graph.concepts.items():
        m = sm.concept_mastery(cid)
        color = "#EEEEEE" if cid not in touched else "#FFB3B3" if m < 0.4 else "#FFE58A" if m < 0.85 else "#A8E6A1"
        lines.append(f'"{cid}" [label="{c.label}\\nGrade {c.grade}' + (f' · {int(m * 100)}%' if cid in touched else '')
                     + f'", fillcolor="{color}"];')
    for b, pres in graph.prereqs.items():
        for a in pres:
            lines.append(f'"{a}" -> "{b}";')
    st.graphviz_chart("\n".join(lines + ["}"]), width="stretch")
    st.markdown("#### My thinking levels")
    level_bars(sm)
    concept_web(p)
    if sm.history:
        st.markdown("#### Recent Brain Check answers")
        for h in reversed(sm.history[-8:]):
            c = graph.concepts.get(h["c"])
            st.markdown(f"{'✅' if h['ok'] else '❌'} {c.label if c else h['c']} · "
                        f"{LEVEL_INFO[h['l']][0]} {LEVEL_INFO[h['l']][1]} → mastery {int(h['p'] * 100)}%")


def concept_web(p: dict):
    """Explore the corpus knowledge graph: a concept, what it links to, where it is taught."""
    tutor = load_tutor()
    kg = tutor.kg
    if kg is None:
        return
    st.markdown("#### 🕸️ Textbook concept web")
    k = kg.stats()
    st.caption(f"Built automatically from your textbooks: {k['concepts']:,} concepts, "
               f"{k['co_occurrence_edges']:,} links. Type a topic to see what it connects to and where it is taught.")
    default = "fraction" if p.get("grade", 6) <= 5 else "magnet"
    q = st.text_input("Topic", value=default, key="kg_topic", label_visibility="collapsed")
    seeds = [t for t in dict.fromkeys(__import__("trace_tutor.rerank_plus", fromlist=["terms"]).terms(q or "")) if t in kg.idf]
    if not seeds:
        st.caption("I couldn't find that word in the textbooks - try another one.")
        return
    seed = max(seeds, key=lambda t: (len(kg.neighbours.get(t, [])) > 0, " " in t, kg.idf[t]))
    nbrs = kg.neighbours.get(seed, [])[:8]
    chs = [c for c, terms_ in kg.chapters.items() if seed in terms_]
    chs.sort(key=lambda c: (int(re.search(r"_g(\d+)", c).group(1)), int(re.search(r"_ch(\d+)", c).group(1))))
    lines = ['digraph W {', 'rankdir=LR; bgcolor="transparent";',
             'node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11];',
             f'"{seed}" [fillcolor="#FFD166", fontsize=14];']
    for n in nbrs:
        lines += [f'"{n}" [fillcolor="#E8F1FF"];', f'"{seed}" -> "{n}" [dir=none, color="#7A9CC6"];']
    for c in chs[:5]:
        g = re.search(r"_g(\d+)", c).group(1)
        title = tutor.chapter_titles.get(c, c).replace('"', "'")
        lines += [f'"{c}" [label="📘 Grade {g}\\n{title}", fillcolor="#E6F7E6"];', f'"{c}" -> "{seed}" [style=dashed, label="teaches"];']
    st.graphviz_chart("\n".join(lines + ["}"]), width="stretch")


ARCH_DOT = """digraph A {
rankdir=LR; bgcolor="transparent"; compound=true;
node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11, fillcolor="#E8F1FF", color="#7A9CC6"];
edge [color="#666666", fontname="Helvetica", fontsize=9];
subgraph cluster_in { label="1 · Multimodal input"; style="rounded,dashed"; color="#999999";
  T [label="Text"]; P [label="Photo → OCR\\n(Tesseract)"]; V [label="Voice → Whisper"]; }
subgraph cluster_ret { label="2 · Grounded retrieval (NCERT Gr 3-8, 4,206 bundles)"; style="rounded,dashed"; color="#999999";
  D [label="Grade & subject\\ndetection"]; H [label="Hybrid search\\nBM25 + MiniLM + RRF"]; R [label="Cross-encoder\\nrerank"];
  S [label="PS-Evidence selector\\n(roles, grade fit,\\nprerequisites)"]; N [label="Neighbour\\nexpansion"];
  KGR [label="Corpus-KG rerank\\n+ MMR (optional)", fillcolor="#F3E8FF"]; CF [label="Mondrian conformal\\nrouter: answer /\\nclarify / refuse", fillcolor="#F3E8FF"]; }
subgraph cluster_fig { label="Textbook figures"; style="rounded,dashed"; color="#999999";
  CL [label="CLIP ViT-B/32\\n+ NCERT adapter", fillcolor="#F3E8FF"]; }
subgraph cluster_gen { label="3 · Answer"; style="rounded,dashed"; color="#999999";
  X [label="Textbook-only\\nextractive"]; G [label="Explain mode\\nLLM on evidence only"]; F [label="Faithfulness gate\\n(semantic support)", fillcolor="#FFF2CC"]; }
subgraph cluster_cog { label="4 · Cognitive-level testing loop"; style="rounded,dashed"; color="#999999";
  Q [label="Bloom-level question\\n(generated + cross-model\\nverified)", fillcolor="#E6F7E6"]; K [label="BKT mastery per\\nconcept × level\\n(fitted on real data)", fillcolor="#E6F7E6"];
  PO [label="Policy: counter-question ↑\\nexplain & retry ↻\\nprerequisite ↓", fillcolor="#E6F7E6"]; KG [label="Knowledge graph\\n(prerequisites)", fillcolor="#E6F7E6"]; }
T -> D; P -> D; V -> D; D -> H -> R -> KGR -> S -> N; R -> CF [style=dashed]; CF -> S [label="chapter", style=dashed];
P -> CL [label="photo match", style=dashed]; N -> CL [label="page figure", style=dashed]; N -> X; N -> G; X -> F; G -> F;
F -> Q [label="topic"]; Q -> K [label="score"]; K -> PO; KG -> PO; PO -> Q [label="next item"]; PO -> G [label="tailored\\nexplanation"];
}"""


def _rjson(name):
    fp = ROOT / "data" / name
    try:
        return json.loads(fp.read_text(encoding="utf-8"))
    except Exception:
        return None


ABL_NAMES = {"B0": "Closed-book LLM", "B1": "BM25 top-3", "A1": "Hybrid (BM25+dense, RRF)",
             "A2": "Hybrid + rerank", "FULL": "Full TRACE (+selector, neighbours)", "EXT": "Textbook-only (no LLM)"}


def _ablation_from_checkpoint():
    """Summarise a still-running ablation from its per-question checkpoint."""
    fp = ROOT / "data/research/ablation_rows.jsonl"
    if not fp.exists():
        return None
    latest = {}
    for line in fp.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            latest[(r["id"], r["variant"])] = r  # duplicates: keep the last
    rows = {v: [] for v in ABL_NAMES}
    for (_, v), r in latest.items():
        rows.setdefault(v, []).append(r)
    ids = set.intersection(*[{r["id"] for r in rs} for rs in rows.values()]) if all(rows.values()) else set()
    if not ids:
        return None
    summary = {}
    for v, rs in rows.items():
        rs = [r for r in rs if r["id"] in ids]
        ins, oos = [r for r in rs if r["in_scope"]], [r for r in rs if not r["in_scope"]]
        ans = [r for r in ins if not r["refused"]]
        summary[v] = {"name": ABL_NAMES.get(v, v),
                      "correct_pct": 100 * sum(r["correct"] for r in ins) / max(len(ins), 1),
                      "answered_pct": 100 * len(ans) / max(len(ins), 1),
                      "support_pct": 100 * (sum(r["support"] for r in ans) / len(ans) if ans and v != "B0" else 0),
                      "declined_oos_pct": 100 * sum(r["refused"] for r in oos) / max(len(oos), 1),
                      "latency_s": sum(r["latency"] for r in rs) / max(len(rs), 1)}
        rows[v] = rs
    first = next(iter(rows.values()))
    return {"model": "ollama:phi3 (run in progress)", "judge": "openai/gpt-oss-120b",
            "n_in_scope": sum(r["in_scope"] for r in first), "n_out_of_scope": sum(not r["in_scope"] for r in first),
            "summary": summary, "rows": rows}


def retrieval_v2_tab(pd):
    ret, clip = _rjson("research/retrieval_eval.json"), _rjson("research/clip_eval.json")
    if not ret and not clip:
        st.info("Run `python scripts/run_retrieval_eval.py` and `python scripts/run_clip_adapter.py` to fill this tab.")
        return
    if ret:
        st.markdown("#### Which retrieval stages find the right chapter?")
        st.caption(f"{ret['n_queries']} silver questions written from the textbook itself (questions and definitions); "
                   "the question's own page is removed from the index, so it must be found from other pages. "
                   "Gold = the chapter. Brackets = 95% bootstrap confidence interval.")
        rows = [{"Variant": v, "Hit@1": m["hit1"][0], "Hit@1 95% CI": f"{m['hit1'][1]}–{m['hit1'][2]}",
                 "Hit@3": m["hit3"][0], "MRR": m["mrr"][0], "Redundancy of top-3": m.get("redundancy3")}
                for v, m in ret["retrieval"].items()]
        df = pd.DataFrame(rows)
        st.bar_chart(df.set_index("Variant")[["Hit@1", "Hit@3"]], stack=False, horizontal=True)
        st.dataframe(df, hide_index=True, width="stretch")
        k = ret["kg"]
        st.markdown(f"**Corpus knowledge graph:** {k['concepts']:,} concepts · {k['co_occurrence_edges']:,} co-occurrence edges · "
                    f"{k['chapter_membership_edges']:,} concept→chapter edges · {k['chapters']} chapters (built from the textbook, no LLM).")
        c = ret["conformal"]
        st.markdown(f"#### Grade-conditional conformal routing (target ≥ {100 * (1 - c['alpha']):.0f}% coverage)")
        st.caption("For each grade separately, the router learns how unsure it may be and returns a *set* of chapters "
                   "that contains the right one with the target probability. 1 chapter → answer; 2–3 → ask "
                   "'did you mean...?'; more → answer from the closest, flagged; nothing relevant → refuse.")
        prow = [{"Grade": g, "Coverage (per-grade)": x["coverage"], "Coverage (one threshold)": x["marginal_coverage"],
                 "Avg. chapters in set": x["set_size"], "Answer %": x["answer"], "Clarify %": x["clarify"],
                 "Broad %": x.get("broad", 0), "Refuse %": x["refuse"]} for g, x in c["per_grade"].items()]
        st.dataframe(pd.DataFrame(prow), hide_index=True, width="stretch")
        rs = c.get("repeated_splits")
        if rs:
            m = st.columns(4)
            m[0].metric("Coverage (20 splits)", f"{rs['coverage_mean']}%")
            m[1].metric("Worst grade, per-grade", f"{rs['worst_grade_mondrian_mean']}%")
            m[2].metric("Worst grade, one threshold", f"{rs['worst_grade_marginal_mean']}%")
            m[3].metric("Off-syllabus refused", f"{c['eval_v2']['out_of_scope_refused']:.0f}%")
    if clip:
        st.markdown("#### Textbook figures: CLIP + NCERT adapter")
        st.caption(f"{clip['n_figures']:,} figures re-extracted from the NCERT PDFs with weak captions (nearby text). "
                   f"Tested on {clip['test_chapters']} chapters never seen in training.")
        rows = []
        for task in clip["zero-shot CLIP"]:
            for met, z in clip["zero-shot CLIP"][task].items():
                a = clip["CLIP + adapter"][task][met]
                rows.append({"Task": task, "Metric": met, "Zero-shot CLIP": z[0], "+ Adapter": a[0],
                             "Adapter 95% CI": f"{a[1]}–{a[2]}"})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def research_dashboard():
    import pandas as pd
    st.markdown("### 📊 Research Dashboard")
    st.caption("Everything behind TRACE-Tutor: question, architecture, literature, ablations, "
               "cognitive-testing experiments, findings and limitations. All numbers are produced by scripts in this repo.")
    abl, cog, loc = _rjson("research/ablations.json"), _rjson("cognitive/results.json"), _rjson("research/local_models.json")
    if not abl:
        abl = _ablation_from_checkpoint()

    # headline metrics
    k = st.columns(4)
    if abl:
        f = abl["summary"]["FULL"]
        k[0].metric("Full TRACE correct", f"{f['correct_pct']:.0f}%",
                    f"{f['correct_pct'] - abl['summary']['B0']['correct_pct']:+.0f} vs LLM alone")
        k[1].metric("Off-syllabus declined", f"{f['declined_oos_pct']:.0f}%",
                    f"{f['declined_oos_pct'] - abl['summary']['B0']['declined_oos_pct']:+.0f} vs LLM alone")
        k[2].metric("Textbook support", f"{f['support_pct']:.0f}%")
    if cog:
        pol = cog["policy"]["grade_5"]
        k[3].metric("Adaptive loop: estimate error", f"{pol['adaptive']['estimate_error']:.2f}",
                    f"{pol['adaptive']['estimate_error'] - pol['fixed_order']['estimate_error']:+.2f} vs fixed",
                    delta_color="inverse")

    t = st.tabs(["🎯 Overview", "📚 Literature", "🧪 RAG ablations", "🧠 Cognitive testing",
                 "🤖 Models", "🧭 Retrieval v2", "✅ Findings & limits"])

    with t[0]:
        st.markdown("#### Research questions")
        st.markdown(
            "1. **Grounding:** can a tutor for NCERT Grades 3-8 answer *only* from the textbook — correctly, "
            "age-appropriately, and refuse what the syllabus does not cover?\n"
            "2. **Cognitive-level testing:** can it measure each student's thinking level per topic "
            "(Bloom: remember → understand → apply → analyse) and adapt — counter-questions when right, "
            "explanation + retry when wrong, prerequisite when stuck?\n"
            "3. **Data:** without real students yet, can real public learning data plus synthetic students "
            "(simulator vs GAN) evaluate the loop credibly?")
        st.markdown("#### Contributions")
        st.markdown(
            "- Textbook-grounded RAG pipeline with PS-Evidence selection, neighbour expansion and a semantic faithfulness gate\n"
            "- Two answer modes: generative (evidence-only) and fully extractive (no LLM)\n"
            "- Bloom-level × BKT mastery over an NCERT prerequisite graph, with an explainable adaptive policy\n"
            "- Bloom-level parameters fitted from ~890k real student answers (ASSISTments)\n"
            "- Synthetic-student comparison: interpretable BKT simulator vs sequence GAN, scored on held-out real data\n"
            "- Child-facing app: multimodal input, picture answers, gamification, learning map")
        st.markdown("#### Architecture")
        st.graphviz_chart(ARCH_DOT, width="stretch")
        st.markdown("#### Plan")
        st.markdown(
            "| Phase | What | Status |\n|---|---|---|\n"
            "| 1 | NCERT corpus (Maths + Science, Gr 3-8) → 4,206 evidence bundles | ✅ |\n"
            "| 2 | Grounded RAG + faithfulness gate | ✅ |\n"
            "| 3 | Child app: XP, badges, streaks, quizzes, read-aloud | ✅ |\n"
            "| 4 | Multimodal input (text + photo + voice), picture answers | ✅ |\n"
            "| 5 | Cognitive-level testing loop + learning map | ✅ |\n"
            "| 6 | Real-data knowledge tracing, synthetic students, ablations | ✅ |\n"
            "| 7 | Pilot with real students (pre/post), human rating of question levels | ⏳ next |\n"
            "| 8 | Pre-primary (3-6 yrs) play-based version, Holistic Progress Card mapping | 🔭 future |")

    with t[1]:
        st.markdown("#### What research already exists — and the gap")
        st.markdown(
            "| Area | State of the art | Gap TRACE targets |\n|---|---|---|\n"
            "| Adaptive testing for young children | Single-skill CATs (vocabulary, early literacy, motor); picture/audio tablet tests reliable | No adaptive test by **cognitive level** for under-8s |\n"
            "| Knowledge tracing & mastery | BKT (1994), DKT (2015), graph KT, ALEKS; field gains ≈0.1-0.2 SD | Mastery tracked per **Bloom level**, not just per skill |\n"
            "| LLM question generation | Can target Bloom levels incl. NCERT (Maity 2024); weaker at high levels | Generation **grounded in textbook + cross-model verified** |\n"
            "| Socratic AI tutors | Plain GPT-4 harmed exam scores (−17%); guarded tutors help (Bastani, PNAS 2025) | Counter-question loop for **school children**, none tested below secondary |\n"
            "| India | Mindspark +0.37 SD maths (AER 2019); TaRL; NCERT QA datasets | No NCERT tutor that **assesses cognitive level** and adapts |")
        st.caption("Novelty is the combination: textbook-grounded answers + Bloom-level mastery over a prerequisite graph "
                   "+ counter-question loop, on NCERT. Claims worded 'to our knowledge'.")
        lit = ROOT / "data/research/literature_review.md"
        if lit.exists():
            txt = lit.read_text(encoding="utf-8")
            st.download_button("⬇️ Download full literature review (with citations)", txt,
                               file_name="TRACE_literature_review.md")
            with st.expander("Read the full literature review"):
                st.markdown(txt)

    with t[2]:
        st.markdown("#### Which parts of the pipeline matter?")
        if not abl:
            st.info("Run `python scripts/run_rag_ablations.py` to produce ablation results.")
        else:
            st.caption(f"{abl['n_in_scope']} in-syllabus + {abl['n_out_of_scope']} out-of-syllabus questions · "
                       f"answer model `{abl['model']}` · independent judge `{abl['judge']}`")
            df = pd.DataFrame([{"Variant": f"{v} · {d['name']}", "Correct %": d["correct_pct"],
                                "Answered %": d["answered_pct"], "Textbook support %": d["support_pct"],
                                "Off-syllabus declined %": d["declined_oos_pct"], "Latency (s)": d["latency_s"]}
                               for v, d in abl["summary"].items()])
            st.dataframe(df.round(1), hide_index=True, width="stretch")
            c1, c2 = st.columns(2)
            c1.markdown("**Correct answers (%)**")
            c1.bar_chart(df.set_index("Variant")["Correct %"], horizontal=True)
            c2.markdown("**Off-syllabus questions declined (%)**")
            c2.bar_chart(df.set_index("Variant")["Off-syllabus declined %"], horizontal=True)
            st.markdown("**Textbook support of answers (%)** — share of sentences backed by retrieved pages")
            st.bar_chart(df.set_index("Variant")["Textbook support %"], horizontal=True)
            with st.expander("Per-question results"):
                v = st.selectbox("Variant", list(abl["rows"]), format_func=lambda x: f"{x} · {abl['summary'][x]['name']}")
                st.dataframe(pd.DataFrame(abl["rows"][v])[["q", "in_scope", "grade", "subject", "refused",
                                                           "correct", "support", "latency"]].round(2),
                             hide_index=True, width="stretch")

    with t[3]:
        if not cog:
            st.info("Run `python scripts/run_cognitive_experiments.py`.")
        else:
            st.markdown("#### 1 · Knowledge tracing on real student data")
            st.dataframe(pd.DataFrame([{"Dataset": k_, "Students": d["students_train"], "Answers": d["answers_train"],
                                        "Skills": d["skills_fitted"], "Test AUC": d["bkt_test"]["auc"],
                                        "RMSE": d["bkt_test"]["rmse"], "Accuracy": d["bkt_test"]["accuracy"]}
                                       for k_, d in cog["datasets"].items()]).round(3), hide_index=True, width="stretch")
            st.markdown("#### 2 · Bloom-level parameters (from real skill difficulty)")
            lv = pd.DataFrame(cog["level_params"]).T[["mean_correct", "p_init", "p_learn", "p_guess", "p_slip"]]
            st.bar_chart(lv[["mean_correct", "p_init", "p_learn"]], stack=False)
            st.caption("Assumption to validate with children: higher Bloom level behaves like a harder skill.")
            st.markdown("#### 3 · Synthetic students: simulator vs GAN (vs held-out real data)")
            f = cog["fidelity"]
            fd = pd.DataFrame({n: {"Accuracy gap ↓": f[k_]["accuracy_gap"], "Learning-curve error ↓": f[k_]["learning_curve_mae"],
                                   "Discriminator acc (0.5 ideal)": f[k_]["discriminator_accuracy"],
                                   "Train-synthetic → test-real AUC ↑": f["tstr_auc"]["real_train" if k_ == "real_vs_real(train)" else k_]}
                               for n, k_ in [("Real data (reference)", "real_vs_real(train)"),
                                             ("BKT simulator", "bkt_simulator"), ("Sequence GAN", "gan")]}).T
            st.dataframe(fd.round(3), width="stretch")
            gl = pd.DataFrame(f["gan_training_log"]).set_index("step")
            st.markdown("GAN training (WGAN-GP losses)")
            st.line_chart(gl)
            st.markdown("#### 4 · Adaptive loop vs fixed and random quizzing (300 simulated students × 40 questions)")
            for g, d in cog["policy"].items():
                pdf = pd.DataFrame({p_: {"True mastery gain ↑": d[p_]["true_mastery_gain"],
                                         "Estimate error ↓": d[p_]["estimate_error"]}
                                    for p_ in ("adaptive", "fixed_order", "random")}).T
                st.markdown(f"**{g.replace('_', ' ').title()}**")
                c1, c2 = st.columns(2)
                c1.bar_chart(pdf["True mastery gain ↑"])
                c2.bar_chart(pdf["Estimate error ↓"])
            st.caption("Simulation evidence: shows the loop behaves as designed, not that children learn more.")

    with t[4]:
        st.markdown("#### Answer models")
        if loc:
            st.dataframe(pd.DataFrame(loc["models"]), hide_index=True, width="stretch")
            st.caption(loc["note"] + f" · phi3 median first word {loc['phi3_latency']['median_first_word_s']}s, "
                       f"total {loc['phi3_latency']['median_total_s']}s")
        st.markdown("- **Local (offline):** phi3 answers, llama3.2 independently verifies quiz questions.\n"
                    "- **Hosted (deployed link):** an open-weights model (Qwen) via Groq, fed only the selected NCERT "
                    "evidence; same faithfulness gate. Judge for ablations: a different, larger model.\n"
                    "- **Textbook-only mode:** no language model at all — verbatim NCERT sentences.")

    with t[5]:
        retrieval_v2_tab(pd)

    with t[6]:
        st.markdown("#### Findings")
        st.markdown(
            "- Grounding trade-off (ablations, phi3, answer-key scoring): the LLM alone was correct on 93% of easy "
            "in-syllabus questions but answered 100% of off-syllabus ones and nothing was traceable to the textbook. "
            "Full TRACE: 83% correct, 100% of off-syllabus questions declined, 69% of answer sentences backed by NCERT pages.\n"
            "- Each stage matters: rerank alone made the model refuse or drift more (67%); the PS-Evidence selector + "
            "neighbour expansion recovered accuracy (83%) while keeping 100% refusal of off-syllabus questions.\n"
            "- Textbook-only quoting is fully faithful (100% support) but only 37% complete answers - verbatim sentences "
            "rarely contain the whole explanation.\n"
            "- Retrieval quality is the main lever: weak answers trace back to pages without a clean definition.\n"
            "- Real data: BKT reaches test AUC ≈0.70-0.75 on ASSISTments, typical for this model family.\n"
            "- Synthetic data: the sequence GAN matched held-out real data far more closely than the simple simulator.\n"
            "- The adaptive loop estimated student knowledge with ~25% lower error than fixed or random quizzing in simulation.\n"
            "- Retrieval v2 (720 leakage-controlled silver questions): the cross-encoder is the one stage with a significant "
            "gain (chapter Hit@1 52% → 61%). The corpus knowledge graph (5.7k concepts) and MMR give no significant accuracy "
            "change; MMR makes the top-3 pages 7% less repetitive at no cost. Both stay optional.\n"
            "- Grade-conditional conformal routing keeps its promise: 92% coverage at a 90% target over 20 random splits, "
            "and the weakest grade gets 84.5% vs 79.1% with one shared threshold. The price is large chapter sets "
            "(the chapter guess is right only 57% of the time), which the app turns into 'did you mean...?' buttons.\n"
            "- Textbook figures: 2,462 figures re-extracted from the PDFs. A small low-rank CLIP adapter trained on "
            "figure-caption and figure-page pairs finds a photo's chapter better on unseen chapters "
            "(Hit@10 38% → 47%), while caption ↔ figure search stays at zero-shot level.")
        st.markdown("#### Limitations (honest)")
        st.markdown(
            "- No real-student learning study yet — simulation and offline evaluation only.\n"
            "- Bloom level of generated questions is verified by a model, not yet by human raters.\n"
            "- Real data is US middle-school maths; Bloom mapping via difficulty is an assumption.\n"
            "- Corpus covers Grades 3-8 English NCERT; no pre-primary, no Indian languages yet.\n"
            "- Small evaluation set (36 questions); LLM-as-judge can err.\n"
            "- Silver questions come from the textbook itself (chapter-level gold), not from children; "
            "figure captions are weak (nearby text), so CLIP numbers are lower bounds.\n"
            "- Conformal coverage is marginal per grade, not per question; the guarantee assumes future questions "
            "look like the calibration questions.")
        st.markdown("#### Next steps")
        st.markdown("1. Pilot: 15-20 students, pre/post test, Brain Check vs plain quiz\n"
                    "2. Two teachers rate question Bloom levels (inter-rater agreement)\n"
                    "3. Pre-primary play-based picture/voice version mapped to the Holistic Progress Card\n"
                    "4. Hindi and regional-language corpus")
        reps = [ROOT / "reports/rag_ablations.md", ROOT / "reports/cognitive_experiments.md",
                ROOT / "reports/retrieval_eval.md", ROOT / "reports/clip_adapter.md"]
        for rp in reps:
            if rp.exists():
                st.download_button(f"⬇️ {rp.name}", rp.read_text(encoding="utf-8"), file_name=rp.name, key=f"dl_{rp.name}")


def pin_gate() -> bool:
    """When TRACE_TUTOR_PIN is set (shared link), ask for it once per session."""
    import hmac
    import os
    pin = os.environ.get("TRACE_TUTOR_PIN", "").strip()
    if not pin or st.session_state.get("unlocked"):
        return True
    st.markdown('<p class="hero">🎓 TRACE-Tutor</p>', unsafe_allow_html=True)
    st.markdown('<p class="sub">This is a private preview. Please enter the PIN you were given.</p>',
                unsafe_allow_html=True)
    tries = st.session_state.get("pin_tries", 0)
    if tries >= 5:
        st.error("Too many wrong tries. Close this tab and open the link again.")
        return False
    with st.form("pin"):
        entered = st.text_input("PIN", type="password", max_chars=32)
        if st.form_submit_button("Unlock 🔓", type="primary"):
            if hmac.compare_digest(entered.strip(), pin):
                st.session_state.unlocked = True
                st.rerun()
            else:
                st.session_state.pin_tries = tries + 1
                time.sleep(2)  # slow down guessing
                st.error("That PIN isn't right.")
    return False


def main():
    if not pin_gate():
        return
    if "profile" not in st.session_state:
        onboarding()
        return
    p = st.session_state.profile
    st.session_state.setdefault("messages", [])
    tutor = load_tutor()
    sidebar(p)

    cel = st.session_state.pop("celebrate", None)
    if cel:
        st.balloons()
        if cel != "balloons":
            st.success(f"🎉 {cel}")

    st.markdown(f'<p class="hero">Hi {p["name"]}! {p["avatar"]}</p>', unsafe_allow_html=True)
    st.markdown('<p class="sub">Ask me anything from your Maths or Science book. '
                'Earn XP, keep your streak alive, and collect every badge!</p>', unsafe_allow_html=True)

    if not engine_ok() and not textbook_forced():
        st.warning("📖 Explain mode is off, so answers are quoted from the textbook. "
                 + ("The app owner needs to add the AI key in the app settings." if hosted()
                    else "Start the Ollama app, then refresh this page."))

    st.session_state.setdefault("page", "💬 Ask")
    page = st.segmented_control("Go to", ["💬 Ask", "🧠 Brain Check", "🗺️ My Map", "📊 Research"],
                                key="page", label_visibility="collapsed") or "💬 Ask"
    if page == "🧠 Brain Check":
        brain_check(tutor, p)
        return
    if page == "🗺️ My Map":
        learning_map(p)
        return
    if page == "📊 Research":
        research_dashboard()
        return

    msgs = st.session_state.messages
    if not msgs:
        st.markdown("#### ✨ Try one of these")
        pool = SURPRISE["Science"][:3] + SURPRISE["Mathematics"][:3]
        cols = st.columns(3)
        for i, q in enumerate(pool):
            if cols[i % 3].button(q, key=f"starter_{i}", width="stretch"):
                st.session_state.pending = {"text": q, "display": q}
                st.rerun()

    last_assistant = max((i for i, m in enumerate(msgs) if m["role"] == "assistant"), default=-1)
    for i, m in enumerate(msgs):
        if m["role"] == "user":
            with st.chat_message("user", avatar=p["avatar"]):
                if m.get("image"):
                    st.image(m["image"], width=220)
                st.markdown(m["content"])
        else:
            with st.chat_message("assistant", avatar="🎓"):
                st.markdown(m["content"])
                if m.get("diagram"):
                    st.graphviz_chart(m["diagram"])
                render_assistant_extras(m, i, p, is_last=(i == last_assistant))

    c1, _ = st.columns([1, 4])
    if c1.button("🎲 Surprise me!", key="surprise", width="stretch", help="Get a random question to explore"):
        subj = random.choice(list(SURPRISE))
        q = random.choice(SURPRISE[subj])
        st.session_state.pending = {"text": q, "display": f"🎲 {q}"}
        st.rerun()

    voice = voice_available()
    val = st.chat_input("Type a question · 📎 add a photo" + (" · 🎤 or just say it" if voice else ""),
                        accept_file=True, file_type=["png", "jpg", "jpeg", "webp"], accept_audio=voice,
                        key="ask_box")
    pending = st.session_state.pop("pending", None)
    if val:
        pending = combine_inputs(val) or pending
    if pending:
        forced = {"grade": pending["grade"], "subject": pending["subject"]} if "grade" in pending else None
        answer_question(tutor, p, pending["text"], pending["display"], forced,
                        topic=pending.get("topic"), use_cache=not pending.get("nocache"),
                        image=pending.get("image"), chapter=pending.get("chapter"))

main()
