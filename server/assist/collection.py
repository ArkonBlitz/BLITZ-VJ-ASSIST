"""Release the read-only collection connection before decoding local tracks."""
from pathlib import Path

from server.detection.rekordbox_history import _import_pyrekordbox


def collection_rows(db_path=None):
    from sqlalchemy import text

    db_class, _ = _import_pyrekordbox()
    db = db_class(**({"path": db_path} if db_path else {}))
    try:
        db.session.execute(text("PRAGMA query_only=ON"))
        return db.session.execute(text("""
            SELECT c.FolderPath, a.Name, c.Title
            FROM djmdContent c LEFT JOIN djmdArtist a ON c.ArtistID = a.ID
            WHERE COALESCE(c.rb_local_deleted, 0) = 0
            ORDER BY c.updated_at DESC, c.ID DESC
        """)).fetchall()
    finally:
        db.close()


def local_tracks(rows, formats, stop):
    tracks = {}
    counts = dict(excluded=0, missing=0, duplicates=0)
    for location, artist, title in rows:
        if stop.is_set():
            break
        path = Path(location or "")
        if (not path.is_absolute() or path.drive.startswith("\\\\")
                or path.suffix.lower() not in formats):
            counts["excluded"] += 1
            continue
        if path in tracks:
            counts["duplicates"] += 1
            continue
        try:
            if not path.is_file():
                counts["missing"] += 1
                continue
        except (ValueError, OSError):
            counts["missing"] += 1
            continue
        tracks[path] = ((artist or "").strip(), (title or "").strip())
    return tracks, counts
