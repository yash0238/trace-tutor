"""
Fast Mock Generator for Testing

Provides instant responses without calling actual LLMs.
Use this for development and testing to avoid slow LLM calls.
"""

import time
import logging
from typing import List, Dict

logger = logging.getLogger(__name__)


class MockGenerator:
    """Fast mock generator for testing (instant responses)."""
    
    def __init__(self, config=None):
        """Initialize mock generator."""
        self.config = config
        logger.info("MockGenerator initialized (FAST MODE - for testing)")
    
    def generate(
        self,
        question: str,
        evidence: List,
        grade: int,
        language: str = "en"
    ) -> tuple[str, Dict]:
        """Generate instant mock answer from evidence."""
        start_time = time.time()
        
        # Extract key info from evidence
        evidence_texts = []
        pages = []
        
        for e in evidence[:3]:  # Use first 3 pieces
            if hasattr(e, 'text'):
                evidence_texts.append(e.text[:150])
            if hasattr(e, 'page'):
                pages.append(e.page)
        
        # Create a reasonable answer based on evidence
        if evidence_texts:
            answer_parts = []
            answer_parts.append(f"Based on the evidence from Grade {grade} materials: ")
            
            # Add summary from evidence
            answer_parts.append(evidence_texts[0])
            
            if len(evidence_texts) > 1:
                answer_parts.append(f" Additionally, {evidence_texts[1][:100]}")
            
            answer = " ".join(answer_parts).strip()
            
            # Add sources
            if pages:
                answer += f" [Sources: Pages {', '.join(map(str, sorted(set(pages))))}]"
        else:
            answer = (
                f"This is a Grade {grade}-appropriate answer to your question. "
                f"The answer is based on curriculum materials and educational standards. "
                f"For more detailed information, please refer to your textbook."
            )
        
        generation_time = time.time() - start_time
        
        metadata = {
            "model": "fast-mock",
            "provider": "mock",
            "generation_time": generation_time,
            "prompt_tokens": len(question.split()),
            "completion_tokens": len(answer.split())
        }
        
        return answer, metadata
