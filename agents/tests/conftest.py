import os

# Unit tests never touch the network or real providers.
os.environ.setdefault("LLM_PROVIDER", "fake")
