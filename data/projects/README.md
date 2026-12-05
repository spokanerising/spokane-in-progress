# Hand-curated projects (being retired, issue 186)

Until Dec. 5, 2026, this folder held one JSON file per hand-curated project: the
rows of the old Google Sheet, plus projects added from /admin/. They have moved
onto city records (`tools/migrate_project_files.py`):

- each project's permit numbers are an anchor in `data/anchors.json`, so the build
  always makes it from the city's records (`anchors.py`);
- what the file added (name, description, developer, stage, homes the city never
  reported, pin…) is an edit in `data/edits/`, dated when the file was added;
- its old page address redirects to the new one (`data/moved-pages.json`, `pages.py`).

Until /admin/'s "add a project" writes an anchor and an edit itself (issue 186,
phase 5), new files may still land here. The build still reads them. To move them
too, run `python3 tools/migrate_project_files.py`.
