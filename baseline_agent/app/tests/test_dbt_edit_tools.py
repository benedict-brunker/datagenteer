from app.tools.core.dbt_read_tools import read_dbt_file
from app.tools.core.dbt_edit_tools import preview_dbt_file_change, apply_dbt_file_change


if __name__ == "__main__":

    target_file = "models/normalized/silver/s_fct_sales.sql"

    print("=== READ ORIGINAL FILE ===")
    original = read_dbt_file.invoke({"relative_path": target_file})
    print(original[:1500])

    # Extract just the file content body from the read tool output
    # The read tool returns a header like: === FILE: path ===
    # so we strip the first line for this simple test.
    if "\n" in original:
        original_content = "\n".join(original.splitlines()[1:])
    else:
        original_content = original

    #create a harmless test change by appending a comment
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
                ##"approved": False,
                "approved": True,
            }
        )
    )