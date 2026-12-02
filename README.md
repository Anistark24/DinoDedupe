# DinoDedupe: Near-Duplicate Photo Finder

DinoDedupe finds photos in a folder that show the same scene or subject, such as burst shots or several attempts at the same picture, and groups them so you can quickly decide which ones to keep. You no longer have to scroll through a whole photo library by hand.

It uses a pretrained **DINOv2** vision model to turn every photo into a numeric "embedding", then groups photos whose embeddings are similar. It never changes your photos on its own: the detector only makes **copies** of grouped photos, you review them in a simple web page, and a separate script deletes the photos you rejected.

## How it works

1. **Detect:** each photo is converted to a 768-number embedding with DINOv2. Photos are compared with cosine similarity, and photos above a similarity threshold are put in the same group.
2. **Review:** a Streamlit page shows one group at a time. You mark each photo as Keep or Remove, and you can come back over several sittings.
3. **Delete:** a small script removes the photos you rejected (to the Recycle Bin or permanently) and clears the temporary copies.

## The three scripts

| Script | What it does |
|---|---|
| `detector.py` | Scans a photo folder (including sub-folders), creates DINOv2 embeddings in batches, saves them as resumable `.npz` checkpoints, groups similar photos, and **copies** each group into its own folder (`group_1`, `group_2`, ...). Your originals are never touched. It also writes `image_similarity_groups.csv` and `image_copy_log.csv`. |
| `reviewer.py` | A Streamlit web page that shows one group at a time with a Keep / Remove choice for each photo. A group's choices are saved only when you submit the complete group, so you can stop at any time and continue later. You can skip a group, or reopen a finished group to change your choices. Saved decisions go to `review_progress.csv`. |
| `remover.py` | Reads `review_progress.csv`, deletes the original photos marked **Remove** (sent to the Recycle Bin or deleted permanently, your choice), and deletes the copies of all reviewed photos from the output folder. |

## Model

- **DINOv2 ViT-B/14** (`facebook/dinov2-base`), loaded through Hugging Face Transformers and run with PyTorch.
- The embedding used is the model's CLS token: 768 numbers per photo.
- Photos are resized to 224 x 224, either by centre cropping or by squashing the whole frame (`resize_mode` setting).
- The model name and embedding size are set in the configuration block at the top of the detector. If you change the model, set the matching embedding size and re-create the embeddings.

## Installation

```bash
git clone https://github.com/<your-username>/DinoDedupe.git
cd DinoDedupe
python -m venv venv
venv\Scripts\activate          # Windows   (macOS/Linux: source venv/bin/activate)
pip install -r requirements.txt
```

For an NVIDIA GPU, install the CUDA build of PyTorch first using the command from [pytorch.org](https://pytorch.org). The first run downloads about 350 MB of model weights.

## Usage

**1. Find duplicate groups.** Edit the settings block at the top of `detector.py`, then run it (as a script or in a notebook):

```bash
python detector.py
```

| Setting | Meaning |
|---|---|
| `source_folder_path` | Folder with your photos (searched recursively) |
| `output_parent_path` | Folder where the `group_N` folders are created. It must be outside the source folder. |
| `similarity_detector_files_path` | Where embeddings, checkpoints and CSV files are stored |
| `similarity_threshold` | Minimum cosine similarity for two photos to be grouped. Tune it on your own photos. |
| `max_group_size` | `"No Limit"` or a number: the most photos allowed in one group |
| `image_size`, `resize_mode` | Size of the image given to the model, and `"crop"` or `"squash"` |
| `inference_batch_size`, `checkpoint_chunk_size` | Photos per model batch (default 4) and embeddings per `.npz` file (default 500) |
| `reset_embeddings` | `True` deletes saved embeddings and starts again. Use it after changing `image_size`, `resize_mode` or the model. |

Embeddings are saved as they are made, so an interrupted run resumes where it stopped, and new photos added to the folder are embedded without redoing the old ones.

**2. Review the groups.** Set `copy_log_csv_path` at the top of `reviewer.py` to the `image_copy_log.csv` from step 1, then start the app:

```bash
streamlit run reviewer.py
```

Choose Keep or Remove for each photo, then:

- **Submit and next group** saves the choices for the complete group and moves to the next group that is not finished.
- **Skip this group** moves on without saving anything for the current group, so it is shown again next time.
- **Submit and exit** saves the current group and shows a message that you can close the page.
- **Go to group** (sidebar) lists every group, with ✅ for finished groups and ⏳ for the rest. Open a finished group to see the choices you saved, change them, and submit again to update them.

Choices are written to disk only when you submit a complete group. If you close the app in the middle of a group, that group's unsaved choices are discarded and the group is shown again next time. When you start the app again it opens the first group that is not finished. The page shows the path of the status file, `review_progress.csv`.

**3. Delete the rejected photos.** Set `status_csv_path` in `remover.py` to that `review_progress.csv`, choose `delete_mode` (`"trash"` or `"permanent"`) and run:

```bash
python remover.py
```

The script shows how many files it will delete and asks you to type `YES`. A copy of a kept photo is left in place if its original no longer exists, so the last copy of a photo is never deleted.

## Folder layout

```
Photography/
├── MyPhotos/                      your photos (never modified by the detector)
├── Duplicate_groups/              output folder
│   ├── group_1/
│   └── group_2/
└── similarity_detector_files/
    ├── embeddings_part_001.npz
    ├── image_similarity_groups.csv
    ├── image_copy_log.csv
    └── review_progress.csv        created by the review app
```

## Notes and limitations

- **Tune the threshold.** Near-identical burst shots group at high similarity values. Photos of the same subject taken from different positions need a lower threshold, which also makes it more likely that unrelated scenes are merged.
- **Grouping is greedy.** The first unassigned photo in file order becomes the anchor of a group, so results depend on the order of the files and groups are not guaranteed to be transitive.
- **Cropping.** With `resize_mode = "crop"` the model sees only the centre of each photo. `"squash"` keeps the whole frame but stretches it slightly.
- **Speed.** Embedding runs on the CPU unless a GPU build of PyTorch is installed.
- **Formats.** JPG, PNG, BMP, TIFF and WEBP are supported. HEIC works after `pip install pillow-heif` and adding the extension to `supported_extensions`. RAW files are not supported.

## Project history

- **Version 1:** duplicate photos were moved into group folders, and you deleted the unwanted ones by hand. A second script then used the copy log to move the photos that were left back to their original locations.
- **Version 2 (this repository):** the manual clean-up is replaced by a Streamlit page where you choose Keep or Remove for each photo. A final script deletes the rejected photos and clears the temporary copies, so nothing has to be moved back.

## Acknowledgements

Built with [DINOv2](https://github.com/facebookresearch/dinov2) by Meta AI (Oquab et al., 2023), released under the Apache 2.0 license.
