
import re

from collections import Counter
from urllib.parse import urlsplit


class SourceQualityEngine:

    DOMAIN_RULES = {
        "noaa.gov": "government",
        "unesco.org": "international_organization",
        "iho.int": "international_organization",

        "nature.com": "scientific_publisher",
        "frontiersin.org": "scientific_publisher",
        "sciencedirect.com": "scientific_publisher",
        "springer.com": "scientific_publisher",
        "wiley.com": "scientific_publisher",

        "eartharxiv.org": "preprint",
        "arxiv.org": "preprint",
        "biorxiv.org": "preprint",

        "seabed2030.org": "research_organization",
        "helmholtz.de": "research_organization",
        "nippon-foundation.or.jp": "foundation",

        "metals.co": "commercial",
        "sciencealert.com": "science_media",
        "hydro-international.com": "industry_media",

        "wikipedia.org": "encyclopedia",
        "researchgate.net": "research_platform",
        "youtube.com": "user_generated",
    }

    PRIORITY_RULES = {
        "government": "high",
        "international_organization": "high",
        "scientific_publisher": "high",
        "academic": "high",
        "research_organization": "high",

        "foundation": "medium",
        "preprint": "medium",
        "science_media": "medium",
        "industry_media": "medium",
        "research_platform": "medium",

        "commercial": "review",
        "encyclopedia": "review",
        "user_generated": "review",
        "unknown": "review",
    }

    def matches_domain(
        self,
        domain: str,
        expected: str,
    ) -> bool:

        return (
            domain == expected
            or domain.endswith("." + expected)
        )

    def extract_domain(
        self,
        source: dict,
    ) -> tuple[str, str]:

        url = source.get("url", "")

        parsed = urlsplit(url)

        hostname = (
            parsed.hostname or ""
        ).lower().rstrip(".")

        if parsed.scheme not in {"http", "https"}:
            return "", "unknown"

        if hostname == (
            "vertexaisearch.cloud.google.com"
        ):

            title = source.get(
                "title", ""
            ).strip().lower().rstrip(".")

            if re.fullmatch(
                r"[a-z0-9-]+"
                r"(?:\.[a-z0-9-]+)+",
                title,
            ):

                return title, "grounding_title"

            return "", "unknown"

        if hostname:

            return hostname, "url_hostname"

        return "", "unknown"

    def classify_domain(
        self,
        domain: str,
    ) -> str:

        if not domain:
            return "unknown"

        for expected, category in (
            self.DOMAIN_RULES.items()
        ):

            if self.matches_domain(
                domain,
                expected,
            ):

                return category

        if domain.endswith((
            ".gov",
            ".gov.uk",
            ".gov.vn",
        )):

            return "government"

        if domain.endswith((
            ".edu",
            ".edu.vn",
            ".ac.uk",
        )):

            return "academic"

        return "unknown"

    def assess_source(
        self,
        source: dict,
    ) -> dict:

        domain, domain_origin = (
            self.extract_domain(source)
        )

        category = self.classify_domain(
            domain
        )

        flags = []

        if domain_origin == "grounding_title":

            flags.append(
                "destination_domain_unverified"
            )

        if category == "commercial":

            flags.append(
                "potential_conflict_of_interest"
            )

        if category == "preprint":

            flags.append(
                "peer_review_not_confirmed"
            )

        if category in {
            "encyclopedia",
            "user_generated",
            "research_platform",
        }:

            flags.append(
                "original_source_required"
            )

        if category == "unknown":

            flags.append(
                "source_type_unknown"
            )

        return {
            **source,
            "quality": {
                "domain": domain,
                "domain_origin": domain_origin,
                "category": category,
                "review_priority": (
                    self.PRIORITY_RULES[category]
                ),
                "flags": flags,
                "content_verified": False,
                "destination_verified": False,
                "peer_review_verified": False,
            },
        }

    def assess_report(
        self,
        report: dict,
    ) -> dict:

        sources = [
            self.assess_source(source)
            for source in report["sources"]
        ]

        source_map = {
            source["id"]: source
            for source in sources
        }

        if len(source_map) != len(sources):

            raise ValueError(
                "Duplicate source IDs"
            )

        claims = []

        for item in report["claims"]:

            source_ids = item["source_ids"]

            if any(
                source_id not in source_map
                for source_id in source_ids
            ):

                raise ValueError(
                    "Unknown claim source ID"
                )

            related_sources = [
                source_map[source_id]
                for source_id in sorted(
                    set(source_ids)
                )
            ]

            categories = Counter(
                source["quality"]["category"]
                for source in related_sources
            )

            priorities = Counter(
                source["quality"][
                    "review_priority"
                ]
                for source in related_sources
            )

            flagged_sources = [
                {
                    "source_id": source["id"],
                    "flags": source["quality"]["flags"],
                }
                for source in related_sources
                if source["quality"]["flags"]
            ]

            claims.append({
                **item,
                "source_profile": {
                    "source_count": len(
                        related_sources
                    ),
                    "categories": dict(categories),
                    "priorities": dict(priorities),
                    "flagged_sources": flagged_sources,
                    "independent_verification": False,
                },
            })

        categories = Counter(
            source["quality"]["category"]
            for source in sources
        )

        priorities = Counter(
            source["quality"]["review_priority"]
            for source in sources
        )

        return {
            **report,
            "sources": sources,
            "claims": claims,
            "source_quality": {
                "method": "domain_heuristic",
                "version": "1.0",
                "source_count": len(sources),
                "categories": dict(categories),
                "priorities": dict(priorities),
                "unknown_source_count": (
                    categories["unknown"]
                ),
                "content_verified_count": 0,
                "destination_verified_count": 0,
            },
            "verification_status": "pending",
        }
