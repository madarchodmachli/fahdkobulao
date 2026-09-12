from enum import StrEnum


class RunStatus(StrEnum):
    STARTED = "started"
    GENERATING = "generating"
    VALIDATING = "validating"
    REPAIRING = "repairing"
    COMPLETED = "completed"
    VALIDATION_FAILED = "validation_failed"
    PROVIDER_FAILED = "provider_failed"
    FAILED = "failed"


class TransformationType(StrEnum):
    DIRECT_ADAPTATION = "direct_adaptation"
    CULTURAL_SUBSTITUTION = "cultural_substitution"
    LOCALIZATION_ADDITION = "localization_addition"

