EDIT_FORMAT_INSTRUCTIONS = """Propose a fix as one or more search/replace blocks in this \
exact format:

<<<FILE: path/to/file.py>>>
<<<SEARCH>>>
exact original code
<<<REPLACE>>>
exact new code
<<<END>>>

The SEARCH block's code content must match the source file exactly, line for line - \
indentation is normalized automatically before matching, so don't worry about getting \
whitespace exactly right, but the actual code on each line must match. Keep the change \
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


def build_retry_prompt(bug_report: str, test_nodeid: str, file_path: str, file_content: str, feedback_note: str) -> str:
    """Used after a real (non-malformed) attempt: logic_incorrect or regression.
    Counts normally against the N=4 retry budget."""
    return f"""You are a coding agent fixing a bug. This is a retry after a previous \
attempt was applied but did not fully succeed.

{EDIT_FORMAT_INSTRUCTIONS}

--- BUG REPORT ---
{bug_report}

--- TARGET TEST ---
{test_nodeid}

--- FEEDBACK FROM PREVIOUS ATTEMPT ---
{feedback_note}

--- CURRENT SOURCE FILE (already reverted to its original, unmodified state): {file_path} ---
{file_content}
--- END SOURCE FILE ---

Propose a corrected fix now, using the search/replace block format shown above."""
