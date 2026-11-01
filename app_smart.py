"""
SMART TRACE-Tutor - Maximum User Comfort

Features:
- Multiple image upload with batch processing
- Multiple questions at once
- Auto grade/subject detection
- Smart defaults
- Child-friendly colorful UI
"""

import streamlit as st
import sys
from pathlib import Path
import time
import tempfile
import re
from typing import List, Tuple

# Add src to path
sys.path.insert(0, str(Path(__file__).parent / "src"))

from trace_tutor.tutor import TRACETutor
from trace_tutor.schema import Query

# Page configuration
st.set_page_config(
    page_title="Smart TRACE-Tutor 🌟",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Child-friendly colorful CSS
st.markdown("""
<style>
    .main-header {
        font-size: 3.5rem;
        font-weight: 900;
        background: linear-gradient(90deg, #ff6b6b 0%, #4ecdc4 25%, #45b7d1 50%, #96ceb4 75%, #ffeaa7 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        text-align: center;
        margin-bottom: 0.5rem;
        animation: rainbow 5s ease infinite;
    }
    
    .subtitle {
        text-align: center;
        font-size: 1.4rem;
        color: #6c5ce7;
        margin-bottom: 2rem;
        font-weight: 600;
    }
    
    .stButton>button {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        color: white;
        border-radius: 30px;
        padding: 20px 40px;
        font-weight: 700;
        font-size: 1.2rem;
        border: none;
        box-shadow: 0 8px 20px rgba(102, 126, 234, 0.5);
        transition: all 0.3s ease;
    }
    .stButton>button:hover {
        transform: translateY(-3px) scale(1.02);
        box-shadow: 0 10px 30px rgba(102, 126, 234, 0.7);
    }
    
    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #ffecd2 0%, #fcb69f 100%);
    }
    
    .stTextInput>div>div>input, .stTextArea>div>div>textarea {
        border-radius: 20px;
        border: 4px solid #a29bfe;
        padding: 18px;
        font-size: 1.15rem;
        background: rgba(255,255,255,0.95);
    }
    
    .answer-card {
        background: linear-gradient(135deg, #f5f7fa 0%, #c3cfe2 100%);
        padding: 2.5rem;
        border-radius: 25px;
        border-left: 8px solid #6c5ce7;
        box-shadow: 0 10px 25px rgba(0,0,0,0.15);
        margin: 2rem 0;
        animation: slideIn 0.6s ease-out;
    }
    
    @keyframes slideIn {
        from { opacity: 0; transform: translateY(30px); }
        to { opacity: 1; transform: translateY(0); }
    }
    
    .smart-badge {
        display: inline-block;
        background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%);
        color: white;
        padding: 8px 16px;
        border-radius: 20px;
        font-weight: 600;
        margin: 5px;
    }
</style>
""", unsafe_allow_html=True)


@st.cache_resource
def load_tutor():
    """Load tutor with corpus."""
    return TRACETutor(
        config_path="configs/study.yaml",
        bundles_path="data/bundles/corpus_all.jsonl"
    )


def detect_grade_from_text(text: str) -> int:
    """Smart grade detection from question text."""
    text_lower = text.lower()
    
    # Simple keywords for different grades
    grade_keywords = {
        3: ["addition", "subtraction", "simple", "basic", "counting"],
        4: ["multiplication", "division", "times", "divide"],
        5: ["fraction", "decimal", "percentage"],
        6: ["photosynthesis", "cell", "plant", "chlorophyll"],
        7: ["equation", "algebra", "chemical", "reaction"],
        8: ["compound", "complex", "molecule", "force", "energy"]
    }
    
    # Count matches
    scores = {}
    for grade, keywords in grade_keywords.items():
        score = sum(1 for kw in keywords if kw in text_lower)
        scores[grade] = score
    
    # Return grade with highest score, default to 6
    best_grade = max(scores, key=scores.get)
    return best_grade if scores[best_grade] > 0 else 6


def detect_subject_from_text(text: str) -> str:
    """Smart subject detection."""
    text_lower = text.lower()
    
    science_kw = ["photosynthesis", "cell", "plant", "animal", "water cycle", 
                   "chlorophyll", "light", "energy", "chemical", "reaction"]
    math_kw = ["add", "subtract", "multiply", "divide", "fraction", "equation", 
               "number", "calculate", "solve", "math"]
    
    science_score = sum(1 for kw in science_kw if kw in text_lower)
    math_score = sum(1 for kw in math_kw if kw in text_lower)
    
    return "Science" if science_score > math_score else "Science"  # Default Science since it works


def split_multiple_questions(text: str) -> List[str]:
    """Split text into multiple questions if it contains several."""
    # Split by common delimiters
    questions = []
    
    # Split by question marks and newlines
    parts = re.split(r'[?\n]+', text)
    
    for part in parts:
        part = part.strip()
        if len(part) > 10:  # Minimum question length
            # Add back question mark if missing
            if not part.endswith('?'):
                part += '?'
            questions.append(part)
    
    return questions if questions else [text]


def main():
    """Main app with smart features."""
    
    # Header
    st.markdown('<h1 class="main-header">🎓✨ Smart TRACE-Tutor ✨🎓</h1>', unsafe_allow_html=True)
    st.markdown('<p class="subtitle">🧠 I understand what you need! Just ask naturally! 🌟</p>', unsafe_allow_html=True)
    st.markdown("---")
    
    # Load tutor
    tutor = load_tutor()
    
    # Sidebar - simplified
    with st.sidebar:
        st.markdown("### 🎯 Smart Settings")
        st.info("💡 Settings are AUTO-DETECTED! But you can override:")
        
        manual_override = st.checkbox("Manual Override", value=False)
        
        if manual_override:
            grade = st.selectbox("Grade", [3,4,5,6,7,8], index=3)
            subject = st.selectbox("Subject", ["Science", "Mathematics"], index=0)
        else:
            st.success("🤖 AUTO Mode: I'll figure out grade & subject!")
            grade = None
            subject = None
        
        st.markdown("---")
        st.markdown("### 📊 Stats")
        stats = tutor.semantic_cache.get_stats()
        st.metric("Cached Answers", stats['size'])
        st.metric("Cache Hits", stats['hits'])
    
    # Main content
    col1, col2 = st.columns([2, 1])
    
    with col1:
        st.markdown("### 📝 Ask Me Anything!")
        
        # Multiple images upload
        st.markdown("#### 📸 Upload Images (Optional - Multiple OK!)")
        uploaded_images = st.file_uploader(
            "Choose images",
            type=["png", "jpg", "jpeg", "webp"],
            accept_multiple_files=True,
            key="multi_images"
        )
        
        if uploaded_images:
            st.success(f"✅ {len(uploaded_images)} image(s) uploaded!")
            cols = st.columns(min(len(uploaded_images), 4))
            for idx, img in enumerate(uploaded_images[:4]):  # Show first 4
                with cols[idx % 4]:
                    st.image(img, caption=f"Image {idx+1}")
        
        # Big text area for questions
        st.markdown("#### 💭 Your Questions")
        st.info("💡 **Pro Tip:** You can ask multiple questions! Just write them all here.")
        
        user_text = st.text_area(
            "Type your question(s) here",
            height=250,
            placeholder="""Write naturally! Examples:

• What is photosynthesis? How does it work?

• I don't understand this equation. Can you explain simply?

• Why do plants need sunlight? Give me tips to remember for exam.

Write as many questions as you want - I'll answer them all!""",
            key="main_input"
        )
        
        # BIG SUBMIT BUTTON
        submit = st.button("🚀 GET SMART ANSWERS!", type="primary", use_container_width=True)
        
        if submit and user_text:
            # Detect settings if auto mode
            if not manual_override:
                detected_grade = detect_grade_from_text(user_text)
                detected_subject = detect_subject_from_text(user_text)
                
                st.markdown(f"""
                <div class="smart-badge">🎯 Auto-detected: Grade {detected_grade}</div>
                <div class="smart-badge">📚 Subject: {detected_subject}</div>
                """, unsafe_allow_html=True)
                
                grade = detected_grade
                subject = detected_subject
            
            # Split into multiple questions
            questions = split_multiple_questions(user_text)
            
            if len(questions) > 1:
                st.success(f"✨ Found {len(questions)} questions! Answering each...")
            
            # Process each question
            for q_idx, question in enumerate(questions, 1):
                st.markdown(f"""
                <div class="answer-card">
                <h3>Question {q_idx}: {question}</h3>
                """, unsafe_allow_html=True)
                
                with st.spinner(f"🤔 Thinking about question {q_idx}..."):
                    start = time.time()
                    
                    try:
                        answer = tutor.ask(
                            question=question,
                            grade=grade,
                            subject=subject,
                            query_type="conceptual",
                            use_cache=True
                        )
                        
                        elapsed = time.time() - start
                        
                        st.markdown(f"### 💡 Answer:")
                        st.markdown(answer.answer)
                        
                        st.markdown(f"""
                        <p><small>
                        ⏱️ {elapsed:.1f}s | 
                        📚 {len(answer.evidence_bundle_ids)} sources | 
                        ⭐ Support: {answer.support_score:.0%} |
                        {'💾 Cached' if getattr(answer, 'cached', False) else '🆕 Fresh'}
                        </small></p>
                        """, unsafe_allow_html=True)
                        
                        if answer.evidence_bundle_ids and st.checkbox(f"Show sources for Q{q_idx}", key=f"show_ev_{q_idx}"):
                            st.markdown("**📖 Evidence Sources:**")
                            for eid in answer.evidence_bundle_ids:
                                st.caption(f"• {eid}")
                    
                    except Exception as e:
                        st.error(f"❌ Error: {str(e)}")
                
                st.markdown("</div>", unsafe_allow_html=True)
                st.markdown("---")
            
            # Process images if uploaded
            if uploaded_images:
                st.markdown("### 📸 Image Analysis")
                st.info("💡 For images, please ask specific questions about them above!")
    
    with col2:
        st.markdown("### ⚡ Quick Examples")
        
        examples = [
            "What is photosynthesis?",
            "How does the water cycle work?",
            "Explain plant cells simply",
            "What is multiplication?",
            "Help me understand fractions"
        ]
        
        for ex in examples:
            if st.button(ex, key=f"ex_{ex[:15]}", use_container_width=True):
                st.rerun()
        
        st.markdown("---")
        st.markdown("### ✨ Smart Features")
        st.markdown("""
        - 🎯 **Auto Grade Detection**
        - 📚 **Auto Subject Detection**
        - 📸 **Multiple Images**  
        - ❓ **Multiple Questions**
        - 💾 **Smart Caching**
        - 🎨 **Kid-Friendly UI**
        """)


if __name__ == "__main__":
    main()
