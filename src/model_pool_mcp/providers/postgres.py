"""Read-only PostgreSQL/pgvector reference adapter for a projected relation."""

import json
import re
import time
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    Field,
    SecretStr,
    StringConstraints,
    ValidationError,
    model_validator,
)

from ..errors import PoolError
from ..knowledge_contracts import (
    SOURCE_FILTER_FIELDS,
    Candidate,
    CandidateAnnotations,
    Contract,
    Hit,
    Identifier,
    ProviderDescription,
    Ranking,
    Representation,
    SearchRequest,
    VectorProfile,
)

SqlName = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z_][a-zA-Z_0-9]{0,62}$")]
LexicalMode = Literal["all_terms", "any_terms", "compound_terms"]


def _web_terms(text, *, keep_compounds=False):
    """Make quoted OR terms without passing through caller search syntax.

    Under the simple dictionary 'EX-6105' contains the signed lexeme '-6105'.
    Splitting it first would leave every code with 'EX' tied for first place.
    Preserve the original boundaries for numeric compounds, including dates.
    """
    words = []
    for token in re.findall(r"[^\W_]+(?:[-._/][^\W_]+)*", text.casefold()):
        if keep_compounds and any(ch.isdecimal() for ch in token):
            words.append(token)
        else:
            words.extend(re.findall(r"[^\W_]+", token))
    return " OR ".join(f'"{word}"' for word in dict.fromkeys(words))


class PostgresConfig(Contract):
    id: Identifier
    dsn: SecretStr
    schema_name: SqlName
    relation: SqlName
    vector_schema: SqlName = "public"
    projected_annotations: bool = False
    lexical_query_mode: LexicalMode = "all_terms"
    representation: Representation | None = None
    vector_profile: VectorProfile | None = None
    statement_timeout_ms: int = Field(default=5000, ge=100, le=30000, strict=True)

    @model_validator(mode="after")
    def profile_requires_projection(self):
        if self.vector_profile and (
            self.representation is None or not self.projected_annotations
        ):
            raise ValueError(
                "Pinned routes require a representation and projected annotations"
            )
        return self


