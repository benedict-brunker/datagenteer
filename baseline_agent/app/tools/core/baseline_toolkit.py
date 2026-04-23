import os 
from langchain_community.agent_toolkits import SQLDatabaseToolkit
from langchain_openai import ChatOpenAI

#Config and DB
from app.config.postgres_connection import db

#Core baseline tools
from app.tools.core.warehouse_map import warehouse_map
from app.tools.core.dbt_read_tools import dbt_repo_map, read_dbt_file
from app.tools.core.dbt_context_tools import get_dbt_model_context, get_dbt_source_context
from app.tools.core.dbt_run_tools import run_dbt_compile, run_dbt_build
from app.tools.core.dbt_edit_tools import preview_dbt_file_change, apply_dbt_file_change, preview_dbt_file_creation, create_dbt_file
from app.tools.core.dbt_git_guard import get_dbt_git_status, can_apply_dbt_changes

#Optional tools
from app.tools.optional.sql_validation_tools import preview_sql_change_plan

#model (deterministic for experimentation   )
model = ChatOpenAI(model='gpt-4o-mini', temperature=0)

#standard SQL toolkit
toolkit = SQLDatabaseToolkit(db=db, llm=model)
sql_tools = toolkit.get_tools()

#final baseline tool list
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

#quick integration check
if __name__ == "__main__":
    print("Usable tables seen by SQLDatabase:")
    print(db.get_usable_table_names())

    print("\nLoaded tools:")
    for tool in tools:
        print("-", tool.name)




