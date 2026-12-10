"""The review page: one group at a time, Keep or Remove for each photo.

Started by `dinodedupe review`, which runs:  streamlit run review_app.py -- <library id>
Streamlit runs this whole script again after every click.
A group's choices are saved only when the complete group is submitted.
"""

import io
import sys
from pathlib import Path

import streamlit as st
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

from dinodedupe import library
from dinodedupe.store import KEEP, REMOVE, Store

THUMBNAIL_SIDE = 1400   # previews are at most this many pixels on the long side

register_heif_opener()   # lets Pillow open HEIC/HEIF photos (iPhone)


@st.cache_data(show_spinner=False, max_entries=300)
def thumbnail(path: str, mtime: float) -> tuple[bytes, tuple[int, int]]:
    """A JPEG preview and the photo's real (width, height). `mtime` makes an edited photo reload."""
    with Image.open(path) as img:
        size = img.size
        if img.getexif().get(0x0112) in (5, 6, 7, 8):            # stored sideways: width and height swap
            size = size[::-1]
        img.draft("RGB", (THUMBNAIL_SIDE, THUMBNAIL_SIDE))      # fast reduced-size JPEG decoding
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((THUMBNAIL_SIDE, THUMBNAIL_SIDE))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85)
    return buf.getvalue(), size


def find_library(library_id: str) -> library.Library:
    for lib in library.all_libraries():
        if lib.id == library_id:
            return lib
    st.error("This folder is no longer registered. Close this tab and run 'dinodedupe review' again.")
    st.stop()


def next_pending(overview, current_id: int | None, skip=()) -> int | None:
    """The first unfinished group after `current_id` (wrapping around) that is not in
    `skip`, or None if there is none."""
    ids = [row["id"] for row in overview]
    start = ids.index(current_id) + 1 if current_id in ids else 0
    for row in overview[start:] + overview[:start]:
        if row["decided"] < row["present"] and row["id"] != current_id and row["id"] not in skip:
            return row["id"]
    return None


def unshowable() -> dict[int, list[str]]:
    """Groups in which a photo could not be shown this session: {group id: [paths]}.
    Such a group can't be finished, so it is marked ⚠️ and skipped when moving on."""
    return st.session_state.setdefault("unshowable", {})


def stuck_message(number: int, paths: list[str], root: Path) -> str:
    s = "s" if len(paths) > 1 else ""
    files = "\n".join(f"- {path}" for path in paths)
    return (f"**Group {number} is still pending:** {len(paths)} photo{s} could not be shown:\n\n{files}\n\n"
            f"Fix or delete the file{s}, then run:  \n`dinodedupe process \"{root}\"`")


def all_reviewed_message(to_remove: int, root: Path) -> str:
    if to_remove:
        next_step = f'To delete the photos marked Remove, run:  \n`dinodedupe apply "{root}"`'
    else:
        next_step = "No photo is marked Remove, so there is nothing to delete."
    return (f"**All groups are reviewed.**\n\n{next_step}\n\n"
            "You can still open any group from **Go to group** in the sidebar and change your choices.")


def submit(lib: library.Library, group_id: int, photo_ids: list[int], then_exit: bool) -> None:
    """Save the choices of one complete group and move on."""
    with Store(lib.db_path) as store:
        store.save_decisions([(i, st.session_state[f"decision_{i}"]) for i in photo_ids])
        overview = store.group_overview()
    if then_exit:
        st.session_state["exited"] = True
    else:
        go_to_next(overview, group_id)


def skip(lib: library.Library, group_id: int) -> None:
    """Leave this group for later. Nothing is saved for it."""
    with Store(lib.db_path) as store:
        go_to_next(store.group_overview(), group_id)


def go_to_next(overview, group_id: int) -> None:
    """Show the next group to review; if there is none, show the summary (group None)."""
    following = next_pending(overview, group_id, skip=unshowable())
    current_pending = any(row["id"] == group_id and row["decided"] < row["present"] for row in overview)
    if following is not None:
        st.session_state["group"] = following
    elif current_pending and group_id not in unshowable():
        st.session_state["note"] = "No other group is waiting for review."   # the last pending group was skipped
    else:
        st.session_state["group"] = None


