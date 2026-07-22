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


def build_reformat_prompt(file_path: str, file_content: str, failed_blocks: list) -> str:
    """failed_blocks: list of (EditBlock, error_str) tuples that didn't apply.

    This is NOT a request to reconsider the fix's logic - only to correct the SEARCH
    text so it matches the file exactly. Per Phase 0: malformed edits are a distinct
    failure category from logically-incorrect fixes, and get one free reformat attempt
    that doesn't consume retry budget.
    """
    blocks_desc = "\n\n".join(
        f"--- Failed block (file: {b.file}, error: {err}) ---\n"
        f"SEARCH was:\n{b.old}\n\nREPLACE was (intended change - keep this logic):\n{b.new}"
        for b, err in failed_blocks
    )
    return f"""Your previous SEARCH/REPLACE block(s) failed to apply because the SEARCH \
text did not match the file's actual content exactly (most likely a whitespace or \
indentation mismatch, since "not_found" means no exact substring match was found).

This is NOT a request to reconsider your fix's logic - keep the same intended change. \
Only correct the SEARCH text so it matches the current file exactly, including \
indentation, and adjust REPLACE to match if needed for the edit to remain coherent.

{blocks_desc}

--- CURRENT FILE CONTENT: {file_path} ---
{file_content}
--- END FILE ---

Re-emit corrected search/replace block(s) in the same format:
<<<FILE: path/to/file.py>>>
<<<SEARCH>>>
exact original code
<<<REPLACE>>>
exact new code
<<<END>>>"""


def build_no_blocks_reformat_prompt(file_path: str, file_content: str) -> str:
    """Nudge for the case where the model's response contained no parseable edit
    block at all (a different flavor of malformed_edit than a failed string match)."""
    return f"""Your previous response did not contain any correctly formatted \
search/replace block, so no edit could be extracted from it.

{EDIT_FORMAT_INSTRUCTIONS}

--- SOURCE FILE: {file_path} ---
{file_content}
--- END SOURCE FILE ---

Re-emit your fix now, using the search/replace block format shown above."""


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
