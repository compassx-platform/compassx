export type AtomicToolInfo = {
  key: string;
  name: string;
  description: string;
};

export type AvailableToolInfo = {
  key: string;
  name: string;
  description: string;
  atomicTools?: AtomicToolInfo[];
};

export const AVAILABLE_TOOLS: AvailableToolInfo[] = [
  {
    key: "sql_warehouse",
    name: "SQL Warehouse",
    description: "Execute SQL queries against CompassX SQL Warehouses, inspect warehouse status, explain plans, and retrieve query history.",
    atomicTools: [
      { key: "execute_query", name: "Execute Query", description: "Execute a SQL query against the warehouse and return rows and columns." },
      { key: "list_warehouses", name: "List Warehouses", description: "List all configured SQL Warehouses and their running status." },
      { key: "get_warehouse", name: "Get Warehouse", description: "Fetch configuration, engine type, and status for a specific warehouse." },
      { key: "explain_query", name: "Explain Query", description: "Fetch the query execution plan from the warehouse engine." },
      { key: "get_query_history", name: "Get Query History", description: "Retrieve recent query execution records and audit metrics." },
      { key: "get_query_result", name: "Get Query Result", description: "Fetch result payload for a previously executed query ID." },
    ],
  },
  { key: "python_code", name: "Python Code Runner", description: "Execute Python code in a sandbox environment." },
  { key: "visualization", name: "Visualization", description: "Render Vega-Lite charts from data." },
  { key: "rag_search", name: "RAG Document Search", description: "Search uploaded agent documents via vector similarity." },
  {
    key: "notebook_manager",
    name: "Notebook Manager",
    description: "Inspect notebook context, create and read notebooks, request cell execution, and return notebook edits.",
    atomicTools: [
      { key: "create_notebook", name: "Create Notebook", description: "Create and register a new Jupyter notebook (.ipynb) inside a specific catalog and schema." },
      { key: "get_cell_output", name: "Get Cell Output", description: "Fetch the current captured output for a notebook cell." },
      { key: "get_variable_state", name: "Get Variable State", description: "Fetch variable state captured for a notebook cell." },
      { key: "get_schema", name: "Get Schema", description: "Fetch schema metadata already attached to the notebook request." },
      { key: "list_imports", name: "List Imports", description: "List imports already present in the notebook." },
      { key: "read_notebook", name: "Read Notebook", description: "Read another .ipynb notebook by relative path for reference." },
      { key: "run_cell", name: "Run Cell", description: "Execute one or more notebook cells and return the outputs." },
      { key: "edit_cell", name: "Edit Cell", description: "Propose replacing one existing notebook cell by index, with user approval in the notebook UI." },
      { key: "add_multiple_cells", name: "Add Multiple Cells", description: "Propose adding several notebook cells at once, with per-cell approval in the notebook UI." },
      { key: "apply_notebook_edit", name: "Apply Notebook Edit", description: "Return the final notebook edit to apply in the UI." },
    ],
  },
  {
    key: "dashboard_manager",
    name: "Dashboard Manager",
    description: "Create, inspect, and configure dashboards — add SQL datasets, add and configure chart/text/filter widgets, run SQL previews to validate data, and publish the result.",
    atomicTools: [
      { key: "list_dashboards", name: "List Dashboards", description: "List all dashboards with id, name, draft status, and page/dataset/widget counts." },
      { key: "get_dashboard", name: "Get Dashboard", description: "Fetch full dashboard structure including pages, widgets, and datasets." },
      { key: "create_dashboard", name: "Create Dashboard", description: "Create a new blank dashboard with a specified name and an initial empty page." },
      { key: "update_dashboard", name: "Update Dashboard", description: "Update dashboard name, permission mode, or theme/settings." },
      { key: "add_dataset", name: "Add Dataset", description: "Add a SQL dataset to a dashboard, returning the dataset id for widget wiring." },
      { key: "update_dataset", name: "Update Dataset", description: "Update an existing dataset's SQL query or name." },
      { key: "add_widget", name: "Add Widget", description: "Add a chart, text, or filter widget to a dashboard page with grid position and chart config." },
      { key: "update_widget", name: "Update Widget", description: "Update a widget's title, chart type, field mappings, or display configuration." },
      { key: "run_query", name: "Run Query", description: "Execute a read-only SQL query through the warehouse to validate SQL and preview column names and sample rows." },
      { key: "publish_dashboard", name: "Publish Dashboard", description: "Publish a draft dashboard, making it visible to consumers." },
    ],
  },
  { key: "invoke_agent", name: "Invoke Agent", description: "Invoke another agent to handle a specialist subtask." },
  {
    key: "volume_files",
    name: "Volume Files",
    description: "Store and read files in a catalog volume. A volume is a folder. The Documents screen is a volume. Writing a file does not use the SQL warehouse.",
    atomicTools: [
      { key: "list_volumes", name: "List Volumes", description: "List catalog volumes, including the Documents volume." },
      { key: "list_files", name: "List Files", description: "List the files stored in a volume." },
      { key: "write_text_file", name: "Write Text File", description: "Store a markdown or text file directly in the volume." },
      { key: "read_text_file", name: "Read Text File", description: "Read a text file from a volume." },
    ],
  },
  {
    key: "catalog",
    name: "Catalog Manager",
    description: "Discover and inspect data assets — tables, notebooks, dashboards, queries, volumes, and models — registered in the CompassX catalog.",
    atomicTools: [
      { key: "list_catalogs", name: "List Catalogs", description: "List all catalogs available in the workspace." },
      { key: "list_schemas", name: "List Schemas", description: "List schemas within a specific catalog." },
      { key: "list_tables", name: "List Tables", description: "List all tables within a catalog or schema." },
      { key: "search_catalog", name: "Search Catalog", description: "Semantic search across all catalog object types in the workspace." },
      { key: "search_catalog_metadata", name: "Search Catalog Metadata", description: "Search catalogs, schemas, and tables directly from catalog database metadata tables (not via embeddings/vectors)." },
      { key: "get_asset_schema", name: "Get Asset Schema", description: "Fetch the full column-level schema for a specific table or foreign table." },
      { key: "get_asset_details", name: "Get Asset Details", description: "Return metadata details about a single catalog object (tables, notebooks, volumes, etc.)." },
      { key: "check_data_coverage", name: "Check Data Coverage", description: "Verify if a table has non-empty data for a given filter (asset, date range, tag)." },
      { key: "resolve_entity", name: "Resolve Entity", description: "Resolve business-facing names (turbine tag, site name) to underlying identifiers." },
      { key: "list_related_assets", name: "List Related Assets", description: "Surface other tables commonly used alongside a table (foreign key linked tables)." },
      { key: "sync_foreign_catalog", name: "Sync Foreign Catalog", description: "Trigger an asynchronous sync of a foreign Postgres catalog." },
    ],
  },
  {
    key: "catalog_editor",
    name: "Catalog Editor",
    description: "Create, edit, and delete schemas, tables, and other catalog metadata.",
    atomicTools: [
      { key: "create_schema", name: "Create Schema", description: "Create a new schema inside a specific catalog." },
      { key: "update_schema", name: "Update Schema", description: "Update description or properties of a schema." },
      { key: "delete_schema", name: "Delete Schema", description: "Delete an empty schema from a specific catalog." },
      { key: "create_volume", name: "Create Volume", description: "Create a new storage volume inside a schema." },
    ],
  },
  {
    key: "mlflow",
    name: "MLflow",
    description: "Track ML experiments and manage the model registry via an MLflow tracking server — create/search experiments and runs, log params/metrics/models, and register, version, and promote models (stages or aliases). Requires an active MLflow connection, created under Connections.",
    atomicTools: [
      { key: "create_experiment", name: "Create Experiment", description: "Create a new MLflow experiment to group related runs." },
      { key: "get_experiment", name: "Get Experiment", description: "Fetch an experiment by id or name." },
      { key: "list_experiments", name: "List Experiments", description: "List and search experiments in the tracking server." },
      { key: "update_experiment", name: "Update Experiment", description: "Rename an experiment." },
      { key: "delete_experiment", name: "Delete Experiment", description: "Delete an experiment." },
      { key: "create_run", name: "Create Run", description: "Start a new run under an experiment." },
      { key: "get_run", name: "Get Run", description: "Fetch a run's parameters, metrics, and tags." },
      { key: "search_runs", name: "Search Runs", description: "Search runs within one or more experiments with a filter." },
      { key: "update_run", name: "Update Run", description: "Update a run's status, end time, or name." },
      { key: "delete_run", name: "Delete Run", description: "Delete a run." },
      { key: "log_param", name: "Log Parameter", description: "Log a single parameter value on a run." },
      { key: "log_metric", name: "Log Metric", description: "Log a single metric value, with an optional step, on a run." },
      { key: "log_batch", name: "Log Batch", description: "Log multiple metrics, parameters, and tags on a run in one call." },
      { key: "set_tag", name: "Set Tag", description: "Set a tag on a run." },
      { key: "log_model", name: "Log Model", description: "Record a logged-model reference on a run for an artifact already uploaded, optionally registering it." },
      { key: "list_artifacts", name: "List Artifacts", description: "List artifact files stored under a run." },
      { key: "register_model", name: "Register Model", description: "Ensure a registered model exists, and optionally create a new version from a source." },
      { key: "list_registered_models", name: "List Registered Models", description: "List and search registered models in the model registry." },
      { key: "get_registered_model", name: "Get Registered Model", description: "Fetch a registered model by name." },
      { key: "update_registered_model", name: "Update Registered Model", description: "Rename or update the description of a registered model." },
      { key: "delete_registered_model", name: "Delete Registered Model", description: "Delete a registered model and all of its versions." },
      { key: "create_model_version", name: "Create Model Version", description: "Create a new version of a registered model from a source artifact." },
      { key: "get_model_version", name: "Get Model Version", description: "Fetch a specific model version." },
      { key: "update_model_version", name: "Update Model Version", description: "Update a model version's description." },
      { key: "delete_model_version", name: "Delete Model Version", description: "Delete a specific model version." },
      { key: "search_model_versions", name: "Search Model Versions", description: "Search model versions across registered models with a filter." },
      { key: "transition_model_version_stage", name: "Transition Model Version Stage", description: "Move a model version between stages, e.g. Staging or Production." },
      { key: "set_registered_model_alias", name: "Set Registered Model Alias", description: "Point an alias, e.g. 'champion', at a specific model version." },
      { key: "delete_registered_model_alias", name: "Delete Registered Model Alias", description: "Remove an alias from a registered model." },
      { key: "get_model_version_by_alias", name: "Get Model Version By Alias", description: "Fetch the model version currently behind an alias." },
    ],
  },
];

export function getAvailableTool(toolKey: string | undefined) {
  return AVAILABLE_TOOLS.find((tool) => tool.key === toolKey);
}
