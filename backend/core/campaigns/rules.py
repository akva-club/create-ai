"""Copy rules for campaign generation, shared by the model context and validation."""

from backend.core.common.copy import CopyRules

CAMPAIGN_RULES = CopyRules(extra_words=("free", "diaspora", "demographic", "audience"))
