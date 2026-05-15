from llama_cpp import Llama
import os

# Path to the model we are downloading
MODEL_PATH = "backend/models/mistral-7b-instruct-v0.2.Q4_K_M.gguf"

class InfraAgent:
    def __init__(self):
        self.llm = None
        if os.path.exists(MODEL_PATH):
            print(f"Loading Local AI Agent from {MODEL_PATH}...")
            # Loading with Metal support (n_gpu_layers=-1 for all on GPU)
            self.llm = Llama(
                model_path=MODEL_PATH,
                n_gpu_layers=-1, 
                n_ctx=2048,
                verbose=False
            )
        else:
            print("Model file not found. Agent running in 'Simulation Mode'.")

    def generate_notice(self, violation_type, contractor, site_details, context=""):
        if not self.llm:
            return f"SIMULATED NOTICE: {contractor} has violated {violation_type} at {site_details}."

        prompt = f"""<s>[INST] You are an AI Infrastructure Governance Officer for the Government of India. 
Generate a formal, authoritative legal notice for a construction violation.

VIOLATION TYPE: {violation_type}
CONTRACTOR: {contractor}
SITE/PROJECT: {site_details}
ADDITIONAL CONTEXT: {context}

Requirements:
1. Use professional, legalistic language.
2. Reference standard safety codes (IS:7969 or CPWD guidelines).
3. Specify that a penalty will be deducted from the next DPR milestone.
4. Demand immediate corrective action within 24 hours.

Format: Formal Letter Header, Body, and Signature. [/INST]"""

        output = self.llm(
            prompt,
            max_tokens=512,
            stop=["</s>"],
            echo=False
        )
        return output['choices'][0]['text'].strip()

# Initialize singleton
agent = InfraAgent()
