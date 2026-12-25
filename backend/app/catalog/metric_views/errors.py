"""User-facing metric view sentences."""

SCALAR_MESSAGE = "A field expression must be scalar."
EXPRESSION_MESSAGE = "That expression is not allowed on a metric view."
MEASURE_MESSAGE = "A measure must be an aggregate or a composed aggregate."
VERSION_MESSAGE = "Metric view YAML version must be 1.1."
SOURCE_MESSAGE = "A metric view source must be a table or a SELECT."
NAME_MESSAGE = "Choose a metric view name that starts with a letter."
EXISTS_MESSAGE = "That name is already used in this schema."
SELECT_SOURCE_MESSAGE = "You need SELECT on every source table."
SELECT_VIEW_MESSAGE = "You need SELECT on this metric view."
WINDOW_MESSAGE = "That window measure cannot be compiled."
STAR_MESSAGE = "Metric view queries cannot use SELECT *."
UNKNOWN_VIEW_MESSAGE = "That metric view is not in this workspace."
UNKNOWN_MEASURE_MESSAGE = "That measure is not on this metric view."
GRAIN_MESSAGE = "Filters and grouping on a metric view use its fields."
ENGINE_MESSAGE = "The metric engine could not run this query."
OWNER_SOURCE_MESSAGE = "The metric view owner cannot read a source table."
DUCKDB_SOURCE_MESSAGE = "Metric views need a DuckDB warehouse to read source tables."
MEASURE_REQUIRES_VIEW = "MEASURE() requires a metric view."
JOIN_MESSAGE = "This query uses more than one metric view or a join."
MAT_TABLE_MESSAGE = "That table is a metric materialization."
INNER_SQL_MESSAGE = "Source SQL cannot query a metric view."


class MetricViewYamlError(Exception):
    def __init__(self, sentence: str) -> None:
        self.sentence = sentence
        super().__init__(sentence)
