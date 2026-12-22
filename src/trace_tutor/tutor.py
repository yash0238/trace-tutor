"""
Main TRACE-Tutor interface.

Orchestrates the complete pipeline: retrieval → selection → generation → verification.
Includes semantic caching for 10-20x speedup on similar questions.
"""

import json
import logging
import os
import re
from pathlib import Path
from typing import List, Optional, Dict

_REPO = Path(__file__).resolve().parents[2]
import yaml
import time

from trace_tutor.schema import Evidence, Query, Answer
from trace_tutor.ingestion import BundleBuilder
from trace_tutor.retrieval import HybridRetriever, Reranker
from trace_tutor.graph import PrerequisiteGraph
from trace_tutor.selection import PSEvidenceSelector, SelectionConfig
from trace_tutor.generation import GroundedGenerator, GenerationConfig
from trace_tutor.semantic_cache import SemanticCache
from trace_tutor.faithfulness_gate import FaithfulnessGate, apply_faithfulness_gate
from trace_tutor.clarification_agent import check_and_clarify, DialogueManager
from trace_tutor.multimodal_retriever import MultimodalRetriever, MMRSelector
from trace_tutor.image_understanding import CLIPImageEncoder
from trace_tutor.audio_processor import SpeechToText, TextToSpeech
from trace_tutor.advanced_retrieval import (
    LateInteractionRetriever,
    DifficultyAwareReranker,
    BanditFusionOptimizer
)


logger = logging.getLogger(__name__)


