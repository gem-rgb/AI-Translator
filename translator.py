"""Telegram translation engine with language detection, memory, and routing."""

from __future__ import annotations

import copy
import logging
import os
import re
import threading
import time
from typing import Any

from langdetect import LangDetectException, detect

from config import config
from translation_runtime import (
    ConversationMemory,
    SmartRouter,
    TranslationCandidate,
    TranslationMetrics,
    choose_best_candidate,
    module_available,
    normalize_provider_name,
    normalize_text,
    score_translation_candidate,
    translation_cache_key,
)


logger = logging.getLogger(__name__)


class TranslationCache:
    """LRU cache wrapper for translations keyed by normalized requests."""

    def __init__(self, maxsize: int = 256):
        self._maxsize = max(1, int(maxsize))
        self._cache: dict[tuple[Any, ...], Any] = {}
        self._order: list[tuple[Any, ...]] = []
        self._lock = threading.Lock()

    def get(self, key):
        """Get cached translation or None."""
        with self._lock:
            if key not in self._cache:
                return None

            try:
                self._order.remove(key)
            except ValueError:
                pass
            self._order.append(key)
            return copy.deepcopy(self._cache[key])

    def put(self, key, value):
        """Store a translation in the cache."""
        with self._lock:
            value_copy = copy.deepcopy(value)
            if key in self._cache:
                try:
                    self._order.remove(key)
                except ValueError:
                    pass
            elif len(self._cache) >= self._maxsize and self._order:
                oldest = self._order.pop(0)
                self._cache.pop(oldest, None)

            self._cache[key] = value_copy
            self._order.append(key)

    def resize(self, maxsize: int) -> None:
        with self._lock:
            self._maxsize = max(1, int(maxsize))
            while len(self._cache) > self._maxsize and self._order:
                oldest = self._order.pop(0)
                self._cache.pop(oldest, None)

    def clear(self):
        with self._lock:
            self._cache.clear()
            self._order.clear()

    @property
    def size(self):
        with self._lock:
            return len(self._cache)


