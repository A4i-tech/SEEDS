from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends
from pymongo import UpdateOne
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import BulkWriteError

from app.models.requests.translation_requests import ExtractItem
from app.platform.auth.dependencies import get_db
from app.platform.error_handling import NotFoundError, ValidationError
from app.platform.redis_client import RedisClient, get_redis_client
from app.platform.settings import get_settings
from app.providers.translation_provider import (
    TransientTranslationError,
    TranslationProvider,
    get_translation_provider,
)
from app.repositories.glossary_repository import GlossaryRepository
from app.repositories.translation_audit_repository import TranslationAuditRepository
from app.repositories.translation_repository import TranslationRepository
from app.repositories.translation_rule_repository import TranslationRuleRepository
from app.repositories.translation_version_repository import TranslationVersionRepository
from app.repositories.website_repository import WebsiteRepository
from app.services.glossary_normalizer import GlossaryNormalizer
from app.services.placeholder_protector import mask, unmask
from app.services.quality_scorer import is_low_confidence, score_translation
from app.services.translation_rules import (
    RuleSet,
    find_exclusion,
    find_override,
    needs_generation,
    served_text,
)

logger = logging.getLogger(__name__)


def _describe(rule: dict[str, Any]) -> str:
    return f"{rule['kind']} {rule['text']!r} lang={rule['lang']} translation={rule['translation']!r}"


