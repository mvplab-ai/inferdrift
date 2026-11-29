from .base import Check, Gate, Options, Outcome, Trial
from .capability import CapabilityCheck
from .contract import ContractCheck
from .fingerprint import FingerprintCheck
from .logprob import LogprobCheck
from .longout import LongOutputCheck
from .params import ParamsCheck
from .tools import ToolsCheck

# Bump when prompts or scoring change in a way that makes old baselines incomparable.
PROBE_SET = 1

ALL: list[Check] = [ParamsCheck(), ToolsCheck(), LogprobCheck(), FingerprintCheck(), LongOutputCheck(), CapabilityCheck(), ContractCheck()]
BY_NAME = {c.name: c for c in ALL}

__all__ = ["ALL", "BY_NAME", "PROBE_SET", "Check", "Gate", "Options", "Outcome", "Trial"]
