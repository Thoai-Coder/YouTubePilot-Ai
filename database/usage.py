from database.connection import database_session
from providers.llm_providers.base import LLMResponse


def record_llm_usage(
    response: LLMResponse,
    operation: str = "generate",
    video_id: int | None = None,
    cost_usd: float | None = None,
) -> int:

    with database_session() as db:
        cursor = db.execute(
            """
            INSERT INTO api_usage (
                video_id,
                provider,
                model,
                operation,
                input_tokens,
                output_tokens,
                thinking_tokens,
                total_tokens,
                cost_usd
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                video_id,
                response.provider,
                response.model,
                operation,
                response.input_tokens,
                response.output_tokens,
                response.thinking_tokens,
                response.total_tokens,
                cost_usd,
            ),
        )

        usage_id = cursor.lastrowid

    return usage_id


def get_usage_summary() -> list[dict]:

    with database_session() as db:
        rows = db.execute("""
            SELECT
                provider,
                model,
                COUNT(*) AS requests,
                SUM(input_tokens) AS input_tokens,
                SUM(output_tokens) AS output_tokens,
                SUM(thinking_tokens) AS thinking_tokens,
                SUM(total_tokens) AS total_tokens,
                SUM(cost_usd) AS known_cost_usd,
                COUNT(*) - COUNT(cost_usd)
                    AS unknown_cost_requests
            FROM api_usage
            GROUP BY provider, model
            ORDER BY total_tokens DESC
        """).fetchall()

    return [dict(row) for row in rows]