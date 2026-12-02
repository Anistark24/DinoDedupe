# =============================================================================
#  USER CONFIGURATION  -  edit only this block, then run the script
# =============================================================================

# The status CSV saved by the review app ("review_progress.csv").
status_csv_path = r"path"

# What happens to the ORIGINAL photos you marked "Remove":
#   "trash"     = send to the Recycle Bin / Trash (can be restored)
#   "permanent" = delete for good (cannot be undone)
delete_mode = "trash"

# =============================================================================
#  END OF USER CONFIGURATION
# =============================================================================

import os
from pathlib import Path

import pandas as pd
from tqdm import tqdm


def main():
    if delete_mode not in ("trash", "permanent"):
        raise ValueError('delete_mode must be "trash" or "permanent".')
    if delete_mode == "trash":
        from send2trash import send2trash          # pip install send2trash

    df = pd.read_csv(status_csv_path, dtype=str).fillna("")

    # 1) Originals of the photos marked "Remove"
    originals = [p for p in df.loc[df["decision"] == "Remove", "original_path"] if os.path.isfile(p)]

    # 2) Copies in the output folder of every processed photo.
    #    One safety rule: a copy of a KEPT photo stays if its original is gone (it would be the last copy).
    original_exists = df["original_path"].map(os.path.isfile)
    last_copy = (df["decision"] == "Keep") & ~original_exists
    copies = [p for p in df.loc[~last_copy, "new_path"] if os.path.isfile(p)]

    what = "send to the trash" if delete_mode == "trash" else "DELETE PERMANENTLY"
    print(f"{len(originals)} original photo(s) to {what}")
    print(f"{len(copies)} copy file(s) in the output folder to DELETE PERMANENTLY")
    if not originals and not copies:
        print("Nothing to do.")
        return
    if input("Type YES to continue: ").strip() != "YES":
        print("Cancelled - nothing was deleted.")
        return

    failed = []
    for p in tqdm(originals, desc="Removing originals", unit=" file"):
        try:
            send2trash(str(Path(p))) if delete_mode == "trash" else os.remove(p)
        except Exception as exc:
            failed.append((p, exc))
    for p in tqdm(copies, desc="Clearing output copies", unit=" file"):
        try:
            os.remove(p)
        except Exception as exc:
            failed.append((p, exc))

    for folder in {Path(p).parent for p in copies}:   # remove group folders that are now empty
        try:
            folder.rmdir()                            # does nothing if the folder still has files
        except OSError:
            pass

    print(f"\nDone. {len(failed)} file(s) could not be deleted.")
    for p, exc in failed:
        print(f"  {p}: {exc}")


if __name__ == "__main__":
    main()
