import os
from pathlib import Path

from llama_cpp import Llama

MODEL_PATH = str(Path(__file__).parent / "models" / "mistral-7b-instruct-v0.2.Q4_K_M.gguf")


class InfraAgent:
    def __init__(self):
        self.llm = None
        if os.path.exists(MODEL_PATH):
            print(f"Loading Local AI Agent from {MODEL_PATH}...")
            self.llm = Llama(
                model_path=MODEL_PATH,
                n_gpu_layers=-1,
                n_ctx=2048,
                verbose=False,
            )
        else:
            print(f"[agent] Mistral model not found at {MODEL_PATH}. LLM-backed notices disabled.")

    def is_ready(self):
        return self.llm is not None

    def generate_notice(self, violation_type, contractor=None, site_details=None, context=""):
        if not self.llm:
            return {
                "available": False,
                "reason": f"Mistral model not loaded ({MODEL_PATH} missing). Notice generation disabled.",
            }

        attribution_lines = []
        if contractor:
            attribution_lines.append(f"CONTRACTOR: {contractor}")
        if site_details:
            attribution_lines.append(f"SITE/PROJECT: {site_details}")
        if not attribution_lines:
            attribution_lines.append("CONTRACTOR: (unattributed — no project context provided)")
        attribution = "\n".join(attribution_lines)

        prompt = f"""<s>[INST] You are an AI Infrastructure Governance Officer for the Government of India.
Generate a formal, authoritative legal notice for the construction violation described below.
Only use the facts provided — do not fabricate contractor names, site locations, or measurements.

VIOLATION TYPE: {violation_type}
{attribution}
EVIDENCE / CONTEXT: {context}

Requirements:
1. Professional, legalistic tone.
2. Reference IS:7969 / CPWD safety codes where applicable.
3. State that penalty will be deducted from the next DPR milestone.
4. Demand corrective action within 24 hours.
5. If contractor or site is unattributed, address the notice generically and note that attribution is pending.

Format: Formal Letter Header, Body, Signature. [/INST]"""

        output = self.llm(prompt, max_tokens=512, stop=["</s>"], echo=False)
        return {
            "available": True,
            "text": output["choices"][0]["text"].strip(),
        }


agent = InfraAgent()
