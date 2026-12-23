"""Non-secret provider selections stored alongside persistent studio data."""
from ..models import ProviderPreferences
from ..schemas import LocalProviderConfig

def selections(db):
    row = db.get(ProviderPreferences, 1)
    result = {key: getattr(row, key) if row else None for key in ('director', 'voice', 'image', 'video', 'lip_sync')}
    result['local_config'] = LocalProviderConfig.model_validate_json(row.local_config if row else '{}').model_dump()
    return result
