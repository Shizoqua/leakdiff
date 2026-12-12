import os

# Haystack sends usage statistics unless this is off. The tests must not reach the network.
os.environ["HAYSTACK_TELEMETRY_ENABLED"] = "False"
