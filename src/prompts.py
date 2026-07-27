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
minimal and scoped to the bug described. The source file below is shown with line \
numbers for your reference only - do not include line numbers or explanations inside \
the SEARCH/REPLACE blocks themselves, only the actual code content."""

REASONING_INSTRUCTIONS = """Before writing the SEARCH/REPLACE block(s), first trace \
(2-4 sentences, plain text) how the variable(s) central to the bug are used and \
transformed by the surrounding code - including statements that appear BEFORE or AFTER \
the section that looks most directly related to the failing test, not just the nearest \
line. Bugs are sometimes caused by an interaction between separate statements \
elsewhere in the same function, not a single isolated line - for example, a variable's \
value may be substituted, normalized, or reassigned by a DIFFERENT statement later in \
the function, which changes what the correct fix at the failing line actually is. Write \
this trace before the edit block(s), then give the fix."""


def _numbered(content: str) -> str:
    lines = content.split("\n")
    width = len(str(len(lines)))
    return "\n".join(f"{i + 1:>{width}} | {line}" for i, line in enumerate(lines))


def build_fix_prompt(bug_report: str, test_nodeid: str, traceback: str, file_path: str, file_content: str) -> str:
    return f"""You are a coding agent fixing a bug. You will be shown a bug report, a \
failing test's traceback, and the relevant source file.

{EDIT_FORMAT_INSTRUCTIONS}

{REASONING_INSTRUCTIONS}

--- BUG REPORT ---
{bug_report}

--- FAILING TEST ---
{test_nodeid}

--- TRACEBACK ---
{traceback}

--- SOURCE FILE (line numbers for reference only): {file_path} ---
{_numbered(file_content)}
--- END SOURCE FILE ---

Trace the relevant data flow, then propose the fix, using the search/replace block \
format shown above."""


def build_retry_prompt(bug_report: str, test_nodeid: str, file_path: str, file_content: str, feedback_note: str) -> str:
    """Used after a real (non-malformed) attempt: logic_incorrect or regression.
    Counts normally against the N=4 retry budget."""
    return f"""You are a coding agent fixing a bug. This is a retry after a previous \
attempt was applied but did not fully succeed.

{EDIT_FORMAT_INSTRUCTIONS}

{REASONING_INSTRUCTIONS}

--- BUG REPORT ---
{bug_report}

--- TARGET TEST ---
{test_nodeid}

--- FEEDBACK FROM PREVIOUS ATTEMPT ---
{feedback_note}

--- CURRENT SOURCE FILE (line numbers for reference only; already reverted to its \
original, unmodified state): {file_path} ---
{_numbered(file_content)}
--- END SOURCE FILE ---

Trace the relevant data flow, then propose a corrected fix, using the search/replace \
block format shown above."""
