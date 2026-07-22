EDIT_FORMAT_INSTRUCTIONS = """Propose a fix as one or more search/replace blocks in this \
exact format:

<<<FILE: path/to/file.py>>>
<<<SEARCH>>>
exact original code
<<<REPLACE>>>
exact new code
<<<END>>>

The SEARCH block must match the source file's text exactly (including whitespace/\
indentation), since it will be applied via exact string replacement. Keep the change \
minimal and scoped to the bug described. Do not include line numbers or explanations \
inside the blocks."""


def build_fix_prompt(bug_report: str, test_nodeid: str, traceback: str, file_path: str, file_content: str) -> str:
    return f"""You are a coding agent fixing a bug. You will be shown a bug report, a \
failing test's traceback, and the relevant source file.

{EDIT_FORMAT_INSTRUCTIONS}

--- BUG REPORT ---
{bug_report}

--- FAILING TEST ---
{test_nodeid}

--- TRACEBACK ---
{traceback}

--- SOURCE FILE: {file_path} ---
{file_content}
--- END SOURCE FILE ---

Propose the fix now, using the search/replace block format shown above."""
