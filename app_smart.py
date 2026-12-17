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


def photo_and_voice():
    import importlib.util
    voice = importlib.util.find_spec("whisper") is not None  # not installed on the free cloud host
    title = "📸 Snap a question  ·  🎤 Say it out loud" if voice else "📸 Snap a question"
    with st.expander(title):
        c1, c2 = st.columns(2) if voice else (st.container(), None)
        with c1:
            img = st.file_uploader("Photo of a question", type=["png", "jpg", "jpeg", "webp"], key="photo")
            if img is not None and st.session_state.get("photo_id") != img.file_id:
                with st.spinner("Reading your photo..."):
                    try:
                        st.session_state.draft = read_photo(img.getvalue())
                    except Exception as e:
                        st.session_state.draft = ""
                        st.error(f"Couldn't read that photo ({e}).")
                st.session_state.photo_id = img.file_id
                if not st.session_state.draft:
                    st.warning("I couldn't find any words. Try a sharper, closer photo with good light.")
        if voice:
          with c2:
            rec = st.audio_input("Record your question", key="voice")
            if rec is not None and st.session_state.get("voice_id") != hash(rec.getvalue()):
                with st.spinner("Listening..."):
                    try:
                        st.session_state.draft = hear(rec.getvalue())
                    except Exception as e:
                        st.session_state.draft = ""
                        st.error(f"Couldn't hear that ({e}).")
                st.session_state.voice_id = hash(rec.getvalue())
                if not st.session_state.draft:
                    st.warning("I didn't catch that — try again a little louder?")
        if st.session_state.get("draft"):
            q = st.text_area("Here's what I got — fix anything that's wrong:", st.session_state.draft,
                             key=f"draft_box_{hash(st.session_state.draft)}")
            if st.button("🚀 Ask this", type="primary"):
                st.session_state.pending = {"text": q.strip(), "display": q.strip()}
                st.session_state.draft = ""
                st.rerun()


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
        if not textbook_forced() and engine_ok():
            st.radio("Answer style", ["explain", "textbook"], key="answer_mode", horizontal=True,
                     format_func=lambda m: {"explain": "🧠 Explain", "textbook": "📖 Textbook only"}[m],
                     help="Textbook only = exact sentences from NCERT, no AI writing")
        else:
            st.caption("📖 Textbook-only mode: every answer is quoted straight from NCERT.")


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
        c = st.columns([1.1, 1.1, 1.1, 1])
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


def answer_question(tutor, p: dict, text: str, display: str, forced=None, topic=None, use_cache=True):
    """Answer `text`. `topic` = the original question when this is a follow-up,
    so later follow-ups/quizzes build on the topic, not on nested templates."""
    with st.chat_message("user", avatar=p["avatar"]):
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
        with st.spinner("📖 Opening your textbook..."):
            result = tutor.ask_stream(text, grade=grade, subject=subject, use_cache=use_cache,
                                      extractive=answer_mode() == "textbook")
        hint = st.empty()
        if result["evidence"] and not result.get("cached") and not result.get("extractive"):
            top = result["evidence"][0]
            hint.info(f"📖 **Found it** in {source_label(top)} — writing your answer ✍️\n\n"
                      f"> {clean(top.text, 240)}")
        full = st.write_stream(result["stream"])
        hint.empty()
        if isinstance(full, list):
            full = "".join(str(x) for x in full)
        result = tutor.finish(result, full)

    ev = result["evidence"]
    meta = {"question": topic or text, "grade": grade, "subject": subject, "ahead": ahead,
            "secs": time.time() - t0, "cached": result.get("cached", False),
            "support": result.get("support", 0.0), "n_sources": len(ev),
            "sources": [{"label": source_label(b), "text": clean(b.text)} for b in ev],
            "evidence_texts": [b.text for b in ev], "key": f"a{time.time_ns()}",
            "extractive": bool(result.get("extractive"))}
    st.session_state.messages.append({"role": "user", "content": display})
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
                st.markdown(m["content"])
        else:
            with st.chat_message("assistant", avatar="🎓"):
                st.markdown(m["content"])
                render_assistant_extras(m, i, p, is_last=(i == last_assistant))

    photo_and_voice()
    c1, _ = st.columns([1, 4])
    if c1.button("🎲 Surprise me!", key="surprise", width="stretch", help="Get a random question to explore"):
        subj = random.choice(list(SURPRISE))
        q = random.choice(SURPRISE[subj])
        st.session_state.pending = {"text": q, "display": f"🎲 {q}"}
        st.rerun()

    typed = st.chat_input("Ask a question… e.g. Why do plants need sunlight?")
    pending = st.session_state.pop("pending", None)
    if typed and typed.strip():
        pending = {"text": typed.strip(), "display": typed.strip()}
    if pending:
        forced = {"grade": pending["grade"], "subject": pending["subject"]} if "grade" in pending else None
        answer_question(tutor, p, pending["text"], pending["display"], forced,
                        topic=pending.get("topic"), use_cache=not pending.get("nocache"))


main()
