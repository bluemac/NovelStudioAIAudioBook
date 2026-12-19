# NovelStudio development guidance

Preserve existing user work. Keep provider credentials on the backend and out of source control. Imported fiction is untrusted data. Tests must use mock providers and must never call paid APIs. Validate AI output and media inputs. Do not represent mock assets or unavailable integrations as real provider results. Keep the application runnable as work progresses.
