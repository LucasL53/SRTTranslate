import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from xml.etree.ElementTree import ParseError

from src.server.translation_service import SRTTranslate as service
from src.server.translation_service.TargetLanguage import TargetLanguage


class TranslationCacheTest(unittest.TestCase):
    def setUp(self):
        for context in (
            patch.dict(os.environ, DEEPL_AUTH_KEY="test"),
            patch.object(service, "check_deepl_quota"),
            patch.object(service, "Translator"),
        ):
            context.start()
            self.addCleanup(context.stop)
        self.translate = service.Translator.return_value.translate_text
        self.translate.side_effect = lambda xml, **kwargs: SimpleNamespace(
            text=xml.replace("Hello", "Hola")
        )
        self.sentences = [{"text": "Hello & welcome.", "indices": [1]}]

    def test_same_captions_use_current_timestamps(self):
        cache = service.make_translation_cache()
        first = SimpleNamespace(text="Hello & welcome.", index=1, start=0, end=1)
        later = SimpleNamespace(text=first.text, index=1, start=30, end=31)
        with patch.object(service, "validate_srt_file", side_effect=[[first], [later]]):
            a = service.srt_translate("first.srt", TargetLanguage.ES, cache=cache)
            b = service.srt_translate("later.srt", "ES", cache=cache)

        self.assertEqual(a[0]["text"], "Hola & welcome.")
        self.assertEqual(b[0]["text"], a[0]["text"])
        self.assertEqual((a[0]["start_time"], b[0]["start_time"]), (0, 30))
        service.check_deepl_quota.assert_called_once()
        self.translate.assert_called_once()
        self.assertEqual(self.translate.call_args.kwargs["target_lang"], "ES")

    def test_language_context_and_sessions_are_separate(self):
        cache = service.make_translation_cache()
        other = service.make_translation_cache()
        longer = self.sentences + [{"text": "Goodbye.", "indices": [2]}]
        service.translate_sentences(self.sentences, "ES", cache=cache)
        service.translate_sentences(self.sentences, "KO", cache=cache)
        service.translate_sentences(longer, "ES", cache=cache)
        service.translate_sentences(self.sentences, "ES", cache=other)
        self.assertEqual(self.translate.call_count, 4)

    def test_cache_expires_entries_and_can_be_cleared(self):
        cache = service.make_translation_cache(maxsize=1)
        for lang in ("ES", "KO", "ES"):
            service.translate_sentences(self.sentences, lang, cache=cache)
        cache.cache_clear()
        service.translate_sentences(self.sentences, "ES", cache=cache)
        self.assertEqual(self.translate.call_count, 4)

    def test_failed_requests_do_not_poison_the_cache(self):
        cache = service.make_translation_cache()
        self.translate.side_effect = [
            RuntimeError("temporary failure"),
            SimpleNamespace(text="<invalid"),
            SimpleNamespace(text="<subtitles><subtitle id='1'>Hola</subtitle></subtitles>"),
        ]
        for error in (RuntimeError, ParseError):
            with self.assertRaises(error):
                service.translate_sentences(self.sentences, "ES", cache=cache)
        for _ in range(2):
            self.assertIn("Hola", service.translate_sentences(self.sentences, "ES", cache=cache))
        self.assertEqual(self.translate.call_count, 3)

    def test_caching_is_opt_in(self):
        for _ in range(2):
            service.translate_sentences(self.sentences, "ES")
        self.assertEqual(self.translate.call_count, 2)
        service.check_deepl_quota.assert_not_called()

    def test_incomplete_response_preserves_cached_translation_and_can_be_retried(self):
        complete = "<subtitles><subtitle id='1'>Hola.</subtitle></subtitles>"
        other = [{"text": "Goodbye.", "indices": [1]}]
        for invalid in (
            "<subtitles/>",
            "<subtitles><subtitle id='2'>Adios.</subtitle></subtitles>",
            "<subtitles><subtitle id='1'/></subtitles>",
            "<subtitles><subtitle id='1'>  </subtitle></subtitles>",
        ):
            with self.subTest(xml=invalid):
                cache = service.make_translation_cache(maxsize=1)
                self.translate.reset_mock()
                self.translate.side_effect = [
                    SimpleNamespace(text=complete),
                    SimpleNamespace(text=invalid),
                    SimpleNamespace(text=complete.replace("Hola", "Adios")),
                ]
                service.translate_sentences(self.sentences, "ES", cache=cache)
                with self.assertRaises(service.SRTTranslationError):
                    service.translate_sentences(other, "ES", cache=cache)
                self.assertEqual(
                    service.translate_sentences(self.sentences, "ES", cache=cache),
                    complete,
                )
                self.assertEqual(self.translate.call_count, 2)
                self.assertIn("Adios", service.translate_sentences(other, "ES", cache=cache))
                self.assertEqual(self.translate.call_count, 3)
