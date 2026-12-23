
import json
import re

from datetime import datetime, timezone
from pathlib import Path

from config.settings import settings
from core.logger import logger


class EvidenceMapper:

    CLAIM_PATTERN = re.compile(
        r"^##[ \t]+CLAIM_ID:[ \t]*(\d+)[ \t]*$",
        re.MULTILINE,
    )

    def parse_sections(
        self,
        text: str,
    ) -> dict:

        matches = list(
            self.CLAIM_PATTERN.finditer(text)
        )

        if not matches:
            raise ValueError(
                "No claim sections found"
            )

        sections = {}

        for index, match in enumerate(matches):

            claim_id = int(match.group(1))

            if claim_id in sections:
                raise ValueError(
                    f"Duplicate claim ID: {claim_id}"
                )

            start = match.end()

            end = (
                matches[index + 1].start()
                if index + 1 < len(matches)
                else len(text)
            )

            content = text[start:end].strip()

            if not content:
                raise ValueError(
                    f"Empty claim section: {claim_id}"
                )

            sections[claim_id] = {
                "claim_id": claim_id,
                "start": start,
                "end": end,
                "text": content,
            }

        return sections

    def deduplicate_sources(
        self,
        sources: list[dict],
    ) -> tuple[list[dict], dict[int, int]]:

        unique_sources = []
        url_map = {}
        id_map = {}

        for source in sources:

            old_id = source["id"]

            if old_id in id_map:
                raise ValueError(
                    f"Duplicate source ID: {old_id}"
                )

            url = source["url"].strip()

            if not url:
                raise ValueError(
                    "Empty source URL"
                )

            if url in url_map:

                id_map[old_id] = url_map[url]

                continue

            new_id = len(unique_sources)

            url_map[url] = new_id
            id_map[old_id] = new_id

            unique_sources.append({
                "id": new_id,
                "title": source.get("title", ""),
                "url": url,
            })

        return unique_sources, id_map

    def locate_support(
        self,
        text: str,
        support: dict,
    ) -> tuple[int, int] | None:

        target = support.get("text", "")

        if not isinstance(target, str):
            return None

        if not target.strip():
            return None

        start = support.get("start_index")

        end = support.get("end_index")

        candidates = set()

        if (
            type(start) is int
            and type(end) is int
            and 0 <= start < end
        ):

            # Check UTF-8 byte offsets.
            encoded = text.encode("utf-8")

            if end <= len(encoded):

                try:

                    segment = encoded[
                        start:end
                    ].decode("utf-8")

                    if segment == target:

                        char_start = len(
                            encoded[:start].decode(
                                "utf-8"
                            )
                        )

                        candidates.add((
                            char_start,
                            char_start + len(target),
                        ))

                except UnicodeDecodeError:
                    pass

            # Check character offsets.
            if end <= len(text):

                if text[start:end] == target:

                    candidates.add((start, end))

        if len(candidates) == 1:

            return next(iter(candidates))

        if len(candidates) > 1:

            return None

        # Fallback: exact and unique text match.
        first = text.find(target)

        if first == -1:

            return None

        second = text.find(
            target,
            first + 1,
        )

        if second != -1:

            return None

        return (
            first,
            first + len(target),
        )

    def map_report(
        self,
        report: dict,
    ) -> dict:

        text = report["evidence_text"]

        sections = self.parse_sections(text)

        claims = report["claims"]

        expected_ids = set(
            report["claim_ids"]
        )

        claim_ids = [
            claim["id"]
            for claim in claims
        ]

        if len(claim_ids) != len(set(claim_ids)):

            raise ValueError(
                "Duplicate claim IDs"
            )

        if (
            set(sections) != expected_ids
            or set(claim_ids) != expected_ids
        ):

            raise ValueError(
                "Claim coverage mismatch"
            )

        sources, source_id_map = (
            self.deduplicate_sources(
                report["sources"]
            )
        )

        mapped = {
            claim["id"]: {
                "claim": claim,
                "evidence_text": sections[
                    claim["id"]
                ]["text"],
                "supports": [],
                "source_ids": [],
                "status": "unverified",
            }
            for claim in claims
        }

        unmapped = []

        seen = set()

        duplicate_support_count = 0

        for index, support in enumerate(
            report["supports"]
        ):

            location = self.locate_support(
                text,
                support,
            )

            if location is None:

                unmapped.append({
                    "support_index": index,
                    "reason": "location_not_found",
                    "support": support,
                })

                continue

            start, end = location

            owners = [
                claim_id
                for claim_id, section
                in sections.items()
                if (
                    section["start"] <= start
                    and end <= section["end"]
                )
            ]

            if len(owners) != 1:

                unmapped.append({
                    "support_index": index,
                    "reason": "ambiguous_section",
                    "support": support,
                })

                continue

            original_ids = support.get(
                "source_ids",
                [],
            )

            if (
                not original_ids
                or any(
                    source_id not in source_id_map
                    for source_id in original_ids
                )
            ):

                unmapped.append({
                    "support_index": index,
                    "reason": "invalid_source_reference",
                    "support": support,
                })

                continue

            claim_id = owners[0]

            new_ids = sorted({
                source_id_map[source_id]
                for source_id in original_ids
            })

            signature = (
                claim_id,
                start,
                end,
                tuple(new_ids),
            )

            if signature in seen:

                duplicate_support_count += 1

                continue

            seen.add(signature)

            mapped[claim_id]["supports"].append({
                "original_support_index": index,
                "text": support["text"],
                "source_ids": new_ids,
                "original_source_ids": original_ids,
                "start_index": start,
                "end_index": end,
            })

        for item in mapped.values():

            item["source_ids"] = sorted({
                source_id
                for support in item["supports"]
                for source_id in support["source_ids"]
            })

            item["evidence_status"] = (
                "grounded"
                if item["supports"]
                else "missing"
            )

        mapped_claims = list(
            mapped.values()
        )

        grounded_count = sum(
            bool(item["supports"])
            for item in mapped_claims
        )

        mapped_support_count = sum(
            len(item["supports"])
            for item in mapped_claims
        )

        return {
            "schema_version": "1.0",
            "research_id": report["research_id"],
            "batch_id": report["batch_id"],
            "topic": report["topic"],
            "created_at": datetime.now(
                timezone.utc
            ).isoformat(),
            "source_id_scope": "mapped_batch",
            "offset_unit": "unicode_codepoint",
            "claim_ids": report["claim_ids"],
            "claims": mapped_claims,
            "sources": sources,
            "source_id_map": source_id_map,
            "unmapped_supports": unmapped,
            "statistics": {
                "claim_count": len(mapped_claims),
                "grounded_claim_count": grounded_count,
                "missing_claim_count": (
                    len(mapped_claims) - grounded_count
                ),
                "original_source_count": len(
                    report["sources"]
                ),
                "unique_source_count": len(sources),
                "duplicate_source_count": (
                    len(report["sources"])
                    - len(sources)
                ),
                "original_support_count": len(
                    report["supports"]
                ),
                "mapped_support_count": (
                    mapped_support_count
                ),
                "unmapped_support_count": len(
                    unmapped
                ),
                "duplicate_support_count": (
                    duplicate_support_count
                ),
            },
            "verification_status": "pending",
        }

    def save_report(
        self,
        report: dict,
    ) -> Path:

        research_id = report["research_id"]

        if not re.fullmatch(
            r"[a-f0-9]{32}",
            research_id,
        ):

            raise ValueError(
                "Invalid research ID"
            )

        batch_id = report["batch_id"]

        if (
            type(batch_id) is not int
            or batch_id < 1
        ):

            raise ValueError(
                "Invalid batch ID"
            )

        output_dir = (
            settings.storage_dir
            / "verification"
            / "mapped"
            / research_id
        )

        output_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        output_path = (
            output_dir
            / f"batch_{batch_id:03d}.json"
        )

        if output_path.exists():

            raise FileExistsError(
                output_path
            )

        temp_path = output_path.with_suffix(
            ".tmp"
        )

        try:

            temp_path.write_text(
                json.dumps(
                    report,
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            temp_path.replace(output_path)

        finally:

            temp_path.unlink(
                missing_ok=True
            )

        logger.success(
            "Mapped evidence saved: {}",
            output_path,
        )

        return output_path