class Translator:
    """Main translation engine with caching, memory, and provider routing."""

    def __init__(self):
        self._cache = TranslationCache(maxsize=config["cache_size"])
        self._online_translator = None
        self._offline_model = None
        self._offline_tokenizer = None
        self._memory = ConversationMemory(max_messages=int(config.get("conversation_memory_size", 12)))
        self._metrics = TranslationMetrics()
        self._router = SmartRouter(config)

    def refresh_from_config(self) -> None:
        """Refresh cache and memory limits after settings changes."""
        self._cache.resize(int(config.get("cache_size", 256)))
        self._memory.set_limit(int(config.get("conversation_memory_size", 12)))

    def detect_language(self, text):
        """Detect the language of the given text."""
        if not text or len(text.strip()) < 3:
            return "unknown"

        try:
            return detect(text)
        except LangDetectException:
            return "unknown"

    def _is_message_noise(self, text):
        """Return a reason for skipping obvious non-message content."""
        compact = re.sub(r"\s+", " ", text or "").strip()
        if not compact:
            return True, "empty"

        if re.match(r"^(https?://|www\.)\S+$", compact, re.IGNORECASE):
            return True, "pure_url"

        if re.match(r"^\S+@\S+\.\S+$", compact):
            return True, "email"

        if re.match(r"^[@#][\w.-]+$", compact):
            return True, "handle"

        if re.match(r"^[A-Za-z]:\\", compact):
            return True, "path"

        if re.match(r"^\d{1,2}:\d{2}$", compact):
            return True, "time"

        if re.match(r"^\d+([.,:/-]\d+)*%?$", compact):
            return True, "numeric"

        if re.match(r"^[^\w\s]+$", compact, re.UNICODE):
            return True, "symbols"

        return False, "meaningful"

    def _normalize_context_value(self, value: str | None, fallback: str) -> str:
        return normalize_text(value or fallback).lower() or fallback

    def _translation_provider_names(self) -> list[str]:
        providers = [
            item["name"]
            for item in self.available_providers()
            if item.get("available")
        ]
        return providers or ["google"]

    def _build_provider_chain(self, route, quality_gate: bool = False) -> list[str]:
        chain: list[str] = []
        for name in [route.provider, *route.fallback_chain]:
            provider = normalize_provider_name(name)
            if provider and provider not in chain:
                chain.append(provider)

        if quality_gate:
            for fallback in ("deepl", "openai", "google", "offline", "mymemory", "pons", "linguee"):
                if fallback not in chain:
                    chain.append(fallback)

        return chain or ["google"]

    def _translate_request(
        self,
        text,
        source_lang="auto",
        target_lang=None,
        *,
        style=None,
        domain=None,
        conversation_id=None,
        provider=None,
        realtime=False,
        use_memory=True,
        quality_gate=None,
        reference_id=None,
        metadata=None,
    ):
        cleaned = normalize_text(text)
        target = normalize_text(target_lang or config.get("target_language", "en")) or "en"
        requested_source = normalize_provider_name(source_lang) or normalize_text(source_lang or "auto").lower() or "auto"
        style_value = self._normalize_context_value(style, str(config.get("translation_style", "neutral")))
        domain_value = self._normalize_context_value(domain, str(config.get("translation_domain", "general")))
        conversation_key = str(conversation_id).strip() if conversation_id else None
        provider_hint = normalize_provider_name(provider or config.get("translation_provider", "google"))
        quality_gate_enabled = bool(
            config.get("translation_quality_gate", False) if quality_gate is None else quality_gate
        )
        multi_provider_enabled = bool(config.get("translation_multi_provider", False))
        allow_quality_gate = quality_gate_enabled or multi_provider_enabled

        result = {
            "original": cleaned,
            "translated": cleaned,
            "source_lang": requested_source if requested_source != "unknown" else "auto",
            "target_lang": target,
            "provider": provider_hint or "google",
            "route": "untranslated",
            "style": style_value,
            "domain": domain_value,
            "conversation_id": conversation_key,
            "was_translated": False,
            "filter_reason": None,
            "memory_used": False,
            "from_cache": False,
            "quality_gate": allow_quality_gate,
            "latency_ms": 0.0,
            "provider_candidates": [],
            "provider_errors": [],
            "metadata": metadata or {},
        }

        if not cleaned:
            result["filter_reason"] = "empty"
            return result

        is_noise, reason = self._is_message_noise(cleaned)
        if is_noise:
            result["filter_reason"] = reason
            return result

        if requested_source == "auto":
            detected = self.detect_language(cleaned)
            result["source_lang"] = detected if detected != "unknown" else "auto"
        else:
            result["source_lang"] = requested_source

        if result["source_lang"] != "auto" and result["source_lang"] == target:
            result["filter_reason"] = "already_target_language"
            return result

        memory_context = ""
        memory_signature_value = ""
        if use_memory and conversation_key:
            memory_context = self._memory.context_text(conversation_key)
            memory_signature_value = self._memory.signature(conversation_key)
            result["memory_used"] = bool(memory_context)

        available_names = self._translation_provider_names()
        route = self._router.select_translation_route(
            text=cleaned,
            source_lang=result["source_lang"],
            target_lang=target,
            style=style_value,
            domain=domain_value,
            realtime=bool(realtime),
            provider_hint=provider_hint,
            available_providers=available_names,
            quality_gate=allow_quality_gate,
        )

        cache_key = translation_cache_key(
            text=cleaned,
            source_lang=str(result["source_lang"]),
            target_lang=target,
            style=style_value,
            domain=domain_value,
            provider=provider_hint or route.provider,
            conversation_id=conversation_key,
            realtime=bool(realtime),
            memory_signature_value=memory_signature_value,
            quality_gate=allow_quality_gate,
        )

        cached = self._cache.get(cache_key)
        if cached is not None:
            cached_result = copy.deepcopy(cached)
            cached_result["from_cache"] = True
            cached_result["quality_gate"] = allow_quality_gate
            cached_result["conversation_id"] = conversation_key
            if conversation_key:
                self._remember_translation(
                    conversation_key,
                    original=cleaned,
                    translated=cached_result.get("translated", cleaned),
                    source_lang=str(cached_result.get("source_lang", result["source_lang"])),
                    target_lang=target,
                    style=style_value,
                    domain=domain_value,
                    provider=str(cached_result.get("provider", route.provider)),
                    reference_id=reference_id,
                )
            self._metrics.record(
                str(cached_result.get("provider", route.provider)),
                success=True,
                cache_hit=True,
                latency_ms=0.0,
                route=cached_result.get("route", route.reason),
                style=style_value,
                domain=domain_value,
                realtime=bool(realtime),
                target_lang=target,
                character_count=len(cleaned),
                billable_character_count=0,
            )
            return cached_result

        start = time.perf_counter()
        provider_chain = self._build_provider_chain(route, quality_gate=allow_quality_gate)
        candidate_results: list[TranslationCandidate] = []
        candidate_errors: list[dict[str, Any]] = []
        selected_candidate: TranslationCandidate | None = None
        last_error: Exception | None = None

        for index, provider_name in enumerate(provider_chain):
            try:
                translated = self._translate_with_provider(
                    provider_name,
                    cleaned,
                    str(result["source_lang"]),
                    target,
                    style=style_value,
                    domain=domain_value,
                    memory_context=memory_context,
                    conversation_id=conversation_key,
                )
                candidate = TranslationCandidate(
                    provider=provider_name,
                    translated=translated,
                    score=score_translation_candidate(
                        cleaned,
                        translated,
                        style=style_value,
                        domain=domain_value,
                    ),
                    metadata={
                        "route": route.reason,
                        "order": index,
                    },
                )
                candidate_results.append(candidate)
                if not allow_quality_gate:
                    selected_candidate = candidate
                    break
            except Exception as exc:
                last_error = exc
                candidate_errors.append({"provider": provider_name, "error": str(exc)})
                logger.debug("Translation provider %s failed: %s", provider_name, exc)

        if selected_candidate is None and candidate_results:
            if allow_quality_gate and len(candidate_results) > 1:
                selected_candidate = choose_best_candidate(
                    cleaned,
                    candidate_results,
                    style=style_value,
                    domain=domain_value,
                )
            else:
                selected_candidate = candidate_results[0]

        if selected_candidate is None:
            result["route"] = route.reason
            result["provider_candidates"] = []
            result["provider_errors"] = candidate_errors
            result["filter_reason"] = "translation_failed"
            self._metrics.record(
                route.provider,
                success=False,
                cache_hit=False,
                latency_ms=(time.perf_counter() - start) * 1000,
                route=route.reason,
                style=style_value,
                domain=domain_value,
                realtime=bool(realtime),
                target_lang=target,
                character_count=len(cleaned),
                billable_character_count=0,
            )
            return result

        translated_value = normalize_text(selected_candidate.translated) or cleaned
        result.update(
            {
                "translated": translated_value,
                "provider": selected_candidate.provider,
                "route": route.reason,
                "was_translated": translated_value.strip() != cleaned.strip(),
                "provider_candidates": [candidate.to_dict() for candidate in candidate_results],
                "provider_errors": candidate_errors,
                "latency_ms": round((time.perf_counter() - start) * 1000, 3),
                "quality_gate": allow_quality_gate,
            }
        )

        if conversation_key:
            self._remember_translation(
                conversation_key,
                original=cleaned,
                translated=translated_value,
                source_lang=str(result["source_lang"]),
                target_lang=target,
                style=style_value,
                domain=domain_value,
                provider=str(result["provider"]),
                reference_id=reference_id,
            )

        self._cache.put(cache_key, result)
        self._metrics.record(
            str(result["provider"]),
            success=bool(candidate_results),
            cache_hit=False,
            latency_ms=result["latency_ms"],
            route=route.reason,
            style=style_value,
            domain=domain_value,
            realtime=bool(realtime),
            target_lang=target,
            character_count=len(cleaned),
            billable_character_count=len(cleaned),
        )
        if metadata:
            result["metadata"] = metadata
        return copy.deepcopy(result)

    def _remember_translation(
        self,
        conversation_id,
        *,
        original,
        translated,
        source_lang,
        target_lang,
        style,
        domain,
        provider,
        reference_id=None,
    ) -> None:
        self._memory.remember(
            conversation_id,
            original=original,
            translated=translated,
            source_lang=source_lang,
            target_lang=target_lang,
            style=style,
            domain=domain,
            provider=provider,
            reference_id=reference_id,
        )

    def _translate_with_provider(
        self,
        provider_name: str,
        text: str,
        source_lang: str,
        target_lang: str,
        *,
        style: str,
        domain: str,
        memory_context: str = "",
        conversation_id: str | None = None,
    ) -> str:
        provider = normalize_provider_name(provider_name)
        if provider == "offline":
            return self._translate_offline(text, target_lang)
        if provider == "deepl":
            return self._translate_deepl(
                text,
                source_lang,
                target_lang,
                style=style,
                domain=domain,
                memory_context=memory_context,
                conversation_id=conversation_id,
            )
        if provider == "openai":
            return self._translate_openai(
                text,
                source_lang,
                target_lang,
                style=style,
                domain=domain,
                memory_context=memory_context,
                conversation_id=conversation_id,
            )
        if provider in {"google", "mymemory", "pons", "linguee"}:
            configured = normalize_provider_name(config.get("translation_provider", "google"))
            if provider == configured:
                return self._translate_online(text, source_lang, target_lang)
            return self._translate_online_provider(text, source_lang, target_lang, provider)
        raise RuntimeError(f"Unsupported translation provider: {provider}")

    def _translate_online(self, text, source_lang, target_lang):
        """Translate using the configured online provider via deep-translator."""
        provider_name = normalize_provider_name(config.get("translation_provider", "google")) or "google"
        return self._translate_online_provider(text, source_lang, target_lang, provider_name)

    def _translate_online_provider(self, text, source_lang, target_lang, provider_name):
        """Translate using a specific deep-translator provider."""
        try:
            from deep_translator import (
                GoogleTranslator,
                LingueeTranslator,
                MyMemoryTranslator,
                PonsTranslator,
            )
        except Exception as exc:
            raise RuntimeError("Online translation requires 'deep-translator'.") from exc

        provider = normalize_provider_name(provider_name) or "google"

        try:
            if provider == "mymemory":
                translator = MyMemoryTranslator(source=source_lang, target=target_lang)
            elif provider == "pons":
                translator = PonsTranslator(source=source_lang, target=target_lang)
            elif provider == "linguee":
                translator = LingueeTranslator(source=source_lang, target=target_lang)
            else:
                translator = GoogleTranslator(source=source_lang, target=target_lang)
        except Exception as exc:
            logger.warning(
                "Provider %s initialization failed, falling back to Google: %s",
                provider,
                exc,
            )
            translator = GoogleTranslator(source=source_lang, target=target_lang)

        if len(text) > 4500:
            chunks = self._split_text(text, 4500)
            results = [translator.translate(chunk) for chunk in chunks]
            return "\n".join(results)

        result = translator.translate(text)
        return result or text

    def _translate_deepl(
        self,
        text: str,
        source_lang: str,
        target_lang: str,
        *,
        style: str,
        domain: str,
        memory_context: str,
        conversation_id: str | None,
    ) -> str:
        try:
            import deepl
        except Exception as exc:
            raise RuntimeError("DeepL translation requires the 'deepl' package.") from exc

        auth_key = (
            config.get("deepl_api_key")
            or os.getenv("DEEPL_AUTH_KEY")
            or os.getenv("DEEPL_API_KEY")
        )
        if not auth_key:
            raise RuntimeError("DeepL translation requires an API key.")

        translator = deepl.Translator(auth_key)
        source_arg = None if source_lang in {"auto", "unknown"} else source_lang.upper()
        target_arg = target_lang.upper()
        result = translator.translate_text(
            text,
            source_lang=source_arg,
            target_lang=target_arg,
            context=memory_context or None,
        )
        return getattr(result, "text", str(result))

    def _translate_openai(
        self,
        text: str,
        source_lang: str,
        target_lang: str,
        *,
        style: str,
        domain: str,
        memory_context: str,
        conversation_id: str | None,
    ) -> str:
        api_key = config.get("openai_api_key") or os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OpenAI translation requires an API key.")

        try:
            from openai import OpenAI
        except Exception as exc:
            raise RuntimeError("OpenAI translation requires the 'openai' package.") from exc

        client = OpenAI(api_key=api_key)
        model_name = str(config.get("openai_translation_model", "gpt-4.1-mini"))
        prompt = (
            "Translate the text below.\n"
            f"Source language: {source_lang}\n"
            f"Target language: {target_lang}\n"
            f"Style: {style}\n"
            f"Domain: {domain}\n"
            "Use the conversation context when it helps maintain consistency.\n"
            f"Context:\n{memory_context or 'None'}\n\n"
            "Text:\n"
            f"{text}\n"
            "Return only the translated text."
        )

        try:
            response = client.responses.create(model=model_name, input=prompt)
            translated = getattr(response, "output_text", "") or ""
            if translated:
                return normalize_text(translated)
        except Exception as exc:
            logger.debug("OpenAI responses API failed, falling back to chat completions: %s", exc)

        response = client.chat.completions.create(
            model=model_name,
            messages=[
                {
                    "role": "system",
                    "content": "You are a precise translation engine. Return only the translated text.",
                },
                {
                    "role": "user",
                    "content": prompt,
                },
            ],
            temperature=0,
        )
        translated = response.choices[0].message.content if response.choices else ""
        return normalize_text(translated or text)

    def _translate_offline(self, text, target_lang):
        """Translate using HuggingFace MarianMT model (offline)."""
        if self._offline_model is None:
            self._load_offline_model(target_lang)

        inputs = self._offline_tokenizer(
            text,
            return_tensors="pt",
            truncation=True,
            max_length=512,
        )
        outputs = self._offline_model.generate(**inputs)
        result = self._offline_tokenizer.decode(outputs[0], skip_special_tokens=True)
        return result

    def _load_offline_model(self, target_lang):
        """Load HuggingFace MarianMT model for offline translation."""
        try:
            from transformers import MarianMTModel, MarianTokenizer

            model_name = f"Helsinki-NLP/opus-mt-mul-{target_lang}"
            logger.info("Loading offline model: %s", model_name)
            self._offline_tokenizer = MarianTokenizer.from_pretrained(model_name)
            self._offline_model = MarianMTModel.from_pretrained(model_name)
            logger.info("Offline model loaded successfully")
        except ImportError:
            raise RuntimeError(
                "Offline translation requires: pip install transformers sentencepiece torch"
            )
        except Exception as exc:
            raise RuntimeError(f"Failed to load offline model: {exc}") from exc

    @staticmethod
    def _split_text(text, max_length):
        """Split text into chunks at sentence boundaries."""
        sentences = text.replace("\n", " \n ").split(". ")
        chunks = []
        current = ""
        for sentence in sentences:
            if len(current) + len(sentence) > max_length:
                if current:
                    chunks.append(current.strip())
                current = sentence
            else:
                current += ". " + sentence if current else sentence
        if current:
            chunks.append(current.strip())
        return chunks

    def process(self, text, target_lang=None):
        """Translate a message and return the structured result."""
        return self.process_text(text, target_lang=target_lang)

    def translate(
        self,
        text,
        source_lang="auto",
        target_lang=None,
        *,
        style=None,
        domain=None,
        conversation_id=None,
        provider=None,
        realtime=False,
        use_memory=True,
        quality_gate=None,
        reference_id=None,
        metadata=None,
    ):
        """Translate text to the target language and return the translated string."""
        result = self._translate_request(
            text,
            source_lang=source_lang,
            target_lang=target_lang,
            style=style,
            domain=domain,
            conversation_id=conversation_id,
            provider=provider,
            realtime=realtime,
            use_memory=use_memory,
            quality_gate=quality_gate,
            reference_id=reference_id,
            metadata=metadata,
        )
        return result["translated"]

    def process_text(
        self,
        text,
        target_lang=None,
        *,
        source_lang="auto",
        style=None,
        domain=None,
        conversation_id=None,
        provider=None,
        realtime=False,
        use_memory=True,
        quality_gate=None,
        reference_id=None,
        metadata=None,
    ):
        """Translate a message and return the structured result."""
        return self._translate_request(
            text,
            source_lang=source_lang,
            target_lang=target_lang,
            style=style,
            domain=domain,
            conversation_id=conversation_id,
            provider=provider,
            realtime=realtime,
            use_memory=use_memory,
            quality_gate=quality_gate,
            reference_id=reference_id,
            metadata=metadata,
        )

    def process_telegram(
        self,
        text,
        target_lang=None,
        *,
        source_lang="auto",
        style=None,
        domain=None,
        conversation_id=None,
        provider=None,
        realtime=False,
        use_memory=True,
        quality_gate=None,
        reference_id=None,
        metadata=None,
    ):
        """Backward-compatible wrapper for Telegram message processing."""
        return self.process_text(
            text,
            target_lang=target_lang,
            source_lang=source_lang,
            style=style,
            domain=domain,
            conversation_id=conversation_id,
            provider=provider,
            realtime=realtime,
            use_memory=use_memory,
            quality_gate=quality_gate,
            reference_id=reference_id,
            metadata=metadata,
        )

    async def stream_translate(
        self,
        message: str,
        *,
        target_lang=None,
        source_lang="auto",
        style=None,
        domain=None,
        conversation_id=None,
        provider=None,
    ):
        """Streaming translation engine generating translated chunks in real-time."""
        import asyncio
        if not message:
            return

        chunks = self._split_text(message, 150)  # Stream in smaller chunks
        for chunk in chunks:
            # Yield translation results asynchronously without blocking
            translated_chunk = await asyncio.to_thread(
                self.translate,
                chunk,
                source_lang=source_lang,
                target_lang=target_lang,
                style=style,
                domain=domain,
                conversation_id=conversation_id,
                provider=provider,
                realtime=True,
                use_memory=True,
            )
            yield translated_chunk

    def batch_translate(self, texts, *, target_lang=None, **kwargs):
        """Translate a batch of texts with the same settings."""
        return [
            self.process_text(text, target_lang=target_lang, **kwargs)
            for text in texts
        ]

    def available_providers(self) -> list[dict[str, Any]]:
        """Return translation provider capabilities for the API."""
        current_provider = normalize_provider_name(config.get("translation_provider", "google"))
        current_mode = normalize_provider_name(config.get("translation_mode", "online"))
        api_key_openai = bool(config.get("openai_api_key") or os.getenv("OPENAI_API_KEY"))
        api_key_deepl = bool(config.get("deepl_api_key") or os.getenv("DEEPL_AUTH_KEY") or os.getenv("DEEPL_API_KEY"))
        return [
            {
                "name": "google",
                "kind": "online",
                "available": module_available("deep_translator"),
                "selected": current_provider == "google",
            },
            {
                "name": "mymemory",
                "kind": "online",
                "available": module_available("deep_translator"),
                "selected": current_provider == "mymemory",
            },
            {
                "name": "pons",
                "kind": "online",
                "available": module_available("deep_translator"),
                "selected": current_provider == "pons",
            },
            {
                "name": "linguee",
                "kind": "online",
                "available": module_available("deep_translator"),
                "selected": current_provider == "linguee",
            },
            {
                "name": "offline",
                "kind": "local",
                "available": module_available("transformers"),
                "selected": current_mode == "offline" or current_provider == "offline",
            },
            {
                "name": "openai",
                "kind": "llm",
                "available": module_available("openai") and api_key_openai,
                "selected": current_provider == "openai",
            },
            {
                "name": "deepl",
                "kind": "premium",
                "available": module_available("deepl") and api_key_deepl,
                "selected": current_provider == "deepl",
            },
        ]

    def metrics_snapshot(self) -> dict[str, Any]:
        return self._metrics.snapshot()

    def memory_snapshot(self, conversation_id: str | None = None) -> dict[str, Any]:
        return self._memory.snapshot(conversation_id)

    @property
    def cache_size(self):
        return self._cache.size

    def clear_cache(self):
        self._cache.clear()

    def clear_memory(self, conversation_id: str | None = None) -> None:
        self._memory.clear(conversation_id)


# Module-level convenience instance
translator = Translator()
