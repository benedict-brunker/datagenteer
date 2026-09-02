from langchain_community.agent_toolkits import SQLDatabaseToolkit
from langchain_community.utilities import SQLDatabase
from langchain_openai import ChatOpenAI

from datagenteer.config.settings import settings
from datagenteer.tools.warehouse_map import warehouse_map
from datagenteer.tools.dbt_read import dbt_repo_map, read_dbt_file
from datagenteer.tools.dbt_context import get_dbt_model_context, get_dbt_source_context
from datagenteer.tools.dbt_run import run_dbt_compile, run_dbt_build
from datagenteer.tools.dbt_edit import (
    preview_dbt_file_change,
    apply_dbt_file_change,
    preview_dbt_file_creation,
    create_dbt_file,
)
from datagenteer.tools.dbt_git_guard import get_dbt_git_status, can_apply_dbt_changes
from datagenteer.tools.sql_validation import preview_sql_change_plan

model = ChatOpenAI(model=settings.openai_model, temperature=0)

db = SQLDatabase.from_uri(settings.pg_uri)
toolkit = SQLDatabaseToolkit(db=db, llm=model)
sql_tools = toolkit.get_tools()

tools = sql_tools + [
    warehouse_map,
    dbt_repo_map,
    read_dbt_file,
    get_dbt_model_context,
    get_dbt_source_context,
    run_dbt_compile,
    run_dbt_build,
    preview_dbt_file_change,
    apply_dbt_file_change,
    preview_dbt_file_creation,
    create_dbt_file,
    preview_sql_change_plan,
    get_dbt_git_status,
    can_apply_dbt_changes,
]