class TRACETutor:
    """
    Complete TRACE-Tutor system.
    
    Combines curriculum-grounded retrieval, role-constrained selection,
    and verified answer generation.
    """
    
    def __init__(
        self,
        config_path: str = "configs/study.yaml",
        bundles_path: Optional[str] = None,
        graph_path: Optional[str] = None
    ):
        """
        Initialize TRACE-Tutor.
        
        Args:
            config_path: Path to configuration YAML
            bundles_path: Path to evidence bundles JSONL (optional)
            graph_path: Path to prerequisite graph JSONL (optional)
        """
        logger.info("Initializing TRACE-Tutor...")
        
        # Load configuration
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        # Load evidence bundles
        if bundles_path:
            self.bundles = BundleBuilder.load_bundles(bundles_path)
            logger.info(f"Loaded {len(self.bundles)} evidence bundles")
        else:
            self.bundles = []
            logger.warning("No bundles loaded - run build_corpus.py first")
        
        # Initialize components
        self._init_retriever()
        self._init_graph(graph_path)
        self._init_selector()
        self._init_generator()
        
        # Initialize semantic cache for performance
        cache_config = self.config.get("cache", {})
        self.semantic_cache = SemanticCache(
            cache_dir=cache_config.get("dir", "data/cache"),
            similarity_threshold=cache_config.get("similarity_threshold", 0.92),
            max_cache_size=cache_config.get("max_size", 1000)
        )
        
        # Initialize multimodal components (LAZY LOADING for performance)
        multimodal_config = self.config.get("multimodal", {})
        self._multimodal_enabled = multimodal_config.get("enabled", True)
        self._multimodal_config = multimodal_config
        
        # Don't load heavy models until actually needed
        self._clip_encoder = None
        self._multimodal_retriever = None
        self._stt = None
        self._tts = None
        
        # Initialize advanced components
        self.faithfulness_gate = FaithfulnessGate(threshold=0.7)
        if self.retriever is not None:
            self.faithfulness_gate.encoder = self.retriever.encoder
        self.dialogue_manager = DialogueManager()
        
        advanced_config = self.config.get("advanced_retrieval", {})
        if advanced_config.get("use_bandit_fusion", False):
            self.bandit_optimizer = BanditFusionOptimizer(learning_rate=0.1)
            weights_path = advanced_config.get("bandit_weights_path", "data/cache/bandit_weights.json")
            if Path(weights_path).exists():
                self.bandit_optimizer.load_weights(weights_path)
        else:
            self.bandit_optimizer = None
        
        logger.info("TRACE-Tutor ready (multimodal: lazy loading)")
    
    @property
    def clip_encoder(self):
        """Lazy load CLIP encoder only when needed."""
        if self._clip_encoder is None and self._multimodal_enabled:
            logger.info("Loading CLIP encoder (one-time initialization)...")
            self._clip_encoder = CLIPImageEncoder(
                model_name=self._multimodal_config.get("clip", {}).get("model", "sentence-transformers/clip-ViT-B-32-multilingual-v1"),
                device=self.config.get("hardware", {}).get("device", "cpu")
            )
        return self._clip_encoder
    
    @property
    def multimodal_retriever(self):
        """Lazy load multimodal retriever only when needed."""
        if self._multimodal_retriever is None and self._multimodal_enabled:
            logger.info("Initializing multimodal retriever...")
            self._multimodal_retriever = MultimodalRetriever(
                text_retriever=self.retriever,
                clip_encoder=self.clip_encoder,
                modality_weights=self._multimodal_config.get("weights", {"text": 0.5, "image": 0.3, "audio": 0.2})
            )
        return self._multimodal_retriever
    
    @property
    def stt(self):
        """Lazy load speech-to-text only when needed."""
        if self._stt is None and self._multimodal_enabled:
            logger.info("Loading Whisper STT (one-time initialization)...")
            self._stt = SpeechToText(
                model_size=self._multimodal_config.get("whisper", {}).get("model_size", "base"),
                device=self.config.get("hardware", {}).get("device", "cpu")
            )
        return self._stt
    
    @property
    def tts(self):
        """Lazy load text-to-speech only when needed."""
        if self._tts is None and self._multimodal_enabled:
            self._tts = TextToSpeech(
                default_lang=self._multimodal_config.get("tts", {}).get("default_language", "en")
            )
        return self._tts
    
    def _init_retriever(self):
        """Initialize hybrid retriever."""
        if not self.bundles:
            self.retriever = None
            return
        
        retrieval_config = self.config.get("retrieval", {})
        
        self.retriever = HybridRetriever(
            evidence_bundles=self.bundles,
            dense_model=retrieval_config.get("dense", {}).get("model", "sentence-transformers/all-MiniLM-L6-v2"),
            cache_dir=self.config.get("hardware", {}).get("cache_dir"),
            device=self.config.get("hardware", {}).get("device", "cpu")
        )
        
        # Initialize reranker if enabled
        if retrieval_config.get("reranker", {}).get("enabled", True):
            self.reranker = Reranker(
                model_name=retrieval_config["reranker"].get("model", "cross-encoder/ms-marco-MiniLM-L6-v2"),
                device=self.config.get("hardware", {}).get("device", "cpu")
            )
        else:
            self.reranker = None
    
    def _init_graph(self, graph_path: Optional[str]):
        """Initialize prerequisite graph."""
        if graph_path and Path(graph_path).exists():
            self.graph = PrerequisiteGraph.load(graph_path)
        elif self.config.get("prerequisite", {}).get("enabled"):
            graph_file = self.config["prerequisite"].get("graph_file")
            if graph_file and Path(graph_file).exists():
                self.graph = PrerequisiteGraph.load(graph_file)
            else:
                logger.warning("Prerequisite graph not found - using empty graph")
                self.graph = PrerequisiteGraph()
        else:
            self.graph = PrerequisiteGraph()
    
    def _init_selector(self):
        """Initialize PS-Evidence selector."""
        selection_config = self.config.get("selection", {})
        
        self.selector = PSEvidenceSelector(
            config=SelectionConfig(
                max_bundles=selection_config.get("max_bundles", 3),
                token_budget=selection_config.get("token_budget", 420),
                relevance_weight=selection_config.get("weights", {}).get("relevance", 1.0),
                role_coverage_weight=selection_config.get("weights", {}).get("role_coverage", 0.3),
                grade_fit_weight=selection_config.get("weights", {}).get("grade_fit", 0.2),
                prerequisite_value_weight=selection_config.get("weights", {}).get("prerequisite_value", 0.15),
                redundancy_penalty=selection_config.get("weights", {}).get("redundancy_penalty", 0.1),
                length_penalty=selection_config.get("weights", {}).get("length_penalty", 0.15),
                require_role_coverage=selection_config.get("require_role_coverage", True)
            )
        )
    
    def _init_generator(self):
        """Initialize answer generator."""
        gen_config = self.config.get("generation", {})
        
        self.generator = GroundedGenerator(
            config=GenerationConfig(
                # Env overrides let the cloud deployment use a hosted model
                # without changing the research config (local default: ollama/phi3)
                provider=os.environ.get("LLM_PROVIDER", gen_config.get("provider", "ollama")),
                model=os.environ.get("LLM_MODEL", gen_config.get("model", "phi3:3b-mini-instruct")),
                temperature=gen_config.get("temperature", 0.3),
                max_tokens=gen_config.get("max_tokens", 256),
                top_p=gen_config.get("top_p", 0.9),
                api_key_env=gen_config.get("api_key_env", "LLM_API_KEY"),
                api_model=gen_config.get("api_model", "gpt-3.5-turbo")
            )
        )
    
    def ask(
        self,
        question: str,
        grade: int,
        subject: str = "EVS",
        query_type: str = "conceptual",
        use_cache: bool = True,
        **kwargs
    ) -> Answer:
        """
        Ask a question and get grounded answer.
        
        Uses semantic caching to achieve 10-20x speedup for similar questions.
        
        Args:
            question: Student question
            grade: Target grade level
            subject: Subject area
            query_type: Type of question (conceptual, direct_fact, etc.)
            use_cache: Whether to use semantic cache (default: True)
            **kwargs: Additional query parameters
        
        Returns:
            Answer object with complete provenance
        """
        if not self.retriever:
            logger.error("No retriever initialized - load bundles first")
            return self._error_answer("System not initialized")
        
        # Check semantic cache first (10-20x faster!)
        if use_cache:
            cached = self.semantic_cache.get(question, grade, subject, query_type)
            if cached:
                # Convert cached response to Answer object
                return Answer(
                    query_id=f"q_{int(time.time())}",
                    answer=cached.answer,
                    evidence_bundle_ids=cached.evidence_bundle_ids,
                    support_score=cached.support_score,
                    model_name=self.generator.config.model + "_cached",
                    total_time=0.0,  # Cache hit is instant
                    retrieval_time=0.0,
                    selection_time=0.0,
                    generation_time=0.0,
                    cached=True
                )
        
        # Create query object
        query = Query(
            id=f"q_{int(time.time())}",
            text=question,
            grade=grade,
            subject=subject,
            query_type=query_type,
            **kwargs
        )
        
        try:
            answer = self.process_query(query)
            
            # Cache the response for future similar questions
            if use_cache and hasattr(answer, 'answer'):
                self.semantic_cache.put(
                    question=question,
                    answer=answer.answer,
                    evidence_bundle_ids=answer.evidence_bundle_ids,
                    support_score=answer.support_score,
                    grade=grade,
                    subject=subject,
                    query_type=query_type
                )
            
            return answer
        except Exception as e:
            logger.error(f"Error processing query: {e}", exc_info=True)
            return self._error_answer(f"Processing error: {str(e)}")
    
    def process_query(self, query: Query) -> Answer:
        """
        Process complete query pipeline.
        
        Pipeline:
        1. Filter by curriculum scope
        2. Hybrid retrieval (BM25 + Dense + RRF)
        3. Rerank with cross-encoder
        4. PS-Evidence selection
        5. Grounded generation
        6. (Optional) Verification
        
        Args:
            query: Query object
        
        Returns:
            Answer object
        """
        total_start = time.time()
        
        # Step 1: Curriculum filtering
        logger.debug(f"Processing query: {query.text[:100]}")
        
        verified_ancestors = None
        if self.config.get("prerequisite", {}).get("enabled") and query.target_lo:
            verified_ancestors = self.graph.get_verified_ancestors(query.target_lo)
        
        allowed_ids = self.retriever.filter_by_curriculum(
            query,
            allow_prerequisites=self.config.get("prerequisite", {}).get("enabled", True),
            verified_ancestors=verified_ancestors
        )
        
        if not allowed_ids:
            return self._fallback_answer(query, "No curriculum-appropriate evidence found")
        
        # Step 2: Hybrid retrieval
        fusion_config = self.config.get("retrieval", {}).get("fusion", {})
        candidates = self.retriever.search_hybrid(
            query.text,
            allowed_ids=allowed_ids,
            top_k_each=fusion_config.get("top_candidates", 20),
            rrf_k=fusion_config.get("k", 60)
        )
        
        # Step 3: Rerank
        if self.reranker:
            rerank_config = self.config.get("retrieval", {}).get("reranker", {})
            candidates = self.reranker.rerank(
                query.text,
                candidates,
                top_k=rerank_config.get("top_k", 12)
            )
            floor = rerank_config.get("min_score", -3.0)
            candidates = [(b, s) for b, s in candidates if s >= floor]
            if not candidates:
                return self._fallback_answer(query, "No sufficiently relevant textbook evidence")

        # Step 4: PS-Evidence selection
        selection_result = self.selector.select(
            query,
            candidates,
            verified_ancestors=verified_ancestors
        )
        
        if selection_result.status != "ok":
            return self._fallback_answer(
                query,
                f"Evidence selection failed: {selection_result.status}"
            )
        
        # Step 5: Generation
        answer = self.generator.generate_answer(query, selection_result.selected_bundles)
        answer.total_time = time.time() - total_start
        
        # Step 6: Faithfulness scoring against the selected textbook evidence.
        # Scores the answer (shown to the user) without replacing it.
        if self.config.get("faithfulness", {}).get("enabled", True) and answer.status == "answer":
            result = self.faithfulness_gate.verify(
                answer.answer, [b.text for b in selection_result.selected_bundles]
            )
            answer.support_score = result["support_score"]
            answer.verified = result["passed"]

        return answer
    
    # ------------------------------------------------------------------
    # Interactive (streaming) API used by the Streamlit app
    # ------------------------------------------------------------------
    def detect_context(self, question: str, top_n: int = 8):
        """Infer (grade, subject) by searching the whole corpus for the question.

        Far more reliable than keyword lists: the textbook itself says where a
        topic is taught. Grade = highest grade among the top hits for the
        winning subject, so the curriculum filter (<= grade) keeps them all.
        """
        hits = self.retriever.search_hybrid(question, None, top_k_each=20)[:top_n]
        if not hits:
            return 6, "Science", 0.0
        votes: Dict[str, float] = {}
        for rank, (b, _) in enumerate(hits):
            votes[b.subject] = votes.get(b.subject, 0.0) + 1.0 / (rank + 1)
        subject = max(votes, key=votes.get)
        confidence = votes[subject] / sum(votes.values())
        grades = [b.grade for b, _ in hits if b.subject == subject][:5]
        return max(grades), subject, confidence

    def _select_evidence(self, query: Query):
        """Retrieval + rerank + selection. Returns (bundles, fallback_reason)."""
        allowed_ids = self.retriever.filter_by_curriculum(
            query, allow_prerequisites=self.config.get("prerequisite", {}).get("enabled", True)
        )
        if not allowed_ids:
            return [], "No textbook pages for this grade and subject yet."
        chapter = getattr(query, "chapter_id", None)
        if chapter and str(chapter).startswith("ncert_"):  # student picked a chapter (clarify buttons)
            only = {i for i in allowed_ids if self.retriever.bundles[self.retriever.id_to_idx[i]].source_id == chapter}
            allowed_ids = only or allowed_ids
        fusion = self.config.get("retrieval", {}).get("fusion", {})
        candidates = self.retriever.search_hybrid(
            query.text, allowed_ids=allowed_ids,
            top_k_each=fusion.get("top_candidates", 20), rrf_k=fusion.get("k", 60),
        )
        if self.reranker:
            candidates = self.reranker.rerank(
                query.text, candidates,
                top_k=self.config.get("retrieval", {}).get("reranker", {}).get("top_k", 12),
            )
            # Cross-encoder logits: >0 relevant, ~-7 and below unrelated. Never
            # hand unrelated text to the LLM - that is how hallucinations start.
            floor = self.config.get("retrieval", {}).get("reranker", {}).get("min_score", -3.0)
            candidates = [(b, s) for b, s in candidates if s >= floor]
            if not candidates:
                return [], "My textbook pages don't seem to cover that one."
            candidates = self._post_rerank(query.text, candidates)
        sel = self.selector.select(query, candidates)
        if sel.status != "ok" or not sel.selected_bundles:
            return [], "I couldn't find the right textbook pages for that."
        return self._expand_with_neighbors(sel.selected_bundles), None

    # ------------------------------------------------------------------
    # Optional research stages (off unless switched on): KG rerank, MMR,
    # conformal routing. Off = the original pipeline, unchanged.
    # ------------------------------------------------------------------
    def feature(self, name: str) -> bool:
        flags = getattr(self, "flags", None) or {}
        if name in flags:
            return bool(flags[name])
        return bool(self.config.get("retrieval", {}).get(name, {}).get("enabled", False))

    @property
    def kg(self):
        if not hasattr(self, "_kg"):
            from .rerank_plus import CorpusKG
            path = Path(self.config.get("retrieval", {}).get("kg", {}).get("path", "data/kg/corpus_kg.json"))
            path = path if path.is_absolute() else _REPO / path
            self._kg = CorpusKG.load(path) if path.exists() else None
        return self._kg

    @property
    def router(self):
        if not hasattr(self, "_router"):
            from .conformal import MondrianRouter
            path = Path(self.config.get("retrieval", {}).get("conformal", {}).get("path", "data/conformal/router.json"))
            path = path if path.is_absolute() else _REPO / path
            self._router = MondrianRouter.load(path) if path.exists() else None
        return self._router

    @property
    def chapter_titles(self) -> Dict[str, str]:
        if not hasattr(self, "_titles"):
            p = _REPO / "data/chapters.json"
            self._titles = {k: v.get("title", k) for k, v in json.loads(p.read_text(encoding="utf-8")).items()} if p.exists() else {}
        return self._titles

    def _post_rerank(self, text: str, candidates):
        rc = self.config.get("retrieval", {})
        if self.feature("kg") and self.kg is not None:
            w = rc.get("kg", {})
            candidates = self.kg.rerank(text, candidates, w.get("alpha", 0.4), w.get("beta", 0.35), w.get("gamma", 0.25))
        if self.feature("mmr"):
            from .rerank_plus import mmr
            R = self.retriever
            candidates = mmr(candidates, lambda b: R.embeddings[R.id_to_idx[b.id]], rc.get("mmr", {}).get("lambda", 0.7))
        return candidates

    def route_question(self, question: str, grade: int, subject: str) -> Optional[dict]:
        """Conformal routing: {'action': answer|clarify|broad|refuse, 'options': [(source_id, title, p)]}."""
        if self.router is None or self.reranker is None:
            return None
        q = Query(id="route", text=question, grade=grade, subject=subject)
        allowed = self.retriever.filter_by_curriculum(q, allow_prerequisites=True)
        if not allowed:
            return None
        cands = self.reranker.rerank(question, self.retriever.search_hybrid(question, allowed, 20, 60), top_k=12)
        universe = sorted({self.retriever.bundles[self.retriever.id_to_idx[i]].source_id for i in allowed})
        r = self.router.route(cands, grade, universe)
        r["options"] = [(c, self.chapter_titles.get(c, c), r["probs"].get(c, 0.0)) for c in r["set"]]
        return r

    _ATOM_ID = re.compile(r"^(.*_p\d+_a)(\d+)$")

    def _expand_with_neighbors(self, bundles: List[Evidence], max_chars: int = 650) -> List[Evidence]:
        """Small-to-big: retrieve on small paragraphs, answer with their context.

        Extraction splits pages into short fragments (median ~33 words), so a
        hit like "Let us explore how salt can be separated..." often has its
        explanation in the next fragment. Add the previous/next fragment from
        the same page (ids stay the same, so sources still point to the hit).
        """
        idx = self.retriever.id_to_idx
        out, used = [], {b.id for b in bundles}
        for b in bundles:
            m = self._ATOM_ID.match(b.id)
            if not m:
                out.append(b)
                continue
            prefix, n = m.group(1), int(m.group(2))
            def text_of(k):
                nid = f"{prefix}{k:02d}"
                if nid in idx and nid not in used:
                    used.add(nid)
                    return " ".join(self.retriever.bundles[idx[nid]].text.split())
                return ""
            core = " ".join(b.text.split())
            after, before = text_of(n + 1), text_of(n - 1)
            room = max_chars - len(core)
            if room > 0 and after:
                core = core + " " + after[:room]
                room = max_chars - len(core)
            if room > 40 and before:
                core = before[-room:].split(" ", 1)[-1] + " " + core
            out.append(b.model_copy(update={"text": core}) if core != b.text else b)
        return out

    _SENT_SPLIT = re.compile(r"(?<=[.!])\s+(?=[A-Z0-9\"'(])")
    _FILLER = ("fig", "activity", "table", "let us", "let's", "you might", "you may have", "similarly",
               "can you", "find out", "try ", "think", "discuss", "observe")
    _DEFN = re.compile(r"\b(is|are) (called|known as)\b|\bmeans\b|\bis defined\b|\bis the\b|\bare the\b", re.I)

    def extract_answer(self, question: str, evidence: list, max_sents: int = 3, max_words: int = 90) -> str:
        """Non-generative answer: the textbook sentences most relevant to the
        question, quoted verbatim in reading order. No language model involved."""
        import numpy as np
        sents = []  # (bundle_idx, sent_idx, text)
        for bi, b in enumerate(evidence):
            for si, s in enumerate(self._SENT_SPLIT.split(" ".join(b.text.split()))):
                s = re.sub(r"\s*\((Fig|Table)\.?\s*[\d.]*\)?\s*$", ".", s.strip()).replace("..", ".")
                low = s.lower()
                if (len(s.split()) < 6 or "____" in s or s.endswith("?") or "?" in s[:-1]
                        or low.startswith(self._FILLER) or len(re.findall(r"\([a-z]\)", s)) >= 2
                        or re.search(r"\b(\w+)([.,]?)\1\2(?!\w)", low)):  # layout-garbled ("primeprime")
                    continue
                sents.append((bi, si, s))
        if not sents:
            return " ".join(evidence[0].text.split())[:400]
        enc = self.retriever.encoder
        q = enc.encode([question], normalize_embeddings=True)[0]
        m = enc.encode([s for _, _, s in sents], normalize_embeddings=True)
        sims = m @ q + np.array([0.08 if self._DEFN.search(s) else 0.0 for _, _, s in sents])
        order = np.argsort(-sims)
        best = float(sims[order[0]])
        picked, words = [], 0
        for i in order:
            if len(picked) >= max_sents or (picked and sims[i] < max(0.25, best - 0.15)):
                break
            w = len(sents[i][2].split())
            if picked and words + w > max_words:
                continue
            picked.append(int(i)); words += w
        picked.sort(key=lambda i: (sents[i][0], sents[i][1]))
        return "📖 **Straight from your textbook:**\n\n" + "\n>\n".join(f"> {sents[i][2]}" for i in picked)

    def ask_stream(self, question: str, grade: int, subject: str, query_type: str = "conceptual",
                   use_cache: bool = True, extractive: bool = False, chapter: Optional[str] = None):
        """Start answering. Returns a dict with evidence and a text-chunk iterator.

        After consuming ``stream``, call ``finish(result, full_text)`` to score
        and cache the answer. Cache hits return the full text as one chunk.
        ``use_cache=False`` for templated follow-ups ("explain simpler", "give an
        example"): they embed almost identically and would hit each other.
        """
        t0 = time.time()
        if chapter:  # chapter-restricted answers must not hit / pollute the shared cache
            use_cache = False
        if extractive:  # its own cache slot: never mix quoted and generated answers
            query = Query(id=f"q_{int(t0 * 1000)}", text=question, grade=grade,
                          subject=subject, query_type=query_type, chapter_id=chapter)
            evidence, reason = self._select_evidence(query)
            if not evidence:
                return {"question": question, "grade": grade, "subject": subject, "query_type": query_type,
                        "evidence": [], "stream": iter([f"🤔 {reason} Try rephrasing, or pick a different grade."]),
                        "cached": False, "t0": t0, "fallback": True}
            return {"question": question, "grade": grade, "subject": subject, "query_type": query_type,
                    "evidence": evidence, "stream": iter([self.extract_answer(question, evidence)]),
                    "cached": False, "t0": t0, "nocache": True, "extractive": True}
        cached = self.semantic_cache.get(question, grade, subject, query_type) if use_cache else None
        if cached:
            ev = [self.retriever.bundles[self.retriever.id_to_idx[i]]
                  for i in cached.evidence_bundle_ids if i in self.retriever.id_to_idx]
            return {"question": question, "grade": grade, "subject": subject, "query_type": query_type,
                    "evidence": ev, "stream": iter([cached.answer]), "cached": True, "t0": t0,
                    "support": cached.support_score}

        query = Query(id=f"q_{int(t0 * 1000)}", text=question, grade=grade,
                      subject=subject, query_type=query_type, chapter_id=chapter)
        evidence, reason = self._select_evidence(query)
        if not evidence:
            return {"question": question, "grade": grade, "subject": subject, "query_type": query_type,
                    "evidence": [], "stream": iter([f"🤔 {reason} Try rephrasing, or pick a different grade."]),
                    "cached": False, "t0": t0, "fallback": True}
        backend = self.generator.backend
        if hasattr(backend, "stream"):
            stream = backend.stream(question, evidence, grade, query.language)
        else:
            text, _ = backend.generate(question=question, evidence=evidence, grade=grade, language=query.language)
            stream = iter([text])
        return {"question": question, "grade": grade, "subject": subject, "query_type": query_type,
                "evidence": evidence, "stream": stream, "cached": False, "t0": t0,
                "retrieval_time": time.time() - t0, "nocache": not use_cache}

    def finish(self, result: dict, full_text: str) -> dict:
        """Score the streamed answer against its evidence and cache it."""
        result["total_time"] = time.time() - result["t0"]
        if result.get("cached") or result.get("fallback"):
            result.setdefault("support", 0.0)
            return result
        ev = result["evidence"]
        scored = full_text
        if result.get("extractive"):  # score the quotes, not the header/markup
            scored = " ".join(l.lstrip("> ").strip() for l in full_text.splitlines()[1:] if l.strip(" >"))
        support = self.faithfulness_gate.verify(scored, [b.text for b in ev])["support_score"]
        result["support"] = support
        refused = "don't cover that" in full_text or "⚠️" in full_text
        if not refused and full_text.strip() and not result.get("nocache"):
            self.semantic_cache.put(
                question=result["question"], answer=full_text,
                evidence_bundle_ids=[b.id for b in ev], support_score=support,
                grade=result["grade"], subject=result["subject"], query_type=result["query_type"],
            )
        return result

    def ask_multimodal(
        self,
        question: str,
        grade: int,
        subject: str = "Science",
        image_path: Optional[str] = None,
        audio_path: Optional[str] = None,
        query_type: str = "conceptual",
        use_cache: bool = True,
        use_faithfulness_gate: bool = True,
        **kwargs
    ) -> Answer:
        """
        Ask question with multimodal inputs (text + image + audio).
        
        Args:
            question: Text question
            grade: Grade level
            subject: Subject area
            image_path: Optional path to uploaded image
            audio_path: Optional path to audio file
            query_type: Query type
            use_cache: Use semantic cache
            use_faithfulness_gate: Apply faithfulness verification
            
        Returns:
            Answer with multimodal evidence
        """
        # Process audio if provided
        audio_transcription = None
        audio_language = None
        audio_confidence = None
        
        if audio_path and self.stt:
            logger.info(f"Transcribing audio: {audio_path}")
            result = self.stt.transcribe(audio_path)
            audio_transcription = result["text"]
            audio_language = result["language"]
            audio_confidence = result["confidence"]
            
            # Use transcription as primary question if text is empty
            if not question or len(question.strip()) < 5:
                question = audio_transcription
        
        # Check for clarification needs
        clarification_check = check_and_clarify(question, grade, subject)
        if clarification_check['needs_clarification']:
            # Return clarification request
            return Answer(
                query_id=f"q_{int(time.time())}",
                answer=clarification_check['clarification_message'],
                status="clarify",
                evidence_bundle_ids=[],
                model_name="clarification_agent",
                generation_time=0.0,
                total_time=0.0
            )
        
        # Create multimodal query
        query = Query(
            id=f"q_{int(time.time())}",
            text=question,
            image_path=image_path,
            audio_path=audio_path,
            audio_transcription=audio_transcription,
            audio_language=audio_language,
            audio_confidence=audio_confidence,
            grade=grade,
            subject=subject,
            query_type=query_type,
            needs_visual=(image_path is not None),
            **kwargs
        )
        
        # Use multimodal retriever if available
        if self.multimodal_retriever and (image_path or audio_path):
            total_start = time.time()
            
            # Multimodal retrieval
            results = self.multimodal_retriever.retrieve(
                query,
                k=20,
                grade_filter=grade,
                subject_filter=subject
            )
            
            # Convert to format expected by selector
            candidates = results
            
            # Selection
            selection_result = self.selector.select(query, candidates)
            
            if selection_result.status != "ok":
                return self._fallback_answer(query, "Evidence selection failed")
            
            # Generation
            answer = self.generator.generate_answer(query, selection_result.selected_bundles)
            answer.total_time = time.time() - total_start
            
            # Collect visual evidence paths
            visual_paths = [
                e.figure_path for e in selection_result.selected_bundles 
                if hasattr(e, 'figure_path') and e.figure_path
            ]
            answer.visual_evidence_paths = visual_paths
            
            # Apply faithfulness gate
            if use_faithfulness_gate:
                answer = apply_faithfulness_gate(
                    answer,
                    selection_result.selected_bundles,
                    threshold=0.7
                )
            
            return answer
        else:
            # Fallback to text-only
            return self.ask(question, grade, subject, query_type, use_cache)
    
    def generate_audio_response(self, answer_text: str, grade: int, language: str = "en") -> Optional[str]:
        """
        Generate audio version of answer.
        
        Args:
            answer_text: Answer text to synthesize
            grade: Grade level (affects pacing)
            language: Language code
            
        Returns:
            Path to audio file or None
        """
        if not self.tts:
            logger.warning("TTS not initialized")
            return None
        
        return self.tts.synthesize_answer(answer_text, grade=grade, lang=language)
    
    def _fallback_answer(self, query: Query, reason: str) -> Answer:
        """Create fallback answer when pipeline cannot produce result."""
        return Answer(
            query_id=query.id,
            answer="I don't have enough information to answer this question.",
            evidence_bundle_ids=[],
            source_pages=[],
            verified=False,
            support_score=0.0,
            model_name="fallback",
            generation_time=0.0,
            total_time=0.0,
            status="fallback",
            fallback_reason=reason
        )
    
    def _error_answer(self, reason: str) -> Answer:
        """Create error answer."""
        return Answer(
            query_id="error",
            answer=f"System error: {reason}",
            evidence_bundle_ids=[],
            source_pages=[],
            verified=False,
            support_score=0.0,
            model_name="error",
            generation_time=0.0,
            total_time=0.0,
            status="abstain",
            fallback_reason=reason
        )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    # Example usage
    try:
        tutor = TRACETutor(config_path="configs/study.yaml")
        
        response = tutor.ask(
            question="Why do plants need sunlight?",
            grade=4,
            subject="EVS"
        )
        
        print(f"Answer: {response.answer}")
        print(f"Sources: {response.source_pages}")
        print(f"Time: {response.total_time:.2f}s")
    
    except FileNotFoundError as e:
        print(f"Configuration or data files not found: {e}")
        print("Run setup scripts first:")
        print("  1. python scripts/download_ncert.py --grades 3 4 5")
        print("  2. python scripts/build_corpus.py")
