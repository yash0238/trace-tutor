"""
Grounded answer generation with local LLM support.

Supports both local models (Ollama, llama.cpp) and API-based generation
with evidence-limited prompting.
"""

import logging
import time
from typing import List, Dict, Optional, Protocol
from dataclasses import dataclass
import os

from trace_tutor.schema import Evidence, Query, Answer
from trace_tutor.mock_generator import MockGenerator


logger = logging.getLogger(__name__)


@dataclass
class GenerationConfig:
    """Configuration for answer generation."""
    provider: str = "ollama"  # "ollama", "openai", "anthropic", "local"
    model: str = "phi3:3b-mini-instruct"
    temperature: float = 0.3
    max_tokens: int = 256
    top_p: float = 0.9
    
    # API settings
    api_key_env: str = "LLM_API_KEY"
    api_model: str = "gpt-3.5-turbo"
    
    # Prompt settings
    include_source_ids: bool = True
    include_grade: bool = True
    include_language: bool = True


class Generator(Protocol):
    """Protocol for answer generators."""
    
    def generate(
        self,
        question: str,
        evidence: List[Evidence],
        grade: int,
        language: str = "en"
    ) -> tuple[str, Dict]:
        """
        Generate answer from evidence.
        
        Returns:
            (answer_text, metadata)
        """
        ...


# Stop phi3 from echoing the prompt scaffold after its answer
STOP_SEQUENCES = ["STUDENT'S QUESTION", "TEXTBOOK EXCERPTS", "HOW TO ANSWER", "\n\n\n\n", "<|end|>", "(Note:"]


PROMPT_RULES = (
    "You are a warm, encouraging tutor for school students in India (NCERT textbooks). "
    "Answer using ONLY the textbook excerpts given below. Never invent facts.\n"
    "Rules:\n"
    "- Use simple words for the student's grade; short sentences.\n"
    "- Start with a direct 1-2 sentence answer.\n"
    "- Then give at most 3 short bullet points or one everyday example from the excerpts.\n"
    "- Keep it under 120 words. No preamble like 'Based on the excerpts'.\n"
    "- No notes, disclaimers or meta-comments.\n"
    "- If the excerpts do not answer the question, reply exactly: "
    "\"My textbook pages don't cover that yet - try asking it another way!\" "
    "Use that sentence ONLY when you give no answer at all."
)


PROMPT_RULES_RICH = (
    "You are an excellent, warm science and maths teacher for Indian school students (NCERT). "
    "Teach using ONLY the facts in the textbook excerpts below - connect and explain them, "
    "but never add facts that are not in them.\n"
    "Write the answer in this layout (markdown, do NOT number the parts):\n"
    "- First line: a direct answer in one or two sentences, with the key term in **bold**.\n"
    "- Then **Why / how:** explain the idea step by step in 2-4 short bullets, simple words for the grade.\n"
    "- Then **Example:** one everyday example a child in India would recognise (from the excerpts, or a "
    "simple real-life case that illustrates exactly what the excerpts say).\n"
    "- Then **Remember:** one short line the student can memorise.\n"
    "Keep it under 170 words. No preamble, notes or disclaimers. Do not mention 'excerpts'.\n"
    "If the excerpts do not answer the question, reply exactly: "
    "\"My textbook pages don't cover that yet - try asking it another way!\""
)


