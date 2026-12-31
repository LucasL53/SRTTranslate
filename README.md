# SRTTranslate
Translating Captions using DeepL API

## Reusing translations

Pass the same cache to repeated calls in one session to avoid asking DeepL
to translate identical captions again.

```python
from src.server.translation_service.SRTTranslate import make_translation_cache, srt_translate

cache = make_translation_cache(maxsize=16)
original = srt_translate("episode.srt", "JA", cache=cache)
retimed = srt_translate("episode-retimed.srt", "JA", cache=cache)
cache.cache_clear()
```

The cache matches the complete subtitle XML and target language, so a change
to the surrounding dialogue produces a new translation. Timestamps are applied
from the current file on every call. A cache keeps up to 16 requests and
responses in memory by default. Use separate caches for different users and
discard or clear each cache at the end of its session. Omitting `cache` keeps
translations uncached.
