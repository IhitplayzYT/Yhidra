# Yhidra

Yhidra is a desktop image mask painter for preparing grayscale masks alongside source images and their paired desired outputs. Paint the parts of an image to mark, then use the saved PNG masks in your image processing workflow.

## Requirements

- Python 3.10 or newer
- Tkinter, included with most Python installations (on some Linux distributions it must be installed separately)
- Packages listed in [`requirements.txt`](requirements.txt)

## Install and run

From the project root, create and activate a virtual environment, install the Python packages, and start Yhidra:

```bash
python -m venv .venv
```

Activate the environment:

```bash
# macOS / Linux
source .venv/bin/activate

# Windows PowerShell
.venv\Scripts\Activate.ps1
```

Install dependencies and launch:

```bash
python -m pip install -r requirements.txt
python src/yhidra.py
```

On Debian or Ubuntu, if Tkinter is missing, install the system package with `sudo apt install python3-tk`.

## Use

1. Select **Open image folder…** and choose a folder containing source images. Supported formats are PNG, JPG/JPEG, WEBP, and BMP.
2. Optionally select **Choose target folder…** to display paired desired output images for reference. Images are paired by filename stem, so `input/scene01.jpg` matches `target/scene01.png`.
3. Choose an output folder for masks, or use the default. For an input folder named `input`, the default is its sibling `masks` folder; otherwise, it is a `masks` folder inside the selected image folder.
4. Paint the mask on the left image. The target image on the right is for reference and is not edited.

The mask uses white for selected areas and black for unselected areas. Yhidra provides these tools:

- **Brush** paints white; **Eraser** paints black. Adjust the brush size with the slider.
- **Bucket fill** fills a connected region with a similar source-image color. Adjust the color tolerance with the slider.
- **Lasso fill** fills the region enclosed by a freehand boundary.
- **Vector fill** creates a polygon by clicking its vertices. Press Enter or select **Confirm shape** to fill it; right-click near a vertex or select **Remove last point** to edit it. Escape or **Cancel shape** clears the pending polygon.
- **Body fill** fills a connected area enclosed by a white mask outline. If the area is open to the image edge, Yhidra stops and asks you to close the gap.

Additional controls:

- **Undo / Redo** and Ctrl+Z / Ctrl+Y keep up to 40 actions per image.
- The mask overlay color can be changed for visibility; this affects only the preview.
- Changes autosave when an output folder is selected. **Save this mask** and **Save all masks** are also available. Ctrl+S saves the current mask.
- Yhidra remembers the selected folders, image, tool, brush size, bucket tolerance, and overlay color between launches.
- Use the left and right arrow keys or **Previous / Next** to move between images.

Masks are saved as grayscale PNG files at the source image's original dimensions, named by filename stem. For example, `person01.jpg` produces `person01.png`. Existing masks with matching names are loaded for further editing. Use unique filename stems in each source folder to avoid name collisions.

## License
Yhidra is distributed under the GNU General Public License v3.0. See [`LICENSE`](LICENSE).