class OllamaGenerator:
    RULES = PROMPT_RULES  # small local models follow the short rule set best
    """
    Generator using Ollama for local model inference.
    
    Ollama provides easy CPU/GPU inference for Llama, Phi, Qwen, etc.
    Install: https://ollama.ai
    """
    
    def __init__(self, config: GenerationConfig):
        """Initialize Ollama generator."""
        self.config = config
        
        try:
            import ollama
            self.client = ollama.Client()
            # Test connection
            self.client.list()
            logger.info(f"Ollama connected, using model: {config.model}")
        except Exception as e:
            logger.error(f"Ollama initialization failed: {e}")
            logger.info("Install Ollama from https://ollama.ai and run: ollama pull phi3:3b-mini-instruct")
            raise
    
    def generate(
        self,
        question: str,
        evidence: List[Evidence],
        grade: int,
        language: str = "en"
    ) -> tuple[str, Dict]:
        """Generate answer using Ollama."""
        import ollama
        
        # Build prompt
        prompt = self._build_prompt(question, evidence, grade, language)
        
        start_time = time.time()
        
        try:
            response = self.client.generate(
                model=self.config.model,
                prompt=prompt,
                keep_alive="30m",  # keep phi3 in RAM between questions
                options={
                    "temperature": self.config.temperature,
                    "num_predict": self.config.max_tokens,
                    "top_p": self.config.top_p,
                    "stop": STOP_SEQUENCES,
                }
            )
            
            answer = response['response'].strip()
            generation_time = time.time() - start_time
            
            metadata = {
                "model": self.config.model,
                "provider": "ollama",
                "generation_time": generation_time,
                "prompt_tokens": response.get('prompt_eval_count', 0),
                "completion_tokens": response.get('eval_count', 0)
            }
            
            return answer, metadata
        
        except Exception as e:
            logger.error(f"Ollama generation failed: {e}")
            return f"[Generation error: {str(e)}]", {"error": str(e)}
    
    def _build_prompt(
        self,
        question: str,
        evidence: List[Evidence],
        grade: int,
        language: str
    ) -> str:
        """Build evidence-grounded prompt.

        The rules block is a fixed prefix (identical for every question) so
        Ollama's prompt cache skips re-reading it; on CPU, prompt reading is
        the main latency cost (~40 tokens/s).
        """
        import re
        parts = [self.RULES, "\nTEXTBOOK EXCERPTS:"]
        for idx, bundle in enumerate(evidence, 1):
            text = re.sub(r"\s+", " ", bundle.text).strip()[:650]
            parts.append(f"[{idx}] {text}")
            if bundle.figure_caption:
                parts.append(f"[Figure: {bundle.figure_caption}]")
        lang = {"en": "English", "hi": "Hindi"}.get(language, language)
        parts.append(f"\nSTUDENT'S QUESTION (Grade {grade}): {question}")
        parts.append(f"\nANSWER (in {lang}, for a Grade {grade} child):")
        return "\n".join(parts)

    def stream(self, question: str, evidence: List[Evidence], grade: int, language: str = "en"):
        """Yield answer text chunks as Ollama generates them."""
        prompt = self._build_prompt(question, evidence, grade, language)
        try:
            for chunk in self.client.generate(
                model=self.config.model,
                prompt=prompt,
                stream=True,
                keep_alive="30m",
                options={
                    "temperature": self.config.temperature,
                    "num_predict": self.config.max_tokens,
                    "top_p": self.config.top_p,
                    "stop": STOP_SEQUENCES,
                },
            ):
                yield chunk["response"]
        except Exception as e:
            logger.error(f"Ollama streaming failed: {e}")
            yield f"\n\n⚠️ I couldn't reach my thinking engine (Ollama). Is it running? ({e})"

    def complete(self, prompt: str, *, model: Optional[str] = None, json_mode: bool = False,
                 temperature: float = 0.3, max_tokens: int = 200) -> str:
        """One-shot completion (used for quizzes); same signature as GroqGenerator."""
        kwargs = {"format": "json"} if json_mode else {}
        r = self.client.generate(model=model or self.config.model, prompt=prompt, keep_alive="30m",
                                 options={"temperature": temperature, "num_predict": max_tokens}, **kwargs)
        return r["response"]


