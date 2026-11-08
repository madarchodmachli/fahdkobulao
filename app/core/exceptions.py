from __future__ import annotations


class ApplicationError(Exception):
    error_type = "application_error"


class AssetValidationError(ApplicationError):
    error_type = "asset_validation_error"


class ProviderError(ApplicationError):
    error_type = "provider_error"


class StructuredOutputError(ApplicationError):
    error_type = "structured_output_error"


class RetrievalError(ApplicationError):
    error_type = "retrieval_error"


class PromptGovernanceError(ApplicationError):
    error_type = "prompt_governance_error"

