# Project environment

Always use the virtual environment in `.venv` for everything, like `.venv/bin/python` and `.venv/bin/pip`. Never use the system Python. When showing commands, drop the `.venv/bin/` prefix and assume the user has activated it.

# Shared checkout

Several agents may be working in this checkout at the same time. Only edit the files your task needs, and leave other changes alone.

Don't revert, reformat, stash or delete files you didn't change, even if they look stray or unfinished. When committing, stage only your own files by path, never `git add -A` or `git add .`.

# Evals

Don't run evals that call the OpenAI API unless the user explicitly confirms that run first: they cost money and take minutes. That covers `make eval`, `make eval-full`, `python -m evals.run` with the `sql` or `hard` suite or no suite, and scripts that call `cad agent` or `agent.answer`. Ask with the exact command.

Free to run without asking: `make test` and `python -m evals.run search`, which use only the local database.

# Code style

Write the code with human readers in mind
Write code with long term maintenance in mind

Prefer canonical and battle-tested technologies and frameworks in a tech stack

Simple is better than complex
Readability counts

Don't write comments, docstrings or help text that say what the code does; write code that says it plainly. Comment only the why that the code can't show, such as a non-obvious constraint or a match with an outside system.

Keep the layout tidy and easy to scan. Group files by topic in subdirectories, and let the path carry the meaning so names can stay short: prefer single-word names for directories and scripts, like `scripts/data/build.py` and `scripts/data/report.py` rather than `scripts/build_data_db.py`.

Try to follow the other principles in the zen of python, below

# The Zen of Python, by Tim Peters

Beautiful is better than ugly.
Explicit is better than implicit.
Simple is better than complex.
Complex is better than complicated.
Flat is better than nested.
Sparse is better than dense.
Readability counts.
Special cases aren't special enough to break the rules.
Although practicality beats purity.
Errors should never pass silently.
Unless explicitly silenced.
In the face of ambiguity, refuse the temptation to guess.
There should be one-- and preferably only one --obvious way to do it.
Although that way may not be obvious at first unless you're Dutch.
Now is better than never.
Although never is often better than *right* now.
If the implementation is hard to explain, it's a bad idea.
If the implementation is easy to explain, it may be a good idea.
Namespaces are one honking great idea -- let's do more of those!