class GroqGenerator(OllamaGenerator):
    """Hosted generation through an OpenAI-compatible API (default: Groq free tier).

    Used for cloud deployment where no local Ollama exists. Same prompt and
    stop rules as the local generator. Configured by environment variables:
    GROQ_API_KEY (or LLM_API_KEY), LLM_BASE_URL, LLM_MODEL.
    Larger hosted models get the richer teaching structure.
    """
    RULES = PROMPT_RULES_RICH

    def __init__(self, config: GenerationConfig):
        import os
        self.config = config
        self.api_key = os.environ.get("GROQ_API_KEY") or os.environ.get("LLM_API_KEY", "")
        self.base_url = os.environ.get("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
        if not self.api_key:
            logger.error("GROQ_API_KEY is not set - hosted generation will fail")

    # Free tiers cap each model's requests per day, so keep a fallback chain:
    # LLM_MODEL first, then LLM_FALLBACK_MODELS (comma-separated). A model that
    # answers 429 is skipped until its retry-after time has passed.
    _cooldown: dict = {}

    def _chain(self, first: Optional[str] = None) -> list:
        import os
        fb = os.environ.get("LLM_FALLBACK_MODELS", "openai/gpt-oss-120b,openai/gpt-oss-20b")
        chain = [first or self.config.model] + [m.strip() for m in fb.split(",") if m.strip()]
        seen, out = set(), []
        for m in chain:
            if m not in seen and self._cooldown.get(m, 0) <= time.time():
                seen.add(m)
                out.append(m)
        return out or [first or self.config.model]

    @staticmethod
    def _adapt(payload: dict) -> dict:
        """gpt-oss models reason before answering: keep reasoning short and leave room for the answer."""
        if "gpt-oss" in payload["model"]:
            payload = dict(payload, reasoning_effort="low", max_tokens=payload["max_tokens"] + 700)
            payload.pop("stop", None)
        return payload

    def _post(self, payload: dict, stream: bool = False):
        """POST with model fallback on rate limits. Returns the first non-429 response."""
        import requests
        r = None
        for m in self._chain(payload.get("model")):
            r = requests.post(f"{self.base_url}/chat/completions",
                              headers={"Authorization": f"Bearer {self.api_key}"},
                              json=self._adapt(dict(payload, model=m)), stream=stream, timeout=90)
            if r.status_code != 429:
                return r
            wait = float(r.headers.get("retry-after", 60) or 60)
            self._cooldown[m] = time.time() + wait
            logger.warning(f"{m} rate-limited for {wait:.0f}s - trying next model")
        return r

    def complete(self, prompt: str, *, model: Optional[str] = None, json_mode: bool = False,
                 temperature: float = 0.3, max_tokens: int = 200) -> str:
        payload = {"model": model or self.config.model, "temperature": temperature,
                   "max_tokens": max_tokens, "messages": [{"role": "user", "content": prompt}]}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        r = self._post(payload)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"] or ""

    def generate(self, question, evidence, grade, language="en"):
        start = time.time()
        try:
            text = self.complete(self._build_prompt(question, evidence, grade, language),
                                 temperature=self.config.temperature, max_tokens=max(self.config.max_tokens, 450))
            return text.strip(), {"model": self.config.model, "provider": "groq",
                                  "generation_time": time.time() - start}
        except Exception as e:
            logger.error(f"Hosted generation failed: {e}")
            return f"[Generation error: {e}]", {"error": str(e)}

    def stream(self, question, evidence, grade, language="en"):
        import json as _json
        payload = {
            "model": self.config.model, "stream": True,
            "temperature": self.config.temperature, "max_tokens": max(self.config.max_tokens, 450),
            "top_p": self.config.top_p, "stop": STOP_SEQUENCES[:4],  # API allows 4
            "messages": [{"role": "user", "content": self._build_prompt(question, evidence, grade, language)}],
        }
        try:
            with self._post(payload, stream=True) as r:
                r.raise_for_status()
                r.encoding = "utf-8"  # SSE has no charset header
                for line in r.iter_lines(decode_unicode=True):
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    delta = _json.loads(data)["choices"][0].get("delta", {}).get("content")
                    if delta:
                        yield delta
        except Exception as e:
            logger.error(f"Hosted streaming failed: {e}")
            yield ENGINE_DOWN + f" ({type(e).__name__})"


ENGINE_DOWN = "\n\n⚠️ I couldn't reach my thinking engine right now."


class OpenAIGenerator:
    """Generator using OpenAI API."""
    
    def __init__(self, config: GenerationConfig):
        """Initialize OpenAI generator."""
        self.config = config
        
        api_key = os.getenv(config.api_key_env)
        if not api_key:
            raise ValueError(f"API key not found in environment variable: {config.api_key_env}")
        
        try:
            from openai import OpenAI
            self.client = OpenAI(api_key=api_key)
            logger.info(f"OpenAI initialized, model: {config.api_model}")
        except ImportError:
            logger.error("OpenAI package not installed. Run: pip install openai")
            raise
    
    def generate(
        self,
        question: str,
        evidence: List[Evidence],
        grade: int,
        language: str = "en"
    ) -> tuple[str, Dict]:
        """Generate answer using OpenAI API."""
        messages = self._build_messages(question, evidence, grade, language)
        
        start_time = time.time()
        
        try:
            response = self.client.chat.completions.create(
                model=self.config.api_model,
                messages=messages,
                temperature=self.config.temperature,
                max_tokens=self.config.max_tokens,
                top_p=self.config.top_p
            )
            
            answer = response.choices[0].message.content.strip()
            generation_time = time.time() - start_time
            
            metadata = {
                "model": self.config.api_model,
                "provider": "openai",
                "generation_time": generation_time,
                "prompt_tokens": response.usage.prompt_tokens,
                "completion_tokens": response.usage.completion_tokens,
                "total_tokens": response.usage.total_tokens
            }
            
            return answer, metadata
        
        except Exception as e:
            logger.error(f"OpenAI generation failed: {e}")
            return f"[Generation error: {str(e)}]", {"error": str(e)}
    
    def _build_messages(
        self,
        question: str,
        evidence: List[Evidence],
        grade: int,
        language: str
    ) -> List[Dict]:
        """Build messages for chat API."""
        system_msg = (
            "You are a grade-aligned tutor. Use ONLY the supplied evidence. "
            "Do not invent facts. If evidence is insufficient, say so clearly."
        )
        
        evidence_text = "\n\n".join([
            f"[Evidence {i+1}] (Page {b.page})\n{b.text[:400]}"
            for i, b in enumerate(evidence)
        ])
        
        user_msg = (
            f"Grade: {grade}\n"
            f"Language: {language}\n\n"
            f"Evidence:\n{evidence_text}\n\n"
            f"Question: {question}\n\n"
            f"Provide a brief, grade-appropriate answer based only on the evidence."
        )
        
        return [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg}
        ]