def main() -> None:
    st.set_page_config(page_title="DinoDedupe review", page_icon="🦕", layout="wide")
    lib = find_library(sys.argv[1])
    st.title("DinoDedupe: review duplicate groups")

    if st.session_state.pop("exited", False):
        st.success("Your choices are saved. You can close this tab "
                   "(and press Ctrl+C in the terminal to stop the review page).")
        st.stop()
    if not lib.exists:
        st.error(f'Folder not found: {lib.root}. If it was moved, run: dinodedupe relink "{lib.root}" <new location>')
        st.stop()

    with Store(lib.db_path) as store:
        overview = store.group_overview()
        if not overview:
            st.info("No duplicate groups in this folder.")
            st.stop()
        to_remove = store.counts()["to_remove"]
        numbers = {row["id"]: row["number"] for row in overview}
        done = {row["id"] for row in overview if row["decided"] == row["present"]}

        # "group" is the group shown, or None for the summary shown when nothing is left to review
        if "group" not in st.session_state or (st.session_state["group"] is not None
                                               and st.session_state["group"] not in numbers):
            st.session_state["group"] = (next_pending(overview, None, skip=unshowable())
                                         or next_pending(overview, None))
        group_id = st.session_state["group"]
        photos = store.group_photos(group_id) if group_id is not None else []

    # --- load the previews before drawing the sidebar, so it already shows ⚠️ for this group
    previews, failed = [], []
    for photo in photos:
        path = lib.root / photo["rel_path"]
        try:
            data, (width, height) = thumbnail(str(path), path.stat().st_mtime)
        except Exception:                                # deleted or unreadable since the last scan
            failed.append(photo["rel_path"])
            continue
        previews.append((photo, data, width, height))
    if failed:
        unshowable()[group_id] = failed
    elif group_id is not None:
        unshowable().pop(group_id, None)
    stuck = {g: paths for g, paths in unshowable().items() if g in numbers and g not in done}

    # --- sidebar
    def label(g: int) -> str:
        mark = "✅" if g in done else "⚠️" if g in stuck else "⏳"
        return f"{mark} Group {numbers[g]}"

    per_row = st.sidebar.slider("Photos per row", 1, 6, 3)
    st.sidebar.selectbox("Go to group", list(numbers), key="group", format_func=label,
                         placeholder="Choose a group to view")
    st.sidebar.caption(f"Folder: {lib.root}")
    if stuck:
        st.sidebar.caption("⚠️ = a photo in the group can't be shown, so the group can't be finished.")

    # --- progress
    st.progress(len(done) / len(overview))
    st.write(f"**{len(done)} of {len(overview)} groups reviewed** · {to_remove} photo(s) marked for removal")
    if st.session_state.get("note"):
        st.info(st.session_state.pop("note"))
    if group_id is None:                             # nothing left to review: only the messages
        if len(done) == len(overview):
            st.success(all_reviewed_message(to_remove, lib.root))
        for g, paths in stuck.items():
            st.warning(stuck_message(numbers[g], paths, lib.root))
        st.stop()

    # --- the group
    state = "✅ reviewed" if group_id in done else "⏳ not reviewed yet"
    st.subheader(f"Group {numbers[group_id]} · {len(photos)} photos · {state}")
    for rel_path in failed:
        st.warning(f"{rel_path}: cannot be shown, so it is left unchanged.")

    shown = []
    for start in range(0, len(previews), per_row):
        for col, (photo, data, width, height) in zip(st.columns(per_row), previews[start:start + per_row]):
            key = f"decision_{photo['id']}"
            with col:
                st.session_state.setdefault(key, photo["decision"] or KEEP)
                st.image(data, width="stretch")
                st.caption(f"{photo['rel_path']} · {width}×{height} · {photo['size'] / 1_000_000:.1f} MB")
                st.radio("Decision", [KEEP, REMOVE], key=key, horizontal=True, label_visibility="collapsed",
                         format_func=lambda d: "✅ Keep" if d == KEEP else "🗑️ Remove")
                shown.append(photo["id"])

    st.divider()
    b1, b2, b3 = st.columns(3)
    b1.button("Submit and next group", key="submit_next", type="primary", width="stretch",
              on_click=submit, args=(lib, group_id, shown, False))
    b2.button("Skip this group", key="skip", width="stretch", on_click=skip, args=(lib, group_id))
    b3.button("Submit and exit", key="submit_exit", width="stretch",
              on_click=submit, args=(lib, group_id, shown, True))
    st.caption("Choices are saved only when you submit a complete group. "
               "Skipping leaves this group for later and saves nothing for it.")


main()
