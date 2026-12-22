"""Drive the real Streamlit app headlessly (AppTest) through every page and the v2 buttons.

Run: python tests/test_app_ui.py        (uses Textbook-only mode so it needs no LLM)
     python tests/test_app_ui.py --explain   (also one Explain-mode answer via the configured LLM)
"""
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.modules["_asyncio"] = None  # Windows/Py3.13 torch+asyncio crash workaround
os.chdir(ROOT)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
os.environ.pop("TRACE_TUTOR_PIN", None)
from streamlit.testing.v1 import AppTest  # noqa: E402

NAME = "UiTestBot"
OK = []


def check(name, cond, info=""):
    print(("ok    " if cond else "FAIL  ") + name, info)
    if not cond:
        sys.exit(1)
    OK.append(name)


def no_exc(at, where):
    check(f"no exception: {where}", not at.exception, str([e.value for e in at.exception])[:600])


def last_meta(at):
    msgs = [m for m in at.session_state["messages"] if m["role"] == "assistant"]
    return msgs[-1]["meta"] if msgs else None, msgs[-1]["content"] if msgs else ""


def ask(at, text, **extra):
    at.session_state["pending"] = {"text": text, "display": text, **extra}
    t0 = time.time()
    at.run()
    return time.time() - t0


def main():
    explain = "--explain" in sys.argv
    at = AppTest.from_file(str(ROOT / "app_smart.py"), default_timeout=900)
    at.run()
    no_exc(at, "first load")
    at.text_input[0].input(NAME)
    at.button[0].click().run()
    no_exc(at, "onboarding")
    check("profile created", "profile" in at.session_state)

    # research toggles exist and default from config
    toggles = {t.key: t.value for t in at.toggle}
    check("research toggles in sidebar", {"feat_conformal", "feat_figures", "feat_kg", "feat_mmr"} <= set(toggles), str(toggles))
    check("defaults: conformal+figures on, kg+mmr off",
          toggles["feat_conformal"] and toggles["feat_figures"] and not toggles["feat_kg"] and not toggles["feat_mmr"])

    at.session_state["answer_mode"] = "textbook"
    secs = ask(at, "What is photosynthesis?")
    no_exc(at, "ask (textbook mode)")
    meta, content = last_meta(at)
    check("answer has textbook sources", meta and meta["n_sources"] > 0, f"{secs:.0f}s")
    check("figures attached when pages have figures", "figures" in meta, str(len(meta.get("figures", []))))
    check("conformal route attached", "route" in meta, str(meta.get("route", {}).get("action")))

    # find a question the router wants to clarify, then press a chapter button
    clarified = False
    for q in ["What is a shadow?", "How do we measure length?", "What are the states of water?",
              "What is a magnet?", "How do plants grow?", "What is a pattern?"]:
        ask(at, q)
        no_exc(at, f"ask '{q}'")
        meta, _ = last_meta(at)
        r = meta.get("route") or {}
        if r.get("action") == "clarify" and r.get("options"):
            btns = [b for b in at.button if b.key and b.key.startswith("ch_")]
            check("clarify buttons rendered", len(btns) == len(r["options"]), f"{q} -> {[o[1] for o in r['options']]}")
            btns[0].click().run()
            no_exc(at, "clarify button -> re-answer in chosen chapter")
            meta2, _ = last_meta(at)
            check("answer restricted to chosen chapter", meta2.get("chapter") == r["options"][0][1], meta2.get("chapter"))
            clarified = True
            break
    check("a clarify case was exercised", clarified)

    # KG + MMR switched on still answers
    at.session_state["feat_kg"] = True
    at.session_state["feat_mmr"] = True
    ask(at, "Why do we need to separate substances?")
    no_exc(at, "ask with KG + MMR on")
    check("KG+MMR answer has sources", last_meta(at)[0]["n_sources"] > 0)
    at.session_state["feat_kg"] = False
    at.session_state["feat_mmr"] = False

    if explain:
        at.session_state["answer_mode"] = "explain"
        secs = ask(at, "Why do magnets attract iron?")
        no_exc(at, "ask (explain mode)")
        meta, content = last_meta(at)
        check("explain answer written", len(content) > 60 and meta["n_sources"] > 0, f"{secs:.0f}s")

    for page in ["🗺️ My Map", "🧠 Brain Check", "📊 Research", "💬 Ask"]:
        at.session_state["page"] = page
        at.run()
        no_exc(at, f"page {page}")
        if page == "🗺️ My Map":
            check("concept web rendered", any("concept web" in (m.value or "") for m in at.markdown))
            at.text_input(key="kg_topic").input("evaporation").run()
            no_exc(at, "concept web search")
        if page == "📊 Research":
            labels = [t.label for t in at.tabs]
            check("Retrieval v2 tab present", "🧭 Retrieval v2" in labels, str(labels))
            check("dashboard tables render", len(at.dataframe) >= 3, f"{len(at.dataframe)} tables")
    print(f"\nALL {len(OK)} UI CHECKS PASSED")


if __name__ == "__main__":
    try:
        main()
    finally:
        for f in (ROOT / "data/profiles").glob(f"{NAME.lower()}*"):
            f.unlink()
