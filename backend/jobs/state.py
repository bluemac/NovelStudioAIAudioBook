"""Compare versioned production plans without relying on JSON formatting."""
from ..schemas import Plan

def matches_plan(job, chapter) -> bool:
    if not job.plan_snapshot: return True
    try:
        return Plan.model_validate_json(job.plan_snapshot) == Plan.model_validate_json(chapter.plan)
    except (ValueError, TypeError):
        return False
