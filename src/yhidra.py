from __future__ import annotations
import io
import json
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, ttk

import numpy as np
from PIL import Image, ImageDraw, ImageTk

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
SESSION_PATH = Path(__file__).with_name(".maskgen_session.json")

class MaskGenApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Yhidra — Image Mask Painter")
        self.root.geometry("1180x820")
        self.root.minsize(760, 560)
        self.image_paths: list[Path] = []
        self.target_dir: Path | None = None
        self.target_paths: dict[str, Path] = {}
        self.output_dir: Path | None = None
        self.index = -1
        self.source: Image.Image | None = None
        self.target: Image.Image | None = None
        self.mask: Image.Image | None = None
        self.masks: dict[Path, Image.Image] = {}
        self.dirty: set[Path] = set()
        self.undo_stack: dict[Path, list[tuple[bytes, list[tuple[int, int]]]]] = {}
        self.redo_stack: dict[Path, list[tuple[bytes, list[tuple[int, int]]]]] = {}
        self.max_history = 40
        self.source_photo: ImageTk.PhotoImage | None = None
        self.target_photo: ImageTk.PhotoImage | None = None
        self.source_item: int | None = None
        self.target_item: int | None = None
        self.display_box = (0, 0, 1, 1)  # left, top, displayed width, displayed height
        self.stroke_last: tuple[int, int] | None = None
        self.lasso_drawing = False
        self.shape_points: list[tuple[int, int]] = []
        self.vector_points: dict[Path, list[tuple[int, int]]] = {}
        self.cursor_position: tuple[int, int] | None = None
        self.cursor_item: int | None = None
        self._session_restoring = False
        self.mask_color = (255, 40, 40)
        self.mask_color_hex = "#FF2828"

        self.tool = tk.StringVar(value="brush")
        self.brush_size = tk.IntVar(value=24)
        self.tolerance = tk.IntVar(value=32)
        self.position_text = tk.StringVar(value="Choose an image folder to begin")
        self.pair_text = tk.StringVar(value="Target folder: not selected")
        self.output_text = tk.StringVar(value="Output: not selected")
        self.tool_hint = tk.StringVar(value="Paint white over the area to replace.")

        self._build_ui()
        self.root.bind("<Control-z>", lambda _event: self.undo())
        self.root.bind("<Control-y>", lambda _event: self.redo())
        self.root.bind("<Control-s>", lambda _event: self.save_current())
        self.root.bind("<Left>", lambda _event: self.show_image(self.index - 1))
        self.root.bind("<Right>", lambda _event: self.show_image(self.index + 1))
        self.root.bind("<Return>", lambda _event: self.confirm_shape())
        self.root.bind("<Escape>", lambda _event: self.cancel_shape())
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self._restore_session()

    def _build_ui(self) -> None:
        toolbar = ttk.Frame(self.root, padding=(8, 8, 8, 4))
        toolbar.pack(side=tk.TOP, fill=tk.X)

        ttk.Button(toolbar, text="Open image folder…", command=self.open_folder).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(toolbar, text="Choose target folder…", command=self.choose_target_folder).pack(side=tk.LEFT, padx=6)
        ttk.Button(toolbar, text="Choose output folder…", command=self.choose_output).pack(side=tk.LEFT, padx=6)
        ttk.Button(toolbar, text="Undo", command=self.undo).pack(side=tk.LEFT, padx=(18, 4))
        ttk.Button(toolbar, text="Redo", command=self.redo).pack(side=tk.LEFT, padx=4)
        self.mask_color_button = ttk.Button(toolbar, text=f"Mask color {self.mask_color_hex}", command=self.choose_mask_color)
        self.mask_color_button.pack(side=tk.LEFT, padx=(12, 4))

        toolrow = ttk.Frame(self.root, padding=(8, 4))
        toolrow.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(toolrow, text="Tool:").pack(side=tk.LEFT, padx=(0, 4))
        for value, label in (
            ("brush", "Brush"),
            ("bucket", "Bucket fill"),
            ("eraser", "Eraser"),
            ("lasso", "Lasso fill"),
            ("vector", "Vector fill"),
            ("body", "Body fill"),
        ):
            ttk.Radiobutton(toolrow, text=label, variable=self.tool, value=value, command=self._update_hint).pack(side=tk.LEFT, padx=4)
        ttk.Label(toolrow, text="Brush size:").pack(side=tk.LEFT, padx=(20, 4))
        ttk.Scale(toolrow, from_=1, to=160, variable=self.brush_size, orient=tk.HORIZONTAL, length=150).pack(side=tk.LEFT)
        self.brush_value = ttk.Label(toolrow, text="24 px", width=7)
        self.brush_value.pack(side=tk.LEFT, padx=(4, 12))
        self.brush_size.trace_add("write", self._brush_changed)
        ttk.Label(toolrow, text="Bucket tolerance:").pack(side=tk.LEFT, padx=(8, 4))
        ttk.Scale(toolrow, from_=0, to=120, variable=self.tolerance, orient=tk.HORIZONTAL, length=130).pack(side=tk.LEFT)
        self.tolerance_value = ttk.Label(toolrow, text="32", width=4)
        self.tolerance_value.pack(side=tk.LEFT, padx=(4, 8))
        self.tolerance.trace_add("write", self._tolerance_changed)

        actionrow = ttk.Frame(self.root, padding=(8, 4))
        actionrow.pack(side=tk.TOP, fill=tk.X)
        ttk.Button(actionrow, text="◀ Previous", command=lambda: self.show_image(self.index - 1)).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(actionrow, text="Next ▶", command=lambda: self.show_image(self.index + 1)).pack(side=tk.LEFT, padx=5)
        ttk.Button(actionrow, text="Confirm shape", command=self.confirm_shape).pack(side=tk.LEFT, padx=(14, 5))
        ttk.Button(actionrow, text="Cancel shape", command=self.cancel_shape).pack(side=tk.LEFT, padx=5)
        ttk.Button(actionrow, text="Remove last point", command=self.remove_last_point).pack(side=tk.LEFT, padx=5)
        ttk.Button(actionrow, text="Clear mask", command=self.clear_mask).pack(side=tk.LEFT, padx=(14, 5))
        ttk.Button(actionrow, text="Save this mask", command=self.save_current).pack(side=tk.LEFT, padx=5)
        ttk.Button(actionrow, text="Save all masks", command=self.save_all).pack(side=tk.LEFT, padx=5)

        image_pair = ttk.Frame(self.root, padding=(8, 4))
        image_pair.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        input_panel = ttk.Frame(image_pair)
        target_panel = ttk.Frame(image_pair)
        input_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 4))
        target_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(4, 0))
        ttk.Label(input_panel, text="Input (X) — paint mask here", anchor=tk.CENTER).pack(side=tk.TOP, fill=tk.X, pady=(0, 4))
        ttk.Label(target_panel, text="Desired output (Y) — reference", anchor=tk.CENTER).pack(side=tk.TOP, fill=tk.X, pady=(0, 4))

        self.source_canvas = tk.Canvas(input_panel, background="#272727", highlightthickness=0, cursor="crosshair")
        self.source_canvas.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self.target_canvas = tk.Canvas(target_panel, background="#272727", highlightthickness=0)
        self.target_canvas.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self.source_canvas.bind("<Configure>", lambda _event: self.render())
        self.target_canvas.bind("<Configure>", lambda _event: self.render())
        self.source_canvas.bind("<ButtonPress-1>", self.pointer_down)
        self.source_canvas.bind("<B1-Motion>", self.pointer_move)
        self.source_canvas.bind("<ButtonRelease-1>", self.pointer_up)
        self.source_canvas.bind("<Motion>", self.pointer_motion)
        self.source_canvas.bind("<Leave>", self.pointer_leave)
        self.source_canvas.bind("<Button-3>", self.right_click)

        footer = ttk.Frame(self.root, padding=(8, 2, 8, 8))
        footer.pack(side=tk.BOTTOM, fill=tk.X)
        ttk.Label(footer, textvariable=self.position_text).pack(side=tk.LEFT)
        ttk.Label(footer, textvariable=self.tool_hint).pack(side=tk.LEFT, padx=18)
        ttk.Label(footer, textvariable=self.pair_text).pack(side=tk.RIGHT, padx=(8, 0))
        ttk.Label(footer, textvariable=self.output_text).pack(side=tk.RIGHT)

    def open_folder(self) -> None:
        selected = filedialog.askdirectory(title="Choose a folder of images")
        if not selected:
            return
        paths = sorted(
            (path for path in Path(selected).iterdir() if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS),
            key=lambda path: path.name.casefold(),
        )
        if not paths:
            messagebox.showinfo("No images found", "The selected folder has no supported images (PNG, JPG, WEBP, or BMP).")
            return
        self._save_dirty()
        self.image_paths = paths
        self.masks.clear()
        self.dirty.clear()
        self._index_target_files()
        self.index = 0
        if self.output_dir is None:
            input_folder = Path(selected)
            self.output_dir = input_folder.parent / "masks" if input_folder.name.lower() == "input" else input_folder / "masks"
            self.output_text.set(f"Output: {self.output_dir}")
        self._save_session()
        self.show_image(0)

    def choose_target_folder(self) -> None:
        selected = filedialog.askdirectory(title="Choose the paired target (Y) image folder")
        if not selected:
            return
        self._save_dirty()
        self.target_dir = Path(selected)
        self._index_target_files()
        self._load_target_image()
        self._save_session()
        self.render()

    def _index_target_files(self) -> None:
        self.target_paths = {}
        if self.target_dir is not None and self.target_dir.is_dir():
            self.target_paths = {
                path.stem: path
                for path in self.target_dir.iterdir()
                if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
            }
            self.pair_text.set(f"Target folder: {self.target_dir}")
        else:
            self.pair_text.set("Target folder: not selected")

    def choose_output(self) -> None:
        selected = filedialog.askdirectory(title="Choose where mask PNG files will be saved")
        if selected:
            self._save_dirty()
            self.output_dir = Path(selected)
            self.output_text.set(f"Output: {self.output_dir}")
            self._load_existing_mask()
            self._save_session()
            self.render()

    def choose_mask_color(self) -> None:
        _rgb, color_hex = colorchooser.askcolor(
            color=self.mask_color_hex,
            title="Choose mask overlay color",
            parent=self.root,
        )
        if not color_hex:
            return
        try:
            self.mask_color = tuple(int(color_hex[i:i + 2], 16) for i in (1, 3, 5))
        except ValueError:
            return
        self.mask_color_hex = color_hex.upper()
        self.mask_color_button.configure(text=f"Mask color {self.mask_color_hex}")
        self._save_session()
        self.render()

    def show_image(self, new_index: int) -> None:
        if not self.image_paths:
            return
        if new_index < 0 or new_index >= len(self.image_paths):
            return
        self._save_dirty()
        if 0 <= self.index < len(self.image_paths) and self.tool.get() == "vector":
            self.vector_points[self.image_paths[self.index]] = self.shape_points.copy()
        self.index = new_index
        self.shape_points = self.vector_points.get(self.image_paths[new_index], []).copy() if self.tool.get() == "vector" else []
        self.lasso_drawing = False
        self.cursor_position = None
        path = self.image_paths[self.index]
        try:
            with Image.open(path) as opened:
                self.source = opened.convert("RGB")
        except Exception as error:  # Keep the rest of the directory usable if one file is invalid.
            messagebox.showerror("Could not open image", f"{path.name}\n\n{error}")
            return
        self._load_existing_mask()
        self._load_target_image()
        self.position_text.set(f"{self.index + 1} / {len(self.image_paths)}    {path.name}    {self.source.width} × {self.source.height}")
        self._save_session()
        self.render()

    def _save_session(self) -> None:
        """Persist the last workspace and selected image for the next launch."""
        if self._session_restoring:
            return
        data = {
            "input_dir": str(self.image_paths[0].parent) if self.image_paths else None,
            "target_dir": str(self.target_dir) if self.target_dir else None,
            "output_dir": str(self.output_dir) if self.output_dir else None,
            "index": self.index,
            "tool": self.tool.get(),
            "brush_size": int(self.brush_size.get()),
            "tolerance": int(self.tolerance.get()),
            "mask_color": self.mask_color_hex,
            "vector_points": {str(path): points for path, points in self.vector_points.items()},
        }
        try:
            temporary = SESSION_PATH.with_suffix(".tmp")
            temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
            temporary.replace(SESSION_PATH)
        except OSError:
            # Workspace and mask data remain usable if preferences cannot be written.
            pass

    def _restore_session(self) -> None:
        """Restore the last folders, settings, and selected input image."""
        try:
            data = json.loads(SESSION_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        self._session_restoring = True
        self.tool.set(data.get("tool", "brush"))
        self.brush_size.set(max(1, min(160, int(data.get("brush_size", 24)))))
        self.tolerance.set(max(0, min(120, int(data.get("tolerance", 32)))))
        saved_color = data.get("mask_color", self.mask_color_hex)
        try:
            if isinstance(saved_color, str) and len(saved_color) == 7 and saved_color.startswith("#"):
                self.mask_color = tuple(int(saved_color[i:i + 2], 16) for i in (1, 3, 5))
                self.mask_color_hex = saved_color.upper()
                self.mask_color_button.configure(text=f"Mask color {self.mask_color_hex}")
        except ValueError:
            pass
        input_dir = Path(data["input_dir"]) if data.get("input_dir") else None
        if input_dir is None or not input_dir.is_dir():
            self._session_restoring = False
            self._update_hint()
            return
        self.target_dir = Path(data["target_dir"]) if data.get("target_dir") else None
        if self.target_dir is not None and not self.target_dir.is_dir():
            self.target_dir = None
        self.output_dir = Path(data["output_dir"]) if data.get("output_dir") else None
        self.image_paths = sorted(
            (path for path in input_dir.iterdir() if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS),
            key=lambda path: path.name.casefold(),
        )
        if not self.image_paths:
            self._session_restoring = False
            return
        self.vector_points = {}
        for saved_path, points in data.get("vector_points", {}).items():
            try:
                image_path = Path(saved_path)
                self.vector_points[image_path] = [(int(point[0]), int(point[1])) for point in points]
            except (TypeError, ValueError, IndexError):
                continue
        if self.output_dir is None:
            self.output_dir = input_dir.parent / "masks" if input_dir.name.lower() == "input" else input_dir / "masks"
        self._index_target_files()
        self.output_text.set(f"Output: {self.output_dir}")
        self._session_restoring = False
        self._update_hint()
        index = max(0, min(len(self.image_paths) - 1, int(data.get("index", 0))))
        self.show_image(index)

    def _load_target_image(self) -> None:
        self.target = None
        if not self.image_paths or self.index < 0 or self.index >= len(self.image_paths):
            return
        source_path = self.image_paths[self.index]
        target_path = self.target_paths.get(source_path.stem)
        if target_path is None:
            return
        try:
            with Image.open(target_path) as opened:
                self.target = opened.convert("RGB")
        except Exception as error:
            messagebox.showwarning("Could not open target image", f"{target_path.name}\n\n{error}")

    def _load_existing_mask(self) -> None:
        if self.source is None or not self.image_paths:
            return
        path = self.image_paths[self.index]
        if path in self.masks:
            self.mask = self.masks[path]
            return
        candidate = self._mask_path(path)
        if candidate is not None and candidate.is_file():
            try:
                with Image.open(candidate) as opened:
                    self.mask = opened.convert("L").resize(self.source.size, Image.Resampling.NEAREST)
            except Exception as error:
                messagebox.showwarning("Could not load existing mask", f"{candidate}\n\n{error}")
                self.mask = Image.new("L", self.source.size, 0)
        else:
            self.mask = Image.new("L", self.source.size, 0)
        self.masks[path] = self.mask

    def _mask_path(self, source_path: Path) -> Path | None:
        if self.output_dir is None:
            return None
        return self.output_dir / f"{source_path.stem}.png"

    def render(self) -> None:
        if self.source is None or self.mask is None:
            self.source_canvas.delete("all")
            self.target_canvas.delete("all")
            self.source_item = self.target_item = None
            return
        self.source_photo, self.display_box = self._render_image(
            self.source_canvas, self.source, self.mask, self.mask_color
        )
        self.source_item = self._canvas_image_item(self.source_canvas, self.source_item, self.source_photo, self.display_box)
        if self.target is None:
            self.target_canvas.delete("all")
            self.target_item = None
            self.target_photo = None
            message = "No matching target image\nChoose the folder containing paired Y images"
            self.target_canvas.create_text(
                max(1, self.target_canvas.winfo_width()) // 2,
                max(1, self.target_canvas.winfo_height()) // 2,
                text=message,
                fill="#dddddd",
                justify=tk.CENTER,
            )
            self._render_shape_preview()
            self._render_brush_cursor()
            return
        # Clear the no-pair placeholder (if present) before placing the target image.
        self.target_canvas.delete("all")
        self.target_item = None
        self.target_photo, target_box = self._render_image(
            self.target_canvas, self.target, None, None
        )
        self.target_item = self._canvas_image_item(self.target_canvas, self.target_item, self.target_photo, target_box)
        self._render_shape_preview()
        self._render_brush_cursor()

    @staticmethod
    def _render_image(
        canvas: tk.Canvas,
        image: Image.Image,
        mask: Image.Image | None,
        overlay_color: tuple[int, int, int] | None,
    ) -> tuple[ImageTk.PhotoImage, tuple[int, int, int, int]]:
        canvas_width = max(1, canvas.winfo_width())
        canvas_height = max(1, canvas.winfo_height())
        scale = min(canvas_width / image.width, canvas_height / image.height)
        view_width = max(1, round(image.width * scale))
        view_height = max(1, round(image.height * scale))
        left, top = (canvas_width - view_width) // 2, (canvas_height - view_height) // 2
        display = image.resize((view_width, view_height), Image.Resampling.LANCZOS).convert("RGBA")
        if mask is not None and overlay_color is not None:
            overlay = Image.new("RGBA", (view_width, view_height), (*overlay_color, 0))
            mask_small = mask.resize((view_width, view_height), Image.Resampling.NEAREST)
            overlay.putalpha(mask_small.point(lambda value: round(value * 0.43)))
            display = Image.alpha_composite(display, overlay)
        return ImageTk.PhotoImage(display.convert("RGB")), (left, top, view_width, view_height)

    @staticmethod
    def _canvas_image_item(
        canvas: tk.Canvas,
        item: int | None,
        photo: ImageTk.PhotoImage,
        box: tuple[int, int, int, int],
    ) -> int:
        left, top, _width, _height = box
        if item is None:
            return canvas.create_image(left, top, anchor=tk.NW, image=photo)
        canvas.coords(item, left, top)
        canvas.itemconfigure(item, image=photo)
        return item

    def _to_image_point(self, event: tk.Event) -> tuple[int, int] | None:
        if self.source is None:
            return None
        left, top, view_width, view_height = self.display_box
        x, y = event.x - left, event.y - top
        if x < 0 or y < 0 or x >= view_width or y >= view_height:
            return None
        ix = min(self.source.width - 1, int(x * self.source.width / view_width))
        iy = min(self.source.height - 1, int(y * self.source.height / view_height))
        return ix, iy

    def pointer_down(self, event: tk.Event) -> None:
        point = self._to_image_point(event)
        if point is None or self.mask is None:
            return
        self.cursor_position = (event.x, event.y)
        active_tool = self.tool.get()
        if active_tool == "bucket":
            self._take_snapshot()
            self._bucket_fill(point)
            return
        if active_tool == "body":
            self._body_fill(point)
            return
        if active_tool == "lasso":
            self.lasso_drawing = True
            self.shape_points = [point]
            self.render()
            return
        if active_tool == "vector":
            self._take_snapshot()
            self.shape_points.append(point)
            self.vector_points[self.image_paths[self.index]] = self.shape_points.copy()
            self._save_session()
            self.render()
            return
        self._take_snapshot()
        self.stroke_last = point
        self._draw_segment(point, point)
        self.render()

    def pointer_move(self, event: tk.Event) -> None:
        self.cursor_position = (event.x, event.y)
        point = self._to_image_point(event)
        if self.lasso_drawing:
            if point is not None:
                last = self.shape_points[-1]
                # Avoid accumulating many near-identical points while the mouse is still.
                dx = point[0] - last[0]
                dy = point[1] - last[1]
                if dx * dx + dy * dy >= 4:
                    self.shape_points.append(point)
                    self.render()
            return
        if point is None:
            self._render_brush_cursor()
            return
        if self.stroke_last is None:
            return
        self._draw_segment(self.stroke_last, point)
        self.stroke_last = point
        self.render()

    def pointer_up(self, event: tk.Event) -> None:
        if self.lasso_drawing:
            point = self._to_image_point(event)
            if point is not None:
                last = self.shape_points[-1]
                dx = point[0] - last[0]
                dy = point[1] - last[1]
                if dx * dx + dy * dy >= 1:
                    self.shape_points.append(point)
            self.lasso_drawing = False
            self._finish_shape()
            return
        self.stroke_last = None
        self._autosave_current()

    def pointer_motion(self, event: tk.Event) -> None:
        if self.lasso_drawing:
            return
        self.cursor_position = (event.x, event.y)
        self._render_brush_cursor()

    def pointer_leave(self, _event: tk.Event) -> None:
        self.cursor_position = None
        if self.cursor_item is not None:
            self.source_canvas.delete(self.cursor_item)
            self.cursor_item = None

    def _draw_segment(self, start: tuple[int, int], end: tuple[int, int]) -> None:
        if self.mask is None or not self.image_paths:
            return
        color = 0 if self.tool.get() == "eraser" else 255
        width = max(1, round(int(self.brush_size.get()) * self.source.width / max(1, self.display_box[2])))
        draw = ImageDraw.Draw(self.mask)
        draw.line((start, end), fill=color, width=width)
        radius = width // 2
        for x, y in (start, end):
            draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)
        self._mark_dirty()

    def _finish_shape(self) -> None:
        if self.mask is None or len(self.shape_points) < 3:
            self.shape_points.clear()
            self.render()
            return
        self._take_snapshot()
        ImageDraw.Draw(self.mask).polygon(self.shape_points, fill=255)
        self.shape_points.clear()
        if self.tool.get() == "vector" and self.image_paths:
            self.vector_points[self.image_paths[self.index]] = []
        self._save_session()
        self._mark_dirty()
        self._autosave_current()
        self.render()

    def confirm_shape(self, _event: tk.Event | None = None) -> str | None:
        if self.tool.get() == "vector" and len(self.shape_points) >= 3:
            self._finish_shape()
            return "break"
        return None

    def remove_last_point(self) -> None:
        if self.tool.get() != "vector" or not self.shape_points:
            return
        self._take_snapshot()
        self.shape_points.pop()
        self.vector_points[self.image_paths[self.index]] = self.shape_points.copy()
        self._save_session()
        self.render()

    def right_click(self, event: tk.Event) -> None:
        if self.tool.get() != "vector" or not self.shape_points:
            return
        left, top, view_width, view_height = self.display_box
        threshold = 18
        nearest_index = -1
        nearest_distance = threshold * threshold
        for index, (image_x, image_y) in enumerate(self.shape_points):
            canvas_x = left + image_x * view_width / self.source.width
            canvas_y = top + image_y * view_height / self.source.height
            distance = (canvas_x - event.x) ** 2 + (canvas_y - event.y) ** 2
            if distance <= nearest_distance:
                nearest_index = index
                nearest_distance = distance
        if nearest_index >= 0:
            self._take_snapshot()
            self.shape_points.pop(nearest_index)
            self.vector_points[self.image_paths[self.index]] = self.shape_points.copy()
            self._save_session()
            self.render()

    def _body_fill(self, seed: tuple[int, int]) -> None:
        """Fill the black connected area enclosed by the currently painted outline."""
        if self.mask is None:
            return
        mask_array = np.asarray(self.mask, dtype=np.uint8)
        height, width = mask_array.shape
        sx, sy = seed
        if mask_array[sy, sx] >= 128:
            return
        region, touches_edge = self._connected_region(mask_array < 128, seed)
        if touches_edge:
            self.tool_hint.set("Body fill stopped: the outline is open. Close gaps and try again.")
            return
        if not region.any():
            return
        self._take_snapshot()
        filled = mask_array.copy()
        filled[region] = 255
        self.mask = Image.fromarray(filled, mode="L")
        self._mask_changed()

    @staticmethod
    def _connected_region(allowed: np.ndarray, seed: tuple[int, int]) -> tuple[np.ndarray, bool]:
        """Return a 4-connected component using scanline flood fill."""
        height, width = allowed.shape
        sx, sy = seed
        region = np.zeros((height, width), dtype=np.bool_)
        if not allowed[sy, sx]:
            return region, False
        stack = [(sx, sy)]
        touches_edge = False
        while stack:
            x, y = stack.pop()
            if region[y, x] or not allowed[y, x]:
                continue
            left = x
            while left > 0 and allowed[y, left - 1] and not region[y, left - 1]:
                left -= 1
            right = x
            while right + 1 < width and allowed[y, right + 1] and not region[y, right + 1]:
                right += 1
            region[y, left:right + 1] = True
            if left == 0 or right == width - 1 or y == 0 or y == height - 1:
                touches_edge = True
            for adjacent_y in (y - 1, y + 1):
                if adjacent_y < 0 or adjacent_y >= height:
                    continue
                scan_x = left
                while scan_x <= right:
                    while scan_x <= right and (region[adjacent_y, scan_x] or not allowed[adjacent_y, scan_x]):
                        scan_x += 1
                    if scan_x <= right:
                        stack.append((scan_x, adjacent_y))
                        scan_x += 1
                        while scan_x <= right and allowed[adjacent_y, scan_x] and not region[adjacent_y, scan_x]:
                            scan_x += 1
        return region, touches_edge

    def cancel_shape(self) -> str:
        self.lasso_drawing = False
        self.shape_points.clear()
        if self.tool.get() == "vector" and self.image_paths:
            self.vector_points[self.image_paths[self.index]] = []
        self._save_session()
        self.render()
        return "break"

    def _render_shape_preview(self) -> None:
        self.source_canvas.delete("shape_preview")
        if self.source is None or not self.shape_points:
            return
        left, top, view_width, view_height = self.display_box
        coords: list[float] = []
        for x, y in self.shape_points:
            coords.extend((left + x * view_width / self.source.width, top + y * view_height / self.source.height))
        if len(coords) >= 4:
            self.source_canvas.create_line(*coords, fill="#00ffff", width=2, dash=(5, 3), tags="shape_preview")
        if len(coords) >= 6:
            self.source_canvas.create_line(
                coords[-2], coords[-1], coords[0], coords[1],
                fill="#00ffff", width=2, dash=(5, 3), tags="shape_preview",
            )
        if self.tool.get() == "vector":
            radius = 3
            for i in range(0, len(coords), 2):
                x, y = coords[i], coords[i + 1]
                self.source_canvas.create_oval(
                    x - radius, y - radius, x + radius, y + radius,
                    fill="#00ffff", outline="#111111", tags="shape_preview",
                )

    def _render_brush_cursor(self) -> None:
        if self.cursor_item is not None:
            self.source_canvas.delete(self.cursor_item)
            self.cursor_item = None
        if self.cursor_position is None or self.tool.get() not in {"brush", "eraser"}:
            return
        left, top, view_width, view_height = self.display_box
        x, y = self.cursor_position
        if x < left or y < top or x >= left + view_width or y >= top + view_height:
            return
        radius = max(1, int(self.brush_size.get())) / 2
        self.cursor_item = self.source_canvas.create_oval(
            x - radius, y - radius, x + radius, y + radius,
            outline="#ffff00", width=1, dash=(2, 2), tags="brush_cursor",
        )

    def _encode_snapshot(self, image: Image.Image) -> bytes:
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    @staticmethod
    def _decode_snapshot(snapshot: bytes) -> Image.Image:
        with Image.open(io.BytesIO(snapshot)) as opened:
            return opened.convert("L")

    def _capture_history_state(self) -> tuple[bytes, list[tuple[int, int]]]:
        assert self.mask is not None
        return self._encode_snapshot(self.mask), self.shape_points.copy()

    def _restore_history_state(self, state: tuple[bytes, list[tuple[int, int]]]) -> None:
        self.mask = self._decode_snapshot(state[0])
        self.shape_points = state[1].copy()
        if self.image_paths:
            self.vector_points[self.image_paths[self.index]] = self.shape_points.copy()
        self._save_session()

    def _bucket_fill(self, seed: tuple[int, int]) -> None:
        """Paint the connected source-image region within the selected color tolerance."""
        if self.source is None or self.mask is None:
            return
        pixels = np.asarray(self.source, dtype=np.int16)
        height, width, _channels = pixels.shape
        sx, sy = seed
        target = pixels[sy, sx]
        tolerance = int(self.tolerance.get())
        # Use max-channel distance, which makes the tolerance easy to interpret as RGB levels.
        allowed = np.max(np.abs(pixels - target), axis=2) <= tolerance
        selected, _touches_edge = self._connected_region(allowed, seed)
        if not selected.any():
            return
        color = 0 if self.tool.get() == "eraser" else 255
        mask_array = np.asarray(self.mask).copy()
        mask_array[selected] = color
        self.mask = Image.fromarray(mask_array.astype(np.uint8), mode="L")
        self.masks[self.image_paths[self.index]] = self.mask
        self._mark_dirty()
        self.render()
        self._autosave_current()

    def _take_snapshot(self) -> None:
        if self.mask is None or not self.image_paths:
            return
        path = self.image_paths[self.index]
        history = self.undo_stack.setdefault(path, [])
        history.append(self._capture_history_state())
        if len(history) > self.max_history:
            history.pop(0)
        self.redo_stack[path] = []

    def undo(self) -> None:
        if not self.image_paths or self.mask is None:
            return
        path = self.image_paths[self.index]
        history = self.undo_stack.get(path, [])
        if not history:
            return
        self.redo_stack.setdefault(path, []).append(self._capture_history_state())
        self._restore_history_state(history.pop())
        self._mask_changed()

    def redo(self) -> None:
        if not self.image_paths or self.mask is None:
            return
        path = self.image_paths[self.index]
        history = self.redo_stack.get(path, [])
        if not history:
            return
        self.undo_stack.setdefault(path, []).append(self._capture_history_state())
        self._restore_history_state(history.pop())
        self._mask_changed()

    def clear_mask(self) -> None:
        if self.mask is None or not self.mask.getbbox():
            return
        self._take_snapshot()
        self.mask = Image.new("L", self.mask.size, 0)
        self._mask_changed()

    def _mask_changed(self) -> None:
        if self.image_paths and self.mask is not None:
            self.masks[self.image_paths[self.index]] = self.mask
            self._mark_dirty()
        self.render()
        self._autosave_current()

    def _mark_dirty(self) -> None:
        if self.image_paths and self.mask is not None:
            path = self.image_paths[self.index]
            self.masks[path] = self.mask
            self.dirty.add(path)

    def save_current(self) -> None:
        if not self.image_paths or self.mask is None:
            return
        if self.output_dir is None:
            messagebox.showerror("Choose an output folder", "Choose an output folder before saving masks.")
            return
        try:
            self.output_dir.mkdir(parents=True, exist_ok=True)
            target = self._mask_path(self.image_paths[self.index])
            assert target is not None
            self.mask.convert("L").save(target, format="PNG")
            self.dirty.discard(self.image_paths[self.index])
            self.output_text.set(f"Saved: {target}")
            self._save_session()
        except Exception as error:
            messagebox.showerror("Could not save mask", str(error))

    def _autosave_current(self) -> None:
        if not self.image_paths or self.mask is None or self.output_dir is None:
            return
        path = self.image_paths[self.index]
        if path not in self.dirty:
            return
        try:
            self.output_dir.mkdir(parents=True, exist_ok=True)
            target = self._mask_path(path)
            assert target is not None
            self.mask.convert("L").save(target, format="PNG")
            self.dirty.discard(path)
            self.output_text.set(f"Autosaved: {target}")
        except Exception as error:
            messagebox.showerror("Could not autosave mask", str(error))

    def save_all(self) -> None:
        if self.output_dir is None:
            messagebox.showerror("Choose an output folder", "Choose an output folder before saving masks.")
            return
        pending = [path for path in self.image_paths if path in self.dirty]
        if not pending:
            messagebox.showinfo("Masks saved", "There are no unsaved mask changes.")
            return
        try:
            self.output_dir.mkdir(parents=True, exist_ok=True)
            for path in pending:
                mask = self.masks[path]
                target = self._mask_path(path)
                assert target is not None
                mask.convert("L").save(target, format="PNG")
            self.dirty.difference_update(pending)
            self.output_text.set(f"Saved {len(pending)} mask(s) to {self.output_dir}")
            messagebox.showinfo("Masks saved", f"Saved {len(pending)} mask(s) to:\n{self.output_dir}")
        except Exception as error:
            messagebox.showerror("Could not save masks", str(error))

    def _save_dirty(self) -> None:
        if not self.dirty:
            return
        if self.output_dir is None:
            return
        try:
            self.output_dir.mkdir(parents=True, exist_ok=True)
            for path in list(self.dirty):
                target = self._mask_path(path)
                if target is not None and path in self.masks:
                    self.masks[path].convert("L").save(target, format="PNG")
                    self.dirty.discard(path)
        except Exception as error:
            messagebox.showerror("Could not save masks", str(error))

    def _brush_changed(self, *_args: object) -> None:
        self.brush_value.configure(text=f"{int(self.brush_size.get())} px")
        self._render_brush_cursor()
        self._save_session()

    def _tolerance_changed(self, *_args: object) -> None:
        self.tolerance_value.configure(text=str(int(self.tolerance.get())))
        self._save_session()

    def _update_hint(self) -> None:
        hints = {
            "brush": "Paint white over the area to replace.",
            "bucket": "Click a similarly colored connected region in the image to mask it.",
            "eraser": "Paint black to remove pixels from the mask.",
            "lasso": "Hold and drag around a region; release to fill it white.",
            "vector": "Click polygon points, then Confirm shape (or press Enter).",
            "body": "Draw a closed brush outline, then click its interior to fill it.",
        }
        if self.tool.get() == "vector" and self.image_paths and not self.shape_points:
            self.shape_points = self.vector_points.get(self.image_paths[self.index], []).copy()
        self.tool_hint.set(hints.get(self.tool.get(), ""))
        self._render_shape_preview()
        self._render_brush_cursor()
        self._save_session()

    def close(self) -> None:
        self._save_dirty()
        self._save_session()
        if self.dirty:
            answer = messagebox.askyesnocancel("Unsaved masks", "Save unsaved mask changes before closing?")
            if answer is None:
                return
            if answer:
                self._save_dirty()
                if self.dirty:
                    return
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    MaskGenApp(root)
    root.mainloop()

if __name__ == "__main__":
    main()
