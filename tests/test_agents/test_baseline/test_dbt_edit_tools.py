from datagenteer.tools.dbt_read import read_dbt_file
from datagenteer.tools.dbt_edit import preview_dbt_file_change, apply_dbt_file_change


if __name__ == "__main__":

    target_file = "models/normalized/silver/s_fct_sales.sql"

    print("=== READ ORIGINAL FILE ===")
    original = read_dbt_file.invoke({"relative_path": target_file})
    print(original[:1500])

    if "\n" in original:
        original_content = "\n".join(original.splitlines()[1:])
    else:
        original_content = original

    new_content = original_content + "\n\n-- baseline test comment, hopefully it works\n"

    print("\n=== PREVIEW FILE CHANGE ===")
    print(
        preview_dbt_file_change.invoke(
            {
                "relative_path": target_file,
                "new_content": new_content,
            }
        )
    )

    print("\n=== APPLY FILE CHANGE WITHOUT APPROVAL ===")
    print(
        apply_dbt_file_change.invoke(
            {
                "relative_path": target_file,
                "new_content": new_content,
                "approved": True,
            }
        )
    )
