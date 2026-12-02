# =============================================================================
#  USER CONFIGURATION  -  edit only this block, then start the app with:
#
#       streamlit run review_duplicates_app.py
# =============================================================================

# The "image_copy_log.csv" written by the detector script.
copy_log_csv_path = r"path"

# Where your Keep/Remove choices are saved (this is the file the delete script reads).
# None = "review_progress.csv" in the same folder as the copy log.
progress_csv_path = None

default_images_per_row = 3     # can also be changed in the app's sidebar (1 to 6)

# =============================================================================
#  END OF USER CONFIGURATION
# =============================================================================

import inspect
import io
import os
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st
from PIL import Image, ImageOps

KEEP, REMOVE, MISSING = "Keep", "Remove", "Missing"
COLUMNS = ["group", "original_path", "new_path", "decision", "reviewed_at"]
THUMBNAIL_SIDE = 1400          # photos are previews of at most this many pixels on the long side

# Newer Streamlit versions use width="stretch"; older ones use use_container_width=True.
STRETCH = ({"width": "stretch"} if "width" in inspect.signature(st.button).parameters
           else {"use_container_width": True})


def paths():
    log_path = Path(str(copy_log_csv_path).strip().strip('"'))
    progress = Path(str(progress_csv_path).strip().strip('"')) if progress_csv_path \
        else log_path.with_name("review_progress.csv")
    return log_path, progress


@st.cache_data(show_spinner=False)
def read_log(path, mtime):
    return pd.read_csv(path, dtype=str).fillna("")


def load_progress(path):
    if not path.exists():
        return pd.DataFrame(columns=COLUMNS)
    return pd.read_csv(path, dtype=str).fillna("")


def write_csv(df, path):
    """Write to a temp file, then rename, so a crash can never leave a half-written file."""
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        df.to_csv(fh, index=False)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


@st.cache_data(show_spinner=False, max_entries=300)
def thumbnail(path, mtime):
    with Image.open(path) as img:
        img.draft("RGB", (THUMBNAIL_SIDE, THUMBNAIL_SIDE))      # fast reduced-size JPEG decoding
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((THUMBNAIL_SIDE, THUMBNAIL_SIDE))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def load_state():
    """The copy log, the saved decisions, the ordered groups and the set of finished groups.
    A group is finished when all of its photos have a saved decision."""
    log_path, progress_path = paths()
    log = read_log(str(log_path), log_path.stat().st_mtime)
    progress = load_progress(progress_path)
    members = log.groupby("group")["original_path"].apply(set)
    groups = sorted(members.index, key=lambda g: int(g.split("_")[-1]))
    decided = set(progress["original_path"])
    done = {g for g in groups if members[g] <= decided}
    return log, progress, groups, done


def move_on(group):
    """Go to the next group that is not finished (wrapping around). False if there is none."""
    _, _, groups, done = load_state()
    i = groups.index(group)
    for g in groups[i + 1:] + groups[:i]:
        if g not in done:
            st.session_state["current_group"] = g
            return True
    return False


def submit(group, then_exit):
    """Save the choices of ONE complete group. Nothing is saved before this is called."""
    log, progress, _, _ = load_state()
    items = log[log["group"] == group]
    now = datetime.now().isoformat(timespec="seconds")
    new_rows = pd.DataFrame([{
        "group": group,
        "original_path": r.original_path,
        "new_path": r.copied_file_path,
        "decision": st.session_state.get(f"dec::{r.original_path}", MISSING),
        "reviewed_at": now,
    } for r in items.itertuples(index=False)], columns=COLUMNS)

    progress = progress[~progress["original_path"].isin(new_rows["original_path"])]
    write_csv(pd.concat([progress, new_rows], ignore_index=True), paths()[1])
    if then_exit:
        st.session_state["saved_exit"] = True
    elif not move_on(group):
        st.session_state["note"] = "Saved. No other group is waiting for review."


def skip(group):
    """Leave this group for later. Nothing is saved for it."""
    if not move_on(group):
        st.session_state["note"] = "There is no other group waiting for review."


def main():
    st.set_page_config(page_title="DinoDedupe - review duplicates", page_icon="🦕", layout="wide")
    st.title("DinoDedupe: review duplicate groups")
    per_row = st.sidebar.slider("Photos per row", 1, 6, int(default_images_per_row))

    if st.session_state.pop("saved_exit", False):
        st.success("Your choices are saved. You can close this tab "
                   "(press Ctrl+C in the terminal to stop the app).")
        st.stop()

    log_path, progress_path = paths()
    if not log_path.is_file():
        st.error(f"Copy log not found: {log_path}")
        st.stop()
    log, progress, groups, done = load_state()
    pending = [g for g in groups if g not in done]

    if st.session_state.get("current_group") not in groups:
        st.session_state["current_group"] = pending[0] if pending else groups[0]
    st.sidebar.selectbox("Go to group", groups, key="current_group",
                         format_func=lambda g: f"{'✅' if g in done else '⏳'} {g}")
    st.sidebar.write("Status file (give this path to the delete script):")
    st.sidebar.code(str(progress_path))

    st.progress(len(done) / len(groups))
    st.write(f"**{len(done)} of {len(groups)} groups reviewed** · "
             f"{int((progress['decision'] == REMOVE).sum())} photo(s) marked for removal")
    if st.session_state.get("note"):
        st.info(st.session_state.pop("note"))
    if not pending:
        st.success("All groups are reviewed. Give the status file to the delete script. "
                   "You can still reopen any group from the sidebar and change your choices.")

    group = st.session_state["current_group"]
    items = log[log["group"] == group]
    saved = dict(zip(progress["original_path"], progress["decision"]))
    st.subheader(f"{group} · {len(items)} photos · "
                 f"{'✅ reviewed' if group in done else '⏳ not reviewed yet'}")

    photos = []
    for r in items.itertuples(index=False):
        key = f"dec::{r.original_path}"
        path = Path(r.copied_file_path)
        try:
            data = thumbnail(str(path), path.stat().st_mtime)
            # start from the saved choice if this group was reviewed before, otherwise Keep
            st.session_state.setdefault(key, saved[r.original_path]
                                        if saved.get(r.original_path) in (KEEP, REMOVE) else KEEP)
        except Exception:                                # copy missing or unreadable
            data = None
            st.session_state[key] = MISSING
        photos.append((r, key, path, data))

    for start in range(0, len(photos), per_row):
        for col, (r, key, path, data) in zip(st.columns(per_row), photos[start:start + per_row]):
            with col:
                if data is None:
                    st.warning(f"{path.name}: cannot be shown, so it will not be changed.")
                    continue
                st.image(data, **STRETCH)
                st.caption(f"{path.name} · {path.stat().st_size / 1024:,.0f} KB")
                st.radio("Decision", [KEEP, REMOVE], key=key, horizontal=True,
                         label_visibility="collapsed",
                         format_func=lambda x: "✅ Keep" if x == KEEP else "🗑️ Remove")

    st.divider()
    b1, b2, b3 = st.columns(3)
    b1.button("Submit and next group", type="primary", on_click=submit, args=(group, False),
              key="submit_next", **STRETCH)
    b2.button("Skip this group", on_click=skip, args=(group,), key="skip", **STRETCH)
    b3.button("Submit and exit", on_click=submit, args=(group, True), key="submit_exit", **STRETCH)
    st.caption("Choices are saved only when you submit a complete group. Skipping leaves this "
               "group for later and saves nothing for it.")


main()