class PostgresProvider:
    def __init__(self, config: PostgresConfig):
        try:
            from psycopg import ProgrammingError
            from psycopg.conninfo import conninfo_to_dict
        except ImportError:
            raise PoolError(
                "dependency_missing", "Install the postgres project extra"
            ) from None
        try:
            connection = conninfo_to_dict(config.dsn.get_secret_value())
        except ProgrammingError:
            raise PoolError(
                "invalid_config", "Invalid PostgreSQL connection configuration"
            ) from None
        if (
            not all(connection.get(key) for key in ("user", "dbname", "host"))
            or "," in connection["host"]
        ):
            raise PoolError(
                "invalid_config", "Set an explicit user, database and single host"
            )
        if "hostaddr" in connection and "," in connection["hostaddr"]:
            raise PoolError("invalid_config", "Set a single PostgreSQL address")
        self.config = config

    def describe(self):
        return ProviderDescription(
            id=self.config.id,
            strategies=["lexical", "dense", "hybrid"]
            if self.config.representation
            else ["lexical"],
            representation=self.config.representation,
            vector_profile=self.config.vector_profile,
        )

    def search(self, request: SearchRequest):
        import psycopg
        from psycopg import sql

        config = self.config
        vector = request.vector
        if vector is not None and (
            vector.representation != config.representation
            or config.vector_profile
            and not config.vector_profile.accepts_query(vector)
        ):
            raise PoolError(
                "representation_mismatch", "Query space differs from provider index"
            )
        started = time.monotonic()
        relation = sql.Identifier(config.schema_name, config.relation)
        predicate, params = self._filters(request)
        ranks = []
        try:
            with (
                psycopg.connect(
                    config.dsn.get_secret_value(),
                    connect_timeout=request.timeout_seconds,
                    options="-c search_path=pg_catalog -c default_transaction_read_only=on",
                ) as conn,
                conn.cursor() as cursor,
            ):
                cursor.execute(
                    "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
                )
                self._timeout(cursor, request, started)
                cursor.execute(
                    """
                    SELECT NOT (
                        has_table_privilege(current_user, %s, 'INSERT,UPDATE,DELETE,TRUNCATE')
                        OR has_any_column_privilege(current_user, %s, 'INSERT,UPDATE')
                    )
                    """,
                    (relation.as_string(conn), relation.as_string(conn)),
                )
                if cursor.fetchone() != (True,):
                    raise PoolError(
                        "provider_permissions",
                        "Use a role with read-only relation access",
                    )
                if request.strategy in ("lexical", "hybrid"):
                    self._timeout(cursor, request, started)
                    ranks.append(
                        self._lexical(cursor, request, relation, predicate, params)
                    )
                if vector is not None:
                    self._timeout(cursor, request, started)
                    ranks.append(
                        self._dense(cursor, request, relation, predicate, params)
                    )
        except (psycopg.errors.QueryCanceled, psycopg.errors.LockNotAvailable):
            raise PoolError(
                "provider_timeout", "PostgreSQL search deadline expired"
            ) from None
        except psycopg.Error:
            raise PoolError(
                "provider_failure", "PostgreSQL reference search failed"
            ) from None
        except (ValidationError, TypeError, ValueError):
            raise PoolError(
                "invalid_output", "PostgreSQL returned an invalid reference row"
            ) from None
        return ranks

    def _timeout(self, cursor, request, started):
        budget = int((request.timeout_seconds - (time.monotonic() - started)) * 1000)
        if budget <= 0:
            raise PoolError("provider_timeout", "PostgreSQL search deadline expired")
        remaining = str(min(self.config.statement_timeout_ms, budget))
        cursor.execute("SELECT set_config('statement_timeout', %s, true)", (remaining,))
        cursor.execute("SELECT set_config('lock_timeout', %s, true)", (remaining,))

    def _filters(self, request):
        from psycopg import sql
        from psycopg.types.json import Jsonb

        filters = request.filters
        source = {
            field: value
            for field in SOURCE_FILTER_FIELDS
            if (value := getattr(filters, field)) is not None
        }
        clauses = [sql.SQL("TRUE")]
        params = []
        for field, value in (("source", source), ("metadata", filters.metadata)):
            if value:
                clauses.append(sql.SQL("{} @> %s").format(sql.Identifier(field)))
                params.append(Jsonb(value))
        if filters.derivation is not None:
            if not self.config.projected_annotations:
                raise PoolError(
                    "unsupported_filter", "Provider does not project derivations"
                )
            clauses.append(sql.SQL("annotations @> %s"))
            params.append(Jsonb({"derivation": filters.derivation}))
        if filters.time_window is not None:
            window = filters.time_window
            clauses.append(
                sql.SQL("""
                    source->>'modality' IN ('audio', 'video')
                    AND jsonb_typeof(source->'timestamp_start') = 'number'
                    AND source->'timestamp_start' < %s
                    AND CASE
                        WHEN source->>'timestamp_end' IS NULL
                            THEN source->'timestamp_start' >= %s
                        WHEN jsonb_typeof(source->'timestamp_end') = 'number'
                            THEN source->'timestamp_end' > %s
                        ELSE FALSE
                    END
                """)
            )
            params.extend((Jsonb(window.end), Jsonb(window.start), Jsonb(window.start)))
        return sql.SQL(" AND ").join(clauses), params

    def _hits(self, cursor, channel, representation=None):
        hits = []
        for (
            key,
            body,
            source,
            start,
            end,
            metadata,
            annotations,
            score,
        ) in cursor.fetchall():
            annotation = CandidateAnnotations.model_validate(annotations)
            if representation is None:
                annotation.embedding_processing = None
            hits.append(
                Hit(
                    candidate=Candidate(
                        id=key,
                        text=body,
                        source=source,
                        start=start,
                        end=end,
                        metadata=metadata,
                        representation=representation,
                        **annotation.model_dump(exclude_none=True),
                    ),
                    raw_score=score,
                )
            )
        if (
            representation
            and self.config.vector_profile
            and any(
                not self.config.vector_profile.accepts_item(hit.candidate)
                for hit in hits
            )
        ):
            raise PoolError(
                "invalid_output", "Indexed vector route differs from provider profile"
            )
        return Ranking(
            id=channel, channel=channel, hits=hits, representation=representation
        )

    def _annotations(self):
        from psycopg import sql

        return (
            sql.Identifier("annotations")
            if self.config.projected_annotations
            else sql.SQL("'{}'::jsonb")
        )

    def _lexical(self, cursor, request, relation, predicate, params):
        from psycopg import sql

        search_text = request.query
        function = "plainto_tsquery"
        if self.config.lexical_query_mode in ("any_terms", "compound_terms"):
            search_text = _web_terms(
                search_text,
                keep_compounds=self.config.lexical_query_mode == "compound_terms",
            )
            function = "websearch_to_tsquery"
        cursor.execute(
            sql.SQL("""
                SELECT id, body, source, char_start, char_end, metadata, {annotations},
                       ts_rank(search_text, query) AS score
                FROM {relation}, {function}('simple', %s) AS query
                WHERE search_text @@ query AND {predicate}
                ORDER BY score DESC, id COLLATE "C" LIMIT %s
            """).format(
                relation=relation,
                predicate=predicate,
                annotations=self._annotations(),
                function=sql.Identifier(function),
            ),
            (search_text, *params, request.pool_size),
        )
        return self._hits(cursor, "lexical")

    def _dense(self, cursor, request, relation, predicate, params):
        from psycopg import sql

        vector = request.vector
        rep = vector.representation
        extension = sql.Identifier(self.config.vector_schema)
        cursor.execute(
            sql.SQL("""
                SELECT id, body, source, char_start, char_end, metadata, evidence,
                       1 - distance AS score
                FROM (
                    SELECT id, body, source, char_start, char_end, metadata,
                           {annotations} AS evidence,
                           CASE WHEN {extension}.vector_dims(embedding) = %s
                                  AND {extension}.vector_norm(embedding) > 0
                                THEN embedding OPERATOR({extension}.<=>)
                                     CAST(%s AS {extension}.vector)
                           END AS distance
                    FROM {relation}
                    WHERE representation_id = %s AND representation_revision = %s
                      AND {predicate}
                ) AS eligible
                WHERE distance IS NOT NULL
                ORDER BY distance, id COLLATE "C" LIMIT %s
            """).format(
                extension=extension,
                relation=relation,
                predicate=predicate,
                annotations=self._annotations(),
            ),
            (
                rep.dimension,
                json.dumps(vector.values, allow_nan=False),
                rep.representation_id,
                rep.revision,
                *params,
                request.pool_size,
            ),
        )
        return self._hits(cursor, "dense", rep)


def configured_providers(path):
    """Load a single provider or a bounded list from an operator-owned file."""
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(65537)
        if len(raw) > 65536:
            raise ValueError("config_size")
        data = json.loads(raw)
        configs = data if isinstance(data, list) else [data]
        if not 1 <= len(configs) <= 8:
            raise ValueError("provider_count")
        providers = [
            PostgresProvider(PostgresConfig.model_validate(config))
            for config in configs
        ]
        if len({provider.config.id for provider in providers}) != len(providers):
            raise ValueError("duplicate_provider")
        return providers
    except (OSError, ValueError):
        raise PoolError(
            "invalid_config", "Invalid PostgreSQL provider configuration"
        ) from None