class GroundedGenerator:
    """
    Main interface for grounded answer generation.
    
    Handles provider selection and evidence formatting.
    """
    
    def __init__(self, config: Optional[GenerationConfig] = None):
        """Initialize generator with config."""
        self.config = config or GenerationConfig()
        
        # Initialize appropriate backend
        if self.config.provider == "mock":
            self.backend = MockGenerator(self.config)
        elif self.config.provider == "ollama":
            self.backend = OllamaGenerator(self.config)
        elif self.config.provider == "groq":
            self.backend = GroqGenerator(self.config)
        elif self.config.provider == "openai":
            self.backend = OpenAIGenerator(self.config)
        elif self.config.provider == "anthropic":
            # TODO: Implement AnthropicGenerator
            raise NotImplementedError("Anthropic provider not yet implemented")
        else:
            logger.warning(f"Unknown provider '{self.config.provider}', using mock generator")
            self.backend = MockGenerator(self.config)
    
    def generate_answer(
        self,
        query: Query,
        evidence_bundles: List[Evidence]
    ) -> Answer:
        """
        Generate complete Answer object from query and evidence.
        
        Args:
            query: Student query
            evidence_bundles: Selected evidence bundles
        
        Returns:
            Answer object with generation and provenance
        """
        if not evidence_bundles:
            return Answer(
                query_id=query.id,
                answer="I don't have enough information to answer this question.",
                evidence_bundle_ids=[],
                source_pages=[],
                verified=False,
                support_score=0.0,
                model_name=self.config.model,
                generation_time=0.0,
                total_time=0.0,
                status="fallback",
                fallback_reason="no_evidence"
            )
        
        total_start = time.time()
        
        # Generate answer
        answer_text, metadata = self.backend.generate(
            question=query.text,
            evidence=evidence_bundles,
            grade=query.grade,
            language=query.language
        )
        
        total_time = time.time() - total_start
        
        # Extract provenance
        bundle_ids = [b.id for b in evidence_bundles]
        source_pages = sorted(set(b.page for b in evidence_bundles))
        
        return Answer(
            query_id=query.id,
            answer=answer_text,
            evidence_bundle_ids=bundle_ids,
            source_pages=source_pages,
            verified=False,  # Will be set by verifier
            support_score=0.0,  # Will be set by verifier
            model_name=metadata.get("model", self.config.model),
            model_version=metadata.get("version"),
            generation_time=metadata.get("generation_time", 0.0),
            total_time=total_time,
            mode="standard",
            language=query.language,
            status="answer"
        )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    print("Generation module ready.")
    print("Supported providers: ollama (default), openai")
    print("Set LLM_API_KEY environment variable for API providers.")
