import os

# Tests run on the defaults of the settings class, not on a section of the root settings.yaml.
os.environ.setdefault("APP_ENV", "test")
