import os

# Tests run on the defaults of config.py, not on a section of settings.yaml.
os.environ.setdefault("APP_ENV", "test")
# Unit tests never touch the network or real providers.
os.environ.setdefault("LLM_PROVIDER", "fake")
