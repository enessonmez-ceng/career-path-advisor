import os
import sys
import tempfile

# Importable backend package and harmless settings, set before any app import
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("GROQ_API_KEY", "test-key")
os.environ.setdefault("OPENAI_API_KEY", "test-key")
os.environ["LANGSMITH_TRACING"] = "false"
os.environ.setdefault("CHROMA_DB_PATH", os.path.join(tempfile.gettempdir(), "cpa-test-chroma"))
