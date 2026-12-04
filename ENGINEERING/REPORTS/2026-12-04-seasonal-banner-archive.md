# Seasonal banner archiving

Archiving preserves the saved banner and image, disables publication, and frees a slot. Restoring opens the banner as a hidden draft with its schedule intact. The editor lists archived banners separately and checks the current revision before moving either way. Archived entries cannot be edited or published until restored.

There are six slots outside the archive and thirty total records. The SQLite backup validator accepts the expanded document and still validates every image path. The PostgreSQL backup inventory already enumerates image references for all banner records.

Validation covers capacity and restore conflicts, archived visibility and image recovery through SQLite backup and restore, and the administrator’s Chromium archive and restore journey.
