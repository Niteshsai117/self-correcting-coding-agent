"""Context-retrieval step: gathers the code shown to the model before it proposes a
fix, as an explicit, named step in the pipeline rather than an inline file read.

Currently this returns the entire source file, not just the enclosing function/class.
That's deliberate, not a placeholder: these benchmark repos' files are small (under
250 lines), so "whole file" is a strict superset of "enclosing function" and costs
nothing extra in context budget, while an AST-based "just the enclosing function"
slice would risk cutting out exactly the kind of non-adjacent-line context (e.g.
slugify's final separator-substitution statement, physically distant from the
stopword-removal block that's actually buggy) that data-flow bugs depend on.

Known limitation: this doesn't scale to large files. If the benchmark grows to include
repos with large single files, this is the place to add smarter retrieval (e.g. the
enclosing function/class plus anything else in the file that assigns to the same
variables) rather than continuing to hand over whole files unconditionally.
"""

from src import workspace


def gather_context(repo_path, file_path: str) -> str:
    return workspace.read_file(repo_path, file_path)
