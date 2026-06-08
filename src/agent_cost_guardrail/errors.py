"""Project-specific exceptions."""


class GuardrailError(Exception):
    """Base class for expected user-facing errors."""


class ConfigError(GuardrailError):
    """Raised when policy or price configuration is invalid."""


class ParseError(GuardrailError):
    """Raised when an input file cannot be parsed."""


class PricingError(GuardrailError):
    """Raised when required price information is missing or invalid."""