class TranslationService:
    _RUNTIME_BATCH_ITEMS = 50
    _RUNTIME_BATCH_CHARS = 45_000

    def __init__(
        self,
        db: AsyncDatabase,
        provider_factory: Callable[[], TranslationProvider],
        redis: RedisClient,
        enforce_lang_validation: bool = True,
    ) -> None:
        self._redis = redis
        self._repo = TranslationRepository(db)
        self._provider_factory = provider_factory
        self._provider_instance: TranslationProvider | None = None
        self._glossary_repo = GlossaryRepository(db)
        self._glossary = GlossaryNormalizer()
        self._version_repo = TranslationVersionRepository(db)
        self._audit_repo = TranslationAuditRepository(db)
        self._rule_repo = TranslationRuleRepository(db)
        self._website_repo = WebsiteRepository(db)
        self._enforce_lang_validation = enforce_lang_validation

    @property
    def _provider(self) -> TranslationProvider:
        if self._provider_instance is None:
            self._provider_instance = self._provider_factory()
        return self._provider_instance

    async def _ensure_site_active(self, site_id: str) -> dict[str, Any]:
        website = await self._website_repo.find_by_site_id(site_id)
        if not website or website.get("status") != "Active":
            raise NotFoundError("website", site_id)
        return website

    async def _ensure_site_owned_by_tenant(self, site_id: str, tenant_id: str) -> dict[str, Any]:
        website = await self._website_repo.find_by_site_id(site_id)
        if not website or website.get("tenant_id") != tenant_id:
            raise NotFoundError("website", site_id)
        return website

    async def _get_translation_owned_by_tenant(self, translation_id: str, tenant_id: str) -> dict[str, Any]:
        doc = await self._repo.find_by_id(translation_id)
        if doc is None:
            raise NotFoundError("Translation", translation_id)
        await self._ensure_site_owned_by_tenant(doc["site_id"], tenant_id)
        return doc

    async def _get_editable_translation(
        self, translation_id: str, tenant_id: str
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        doc = await self._get_translation_owned_by_tenant(translation_id, tenant_id)
        rules = await self._rules_for_docs(doc["site_id"], [doc])
        if find_exclusion(rules, doc["source_text"]):
            raise ValidationError(
                "This text matches an exclusion rule, so it stays in the source language. Delete the rule to edit it."
            )
        return doc, rules

    async def _ensure_lang_enabled(self, site_id: str, lang: str) -> None:
        if not self._enforce_lang_validation:
            return
        website = await self._website_repo.find_by_site_id(site_id)
        codes = {entry["code"] for entry in (website or {}).get("languages") or [] if entry.get("enabled")}
        if lang not in codes:
            raise ValidationError(f"lang {lang!r} is not an enabled language for this site")

    async def _audit(
        self,
        *,
        translation_id: str,
        site_id: str,
        route: str,
        key: str,
        action: str,
        actor: str,
        lang: str | None = None,
        provider: str | None = None,
        detail: str = "",
    ) -> None:
        await self._repo.append_audit_entry(translation_id, action, actor, detail=detail)
        await self._audit_repo.record(
            site_id=site_id,
            route=route,
            key=key,
            action=action,
            actor=actor,
            lang=lang,
            provider=provider,
            detail=detail,
        )

    @staticmethod
    def _cache_key(site_id: str, route: str | None = None, lang: str | None = None) -> str:
        return f"trc:{site_id}:" if route is None else f"trc:{site_id}:{lang}:{route}"

    async def _cache_keys(self, site_id: str, routes: list[str]) -> list[str]:
        if not routes:
            return []
        website = await self._website_repo.find_by_site_id(site_id)
        langs = [entry["code"] for entry in (website or {}).get("languages") or []]
        return [self._cache_key(site_id, route, lang) for route in routes for lang in langs]

    async def extract_items(
        self,
        site_id: str,
        items: list[ExtractItem],
    ) -> None:
        await self._ensure_site_active(site_id)
        known = await self._repo.find_route_keys(site_id, list({item.route for item in items}))
        new_routes = {item.route for item in items if (item.route, item.key) not in known}
        await self._repo.upsert_sources(site_id, items)
        await self._redis.delete_cached(*await self._cache_keys(site_id, list(new_routes)))

    async def _persist_translation(
        self, site_id: str, route: str, doc: dict[str, Any], lang: str,
        translated: str, provider_name: str, quality_score: float = 1.0,
        auto_approved: bool = False,
    ) -> None:
        actor = f"system:{provider_name}"
        await self._repo.save_translation(
            site_id=site_id, route=route, key=doc["key"], lang=lang,
            text=translated, provider=provider_name, quality_score=quality_score, created_by=actor,
            auto_approved=auto_approved,
        )
        await self._audit(
            translation_id=str(doc["_id"]), site_id=site_id, route=route, key=doc["key"],
            action="translated", actor=actor, lang=lang, provider=provider_name,
        )

    async def runtime_translate(self, site_id: str, route: str, lang: str) -> dict[str, str]:
        await self._ensure_site_active(site_id)
        await self._ensure_lang_enabled(site_id, lang)
        key = self._cache_key(site_id, route, lang)
        cached = await self._redis.get_cached(key)
        if cached is not None:
            return cached
        result, generated = await self._generate_translations(
            site_id, route, lang, serve_pending=self._is_first_party(site_id)
        )
        if result and not generated:
            await self._redis.set_cached(key, result, get_settings().translation_cache_ttl_seconds)
        return result

    async def generate_for_review(self, site_id: str, tenant_id: str, route: str, lang: str) -> dict[str, str]:
        website = await self._ensure_site_owned_by_tenant(site_id, tenant_id)
        if website.get("status") != "Active":
            raise NotFoundError("website", site_id)
        await self._ensure_lang_enabled(site_id, lang)
        result, _ = await self._generate_translations(site_id, route, lang, serve_pending=True)
        await self._redis.delete_cached(self._cache_key(site_id, route, lang))
        return result

    def _is_first_party(self, site_id: str) -> bool:
        ids = getattr(get_settings(), "first_party_site_ids", "") or ""
        if not ids:
            return False
        return site_id in {s.strip() for s in ids.split(",") if s.strip()}

    async def _generate_translations(
        self, site_id: str, route: str, lang: str, serve_pending: bool
    ) -> tuple[dict[str, str], bool]:
        first_party = self._is_first_party(site_id)
        docs = await self._repo.find_by_route(site_id, route)
        rules = await self._rules_for_docs(site_id, docs)
        result: dict[str, str] = {}
        glossary_cache: dict[str, list[dict[str, Any]]] = {}
        pending: list[tuple[dict[str, Any], str, dict[str, str], str, str]] = []
        matches = await self._repo.find_exact_matches(
            site_id,
            [d for d in docs if needs_generation(rules, d, lang)],
            lang,
            get_settings().translation_memory_batch_size,
        )

        for doc in docs:
            if not needs_generation(rules, doc, lang):
                result[doc["key"]] = served_text(rules, doc, lang, first_party)
                continue

            source_lang = doc.get("source_lang", "en")
            if lang not in glossary_cache:
                glossary_cache[lang] = await self._glossary_repo.find_by_lang(lang)
            normalized = self._glossary.apply(doc["source_text"], glossary_cache[lang])

            translated = matches.get((source_lang, doc["source_text"]))
            if translated is not None:
                await self._persist_translation(
                    site_id, route, doc, lang, translated, "TranslationMemory", 1.0, auto_approved=True
                )
                result[doc["key"]] = translated
                continue

            masked, pmap = mask(normalized)
            pending.append((doc, masked, pmap, source_lang, normalized))

        await self._runtime_batch_ai(site_id, route, lang, pending, result, serve_pending)
        return result, any(needs_generation(rules, doc, lang) for doc in docs)

    async def _runtime_batch_ai(self, site_id, route, lang, pending, result, serve_pending) -> None:
        by_src: dict[str, list] = {}
        for entry in pending:
            by_src.setdefault(entry[3], []).append(entry)

        for source_lang, entries in by_src.items():
            for chunk in self._chunk(entries):
                masked_texts = [m for (_d, m, _p, _s, _n) in chunk]
                try:
                    outs = await self._provider.translate_batch(masked_texts, source_lang, lang)
                    for (doc, _m, pmap, _s, normalized), out in zip(chunk, outs, strict=True):
                        translated = unmask(out, pmap)
                        quality = score_translation(normalized, out, pmap)
                        await self._persist_translation(site_id, route, doc, lang, translated, type(self._provider).__name__, quality)
                        result[doc["key"]] = translated if serve_pending else doc["source_text"]
                except (TransientTranslationError, ValueError):
                    for doc, masked, pmap, _s, normalized in chunk:
                        try:
                            out = await self._provider.translate(masked, source_lang, lang)
                        except TransientTranslationError:
                            result[doc["key"]] = doc["source_text"]
                            continue
                        translated = unmask(out, pmap)
                        quality = score_translation(normalized, out, pmap)
                        await self._persist_translation(site_id, route, doc, lang, translated, type(self._provider).__name__, quality)
                        result[doc["key"]] = translated if serve_pending else doc["source_text"]

    def _chunk(self, entries: list) -> list[list]:
        out: list[list] = []
        cur: list = []
        cur_chars = 0
        for e in entries:
            clen = len(e[1])
            if cur and (len(cur) >= self._RUNTIME_BATCH_ITEMS or cur_chars + clen > self._RUNTIME_BATCH_CHARS):
                out.append(cur)
                cur, cur_chars = [], 0
            cur.append(e)
            cur_chars += clen
        if cur:
            out.append(cur)
        return out

    async def get_or_translate(self, site_id: str, route: str, lang: str) -> dict[str, str]:
        docs = await self._repo.find_by_route(site_id, route)
        rules = await self._rules_for_docs(site_id, docs)
        result: dict[str, str] = {}
        first_party = self._is_first_party(site_id)
        matches = await self._repo.find_exact_matches(
            site_id,
            [d for d in docs if needs_generation(rules, d, lang)],
            lang,
            get_settings().translation_memory_batch_size,
        )

        for doc in docs:
            if not needs_generation(rules, doc, lang):
                result[doc["key"]] = served_text(rules, doc, lang, first_party)
                continue

            source_lang = doc.get("source_lang", "en")
            glossary_terms = await self._glossary_repo.find_by_lang(lang)
            normalized_text = self._glossary.apply(doc["source_text"], glossary_terms)

            translated = matches.get((source_lang, doc["source_text"]))
            auto_approved = False
            if translated is not None:
                provider_name = "TranslationMemory"
                quality_score = 1.0
                auto_approved = True
            else:
                masked_text, placeholder_map = mask(normalized_text)
                try:
                    masked_translated = await self._provider.translate(
                        text=masked_text,
                        source_lang=source_lang,
                        target_lang=lang,
                    )
                except TransientTranslationError:
                    result[doc["key"]] = doc["source_text"]
                    continue
                translated = unmask(masked_translated, placeholder_map)
                provider_name = type(self._provider).__name__
                quality_score = score_translation(normalized_text, masked_translated, placeholder_map)

            actor = f"system:{provider_name}"
            await self._repo.save_translation(
                site_id=site_id,
                route=route,
                key=doc["key"],
                lang=lang,
                text=translated,
                provider=provider_name,
                quality_score=quality_score,
                created_by=actor,
                auto_approved=auto_approved,
            )
            await self._audit(
                translation_id=str(doc["_id"]),
                site_id=site_id,
                route=route,
                key=doc["key"],
                action="translated",
                actor=actor,
                lang=lang,
                provider=provider_name,
            )
            result[doc["key"]] = translated if (auto_approved or first_party) else doc["source_text"]

        await self._redis.delete_cached(self._cache_key(site_id, route, lang))
        return result

    async def list_routes(self, site_id: str, tenant_id: str) -> list[str]:
        await self._ensure_site_owned_by_tenant(site_id, tenant_id)
        return await self._repo.list_routes(site_id)

    async def list_translations(
        self,
        site_id: str,
        tenant_id: str | None = None,
        route: str | None = None,
        status: str | None = None,
        low_confidence_only: bool = False,
    ) -> list[dict[str, Any]]:
        if tenant_id is not None:
            await self._ensure_site_owned_by_tenant(site_id, tenant_id)
        if route:
            docs = await self._repo.find_by_route(site_id, route)
            if status:
                docs = [doc for doc in docs if doc.get("status") == status]
        else:
            docs = await self._repo.find_by_site(site_id, status)

        if low_confidence_only:
            threshold = get_settings().low_confidence_threshold
            docs = [
                doc
                for doc in docs
                if any(
                    is_low_confidence(t.get("quality_score"), threshold)
                    for t in (doc.get("translations") or {}).values()
                )
            ]

        rules = await self._rules_for_docs(site_id, docs)
        for doc in docs:
            exclusion = find_exclusion(rules, doc["source_text"])
            doc["exclusion_rule_id"] = str(exclusion["_id"]) if exclusion else ""
            doc["exclusion_pattern"] = exclusion["text"] if exclusion else ""
            doc["shared"] = {}
            for lang in () if exclusion else rules.override_langs:
                own = (doc.get("translations") or {}).get(lang, {})
                override = find_override(rules, doc["source_text"], lang)
                if override and own.get("status") != "approved":
                    doc["shared"][lang] = {"rule_id": str(override["_id"]), "translation": override["translation"]}
        return docs

    async def bulk_approve_pending(
        self,
        site_id: str,
        tenant_id: str,
        approved_by: str,
        route: str | None = None,
        lang: str | None = None,
    ) -> dict[str, int]:
        await self._ensure_site_owned_by_tenant(site_id, tenant_id)
        docs = await self.list_translations(site_id, route=route)
        rules = await self._rules_for_docs(site_id, docs)

        now = datetime.now(UTC)
        ops: list[UpdateOne] = []
        op_translation_ids: list[str] = []
        op_lang_counts: list[int] = []
        versions_by_translation: dict[str, list[dict[str, Any]]] = {}
        audits_by_translation: dict[str, list[dict[str, Any]]] = {}
        approved = 0
        skipped = 0

        for doc in docs:
            translation_id = str(doc["_id"])
            excluded = find_exclusion(rules, doc["source_text"]) is not None
            translations_snapshot = dict(doc.get("translations") or {})
            version = doc.get("version", 0)
            set_fields: dict[str, Any] = {}
            audit_pushes: list[dict[str, Any]] = []
            lang_count = 0

            for doc_lang, entry in (doc.get("translations") or {}).items():
                if lang and doc_lang != lang:
                    continue
                if (
                    entry.get("status") in ("approved", "rejected")
                    or excluded
                    or find_override(rules, doc["source_text"], doc_lang)
                ):
                    skipped += 1
                    continue

                version += 1
                versions_by_translation.setdefault(translation_id, []).append({
                    "translation_id": translation_id,
                    "version": version,
                    "translations": translations_snapshot,
                    "approved_by": approved_by,
                    "approved_at": now,
                    "created_at": now,
                })
                set_fields[f"translations.{doc_lang}.status"] = "approved"
                set_fields[f"translations.{doc_lang}.approved_by"] = approved_by
                set_fields[f"translations.{doc_lang}.approved_at"] = now
                set_fields[f"translations.{doc_lang}.quality_score"] = 1.0
                set_fields["status"] = "approved"
                set_fields["approved_by"] = approved_by
                set_fields["approved_at"] = now
                set_fields["version"] = version
                set_fields["updated_at"] = now
                audit_pushes.append(
                    {"action": "approved", "actor": approved_by, "detail": f"version={version}", "at": now}
                )
                audits_by_translation.setdefault(translation_id, []).append({
                    "site_id": site_id,
                    "route": doc["route"],
                    "key": doc["key"],
                    "lang": doc_lang,
                    "action": "approved",
                    "actor": approved_by,
                    "provider": None,
                    "detail": f"version={version}",
                    "at": now,
                })
                translations_snapshot = {
                    **translations_snapshot,
                    doc_lang: {**entry, "status": "approved", "approved_by": approved_by, "approved_at": now},
                }
                approved += 1
                lang_count += 1

            if lang_count:
                ops.append(
                    UpdateOne(
                        {"_id": doc["_id"]},
                        {"$set": set_fields, "$push": {"audit_log": {"$each": audit_pushes}}},
                    )
                )
                op_translation_ids.append(translation_id)
                op_lang_counts.append(lang_count)

        failed = 0
        failed_translation_ids: set[str] = set()
        if ops:
            try:
                await self._repo.bulk_approve(ops)
            except BulkWriteError as exc:
                for err in exc.details.get("writeErrors", []):
                    idx = err["index"]
                    failed_translation_ids.add(op_translation_ids[idx])
                    failed += op_lang_counts[idx]
                approved -= failed
                logger.warning(
                    "bulk_approve_pending: %d translation(s) failed to update",
                    failed,
                    extra={"site_id": site_id, "route": route},
                )
            await self._redis.delete_cached(*{
                self._cache_key(site_id, a["route"], a["lang"])
                for entries in audits_by_translation.values()
                for a in entries
            })

        version_docs = [
            v for tid, vs in versions_by_translation.items() if tid not in failed_translation_ids for v in vs
        ]
        audit_docs = [
            a for tid, aes in audits_by_translation.items() if tid not in failed_translation_ids for a in aes
        ]
        if version_docs:
            await self._version_repo.add_versions_bulk(version_docs)
        if audit_docs:
            await self._audit_repo.record_bulk(audit_docs)

        return {"approved": approved, "skipped": skipped, "failed": failed}

    async def get_translation(self, translation_id: str, tenant_id: str) -> dict[str, Any]:
        return await self._get_translation_owned_by_tenant(translation_id, tenant_id)

    async def update_translation(
        self, translation_id: str, tenant_id: str, lang: str, text: str, editor: str = ""
    ) -> dict[str, Any]:
        doc, rules = await self._get_editable_translation(translation_id, tenant_id)
        await self._repo.update_translation_text(translation_id, lang, text)
        await self._redis.delete_cached(self._cache_key(doc["site_id"], doc["route"], lang))
        await self._audit(
            translation_id=translation_id,
            site_id=doc["site_id"],
            route=doc["route"],
            key=doc["key"],
            action="edited",
            actor=editor,
            lang=lang,
            detail=f"lang={lang}",
        )
        if find_override(rules, doc["source_text"], lang):
            doc["translations"].setdefault(lang, {})["text"] = text
            return await self._approve(doc, translation_id, tenant_id, lang, editor)
        return await self._get_translation_owned_by_tenant(translation_id, tenant_id)

    async def approve_translation(
        self, translation_id: str, tenant_id: str, lang: str, approved_by: str
    ) -> dict[str, Any]:
        doc, _ = await self._get_editable_translation(translation_id, tenant_id)
        if lang not in doc["translations"]:
            raise ValidationError(f"This page has no '{lang}' translation to approve.")
        if not doc["translations"][lang]["text"].strip():
            raise ValidationError("Cannot approve a blank translation.")
        return await self._approve(doc, translation_id, tenant_id, lang, approved_by)

    async def _approve(
        self, doc: dict[str, Any], translation_id: str, tenant_id: str, lang: str, approved_by: str
    ) -> dict[str, Any]:
        next_version = doc.get("version", 0) + 1
        approved_at = datetime.now(UTC)

        await self._version_repo.add_version(
            translation_id=translation_id,
            version=next_version,
            translations=doc.get("translations") or {},
            approved_by=approved_by,
            approved_at=approved_at,
        )
        await self._repo.approve_translation(translation_id, lang, approved_by, version=next_version)
        await self._redis.delete_cached(self._cache_key(doc["site_id"], doc["route"], lang))
        await self._audit(
            translation_id=translation_id,
            site_id=doc["site_id"],
            route=doc["route"],
            key=doc["key"],
            action="approved",
            actor=approved_by,
            lang=lang,
            detail=f"version={next_version}",
        )
        return await self._get_translation_owned_by_tenant(translation_id, tenant_id)

    async def reject_translation(
        self, translation_id: str, tenant_id: str, lang: str, rejected_by: str, reason: str
    ) -> dict[str, Any]:
        doc, _ = await self._get_editable_translation(translation_id, tenant_id)
        await self._repo.reject_translation(translation_id, lang, rejected_by, reason)
        await self._redis.delete_cached(self._cache_key(doc["site_id"], doc["route"], lang))
        await self._audit(
            translation_id=translation_id,
            site_id=doc["site_id"],
            route=doc["route"],
            key=doc["key"],
            action="rejected",
            actor=rejected_by,
            lang=lang,
            detail=reason,
        )
        return await self._get_translation_owned_by_tenant(translation_id, tenant_id)

    async def get_audit_trail(
        self,
        site_id: str,
        tenant_id: str,
        route: str | None = None,
        key: str | None = None,
        action: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        await self._ensure_site_owned_by_tenant(site_id, tenant_id)
        if route and key:
            return await self._audit_repo.find_by_item(site_id, route, key)
        return await self._audit_repo.find_by_site(site_id, route=route, action=action, limit=limit)

    async def _rules(self, site_id: str) -> RuleSet:
        return RuleSet(await self._rule_repo.find_by_site(site_id))

    async def _rules_for_docs(self, site_id: str, docs: list[dict[str, Any]]) -> RuleSet:
        texts = [d["source_text"].strip() for d in docs]
        return RuleSet(await self._rule_repo.find_for_texts(site_id, texts))

    async def _get_rule_owned_by_tenant(self, rule_id: str, tenant_id: str) -> dict[str, Any]:
        rule = await self._rule_repo.find_by_id(rule_id)
        if rule is None:
            raise NotFoundError("Rule")
        await self._ensure_site_owned_by_tenant(rule["site_id"], tenant_id)
        return rule

    async def _audit_rule(self, rule: dict[str, Any], action: str, editor: str, detail: str) -> None:
        await self._audit_repo.record(
            site_id=rule["site_id"],
            route="",
            key=rule["text"],
            action=action,
            actor=editor,
            lang=rule["lang"] or None,
            detail=detail,
        )

    async def list_rules(self, site_id: str, tenant_id: str) -> list[dict[str, Any]]:
        await self._ensure_site_owned_by_tenant(site_id, tenant_id)
        return await self._rule_repo.find_by_site(site_id)

    async def add_rule(self, site_id: str, tenant_id: str, fields: dict[str, Any], editor: str) -> dict[str, Any]:
        await self._ensure_site_owned_by_tenant(site_id, tenant_id)
        if fields["kind"] == "override":
            await self._ensure_lang_enabled(site_id, fields["lang"])
        rule = await self._rule_repo.insert(site_id, fields, editor)
        await self._redis.delete_cached_prefix(self._cache_key(site_id))
        await self._audit_rule(rule, "rule_added", editor, _describe(rule))
        return rule

    async def update_rule(
        self, rule_id: str, tenant_id: str, fields: dict[str, Any], editor: str
    ) -> dict[str, Any]:
        old = await self._get_rule_owned_by_tenant(rule_id, tenant_id)
        if fields["kind"] == "override":
            await self._ensure_lang_enabled(old["site_id"], fields["lang"])
        rule = await self._rule_repo.update(rule_id, old["site_id"], fields, editor)
        await self._redis.delete_cached_prefix(self._cache_key(old["site_id"]))
        await self._audit_rule(rule, "rule_updated", editor, f"{_describe(old)} -> {_describe(rule)}")
        return rule

    async def delete_rule(self, rule_id: str, tenant_id: str, editor: str) -> None:
        rule = await self._get_rule_owned_by_tenant(rule_id, tenant_id)
        await self._rule_repo.delete(rule_id, rule["site_id"])
        await self._redis.delete_cached_prefix(self._cache_key(rule["site_id"]))
        await self._audit_rule(rule, "rule_deleted", editor, _describe(rule))

    async def get_version_history(self, translation_id: str, tenant_id: str) -> list[dict[str, Any]]:
        await self._get_translation_owned_by_tenant(translation_id, tenant_id)
        return await self._version_repo.find_by_translation(translation_id)


def get_translation_service(
    db: AsyncDatabase = Depends(get_db),
) -> TranslationService:
    return TranslationService(db, lambda: get_translation_provider(get_settings()), get_redis_client())
