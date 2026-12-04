

import vtk
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QListWidgetItem, QToolBar, QAction, QToolButton, QVBoxLayout, QPushButton, QLabel, QWidget, QDockWidget, QListWidget, QHBoxLayout, QPushButton, QCheckBox, QLineEdit, QColorDialog, QSizePolicy)
from PyQt5.QtCore import pyqtSignal, QObject
from PyQt5.QtGui import QColor

from logger import logger
from color_rotator import ColorRotator

import numpy as np
import math

from vtk_tools import from_vtk_color, to_vtk_color


def segmentation_bounds_world(image):
    """World-space diagonal corners of the non-zero voxels, or None if empty.

    Matches the viewer's index mapping: voxel ``i`` is centered at
    ``origin + i * spacing``.
    """
    if image is None:
        return None
    scalars = image.GetPointData().GetScalars()
    if scalars is None:
        return None
    dims = image.GetDimensions()
    nx, ny, nz = int(dims[0]), int(dims[1]), int(dims[2])
    if nx <= 0 or ny <= 0 or nz <= 0:
        return None
    from vtk.util import numpy_support

    values = numpy_support.vtk_to_numpy(scalars)
    if values.size < nx * ny * nz:
        return None
    volume = values[: nx * ny * nz].reshape((nz, ny, nx))
    labeled = volume != 0
    if not labeled.any():
        return None
    zs, ys, xs = np.where(labeled)
    origin = image.GetOrigin()
    spacing = image.GetSpacing()
    x0 = float(origin[0] + (int(xs.min()) - 0.5) * spacing[0])
    x1 = float(origin[0] + (int(xs.max()) + 0.5) * spacing[0])
    y0 = float(origin[1] + (int(ys.min()) - 0.5) * spacing[1])
    y1 = float(origin[1] + (int(ys.max()) + 0.5) * spacing[1])
    z = 0.1
    return [x0, y0, z], [x1, y1, z]


def create_segmentation_boundary_actor(segmentation, color):
    """Line actor tracing the edge between labeled pixels and background."""
    contour = vtk.vtkContourFilter()
    contour.SetInputData(segmentation)
    contour.SetValue(0, 0.5)
    contour.Update()

    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputConnection(contour.GetOutputPort())
    mapper.ScalarVisibilityOff()

    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(float(color[0]), float(color[1]), float(color[2]))
    actor.GetProperty().SetOpacity(1.0)
    actor.GetProperty().SetLineWidth(2.0)
    # Keep the outline in front of the filled image without shifting it in x or y.
    actor.SetPosition(0.0, 0.0, 0.05)
    actor._boundary_contour = contour
    return actor


class PaintBrush:
    def __init__(self, radius_in_pixel=(20,20), pixel_spacing=(1.0, 1.0), color= (0,255,0), line_thickness= 1):
        self.radius_in_pixel = radius_in_pixel
        self.pixel_spacing = pixel_spacing

        # Paintbrush setup
        self.enabled = False

        # Brush actor for visualization
        self.brush_actor = vtk.vtkActor()
        self.brush_actor.SetVisibility(False)  # Initially hidden

        # Create a green brush representation
        # Create a 2D circle for brush visualization
        self.brush_source = vtk.vtkPolyData()
        self.circle_points = vtk.vtkPoints()
        self.circle_lines = vtk.vtkCellArray()


        self.brush_source.SetPoints(self.circle_points)
        self.brush_source.SetLines(self.circle_lines)
        self.brush_mapper = vtk.vtkPolyDataMapper()
        self.brush_mapper.SetInputData(self.brush_source)
        self.brush_actor.SetMapper(self.brush_mapper)
        self.brush_actor.GetProperty().SetColor(color[0], color[1], color[2])  

        self.set_radius_in_pixel(radius_in_pixel, pixel_spacing=(1.0, 1.0))
    def get_actor(self):
        return self.brush_actor
    
    def set_color(self, color_vtk):
        if hasattr(self, 'brush_actor') and self.brush_actor is not None:
            self.brush_actor.GetProperty().SetColor(color_vtk[0], color_vtk[1], color_vtk[2]) 

    def set_radius_in_pixel(self, radius_in_pixel, pixel_spacing):
        
        self.radius_in_pixel = radius_in_pixel
        self.pixel_spacing = pixel_spacing

        radius_in_real = (radius_in_pixel[0] * pixel_spacing[0], radius_in_pixel[1] * pixel_spacing[1])

        self.update_circle_geometry(radius_in_real)

    def update_circle_geometry(self, radius_in_real):
        """Update the circle geometry to reflect the current radius."""
        self.circle_points.Reset()
        self.circle_lines.Reset()

        num_segments = 50  # Number of segments for the circle
        for i in range(num_segments):
            angle = 2.0 * math.pi * i / num_segments
            x = radius_in_real[0] * math.cos(angle)
            y = radius_in_real[1] * math.sin(angle)
            self.circle_points.InsertNextPoint(x, y, 0)

            # Connect the points to form a circle
            if i > 0:
                line = vtk.vtkLine()
                line.GetPointIds().SetId(0, i - 1)
                line.GetPointIds().SetId(1, i)
                self.circle_lines.InsertNextCell(line)

        # Close the circle
        line = vtk.vtkLine()
        line.GetPointIds().SetId(0, num_segments - 1)
        line.GetPointIds().SetId(1, 0)
        self.circle_lines.InsertNextCell(line)

        # Notify VTK that the geometry has been updated
        self.circle_points.Modified()
        self.circle_lines.Modified()
        self.brush_source.Modified()


    def paint(self, segmentation, x, y, value=1):
        """Draw a circle on the segmentation at (x, y) with the given radius."""
        dims = segmentation.GetDimensions()
        scalars = segmentation.GetPointData().GetScalars()
        extent = segmentation.GetExtent()

        # radius in pixel space
        radius_in_pixelx = self.radius_in_pixel[0]
        radius_in_pixely = self.radius_in_pixel[1]

        for i in range(-radius_in_pixelx, radius_in_pixelx + 1):
            for j in range(-radius_in_pixely, radius_in_pixely + 1):
                
                # Check if the pixel is within the circle
                if ((i/radius_in_pixelx)**2 + (j/radius_in_pixely)**2) <= 1.0:
                    xi = x + i
                    yj = y + j
                    if extent[0] <= xi <= extent[1] and extent[2] <= yj <= extent[3]:
                        idx = (yj - extent[2]) * dims[0] + (xi - extent[0])
                        scalars.SetTuple1(idx, value)

class SegmentationItem:
    def __init__(self, segmentation, visible=True, color=np.array([255, 255, 128]), alpha=0.5, actor=None) -> None:
        self.segmentation = segmentation
        self.visible = visible
        self.color = color
        self.alpha = alpha
        self.actor = actor
        self.modified = False

    def is_empty(self):
        """True when the layer has no labeled pixels."""
        image = self.segmentation
        if image is None:
            return True
        scalars = image.GetPointData().GetScalars()
        if scalars is None:
            return True
        from vtk.util import numpy_support
        values = numpy_support.vtk_to_numpy(scalars)
        return not bool(np.any(values != 0))

from line_edit2 import LineEdit2

class SegmentationListItemWidget(QWidget):
    
    def get_viewer(self):
        return self.manager
    
    def __init__(self, layer_name, layer_data, manager):
        super().__init__()
        self.manager = manager
        self.layer_name = layer_name
        self.layer_data = layer_data
        self.list_widget = None
        self.list_widget_item = None

        self.main_layout = QVBoxLayout()
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)

        header = QWidget()
        self.layout = QHBoxLayout()
        self.layout.setContentsMargins(0, 0, 0, 0)

        # Checkbox for visibility
        self.checkbox = QCheckBox()
        self.checkbox.setChecked(True)
        self.checkbox.stateChanged.connect(self.visible_checkbox_clicked)
        from qt_tools import enable_show_hide_all_menu
        enable_show_hide_all_menu(self.checkbox, lambda: self.manager.list_widget)
        self.layout.addWidget(self.checkbox)

        # Color patch for layer
        self.color_patch = QLabel()
        self.color_patch.setFixedSize(16, 16)  # Small square
        self.color_patch.setCursor(Qt.PointingHandCursor)
        self.color_patch.mousePressEvent = self.change_color_clicked  # Assign event for color change
        self._update_color_patch_style()
        self.layout.addWidget(self.color_patch)

        # Label for the layer name
        self.label = QLabel(layer_name)
        self.label.setCursor(Qt.PointingHandCursor)
        self.label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.label.mouseDoubleClickEvent = self.activate_editor  # Assign double-click to activate editor
        self.layout.addWidget(self.label, 1)

        # Editable name field
        self.edit_name = LineEdit2(layer_name)
        self.edit_name.focus_out_callback = self.focusOutEvent
        self.edit_name.setToolTip("Edit the layer name (must be unique and file-system compatible).")
        self.edit_name.hide()  # Initially hidden
        self.edit_name.returnPressed.connect(self.deactivate_editor)  # Commit name on Enter
        self.edit_name.editingFinished.connect(self.deactivate_editor)  # Commit name on losing focus
        self.edit_name.textChanged.connect(self.validate_name)
        self.layout.addWidget(self.edit_name, 1)

        # Remove button (with 'x')
        self.remove_button = QPushButton("X")
        self.remove_button.setMinimumSize(25, 25)  # Adjust size for better appearance
        self.remove_button.setToolTip("Remove this layer")
        self.remove_button.clicked.connect(self.remove_layer_clicked)
        self.layout.addWidget(self.remove_button, alignment=Qt.AlignCenter)

        btn_style = "QPushButton { padding: 0; margin: 0; border: none; background: transparent; }"
        self.toggle_button = QPushButton()
        self.toggle_button.setFixedSize(24, 24)
        self.toggle_button.setCheckable(True)
        self.toggle_button.setChecked(False)
        self.toggle_button.setStyleSheet(btn_style)
        self.toggle_button.setToolTip("Show or hide layer details")
        self.toggle_button.clicked.connect(self.toggle_details)
        self._update_toggle_button_icon()
        self.layout.addWidget(self.toggle_button, alignment=Qt.AlignCenter)

        header.setLayout(self.layout)
        self.main_layout.addWidget(header)
        self.details_widget = self._create_details_widget()
        self.main_layout.addWidget(self.details_widget)
        self.setLayout(self.main_layout)

    def _create_details_widget(self):
        from labeled_float_slider import LabeledFloatSlider

        widget = QWidget()
        layout = QVBoxLayout()
        layout.setContentsMargins(10, 0, 0, 0)

        self.alpha_slider = LabeledFloatSlider(
            label_text="Alpha",
            f0=0.0,
            f1=1.0,
            initial_value=float(self.layer_data.alpha),
            float_format_string="{:0.2f}",
            orientation=Qt.Horizontal,
        )
        self.alpha_slider.value_changed.connect(self.alpha_changed)
        layout.addWidget(self.alpha_slider)

        buttons = QHBoxLayout()
        self.clear_button = QPushButton("Clear")
        self.clear_button.setToolTip("Clear this layer (set all pixels to empty)")
        self.clear_button.clicked.connect(self.clear_layer_clicked)
        buttons.addWidget(self.clear_button)

        self.duplicate_button = QPushButton("Duplicate")
        self.duplicate_button.setToolTip("Duplicate")
        self.duplicate_button.clicked.connect(self.duplicate_layer_clicked)
        buttons.addWidget(self.duplicate_button)

        self.bounding_box_button = QPushButton("Create Bounding Box Rect")
        self.bounding_box_button.setToolTip("Add a rectangle around the labeled pixels")
        self.bounding_box_button.clicked.connect(self.create_bounding_box_rect_clicked)
        buttons.addWidget(self.bounding_box_button)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        widget.setLayout(layout)
        widget.setVisible(False)
        return widget

    def _update_toggle_button_icon(self):
        from ui_icons import material_icon

        expanded = self.toggle_button.isChecked()
        name = "mdi.chevron-up" if expanded else "mdi.chevron-down"
        icon = material_icon(name, color="#616161")
        if icon.isNull():
            self.toggle_button.setText("^" if expanded else "v")
            return
        self.toggle_button.setText("")
        self.toggle_button.setIcon(icon)
        self.toggle_button.setIconSize(self.toggle_button.size() * 0.7)

    def toggle_details(self):
        expanded = self.toggle_button.isChecked()
        self._update_toggle_button_icon()
        self.details_widget.setVisible(expanded)
        if self.list_widget_item is not None:
            self.list_widget_item.setSizeHint(self.sizeHint())
        if self.list_widget is not None:
            self.list_widget.doItemsLayout()

    def _refresh_color(self):
        actor = self.layer_data.actor
        lookup = getattr(actor, "_label_lookup", None)
        color_mapper = getattr(actor, "_label_mapper", None)
        if lookup is None or color_mapper is None:
            return
        color = self.layer_data.color
        lookup.SetTableValue(
            1,
            color[0] / 255.0,
            color[1] / 255.0,
            color[2] / 255.0,
            float(self.layer_data.alpha),
        )
        lookup.Modified()
        color_mapper.Update()
        boundary = getattr(actor, "_boundary_actor", None)
        if boundary is not None:
            boundary.GetProperty().SetColor(
                color[0] / 255.0,
                color[1] / 255.0,
                color[2] / 255.0,
            )
        window = self.manager.vtk_renderer.GetRenderWindow()
        if window is not None:
            window.Render()

    def alpha_changed(self, value, sender):
        del sender
        self.layer_data.alpha = float(value)
        self.layer_data.modified = True
        self.manager._modified = True
        self._refresh_color()

    def clear_layer_clicked(self):
        image = self.layer_data.segmentation
        if image is None:
            return
        scalars = image.GetPointData().GetScalars()
        if scalars is None:
            return
        scalars.Fill(0)
        scalars.Modified()
        image.Modified()
        self.layer_data.modified = True
        self.manager._modified = True
        color_mapper = getattr(self.layer_data.actor, "_label_mapper", None)
        if color_mapper is not None:
            color_mapper.Update()
        boundary = getattr(self.layer_data.actor, "_boundary_actor", None)
        contour = getattr(boundary, "_boundary_contour", None)
        if contour is not None:
            contour.Update()
        window = self.manager.vtk_renderer.GetRenderWindow()
        if window is not None:
            window.Render()
        self._update_color_patch_style()

    def duplicate_layer_clicked(self):
        copied = vtk.vtkImageData()
        copied.DeepCopy(self.layer_data.segmentation)
        color = self.manager.color_rotator.next()
        base_name = f"{self.layer_name}_copy"
        layer_name = base_name
        index = 2
        while layer_name in self.manager.segmentation_layers:
            layer_name = f"{base_name} {index}"
            index += 1
        self.manager.add_layer(
            segmentation=copied,
            layer_name=layer_name,
            color_vtk=[color[0] / 255.0, color[1] / 255.0, color[2] / 255.0],
            alpha=self.layer_data.alpha,
        )

    def create_bounding_box_rect_clicked(self):
        corners = segmentation_bounds_world(self.layer_data.segmentation)
        if corners is None:
            self.manager.print_status(f"{self.layer_name} has no labeled pixels.")
            return
        viewer = getattr(self.manager, "vtk_viewer", None)
        main_window = getattr(viewer, "main_window", None)
        rects = getattr(main_window, "rect_list_manager", None)
        if rects is None:
            self.manager.print_status("Rectangle list is not available.")
            return
        if hasattr(main_window, "show_manager"):
            main_window.show_manager(rects)
        name = self.layer_name
        if name in rects.rects:
            name = rects.generate_unique_name(self.layer_name)
        color = self.layer_data.color
        rects.add_rect(
            corner1=corners[0],
            corner2=corners[1],
            color=[int(color[0]), int(color[1]), int(color[2])],
            name=name,
        )
        rects._modified = True
        if name in rects.rects:
            rects.rects[name].modified = True
        self.manager.print_status(f"Bounding box rect added: {name}")

    def remove_layer_clicked(self):
        """Remove the layer when the 'x' button is clicked."""
        self.manager.remove_segmentation_by_name(self.layer_name)

    def visible_checkbox_clicked(self, state):
        visibility = state == Qt.Checked
        self.layer_data.visible = visibility
        self.layer_data.actor.SetVisibility(visibility)
        boundary = getattr(self.layer_data.actor, "_boundary_actor", None)
        if boundary is not None:
            boundary.SetVisibility(visibility)
        self.manager.on_layer_changed(self.layer_name)

    def get_layer_color_hex(self):
        """Convert the layer's color (numpy array) to a hex color string."""
        color = self.layer_data.color
        return f"rgb({color[0]}, {color[1]}, {color[2]})"

    def _update_color_patch_style(self):
        """Filled swatch when the layer has pixels. Empty layers show only a colored outline."""
        color_hex = self.get_layer_color_hex()
        if self.layer_data.is_empty():
            self.color_patch.setStyleSheet(
                f"background-color: transparent; border: 2px solid {color_hex};"
            )
        else:
            self.color_patch.setStyleSheet(
                f"background-color: {color_hex}; border: 1px solid black;"
            )

    def change_color_clicked(self, event):
        
        """Open a color chooser dialog and update the layer's color."""
        # Get the current color in QColor format
        current_color = QColor(
            self.layer_data.color[0], 
            self.layer_data.color[1], 
            self.layer_data.color[2]
        )
        color = QColorDialog.getColor(current_color, self, "Select Layer Color")

        if color.isValid():
            
            c = [color.red(), color.green(), color.blue()]
            self.layer_data.color = c
            self._update_color_patch_style()
            self._refresh_color()
            self.manager.on_layer_changed(self.layer_name)
            self.manager.print_status(f"Color changed to ({c[0]}, {c[1]}, {c[2]})")



    def focusOutEvent(self, event):
        """Deactivate the editor when it loses focus."""
        if self.edit_name.isVisible():
            self.deactivate_editor()
        super().focusOutEvent(event)

    def activate_editor(self, event):
        """Activate the name editor (QLineEdit) and hide the label."""
        self.label.hide()
        self.edit_name.setText(self.label.text())
        self.edit_name.show()
        self.edit_name.setFocus()
        self.edit_name.selectAll()  # Select all text for easy replacement

    def deactivate_editor(self):
        """Deactivate the editor, validate the name, and show the label."""

        new_name = self.edit_name.text()
        self.validate_name()

        # If valid, update the label and layer name
        if self.edit_name.toolTip() == "":
            self.label.setText(new_name)
            self.layer_name = new_name

        # Show the label and hide the editor
        self.label.show()
        self.edit_name.hide()

    def validate_name(self):
        """Validate the layer name for uniqueness and file system compatibility."""
        new_name = self.edit_name.text()

        # Check for invalid file system characters
        invalid_chars = r'<>:"/\|?*'
        if any(char in new_name for char in invalid_chars) or new_name.strip() == "":
            self.edit_name.setStyleSheet("background-color: rgb(255, 99, 71);")  # Radish color
            self.edit_name.setToolTip("Layer name contains invalid characters or is empty.")
            return

        # Check for uniqueness
        existing_names = [name for name in self.manager.segmentation_layers.keys() if name != self.layer_name]
        if new_name in existing_names:
            self.edit_name.setStyleSheet("background-color: rgb(255, 99, 71);")  # Radish color
            self.edit_name.setToolTip("Layer name must be unique.")
            return

        # Name is valid
        self.edit_name.setStyleSheet("")  # Reset background
        self.edit_name.setToolTip("")
        self.update_layer_name(new_name)


    def update_layer_name(self, new_name):
        """Update the layer name in the viewer."""
        if new_name != self.layer_name:
            
            self.manager.segmentation_layers[new_name] = self.manager.segmentation_layers.pop(self.layer_name)
            
            # if the current layer is the active layer, update the active layer name as well
            if self.manager.active_layer_name == self.layer_name:
                self.manager.active_layer_name = new_name
            
            self.layer_name = new_name

            self.manager.on_layer_changed(new_name)

from PyQt5.QtCore import pyqtSignal, QObject

from color_rotator import ColorRotator

class SegmentationListManager(QObject):
    # Signal to emit log messages
    log_message = pyqtSignal(str, str)  # Format: log_message(type, message)

    def __init__(self, vtk_viewer, name):
        super().__init__()  # Initialize QObject

        self.vtk_viewer = vtk_viewer
        self.vtk_renderer = vtk_viewer.get_renderer()
        self.active_layer_name = None
        self.name = name

        # segmentation data
        self.segmentation_layers = {}
        self.active_layer_name = None

        self.paint_active = False
        self.paint_brush_color = [0,1,0]

        self.erase_active = False
        self.erase_brush_color = [0, 0.5, 1.0]

        self.paintbrush = None
        self.pencil_active = False
        self.pencil_erase_active = False
        self.scribble_active = False
        self.scribble_mode = "foreground"
        self.scribble_fg_layer_name = "Scribble FG"
        self.scribble_bg_layer_name = "Scribble BG"
        self.scribble_lamda = 1.0
        self.scribble_sigma = 0.1
        self.scribble_num_bins = 64
        self._pencil_points = []
        self.get_nnunet_prediction_context = None
        self.threshold_tool_dialog = None
        self.otsu_tool_dialog = None
        self.canny_tool_dialog = None
        self.bb_tool_dialog = None
        self.boolean_tool_dialog = None
        self.extract_largest_tool_dialog = None
        self.binary_morph_tool_dialog = None
        self.nnunet_prediction_tool_dialog = None
        self._binary_morph_baseline = None

        self.color_rotator = ColorRotator()

        self._modified = False

        logger.info("SegmentationListManager initialized")

    def get_vtk_viewer(self):
        return self.vtk_viewer
    
    def get_base_vtk_image(self):
        if self.vtk_viewer is None:
            return None
        
        return self.get_vtk_viewer().get_vtk_image()

    def get_segmentation_vtk_images(self):
        vtk_images = []
        for _, layer_data in self.segmentation_layers.items():
            vtk_images.append(layer_data.segmentation)
        return vtk_images
    
    def reset_modified(self):
        self._modified = False
        for _, data in self.segmentation_layers.items():
            data.modified = False
       
    def modified(self):
        if self._modified:
            return True
        
        for _, data in self.segmentation_layers.items():
            if data.modified:
                return True
        
        return False


    def setup_ui(self):   
        toolbar = self.create_toolbar()
        dock = self.create_dock_widget()

        self.toolbar = toolbar
        self.dock_widget = dock

        return toolbar, dock

    def create_toolbar(self):
        """Segmentation tools, matching the 3D app except Interpolation."""
        from ui_icons import apply_icon

        toolbar = QToolBar("Segmentation Tools")
        toolbar.setObjectName("SegmentationToolsToolbar")
        toolbar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self._create_segmentation_tool_actions(apply_icon)

        for action_name in (
            "paint_action",
            "pencil_action",
            "threshold_tool_action",
            "otsu_tool_action",
            "canny_tool_action",
            "bb_center_tool_action",
            "boolean_tool_action",
            "nnunet_prediction_tool_action",
            "scribble_action",
            "extract_largest_tool_action",
            "binary_morph_tool_action",
        ):
            toolbar.addWidget(self._tool_button_for_action(getattr(self, action_name), toolbar))
        return toolbar

    def _tool_button_for_action(self, action, parent=None):
        button = QToolButton(parent)
        button.setDefaultAction(action)
        button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        return button

    def _create_segmentation_tool_actions(self, apply_icon):
        from labeled_slider import LabeledSlider

        self.paint_action, self.paint_button = self.create_checkable_button(
            "Paint Tool", self.paint_active, None, self.toggle_paint_tool
        )
        apply_icon(self.paint_action)
        self.erase_action, self.erase_button = self.create_checkable_button(
            "Erase", self.erase_active, None, self.toggle_erase_tool
        )
        self.brush_size_slider = LabeledSlider("Brush Size:", initial_value=20)
        self.brush_size_slider.slider.setMinimum(3)
        self.brush_size_slider.slider.setMaximum(100)
        self.brush_size_slider.slider.valueChanged.connect(self.update_brush_size)

        self.pencil_action, self.pencil_button = self.create_checkable_button(
            "Pencil Tool", False, None, self.toggle_pencil_tool
        )
        apply_icon(self.pencil_action)
        self.pencil_action.setToolTip("Click to draw a polygon. Right-click to close and fill.")

        self.threshold_tool_action = QAction("Threshold Tool")
        apply_icon(self.threshold_tool_action)
        self.threshold_tool_action.setToolTip(
            "Create a binary mask on the target layer from intensity thresholds"
        )
        self.threshold_tool_action.triggered.connect(self.show_threshold_tool_clicked)

        self.otsu_tool_action = QAction("Otsu Threshold Tool")
        apply_icon(self.otsu_tool_action)
        self.otsu_tool_action.setToolTip(
            "Label pixels at or above an automatic Otsu threshold"
        )
        self.otsu_tool_action.triggered.connect(self.show_otsu_tool_clicked)

        self.canny_tool_action = QAction("Canny Edge Detection")
        apply_icon(self.canny_tool_action)
        self.canny_tool_action.setToolTip(
            "Label Canny edges on the target layer"
        )
        self.canny_tool_action.triggered.connect(self.show_canny_tool_clicked)

        self.bb_center_tool_action = QAction("BB Center Detection")
        apply_icon(self.bb_center_tool_action)
        self.bb_center_tool_action.setToolTip(
            "Find the BB with connected-component, LoG, or Otsu search and mark its center"
        )
        self.bb_center_tool_action.triggered.connect(self.show_bb_center_tool_clicked)

        self.boolean_tool_action = QAction("Boolean Tool")
        apply_icon(self.boolean_tool_action)
        self.boolean_tool_action.setToolTip("Combine two layers with AND, OR, or subtraction")
        self.boolean_tool_action.triggered.connect(self.show_boolean_tool_clicked)

        self.nnunet_prediction_tool_action = QAction("nnUNet Prediction Tool")
        apply_icon(self.nnunet_prediction_tool_action)
        self.nnunet_prediction_tool_action.setEnabled(False)
        self.nnunet_prediction_tool_action.setToolTip(
            "Run an approved 2D nnU-Net model on the open image"
        )
        self.nnunet_prediction_tool_action.triggered.connect(self.show_nnunet_prediction_tool_clicked)

        self.scribble_action, self.scribble_button = self.create_checkable_button(
            "Scribble Tool", False, None, self.toggle_scribble_tool
        )
        apply_icon(self.scribble_action)
        self.scribble_action.setToolTip(
            "Draw foreground and background scribbles, then run GraphCut"
        )

        self.extract_largest_tool_action = QAction("Extract Largest Component")
        apply_icon(self.extract_largest_tool_action)
        self.extract_largest_tool_action.setToolTip(
            "Keep the largest connected components in the target layer"
        )
        self.extract_largest_tool_action.triggered.connect(self.show_extract_largest_tool_clicked)

        self.binary_morph_tool_action = QAction("Binary Morphology Tool")
        apply_icon(self.binary_morph_tool_action)
        self.binary_morph_tool_action.setToolTip(
            "Dilate, erode, open, or close the target layer"
        )
        self.binary_morph_tool_action.triggered.connect(self.show_binary_morph_tool_clicked)
    
    def create_dock_widget(self):
        
        # Create a dockable widget
        dock = QDockWidget(self.name)

        # Layer manager layout
        main_widget = QWidget()
        main_layout = QVBoxLayout()

        # Layer list
        self.list_widget = QListWidget()
        self.list_widget.currentItemChanged.connect(self.list_widget_on_current_item_changed)
       
        # Enable Reordering
        self.list_widget.setDragEnabled(True)
        self.list_widget.setAcceptDrops(True)
        self.list_widget.setDropIndicatorShown(True)
        self.list_widget.setDragDropMode(QListWidget.InternalMove)
       
        main_layout.addWidget(self.list_widget)

        # Buttons to manage layers
        button_layout = QHBoxLayout()

        add_layer_button = QPushButton("Add Layer")
        add_layer_button.clicked.connect(self.add_layer_clicked)
        button_layout.addWidget(add_layer_button)
        main_layout.addLayout(button_layout)

        # Set layout for the layer manager
        main_widget.setLayout(main_layout)
        
        dock.setWidget(main_widget)

        return dock

    def get_exclusive_actions(self):
        return [self.paint_action, self.pencil_action, self.scribble_action]
    
    def clear(self):
        for name in ("paint_action", "pencil_action", "scribble_action"):
            action = getattr(self, name, None)
            if action is not None and action.isChecked():
                action.setChecked(False)
        self._clear_threshold_preview()
        self._clear_otsu_preview()
        self._clear_canny_preview()
        self._clear_bb_preview()

        # remove actors
        for layer_name, layer_data in self.segmentation_layers.items():
            print(f"removing actor of layer {layer_name}")
            actor = layer_data.actor
            self.vtk_renderer.RemoveActor(actor)
            boundary = getattr(actor, "_boundary_actor", None)
            if boundary is not None:
                self.vtk_renderer.RemoveActor(boundary)
        
        self.vtk_image = None
        self._modified = False
        self.segmentation_layers.clear()
        self.list_widget.clear()


    def save_segmentation_layer(self, segmentation, file_path):
        from itkvtk import save_vtk_image_using_sitk
        save_vtk_image_using_sitk(segmentation, file_path)

    def save_state(self,data_dict, data_dir):
        import os
        # Save segmentation layers as '.mha'
        data_dict["segmentations"] = {}

        for layer_name, layer_data in self.segmentation_layers.items():
            segmentation_file = f"{layer_name}.mha"
            segmentation_path = os.path.join(data_dir, segmentation_file )
            self.save_segmentation_layer(layer_data.segmentation, segmentation_path)

            # Add layer metadata to the workspace data
            data_dict["segmentations"][layer_name] = {
                "file": segmentation_file,
                "color": list(layer_data.color),
                "alpha": layer_data.alpha,
            }

    def load_state(self, data_dict, data_dir, aux_data):
        import os

        self.clear()

        self.vtk_image = aux_data['base_image']

        # Load segmentation layers
        from itkvtk import load_vtk_image_using_sitk
        for layer_name, layer_metadata in data_dict.get("segmentations", {}).items():
            seg_path = os.path.join(data_dir, layer_metadata["file"])
            if os.path.exists(seg_path):
                try:
                    vtk_seg = load_vtk_image_using_sitk(seg_path)

                    self.add_layer(
                        segmentation=vtk_seg,
                        layer_name=layer_name,
                        color_vtk=to_vtk_color(layer_metadata["color"]),
                        alpha=layer_metadata["alpha"]
                    )
                    
                except Exception as e:
                    self.print_status(f"Failed to load segmentation layer {layer_name}: {e}")
            else:
                self.print_status(f"Segmentation file for layer {layer_name} not found.")

    def render(self):
        self.vtk_renderer.GetRenderWindow().Render()

    def on_layer_changed(self, layer_name):
        self._modified = True
        self.render()

    def get_active_layer(self):
        return self.segmentation_layers.get(self.active_layer_name, None)

    def enable_paintbrush(self, enabled=True):
        
        if self.paintbrush is None:
            self.paintbrush = PaintBrush()
            self.paintbrush.set_radius_in_pixel(radius_in_pixel=(20, 20), pixel_spacing=self.vtk_viewer.vtk_image.GetSpacing())
            self.vtk_viewer.get_renderer().AddActor(self.paintbrush.get_actor())

        self.paintbrush.enabled = enabled

        interactor = self.vtk_viewer.interactor 
        if enabled:
            self.left_button_press_observer = interactor.AddObserver("LeftButtonPressEvent", self.on_left_button_press)
            self.mouse_move_observer = interactor.AddObserver("MouseMoveEvent", self.on_mouse_move)
            self.left_button_release_observer = interactor.AddObserver("LeftButtonReleaseEvent", self.on_left_button_release)
        else:
            for attr in (
                "left_button_press_observer",
                "mouse_move_observer",
                "left_button_release_observer",
            ):
                tag = getattr(self, attr, None)
                if tag is not None:
                    interactor.RemoveObserver(tag)
                    setattr(self, attr, None)
            if self.paintbrush is not None:
                self.paintbrush.get_actor().SetVisibility(False)

        self.left_button_is_pressed = False
        self.last_mouse_position = None
        
        print(f"Painbrush mode: {'enabled' if enabled else 'disabled'}")


    def paint_at_mouse_position(self):
        
        vtk_viewer = self.vtk_viewer
        vtk_image = vtk_viewer.vtk_image
        
        mouse_pos = vtk_viewer.interactor.GetEventPosition()
        picker = vtk.vtkWorldPointPicker()
        picker.Pick(mouse_pos[0], mouse_pos[1], 0, vtk_viewer.get_renderer())
        world_pos = picker.GetPickPosition()

        print(f"World position: ({world_pos[0]:.2f}, {world_pos[1]:.2f}, {world_pos[2]:.2f})"
              f"Mouse position: ({mouse_pos[0]:.2f}, {mouse_pos[1]:.2f})")
        
        dims = vtk_image.GetDimensions()
        spacing = vtk_image.GetSpacing()
        origin = vtk_image.GetOrigin()

        print(f"Image dimensions: {dims}")
        print(f"Image spacing: {spacing}")
        print(f"Image origin: {origin}")

        x = int((world_pos[0] - origin[0]) / spacing[0] + 0.49999999)
        y = int((world_pos[1] - origin[1]) / spacing[1] + 0.49999999)


        if not (0 <= x < dims[0] and 0 <= y < dims[1]):
            print(f"Point ({x}, {y}) is outside the image bounds.")
            return

        layer = self._brush_target_layer()
        if layer is None:
            print("No active layer selected.")
            return

        segmentation = layer.segmentation

        if self.scribble_active:
            value = 1
        elif self.paint_active and not self.erase_active:
            value = 1
        else:
            value = 0

        self.paintbrush.paint(segmentation, x, y, value)
        
        segmentation.Modified() # flag vtkImageData as Modified to update the pipeline.
        
        self._modified = True
        self.render()
        self.refresh_layer_swatch(layer)

    def on_left_button_press(self, obj, event):
        if not self.paintbrush.enabled:
            return
        
        self.left_button_is_pressed = True
        self.last_mouse_position = self.vtk_viewer.interactor.GetEventPosition()
        
        if self.left_button_is_pressed and self.paintbrush.enabled and self.active_layer_name is not None:
            print('paint...')
            self.paint_at_mouse_position()
       
    def on_mouse_move(self, obj, event):
        if not self.paintbrush.enabled:
            return

        if self.paintbrush.enabled:
            mouse_pos = self.vtk_viewer.interactor.GetEventPosition()
            picker = vtk.vtkWorldPointPicker()
            picker.Pick(mouse_pos[0], mouse_pos[1], 0, self.vtk_viewer.get_renderer())

            # Get world position
            world_pos = picker.GetPickPosition()

            # Update the brush position (ensure Z remains on the image plane + 0.1 to show on top of the image)
            self.paintbrush.get_actor().SetPosition(world_pos[0], world_pos[1], world_pos[2] + 0.1)
            self.paintbrush.get_actor().SetVisibility(True)  # Make the brush visible

            if self.scribble_active and self.scribble_mode == "background":
                self.paintbrush.set_color([1.0, 0.0, 0.0])
            elif self.erase_active:
                self.paintbrush.set_color(self.erase_brush_color)
            else:
                self.paintbrush.set_color(self.paint_brush_color)

            # Paint 
            if self.left_button_is_pressed and self.paintbrush.enabled and self.active_layer_name is not None:
                print('paint...')
                self.paint_at_mouse_position()
        else:
            self.paintbrush.get_actor().SetVisibility(False)  # Hide the brush when not painting
       
    def on_left_button_release(self, obj, event):
        if not self.paintbrush.enabled:
            return
        
        self.left_button_is_pressed = False
        self.last_mouse_position = None

    def create_checkable_button(self, label, checked, toolbar, on_toggled_fn):
        action = QAction(label)
        action.setCheckable(True)  # Make it togglable
        action.setChecked(checked)  # Sync with initial state
        #action.triggered.connect(on_click_fn)
        action.toggled.connect(on_toggled_fn)

        # Create a QToolButton for the action
        button = QToolButton(toolbar)
        button.setCheckable(True)
        button.setChecked(checked)
        button.setDefaultAction(action)

        # add to the toolbar
        if toolbar is not None:
            toolbar.addWidget(button)

        return action, button
 
    def update_button_style(self, button, checked):
        """Update the button's style to dim or brighten the icon."""
        if checked:
            button.setStyleSheet("QToolButton { opacity: 1.0; }")  # Normal icon
        else:
            button.setStyleSheet("QToolButton { opacity: 0.5; }")  # Dimmed icon

    def update_brush_size(self, value):
        image = self.get_base_vtk_image()
        if self.paintbrush is None or image is None:
            return
        self.paintbrush.set_radius_in_pixel(
            radius_in_pixel=(value, value),
            pixel_spacing=image.GetSpacing())


    def list_widget_on_current_item_changed(self, current, previous):
        if current:
            # Retrieve the custom widget associated with the current QListWidgetItem
            item_widget = self.list_widget.itemWidget(current)
            
            if item_widget and isinstance(item_widget, SegmentationListItemWidget):
                # Access the layer_name from the custom widget
                layer_name = item_widget.layer_name
                if self.active_layer_name != layer_name:
                    self.active_layer_name = layer_name
                    self.print_status(f"Layer {layer_name} selected")
                    

    def toggle_paint_tool(self, checked):
        if self.paint_active == checked:
            return
        self.erase_active = False
        self.erase_action.blockSignals(True)
        self.erase_action.setChecked(False)
        self.erase_action.blockSignals(False)
        self.paint_active = checked
        if self.paint_active:
            self._show_paint_dialog()
            self.print_status("Paint tool activated")
        else:
            self._close_dialog("paint_tool_dialog")
            self.print_status("Paint tool deactivated")
        self._sync_brush_enabled()

    def toggle_erase_tool(self, checked):
        if self.erase_active == checked:
            return
        self.erase_active = checked
        if self.erase_active:
            self.print_status("Erase mode")
        else:
            self.print_status("Paint mode")

    def get_status_bar(self):
        return self._mainwindow.status_bar
    
    def print_status(self, msg):
        #if self.get_status_bar() is not None:
        #    self.get_status_bar().showMessage(msg)
    
        """
        Emit a log message with the specified type.
        log_type can be INFO, WARNING, ERROR, etc.
        """
        log_type = "INFO"
        self.log_message.emit(log_type, msg)

    def add_layer_widget_item(self, layer_name, layer_data):

        # Create a custom widget for the layer
        layer_item_widget = SegmentationListItemWidget(layer_name, layer_data, self)
        layer_item = QListWidgetItem(self.list_widget)
        layer_item_widget.list_widget = self.list_widget
        layer_item_widget.list_widget_item = layer_item
        layer_item.setSizeHint(layer_item_widget.sizeHint())
        self.list_widget.addItem(layer_item)
        self.list_widget.setItemWidget(layer_item, layer_item_widget) # This replaces the default text-based display with the custom widget that includes the checkbox and label.

        # set the added as active (do I need to indicate this in the list widget?)
        self.active_layer_name = layer_name
    
    def generate_unique_layer_name(self, base_name="Layer"):
        index = 1
        while f"{base_name} {index}" in self.segmentation_layers:
            index += 1
        return f"{base_name} {index}"
    
    def add_layer(self, segmentation, layer_name, color_vtk, alpha):
        actor = self.create_segmentation_actor(segmentation, color=color_vtk, alpha=alpha)
        layer_data = SegmentationItem(segmentation=segmentation, color=from_vtk_color(color_vtk), alpha=alpha, actor=actor)
        self.segmentation_layers[layer_name] = layer_data
        self.vtk_renderer.AddActor(actor)
        boundary = getattr(actor, "_boundary_actor", None)
        if boundary is not None:
            self.vtk_renderer.AddActor(boundary)
        self.vtk_renderer.GetRenderWindow().Render()

        self.add_layer_widget_item(layer_name, layer_data)

        # Select the last item in the list widget (to activate it)
        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(self.list_widget.count() - 1)

        self._modified = True

    def add_layer_clicked(self):

        # Generate a random bright color for the new layer
        layer_color = self.color_rotator.next()

        # add layer data        
        layer_name = self.generate_unique_layer_name()
        
        # empty segmentation
        segmentation = self.create_empty_segmentation()

        self.add_layer(
            segmentation=segmentation, 
            layer_name=layer_name, 
            color_vtk=[layer_color[0]/255, layer_color[1]/255, layer_color[2]/255],
            alpha=0.8)
        
        self.print_status(f'A layer added: {layer_name}, and active layer is now {self.active_layer_name}')
        

    def remove_segmentation_by_name(self, layer_name):
        
        if layer_name in self.segmentation_layers:
            # remove actor
            actor = self.segmentation_layers[layer_name].actor
            self.vtk_renderer.RemoveActor(actor)
            boundary = getattr(actor, "_boundary_actor", None)
            if boundary is not None:
                self.vtk_renderer.RemoveActor(boundary)

            # Remove from the data list
            del self.segmentation_layers[layer_name]

            # Remove from the list widget
            item, _ = self.find_list_widget_item_by_text(layer_name)
            if item is not None:
                self.list_widget.takeItem(self.list_widget.row(item))
            else:
                logger.error(f'Internal error! List item of {layer_name} is not found!')

            # Select the last item in the list widget (to activate it)
            if layer_name == self.active_layer_name and self.list_widget.count() > 0:
                self.list_widget.setCurrentRow(self.list_widget.count() - 1)

            self._modified = True

            self.vtk_renderer.GetRenderWindow().Render()
        else:
            logger.error(f'Remove layer failed. the name {layer_name} given is not in the segmentation layer list')
    
    def find_list_widget_item_by_text(self, text):
        """
        Find a QListWidgetItem in the list widget based on its text.

        :param list_widget: The QListWidget instance.
        :param text: The text of the item to find.
        :return: The matching QListWidgetItem or None if not found.
        """
        list_widget = self.list_widget

        for index in range(list_widget.count()):
            item = list_widget.item(index)
            item_widget = list_widget.itemWidget(item)

            if item_widget.layer_name == text:
                return item, item_widget
        return None

    def remove_layer_clicked(self):
        #if len(self.list_widget) == 1:
        #        self.print_status("At least 1 layer is required.")
        #        return 

        selected_items = self.list_widget.selectedItems()
        if not selected_items:
            return

        for item in selected_items:
            widget = self.list_widget.itemWidget(item)
            layer_name = widget.layer_name
            self.remove_layer(layer_name)

        # render
        self.vtk_renderer.GetRenderWindow().Render()    

        self._modified = True

        self.print_status(f"Selected layers removed successfully. The acive layer is now {self.active_layer_name}")


    def toggle_visibility(self):
        """Toggle the visibility of the selected layer."""
        current_item = self.list_widget.currentItem()
        if current_item:
            layer_name = current_item.text()
            actor = self.segments[layer_name]['actor']
            visibility = actor.GetVisibility()
            actor.SetVisibility(not visibility)
            print(f"Toggled visibility for layer: {layer_name} (Visible: {not visibility})")

    def get_base_image(self):
        return self.vtk_viewer.vtk_image
    
    def create_empty_segmentation(self):
        """Create an empty segmentation as vtkImageData with the same geometry as the base image."""
        
        image_data = self.get_base_image() 
        
        if image_data is None:
            raise ValueError("Base image data is not loaded. Cannot create segmentation.")

        # Get properties from the base image
        dims = image_data.GetDimensions()
        spacing = image_data.GetSpacing()
        origin = image_data.GetOrigin()
        direction_matrix = image_data.GetDirectionMatrix()

        # Create a new vtkImageData object for the segmentation
        segmentation = vtk.vtkImageData()
        segmentation.SetDimensions(dims)
        segmentation.SetSpacing(spacing)
        segmentation.SetOrigin(origin)
        segmentation.AllocateScalars(vtk.VTK_UNSIGNED_CHAR, 1)  # Single component for segmentation
        segmentation.GetPointData().GetScalars().Fill(0)  # Initialize with zeros

        # Set the direction matrix if supported
        if hasattr(segmentation, 'SetDirectionMatrix') and direction_matrix is not None:
            segmentation.SetDirectionMatrix(direction_matrix)

        return segmentation

    def create_segmentation_actor(self, segmentation, color=(1, 0, 0), alpha=0.8):
        """Create a VTK actor for a segmentation layer."""
        # Create a lookup table for coloring the segmentation
        lookup_table = vtk.vtkLookupTable()
        lookup_table.SetNumberOfTableValues(2)  # For 0 (background) and 1 (segmentation)
        lookup_table.SetTableRange(0, 1)       # Scalar range
        lookup_table.SetTableValue(0, 0, 0, 0, 0)  # Background: Transparent
        lookup_table.SetTableValue(1, color[0], color[1], color[2], alpha)  # Segmentation: Red with 50% opacity
        lookup_table.Build()
        
        mapper = vtk.vtkImageMapToColors()
        mapper.SetInputData(segmentation)
        mapper.SetLookupTable(lookup_table)
        mapper.Update()

        actor = vtk.vtkImageActor()
        actor.GetMapper().SetInputConnection(mapper.GetOutputPort())
        actor._label_lookup = lookup_table
        actor._label_mapper = mapper
        actor._boundary_actor = create_segmentation_boundary_actor(segmentation, color)

        return actor

    def _sync_brush_enabled(self):
        self.enable_paintbrush(self.paint_active or self.scribble_active)

    def _close_dialog(self, attr):
        dialog = getattr(self, attr, None)
        if dialog is not None:
            dialog.close()

    def _brush_target_layer(self):
        if self.scribble_active:
            self._ensure_scribble_layers()
            name = (
                self.scribble_bg_layer_name
                if self.scribble_mode == "background"
                else self.scribble_fg_layer_name
            )
            return self.segmentation_layers.get(name)
        name = getattr(self, "_paint_target_layer_name", None)
        if name and name in self.segmentation_layers:
            return self.segmentation_layers[name]
        return self.get_active_layer()

    def _refresh_layer(self, layer):
        if layer is None:
            return
        image = layer.segmentation
        image.Modified()
        contour = getattr(getattr(layer, "actor", None), "_boundary_contour", None)
        if contour is not None:
            contour.Update()
        mapper = getattr(getattr(layer, "actor", None), "_label_mapper", None)
        if mapper is not None:
            mapper.Update()
        layer.modified = True
        self._modified = True
        self.render()
        self.refresh_layer_swatch(layer)

    def refresh_layer_swatch(self, layer):
        list_widget = getattr(self, "list_widget", None)
        if list_widget is None or layer is None:
            return
        for row in range(list_widget.count()):
            widget = list_widget.itemWidget(list_widget.item(row))
            if widget is not None and getattr(widget, "layer_data", None) is layer:
                widget._update_color_patch_style()
                return

    def layer_names(self, skip=()):
        skipped = set(skip)
        return [name for name in self.segmentation_layers if name not in skipped]

    def get_segmentation_layer_list(self):
        layers = self.segmentation_layers

        class _Lookup:
            def get_layer_by_name(_self, name):
                return layers.get(name)

        return _Lookup()

    def _fill_combo(self, combo, names, preferred=None):
        current = preferred or combo.currentText()
        combo.blockSignals(True)
        combo.clear()
        combo.addItems(names)
        if current in names:
            combo.setCurrentText(current)
        elif names:
            combo.setCurrentIndex(0)
        combo.blockSignals(False)

    def _tool_dialog(self, title, key):
        from PyQt5.QtWidgets import QDialog
        import qt_tools

        dialog = QDialog(self.dock_widget)
        dialog.setWindowTitle(title)
        dialog.setModal(False)
        dialog.setWindowFlags(dialog.windowFlags() | Qt.Tool | Qt.WindowStaysOnTopHint)
        dialog.setAttribute(Qt.WA_ShowWithoutActivating, True)
        qt_tools.persist_widget_geometry(dialog, key)
        return dialog

    def _warn(self, title, message):
        from PyQt5.QtWidgets import QMessageBox
        QMessageBox.warning(self.dock_widget, title, message)

    def _require_image(self, title):
        if self.get_base_vtk_image() is None:
            self._warn(title, "Open an image in the viewer first.")
            return False
        return True

    def update_nnunet_prediction_tool_button_state(self):
        action = getattr(self, "nnunet_prediction_tool_action", None)
        if action is not None:
            action.setEnabled(self.get_base_vtk_image() is not None)

    def _show_paint_dialog(self):
        dialog = getattr(self, "paint_tool_dialog", None)
        if dialog is None:
            from PyQt5.QtWidgets import QCheckBox, QComboBox, QFormLayout, QLabel, QVBoxLayout

            dialog = self._tool_dialog("Paint Tool", "tool_paint")
            dialog.resize(360, 180)
            layout = QVBoxLayout(dialog)
            form = QFormLayout()
            self.paint_target_combo = QComboBox(dialog)
            self.paint_target_combo.currentTextChanged.connect(
                lambda name: setattr(self, "_paint_target_layer_name", name or None)
            )
            form.addRow("Target Layer:", self.paint_target_combo)
            form.addRow(self.brush_size_slider)
            self.paint_erase_checkbox = QCheckBox("Erase", dialog)
            self.paint_erase_checkbox.toggled.connect(self.erase_action.setChecked)
            form.addRow(self.paint_erase_checkbox)
            layout.addLayout(form)
            hint = QLabel("Drag on the image to paint the target layer. Turn on Erase to clear.")
            hint.setWordWrap(True)
            layout.addWidget(hint)
            dialog.finished.connect(lambda: self.paint_action.setChecked(False))
            self.paint_tool_dialog = dialog
        self._fill_combo(self.paint_target_combo, self.layer_names(), self.active_layer_name)
        self._paint_target_layer_name = self.paint_target_combo.currentText() or None
        dialog.show()
        dialog.raise_()

    def toggle_pencil_tool(self, checked):
        if self.pencil_active == checked:
            return
        self.pencil_active = checked
        if checked:
            self._show_pencil_dialog()
            self._enable_pencil(True)
            self.print_status("Pencil tool activated. Right-click to close the polygon.")
        else:
            self._enable_pencil(False)
            self._close_dialog("pencil_tool_dialog")
            self.print_status("Pencil tool deactivated")

    def _show_pencil_dialog(self):
        dialog = getattr(self, "pencil_tool_dialog", None)
        if dialog is None:
            from PyQt5.QtWidgets import QCheckBox, QComboBox, QFormLayout, QLabel, QVBoxLayout

            dialog = self._tool_dialog("Pencil Tool", "tool_pencil")
            dialog.resize(360, 160)
            layout = QVBoxLayout(dialog)
            form = QFormLayout()
            self.pencil_target_combo = QComboBox(dialog)
            form.addRow("Target Layer:", self.pencil_target_combo)
            self.pencil_erase_checkbox = QCheckBox("Erase", dialog)
            self.pencil_erase_checkbox.toggled.connect(
                lambda checked: setattr(self, "pencil_erase_active", bool(checked))
            )
            form.addRow(self.pencil_erase_checkbox)
            layout.addLayout(form)
            hint = QLabel("Click to add polygon points. Right-click to close and fill.")
            hint.setWordWrap(True)
            layout.addWidget(hint)
            dialog.finished.connect(lambda: self.pencil_action.setChecked(False))
            self.pencil_tool_dialog = dialog
        self._fill_combo(self.pencil_target_combo, self.layer_names(), self.active_layer_name)
        dialog.show()
        dialog.raise_()

    def _pencil_target_layer(self):
        combo = getattr(self, "pencil_target_combo", None)
        name = combo.currentText() if combo is not None else ""
        if name and name in self.segmentation_layers:
            return self.segmentation_layers[name]
        return self.get_active_layer()

    def _enable_pencil(self, enabled):
        interactor = self.vtk_viewer.interactor
        if enabled:
            if getattr(self, "pencil_overlay_actor", None) is None:
                self._create_pencil_overlay()
            self._pencil_observers = [
                interactor.AddObserver("LeftButtonPressEvent", self._on_pencil_left),
                interactor.AddObserver("RightButtonPressEvent", self._on_pencil_right),
                interactor.AddObserver("MouseMoveEvent", self._on_pencil_move),
            ]
        else:
            for tag in getattr(self, "_pencil_observers", []) or []:
                interactor.RemoveObserver(tag)
            self._pencil_observers = []
            self._reset_pencil()

    def _create_pencil_overlay(self):
        points = vtk.vtkPoints()
        lines = vtk.vtkCellArray()
        poly = vtk.vtkPolyData()
        poly.SetPoints(points)
        poly.SetLines(lines)
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputData(poly)
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        actor.GetProperty().SetColor(0.0, 1.0, 0.0)
        actor.GetProperty().SetLineWidth(2.0)
        actor.SetVisibility(False)
        self.vtk_renderer.AddActor(actor)
        self.pencil_overlay_points = points
        self.pencil_overlay_lines = lines
        self.pencil_overlay_poly = poly
        self.pencil_overlay_actor = actor

    def _reset_pencil(self):
        self._pencil_points = []
        actor = getattr(self, "pencil_overlay_actor", None)
        if actor is not None:
            self.pencil_overlay_points.Reset()
            self.pencil_overlay_lines.Reset()
            self.pencil_overlay_poly.Modified()
            actor.SetVisibility(False)
            self.render()

    def _world_at_cursor(self):
        mouse_pos = self.vtk_viewer.interactor.GetEventPosition()
        picker = vtk.vtkWorldPointPicker()
        picker.Pick(mouse_pos[0], mouse_pos[1], 0, self.vtk_renderer)
        return picker.GetPickPosition()

    def _ijk_at_world(self, world):
        image = self.get_base_vtk_image()
        if image is None:
            return None
        origin = image.GetOrigin()
        spacing = image.GetSpacing()
        dims = image.GetDimensions()
        x = int((world[0] - origin[0]) / spacing[0] + 0.49999999)
        y = int((world[1] - origin[1]) / spacing[1] + 0.49999999)
        if not (0 <= x < dims[0] and 0 <= y < dims[1]):
            return None
        return x, y

    def _on_pencil_left(self, _obj, _event):
        if not self.pencil_active:
            return
        ijk = self._ijk_at_world(self._world_at_cursor())
        if ijk is None:
            return
        self._pencil_points.append(ijk)
        self._redraw_pencil()
        self.print_status(f"Pencil: point {len(self._pencil_points)}")

    def _on_pencil_move(self, _obj, _event):
        if self.pencil_active and self._pencil_points:
            self._redraw_pencil(extra=self._world_at_cursor())

    def _on_pencil_right(self, _obj, _event):
        if not self.pencil_active:
            return
        self._fill_pencil_polygon()

    def _redraw_pencil(self, extra=None):
        image = self.get_base_vtk_image()
        if image is None or getattr(self, "pencil_overlay_points", None) is None:
            return
        origin = image.GetOrigin()
        spacing = image.GetSpacing()
        points = self.pencil_overlay_points
        lines = self.pencil_overlay_lines
        points.Reset()
        lines.Reset()
        coords = []
        for x, y in self._pencil_points:
            coords.append((
                origin[0] + x * spacing[0],
                origin[1] + y * spacing[1],
                0.12,
            ))
        if extra is not None:
            coords.append((extra[0], extra[1], 0.12))
        for coord in coords:
            points.InsertNextPoint(*coord)
        if points.GetNumberOfPoints() >= 2:
            line = vtk.vtkPolyLine()
            line.GetPointIds().SetNumberOfIds(points.GetNumberOfPoints())
            for index in range(points.GetNumberOfPoints()):
                line.GetPointIds().SetId(index, index)
            lines.InsertNextCell(line)
        self.pencil_overlay_poly.Modified()
        self.pencil_overlay_actor.SetVisibility(True)
        self.render()

    def _fill_pencil_polygon(self):
        import cv2

        layer = self._pencil_target_layer()
        points = list(self._pencil_points)
        self._reset_pencil()
        if layer is None or len(points) < 3:
            self.print_status("Pencil: need a target layer and at least 3 points")
            return
        image = layer.segmentation
        dims = image.GetDimensions()
        from vtk.util import numpy_support
        scalars = image.GetPointData().GetScalars()
        volume = numpy_support.vtk_to_numpy(scalars).reshape((dims[2], dims[1], dims[0]))
        mask = np.zeros((dims[1], dims[0]), dtype=np.uint8)
        polygon = np.array(points, dtype=np.int32).reshape(1, -1, 2)
        cv2.fillPoly(mask, polygon, 1)
        value = 0 if self.pencil_erase_active else 1
        volume[0][mask > 0] = value
        scalars.Modified()
        self._refresh_layer(layer)
        self.print_status(f"Pencil: {'erased' if value == 0 else 'filled'} polygon ({len(points)} points)")

    def show_threshold_tool_clicked(self):
        if not self._require_image("Threshold Tool"):
            return
        dialog = getattr(self, "threshold_tool_dialog", None)
        if dialog is None:
            from PyQt5.QtCore import QTimer
            from PyQt5.QtWidgets import QComboBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

            dialog = self._tool_dialog("Threshold Tool", "tool_threshold")
            dialog.resize(460, 300)
            layout = QVBoxLayout(dialog)
            form = QFormLayout()
            self.threshold_target_combo = QComboBox(dialog)
            self.threshold_target_combo.currentTextChanged.connect(self._schedule_threshold_preview)
            form.addRow("Target Layer:", self.threshold_target_combo)
            self.threshold_limit_combo = QComboBox(dialog)
            self.threshold_limit_combo.addItem("Whole image", "whole")
            self.threshold_limit_combo.addItem("Rectangle", "rect")
            self.threshold_limit_combo.addItem("Segmentation layer", "layer")
            self.threshold_limit_combo.currentIndexChanged.connect(self._on_threshold_limit_mode_changed)
            form.addRow("Limit:", self.threshold_limit_combo)
            self.threshold_limit_name_combo = QComboBox(dialog)
            self.threshold_limit_name_combo.currentTextChanged.connect(self._schedule_threshold_preview)
            form.addRow("Limit to:", self.threshold_limit_name_combo)
            lower_row, self.threshold_lower_slider, self.threshold_lower_label = self._make_threshold_slider("Lower")
            upper_row, self.threshold_upper_slider, self.threshold_upper_label = self._make_threshold_slider("Upper")
            form.addRow(lower_row)
            form.addRow(upper_row)
            layout.addLayout(form)
            hint = QLabel(
                "The mask updates as a preview after the slider settles. "
                "Apply writes it onto the target layer. "
                "A rectangle or segmentation layer changes only the pixels inside it."
            )
            hint.setWordWrap(True)
            layout.addWidget(hint)
            row = QHBoxLayout()
            apply_btn = QPushButton("Apply")
            apply_btn.clicked.connect(self.run_threshold_tool)
            close_btn = QPushButton("Close")
            close_btn.clicked.connect(dialog.close)
            row.addWidget(apply_btn)
            row.addStretch(1)
            row.addWidget(close_btn)
            layout.addLayout(row)
            self._threshold_preview_timer = QTimer(self)
            self._threshold_preview_timer.setSingleShot(True)
            self._threshold_preview_timer.setInterval(80)
            self._threshold_preview_timer.timeout.connect(self._update_threshold_preview)
            dialog.finished.connect(self._clear_threshold_preview)
            self.threshold_tool_dialog = dialog
        self._fill_combo(self.threshold_target_combo, self.layer_names(), self.active_layer_name)
        self._refresh_threshold_limit_choices(prefer_current=True)
        self._sync_threshold_range()
        dialog.show()
        dialog.raise_()

    def _make_threshold_slider(self, title):
        from PyQt5.QtWidgets import QHBoxLayout, QLabel, QSlider, QWidget

        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel(title))
        slider = QSlider(Qt.Horizontal)
        slider.setMinimum(0)
        slider.setMaximum(1000)
        value_label = QLabel()
        value_label.setMinimumWidth(72)
        layout.addWidget(slider, 1)
        layout.addWidget(value_label)
        slider.valueChanged.connect(self._on_threshold_slider_moved)
        slider.sliderReleased.connect(self._preview_threshold_now)
        return row, slider, value_label

    def _on_threshold_slider_moved(self, _value):
        lower = self.threshold_lower_slider
        upper = self.threshold_upper_slider
        if lower.value() > upper.value():
            # Push the other handle so the two values meet.
            # Raising Lower pulls Upper up. Lowering Upper pulls Lower down.
            sender = self.sender()
            if sender is upper:
                lower.blockSignals(True)
                lower.setValue(upper.value())
                lower.blockSignals(False)
            else:
                upper.blockSignals(True)
                upper.setValue(lower.value())
                upper.blockSignals(False)
        self._update_threshold_labels()
        self._schedule_threshold_preview()

    def _sync_threshold_range(self):
        from threshold_tool import scalar_range_of_vtk_image

        base = self.get_base_vtk_image()
        if base is None or not hasattr(self, "threshold_lower_slider"):
            return
        low, high = scalar_range_of_vtk_image(base)
        if high <= low:
            high = low + 1.0
        same = (
            getattr(self, "_threshold_low", None) == low
            and getattr(self, "_threshold_high", None) == high
        )
        self._threshold_low = low
        self._threshold_high = high
        span = high - low
        integer_scale = span <= 10000 and abs(low - round(low)) < 1e-6 and abs(high - round(high)) < 1e-6
        self._threshold_integer_scale = integer_scale
        lower = self.threshold_lower_slider
        upper = self.threshold_upper_slider
        lower.blockSignals(True)
        upper.blockSignals(True)
        if integer_scale:
            lower.setMinimum(int(round(low)))
            lower.setMaximum(int(round(high)))
            upper.setMinimum(int(round(low)))
            upper.setMaximum(int(round(high)))
            if not same:
                lower.setValue(int(round(low)))
                upper.setValue(int(round(high)))
        else:
            lower.setMinimum(0)
            lower.setMaximum(1000)
            upper.setMinimum(0)
            upper.setMaximum(1000)
            if not same:
                lower.setValue(0)
                upper.setValue(1000)
        lower.blockSignals(False)
        upper.blockSignals(False)
        self._update_threshold_labels()
        self._schedule_threshold_preview()

    def _threshold_values(self):
        lower_slider = self.threshold_lower_slider
        upper_slider = self.threshold_upper_slider
        if getattr(self, "_threshold_integer_scale", False):
            return float(lower_slider.value()), float(upper_slider.value())
        low = float(getattr(self, "_threshold_low", 0.0))
        high = float(getattr(self, "_threshold_high", 1.0))
        span = high - low

        def mapped(slider):
            steps = max(slider.maximum() - slider.minimum(), 1)
            return low + (slider.value() - slider.minimum()) / steps * span

        return mapped(lower_slider), mapped(upper_slider)

    def _update_threshold_labels(self):
        if not hasattr(self, "threshold_lower_label"):
            return
        lower, upper = self._threshold_values()
        span = abs(float(getattr(self, "_threshold_high", upper)) - float(getattr(self, "_threshold_low", lower)))
        fmt = "{:.0f}" if span >= 50 else "{:.2f}"
        self.threshold_lower_label.setText(fmt.format(lower))
        self.threshold_upper_label.setText(fmt.format(upper))

    def _schedule_threshold_preview(self, *_args):
        timer = getattr(self, "_threshold_preview_timer", None)
        if timer is not None:
            timer.start()

    def _preview_threshold_now(self):
        timer = getattr(self, "_threshold_preview_timer", None)
        if timer is not None:
            timer.stop()
        self._update_threshold_preview()

    def _rect_manager(self):
        viewer = getattr(self, "vtk_viewer", None)
        main_window = getattr(viewer, "main_window", None)
        return getattr(main_window, "rect_list_manager", None)

    def _on_threshold_limit_mode_changed(self, *_args):
        self._refresh_threshold_limit_choices(prefer_current=False)
        self._schedule_threshold_preview()

    def _refresh_threshold_limit_choices(self, prefer_current=True):
        self._refresh_limit_choices(
            getattr(self, "threshold_limit_combo", None),
            getattr(self, "threshold_limit_name_combo", None),
            prefer_current=prefer_current,
        )

    def _refresh_limit_choices(self, mode_combo, name_combo, prefer_current=True):
        if mode_combo is None or name_combo is None:
            return
        mode = mode_combo.currentData()
        if mode in (None, "whole"):
            name_combo.blockSignals(True)
            name_combo.clear()
            name_combo.addItem("Entire image")
            name_combo.setEnabled(False)
            name_combo.blockSignals(False)
            return
        name_combo.setEnabled(True)
        if mode == "rect":
            rects = self._rect_manager()
            names = list(rects.rects) if rects is not None else []
            preferred = getattr(rects, "active_rect_name", None) if rects is not None else None
        else:
            names = self.layer_names()
            preferred = self.active_layer_name
        if prefer_current and name_combo.currentText() in names:
            preferred = name_combo.currentText()
        self._fill_combo(name_combo, names, preferred)

    def _threshold_region_mask(self, base):
        """None for the whole image, a boolean mask, or False when the limit is missing."""
        return self._region_mask_from_combos(
            base,
            getattr(self, "threshold_limit_combo", None),
            getattr(self, "threshold_limit_name_combo", None),
        )

    def _region_mask_from_combos(self, base, mode_combo, name_combo):
        """None for the whole image, a boolean mask, or False when the limit is missing."""
        mode = mode_combo.currentData() if mode_combo is not None else "whole"
        if mode in (None, "whole"):
            return None
        from threshold_tool import label_region_mask, rect_region_mask

        name = name_combo.currentText() if name_combo is not None else ""
        if mode == "rect":
            rects = self._rect_manager()
            rect = rects.rects.get(name) if rects is not None else None
            if rect is None or not getattr(rect, "corners", None):
                return False
            return rect_region_mask(base, rect.corners[0], rect.corners[2])
        layer = self.segmentation_layers.get(name)
        if layer is None:
            return False
        return label_region_mask(layer.segmentation)

    def _copy_segmentation_scalars(self, source, target):
        from vtk.util import numpy_support

        src = numpy_support.vtk_to_numpy(source.GetPointData().GetScalars()).reshape(-1)
        dst = numpy_support.vtk_to_numpy(target.GetPointData().GetScalars()).reshape(-1)
        count = min(src.size, dst.size)
        dst[:count] = src[:count]
        target.GetPointData().GetScalars().Modified()
        target.Modified()

    def _update_threshold_preview(self):
        from threshold_tool import apply_threshold_to_layer

        dialog = getattr(self, "threshold_tool_dialog", None)
        if dialog is None or not dialog.isVisible():
            return
        base = self.get_base_vtk_image()
        name = self.threshold_target_combo.currentText() if hasattr(self, "threshold_target_combo") else ""
        layer = self.segmentation_layers.get(name)
        if base is None or layer is None:
            self._clear_threshold_preview()
            return
        self._refresh_threshold_limit_choices(prefer_current=True)
        region = self._threshold_region_mask(base)
        if region is False:
            self._clear_threshold_preview()
            return
        self._ensure_threshold_preview(layer)
        self._hide_threshold_target(layer)
        if region is not None:
            self._copy_segmentation_scalars(layer.segmentation, self._threshold_preview_image)
        lower, upper = self._threshold_values()
        apply_threshold_to_layer(
            base,
            self._threshold_preview_image,
            lower=lower,
            upper=upper,
            region=region,
        )
        self._refresh_threshold_preview_actor()
        self.render()

    def _ensure_threshold_preview(self, layer):
        color = tuple(int(c) for c in list(layer.color)[:3])
        key = (id(self.get_base_vtk_image()), layer, color)
        if getattr(self, "_threshold_preview_key", None) == key and getattr(self, "_threshold_preview_actor", None) is not None:
            return
        self._remove_threshold_preview_actors()
        image = self.create_empty_segmentation()
        color_vtk = [c / 255.0 for c in color]
        actor = self.create_segmentation_actor(image, color=color_vtk, alpha=0.45)
        self.vtk_renderer.AddActor(actor)
        boundary = getattr(actor, "_boundary_actor", None)
        if boundary is not None:
            self.vtk_renderer.AddActor(boundary)
        self._threshold_preview_image = image
        self._threshold_preview_actor = actor
        self._threshold_preview_key = key

    def _refresh_threshold_preview_actor(self):
        image = getattr(self, "_threshold_preview_image", None)
        actor = getattr(self, "_threshold_preview_actor", None)
        if image is None or actor is None:
            return
        image.Modified()
        contour = getattr(actor, "_boundary_contour", None)
        if contour is not None:
            contour.Update()
        mapper = getattr(actor, "_label_mapper", None)
        if mapper is not None:
            mapper.Update()

    def _hide_threshold_target(self, layer):
        if getattr(self, "_threshold_hidden_layer", None) is layer:
            return
        self._restore_threshold_target()
        actor = getattr(layer, "actor", None)
        if actor is None:
            return
        boundary = getattr(actor, "_boundary_actor", None)
        self._threshold_hidden_layer = layer
        self._threshold_target_was_visible = bool(actor.GetVisibility())
        self._threshold_boundary_was_visible = bool(boundary.GetVisibility()) if boundary is not None else False
        actor.SetVisibility(False)
        if boundary is not None:
            boundary.SetVisibility(False)

    def _restore_threshold_target(self):
        layer = getattr(self, "_threshold_hidden_layer", None)
        self._threshold_hidden_layer = None
        if layer is None:
            return
        actor = getattr(layer, "actor", None)
        if actor is None:
            return
        visible = bool(getattr(self, "_threshold_target_was_visible", True))
        actor.SetVisibility(visible)
        boundary = getattr(actor, "_boundary_actor", None)
        if boundary is not None:
            boundary.SetVisibility(bool(getattr(self, "_threshold_boundary_was_visible", visible)))

    def _remove_threshold_preview_actors(self):
        actor = getattr(self, "_threshold_preview_actor", None)
        renderer = getattr(self, "vtk_renderer", None)
        if actor is not None and renderer is not None:
            renderer.RemoveActor(actor)
            boundary = getattr(actor, "_boundary_actor", None)
            if boundary is not None:
                renderer.RemoveActor(boundary)
        self._threshold_preview_actor = None
        self._threshold_preview_image = None
        self._threshold_preview_key = None

    def _clear_threshold_preview(self, *_args):
        timer = getattr(self, "_threshold_preview_timer", None)
        if timer is not None:
            timer.stop()
        self._remove_threshold_preview_actors()
        self._restore_threshold_target()
        if getattr(self, "vtk_renderer", None) is not None:
            self.render()

    def run_threshold_tool(self):
        from threshold_tool import apply_threshold_to_layer

        name = self.threshold_target_combo.currentText()
        layer = self.segmentation_layers.get(name)
        base = self.get_base_vtk_image()
        if layer is None or base is None:
            self._warn("Threshold Tool", "Select a target layer and open an image.")
            return
        lower, upper = self._threshold_values()
        region = self._threshold_region_mask(base)
        if region is False:
            mode = self.threshold_limit_combo.currentData()
            what = "rectangle" if mode == "rect" else "segmentation layer"
            self._warn("Threshold Tool", f"Select a {what} to limit the threshold.")
            return
        count = apply_threshold_to_layer(
            base,
            layer.segmentation,
            lower=lower,
            upper=upper,
            region=region,
        )
        self._clear_threshold_preview()
        self._refresh_layer(layer)
        if region is None:
            self.print_status(f"Threshold applied to '{name}' ({count} pixels)")
        else:
            limit = self.threshold_limit_name_combo.currentText()
            self.print_status(f"Threshold applied to '{name}' inside '{limit}' ({count} pixels)")

    def show_otsu_tool_clicked(self):
        if not self._require_image("Otsu Threshold Tool"):
            return
        dialog = getattr(self, "otsu_tool_dialog", None)
        if dialog is None:
            from PyQt5.QtWidgets import QComboBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

            dialog = self._tool_dialog("Otsu Threshold Tool", "tool_otsu")
            dialog.resize(460, 260)
            layout = QVBoxLayout(dialog)
            form = QFormLayout()
            self.otsu_target_combo = QComboBox(dialog)
            self.otsu_target_combo.currentTextChanged.connect(self._update_otsu_preview)
            form.addRow("Target Layer:", self.otsu_target_combo)
            self.otsu_limit_combo = QComboBox(dialog)
            self.otsu_limit_combo.addItem("Whole image", "whole")
            self.otsu_limit_combo.addItem("Rectangle", "rect")
            self.otsu_limit_combo.addItem("Segmentation layer", "layer")
            self.otsu_limit_combo.currentIndexChanged.connect(self._on_otsu_limit_mode_changed)
            form.addRow("Limit:", self.otsu_limit_combo)
            self.otsu_limit_name_combo = QComboBox(dialog)
            self.otsu_limit_name_combo.currentTextChanged.connect(self._update_otsu_preview)
            form.addRow("Limit to:", self.otsu_limit_name_combo)
            self.otsu_level_label = QLabel(dialog)
            form.addRow("Threshold:", self.otsu_level_label)
            layout.addLayout(form)
            hint = QLabel(
                "Otsu chooses the threshold from the pixels inside the limit. "
                "Pixels at or above it are labeled. "
                "Apply writes that mask onto the target layer."
            )
            hint.setWordWrap(True)
            layout.addWidget(hint)
            row = QHBoxLayout()
            apply_btn = QPushButton("Apply")
            apply_btn.clicked.connect(self.run_otsu_tool)
            close_btn = QPushButton("Close")
            close_btn.clicked.connect(dialog.close)
            row.addWidget(apply_btn)
            row.addStretch(1)
            row.addWidget(close_btn)
            layout.addLayout(row)
            dialog.finished.connect(self._clear_otsu_preview)
            self.otsu_tool_dialog = dialog
        self._fill_combo(self.otsu_target_combo, self.layer_names(), self.active_layer_name)
        self._refresh_limit_choices(self.otsu_limit_combo, self.otsu_limit_name_combo, prefer_current=True)
        dialog.show()
        dialog.raise_()
        self._update_otsu_preview()

    def _on_otsu_limit_mode_changed(self, *_args):
        self._refresh_limit_choices(
            self.otsu_limit_combo,
            self.otsu_limit_name_combo,
            prefer_current=False,
        )
        self._update_otsu_preview()

    def _set_otsu_level_label(self, level):
        label = getattr(self, "otsu_level_label", None)
        if label is None:
            return
        if level is None:
            label.setText("—")
            return
        if abs(level - round(level)) < 1e-3:
            label.setText(f"{level:.0f}")
        else:
            label.setText(f"{level:.2f}")

    def _update_otsu_preview(self, *_args):
        from threshold_tool import apply_otsu_to_layer

        dialog = getattr(self, "otsu_tool_dialog", None)
        if dialog is None or not dialog.isVisible():
            return
        base = self.get_base_vtk_image()
        name = self.otsu_target_combo.currentText() if hasattr(self, "otsu_target_combo") else ""
        layer = self.segmentation_layers.get(name)
        if base is None or layer is None:
            self._clear_otsu_preview()
            self._set_otsu_level_label(None)
            return
        self._refresh_limit_choices(self.otsu_limit_combo, self.otsu_limit_name_combo, prefer_current=True)
        region = self._region_mask_from_combos(base, self.otsu_limit_combo, self.otsu_limit_name_combo)
        if region is False:
            self._clear_otsu_preview()
            self._set_otsu_level_label(None)
            return
        self._ensure_otsu_preview(layer)
        self._hide_otsu_target(layer)
        if region is not None:
            self._copy_segmentation_scalars(layer.segmentation, self._otsu_preview_image)
        _count, level = apply_otsu_to_layer(base, self._otsu_preview_image, region=region)
        self._set_otsu_level_label(level)
        self._refresh_otsu_preview_actor()
        self.render()

    def _ensure_otsu_preview(self, layer):
        color = tuple(int(c) for c in list(layer.color)[:3])
        key = (id(self.get_base_vtk_image()), layer, color)
        if getattr(self, "_otsu_preview_key", None) == key and getattr(self, "_otsu_preview_actor", None) is not None:
            return
        self._remove_otsu_preview_actors()
        image = self.create_empty_segmentation()
        color_vtk = [c / 255.0 for c in color]
        actor = self.create_segmentation_actor(image, color=color_vtk, alpha=0.45)
        self.vtk_renderer.AddActor(actor)
        boundary = getattr(actor, "_boundary_actor", None)
        if boundary is not None:
            self.vtk_renderer.AddActor(boundary)
        self._otsu_preview_image = image
        self._otsu_preview_actor = actor
        self._otsu_preview_key = key

    def _refresh_otsu_preview_actor(self):
        image = getattr(self, "_otsu_preview_image", None)
        actor = getattr(self, "_otsu_preview_actor", None)
        if image is None or actor is None:
            return
        image.Modified()
        contour = getattr(actor, "_boundary_contour", None)
        if contour is not None:
            contour.Update()
        mapper = getattr(actor, "_label_mapper", None)
        if mapper is not None:
            mapper.Update()

    def _hide_otsu_target(self, layer):
        if getattr(self, "_otsu_hidden_layer", None) is layer:
            return
        self._restore_otsu_target()
        actor = getattr(layer, "actor", None)
        if actor is None:
            return
        boundary = getattr(actor, "_boundary_actor", None)
        self._otsu_hidden_layer = layer
        self._otsu_target_was_visible = bool(actor.GetVisibility())
        self._otsu_boundary_was_visible = bool(boundary.GetVisibility()) if boundary is not None else False
        actor.SetVisibility(False)
        if boundary is not None:
            boundary.SetVisibility(False)

    def _restore_otsu_target(self):
        layer = getattr(self, "_otsu_hidden_layer", None)
        self._otsu_hidden_layer = None
        if layer is None:
            return
        actor = getattr(layer, "actor", None)
        if actor is None:
            return
        visible = bool(getattr(self, "_otsu_target_was_visible", True))
        actor.SetVisibility(visible)
        boundary = getattr(actor, "_boundary_actor", None)
        if boundary is not None:
            boundary.SetVisibility(bool(getattr(self, "_otsu_boundary_was_visible", visible)))

    def _remove_otsu_preview_actors(self):
        actor = getattr(self, "_otsu_preview_actor", None)
        renderer = getattr(self, "vtk_renderer", None)
        if actor is not None and renderer is not None:
            renderer.RemoveActor(actor)
            boundary = getattr(actor, "_boundary_actor", None)
            if boundary is not None:
                renderer.RemoveActor(boundary)
        self._otsu_preview_actor = None
        self._otsu_preview_image = None
        self._otsu_preview_key = None

    def _clear_otsu_preview(self, *_args):
        self._remove_otsu_preview_actors()
        self._restore_otsu_target()
        if getattr(self, "vtk_renderer", None) is not None:
            self.render()

    def run_otsu_tool(self):
        from threshold_tool import apply_otsu_to_layer

        name = self.otsu_target_combo.currentText()
        layer = self.segmentation_layers.get(name)
        base = self.get_base_vtk_image()
        if layer is None or base is None:
            self._warn("Otsu Threshold Tool", "Select a target layer and open an image.")
            return
        region = self._region_mask_from_combos(base, self.otsu_limit_combo, self.otsu_limit_name_combo)
        if region is False:
            mode = self.otsu_limit_combo.currentData()
            what = "rectangle" if mode == "rect" else "segmentation layer"
            self._warn("Otsu Threshold Tool", f"Select a {what} to limit the threshold.")
            return
        count, level = apply_otsu_to_layer(base, layer.segmentation, region=region)
        self._set_otsu_level_label(level)
        self._clear_otsu_preview()
        self._refresh_layer(layer)
        if region is None:
            self.print_status(f"Otsu threshold {level:.3g} applied to '{name}' ({count} pixels)")
        else:
            limit = self.otsu_limit_name_combo.currentText()
            self.print_status(
                f"Otsu threshold {level:.3g} applied to '{name}' inside '{limit}' ({count} pixels)"
            )

    def show_canny_tool_clicked(self):
        if not self._require_image("Canny Edge Detection"):
            return
        dialog = getattr(self, "canny_tool_dialog", None)
        if dialog is None:
            from PyQt5.QtCore import QTimer
            from PyQt5.QtWidgets import (
                QComboBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget,
            )

            dialog = self._tool_dialog("Canny Edge Detection", "tool_canny")
            dialog.resize(460, 340)
            layout = QVBoxLayout(dialog)
            form = QFormLayout()
            self.canny_target_combo = QComboBox(dialog)
            self.canny_target_combo.currentTextChanged.connect(self._schedule_canny_preview)
            form.addRow("Target Layer:", self.canny_target_combo)
            low_row, self.canny_low_slider, self.canny_low_label = self._make_canny_slider("Low")
            high_row, self.canny_high_slider, self.canny_high_label = self._make_canny_slider("High")
            self.canny_low_slider.setValue(50)
            self.canny_high_slider.setValue(150)
            form.addRow(low_row)
            form.addRow(high_row)
            self.canny_aperture_combo = QComboBox(dialog)
            for size in (3, 5, 7):
                self.canny_aperture_combo.addItem(str(size), size)
            self.canny_aperture_combo.currentIndexChanged.connect(self._schedule_canny_preview)
            form.addRow("Kernel:", self.canny_aperture_combo)
            self.canny_limit_combo = QComboBox(dialog)
            self.canny_limit_combo.addItem("Whole image", "whole")
            self.canny_limit_combo.addItem("Rectangle", "rect")
            self.canny_limit_combo.addItem("Segmentation layer", "layer")
            self.canny_limit_combo.currentIndexChanged.connect(self._on_canny_limit_mode_changed)
            form.addRow("Limit:", self.canny_limit_combo)
            self.canny_limit_name_combo = QComboBox(dialog)
            self.canny_limit_name_combo.currentTextChanged.connect(self._schedule_canny_preview)
            form.addRow("Limit to:", self.canny_limit_name_combo)
            layout.addLayout(form)
            hint = QLabel(
                "Low and high are hysteresis thresholds on the 8-bit contrast of the limit. "
                "Edges update as a preview. Apply writes them onto the target layer."
            )
            hint.setWordWrap(True)
            layout.addWidget(hint)
            row = QHBoxLayout()
            apply_btn = QPushButton("Apply")
            apply_btn.clicked.connect(self.run_canny_tool)
            close_btn = QPushButton("Close")
            close_btn.clicked.connect(dialog.close)
            row.addWidget(apply_btn)
            row.addStretch(1)
            row.addWidget(close_btn)
            layout.addLayout(row)
            self._canny_preview_timer = QTimer(self)
            self._canny_preview_timer.setSingleShot(True)
            self._canny_preview_timer.setInterval(80)
            self._canny_preview_timer.timeout.connect(self._update_canny_preview)
            dialog.finished.connect(self._clear_canny_preview)
            self.canny_tool_dialog = dialog
            self._update_canny_labels()
        self._fill_combo(self.canny_target_combo, self.layer_names(), self.active_layer_name)
        self._refresh_limit_choices(self.canny_limit_combo, self.canny_limit_name_combo, prefer_current=True)
        dialog.show()
        dialog.raise_()
        self._update_canny_preview()

    def _make_canny_slider(self, title):
        from PyQt5.QtWidgets import QHBoxLayout, QLabel, QSlider, QWidget

        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel(title))
        slider = QSlider(Qt.Horizontal)
        slider.setMinimum(0)
        slider.setMaximum(255)
        value_label = QLabel("0")
        value_label.setMinimumWidth(36)
        layout.addWidget(slider, 1)
        layout.addWidget(value_label)
        slider.valueChanged.connect(self._on_canny_slider_moved)
        slider.sliderReleased.connect(self._preview_canny_now)
        return row, slider, value_label

    def _on_canny_slider_moved(self, _value):
        low = self.canny_low_slider
        high = self.canny_high_slider
        if low.value() > high.value():
            sender = self.sender()
            if sender is high:
                low.blockSignals(True)
                low.setValue(high.value())
                low.blockSignals(False)
            else:
                high.blockSignals(True)
                high.setValue(low.value())
                high.blockSignals(False)
        self._update_canny_labels()
        self._schedule_canny_preview()

    def _update_canny_labels(self):
        if not hasattr(self, "canny_low_label"):
            return
        self.canny_low_label.setText(str(self.canny_low_slider.value()))
        self.canny_high_label.setText(str(self.canny_high_slider.value()))

    def _on_canny_limit_mode_changed(self, *_args):
        self._refresh_limit_choices(self.canny_limit_combo, self.canny_limit_name_combo, prefer_current=False)
        self._schedule_canny_preview()

    def _schedule_canny_preview(self, *_args):
        timer = getattr(self, "_canny_preview_timer", None)
        if timer is not None:
            timer.start()

    def _preview_canny_now(self):
        timer = getattr(self, "_canny_preview_timer", None)
        if timer is not None:
            timer.stop()
        self._update_canny_preview()

    def _canny_settings(self):
        aperture = self.canny_aperture_combo.currentData()
        return (
            float(self.canny_low_slider.value()),
            float(self.canny_high_slider.value()),
            int(aperture if aperture is not None else 3),
        )

    def _update_canny_preview(self, *_args):
        from canny_tool import canny_edges_vtk

        dialog = getattr(self, "canny_tool_dialog", None)
        if dialog is None or not dialog.isVisible():
            return
        base = self.get_base_vtk_image()
        name = self.canny_target_combo.currentText() if hasattr(self, "canny_target_combo") else ""
        layer = self.segmentation_layers.get(name)
        if base is None or layer is None:
            self._clear_canny_preview()
            return
        self._refresh_limit_choices(self.canny_limit_combo, self.canny_limit_name_combo, prefer_current=True)
        region = self._region_mask_from_combos(base, self.canny_limit_combo, self.canny_limit_name_combo)
        if region is False:
            self._clear_canny_preview()
            return
        low, high, aperture = self._canny_settings()
        mask = canny_edges_vtk(base, low, high, aperture=aperture, region=region)
        self._ensure_canny_preview(layer)
        self._hide_canny_target(layer)
        if region is not None:
            self._copy_segmentation_scalars(layer.segmentation, self._canny_preview_image)
        self._write_preview_mask(self._canny_preview_image, mask, region)
        self._refresh_canny_preview_actor()
        self.render()

    def _ensure_canny_preview(self, layer):
        color = tuple(int(c) for c in list(layer.color)[:3])
        key = (id(self.get_base_vtk_image()), layer, color)
        if getattr(self, "_canny_preview_key", None) == key and getattr(self, "_canny_preview_actor", None) is not None:
            return
        self._remove_canny_preview_actors()
        image = self.create_empty_segmentation()
        color_vtk = [c / 255.0 for c in color]
        actor = self.create_segmentation_actor(image, color=color_vtk, alpha=0.45)
        self.vtk_renderer.AddActor(actor)
        boundary = getattr(actor, "_boundary_actor", None)
        if boundary is not None:
            self.vtk_renderer.AddActor(boundary)
        self._canny_preview_image = image
        self._canny_preview_actor = actor
        self._canny_preview_key = key

    def _refresh_canny_preview_actor(self):
        image = getattr(self, "_canny_preview_image", None)
        actor = getattr(self, "_canny_preview_actor", None)
        if image is None or actor is None:
            return
        image.Modified()
        contour = getattr(actor, "_boundary_contour", None)
        if contour is not None:
            contour.Update()
        mapper = getattr(actor, "_label_mapper", None)
        if mapper is not None:
            mapper.Update()

    def _hide_canny_target(self, layer):
        if getattr(self, "_canny_hidden_layer", None) is layer:
            return
        self._restore_canny_target()
        actor = getattr(layer, "actor", None)
        if actor is None:
            return
        boundary = getattr(actor, "_boundary_actor", None)
        self._canny_hidden_layer = layer
        self._canny_target_was_visible = bool(actor.GetVisibility())
        self._canny_boundary_was_visible = bool(boundary.GetVisibility()) if boundary is not None else False
        actor.SetVisibility(False)
        if boundary is not None:
            boundary.SetVisibility(False)

    def _restore_canny_target(self):
        layer = getattr(self, "_canny_hidden_layer", None)
        self._canny_hidden_layer = None
        if layer is None:
            return
        actor = getattr(layer, "actor", None)
        if actor is None:
            return
        visible = bool(getattr(self, "_canny_target_was_visible", True))
        actor.SetVisibility(visible)
        boundary = getattr(actor, "_boundary_actor", None)
        if boundary is not None:
            boundary.SetVisibility(bool(getattr(self, "_canny_boundary_was_visible", visible)))

    def _remove_canny_preview_actors(self):
        actor = getattr(self, "_canny_preview_actor", None)
        renderer = getattr(self, "vtk_renderer", None)
        if actor is not None and renderer is not None:
            renderer.RemoveActor(actor)
            boundary = getattr(actor, "_boundary_actor", None)
            if boundary is not None:
                renderer.RemoveActor(boundary)
        self._canny_preview_actor = None
        self._canny_preview_image = None
        self._canny_preview_key = None

    def _clear_canny_preview(self, *_args):
        timer = getattr(self, "_canny_preview_timer", None)
        if timer is not None:
            timer.stop()
        self._remove_canny_preview_actors()
        self._restore_canny_target()
        if getattr(self, "vtk_renderer", None) is not None:
            self.render()

    def run_canny_tool(self):
        from canny_tool import canny_edges_vtk

        name = self.canny_target_combo.currentText()
        layer = self.segmentation_layers.get(name)
        base = self.get_base_vtk_image()
        if layer is None or base is None:
            self._warn("Canny Edge Detection", "Select a target layer and open an image.")
            return
        region = self._region_mask_from_combos(base, self.canny_limit_combo, self.canny_limit_name_combo)
        if region is False:
            mode = self.canny_limit_combo.currentData()
            what = "rectangle" if mode == "rect" else "segmentation layer"
            self._warn("Canny Edge Detection", f"Select a {what} to limit the edges.")
            return
        low, high, aperture = self._canny_settings()
        mask = canny_edges_vtk(base, low, high, aperture=aperture, region=region)
        self._write_preview_mask(layer.segmentation, mask, region)
        self._clear_canny_preview()
        self._refresh_layer(layer)
        count = int(np.count_nonzero(mask))
        if region is None:
            self.print_status(f"Canny edges applied to '{name}' ({count} pixels)")
        else:
            limit = self.canny_limit_name_combo.currentText()
            self.print_status(f"Canny edges applied to '{name}' inside '{limit}' ({count} pixels)")

    def show_bb_center_tool_clicked(self):
        if not self._require_image("BB Center Detection"):
            return
        dialog = getattr(self, "bb_tool_dialog", None)
        if dialog is None:
            from PyQt5.QtCore import QTimer
            from PyQt5.QtWidgets import (
                QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
                QPushButton, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
            )

            dialog = self._tool_dialog("BB Center Detection", "tool_bb_center")
            dialog.resize(480, 460)
            layout = QVBoxLayout(dialog)
            form = QFormLayout()
            self.bb_target_combo = QComboBox(dialog)
            self.bb_target_combo.currentTextChanged.connect(self._schedule_bb_preview)
            form.addRow("Target Layer:", self.bb_target_combo)
            self.bb_algorithm_combo = QComboBox(dialog)
            self.bb_algorithm_combo.addItem("Connected Component", "ConnectedComponent")
            self.bb_algorithm_combo.addItem("LoG", "LoG")
            self.bb_algorithm_combo.addItem("Otsu Threshold", "OtsuThreshold")
            self.bb_algorithm_combo.currentIndexChanged.connect(self._on_bb_algorithm_changed)
            form.addRow("Algorithm:", self.bb_algorithm_combo)

            def double_box(value, low, high, step):
                box = QDoubleSpinBox(dialog)
                box.setRange(low, high)
                box.setSingleStep(step)
                box.setDecimals(2)
                box.setValue(value)
                box.valueChanged.connect(self._schedule_bb_preview)
                return box

            def int_box(value, low, high):
                box = QSpinBox(dialog)
                box.setRange(low, high)
                box.setValue(value)
                box.valueChanged.connect(self._schedule_bb_preview)
                return box

            self.bb_params_stack = QStackedWidget(dialog)
            connected = QWidget()
            connected_form = QFormLayout(connected)
            self.bb_cc_multiplier = double_box(2.5, 0.1, 20.0, 0.1)
            self.bb_cc_radius = int_box(2, 0, 20)
            self.bb_cc_iterations = int_box(5, 1, 20)
            self.bb_cc_refinements = int_box(10, 1, 30)
            self.bb_seed_combo = QComboBox(dialog)
            self.bb_seed_combo.currentTextChanged.connect(self._schedule_bb_preview)
            connected_form.addRow("Seed point:", self.bb_seed_combo)
            connected_form.addRow("Multiplier:", self.bb_cc_multiplier)
            connected_form.addRow("Neighborhood:", self.bb_cc_radius)
            connected_form.addRow("Iterations:", self.bb_cc_iterations)
            connected_form.addRow("Refinements:", self.bb_cc_refinements)
            log_page = QWidget()
            log_form = QFormLayout(log_page)
            self.bb_log_sigma = double_box(1.0, 0.1, 20.0, 0.1)
            self.bb_log_erode = int_box(10, 0, 50)
            self.bb_log_fraction = double_box(0.5, 0.05, 1.0, 0.05)
            log_form.addRow("Sigma:", self.bb_log_sigma)
            log_form.addRow("Erode:", self.bb_log_erode)
            log_form.addRow("Peak fraction:", self.bb_log_fraction)
            otsu_page = QWidget()
            otsu_form = QFormLayout(otsu_page)
            self.bb_otsu_class_combo = QComboBox(dialog)
            self.bb_otsu_class_combo.addItem("Darker", "darker")
            self.bb_otsu_class_combo.addItem("Brighter", "brighter")
            self.bb_otsu_class_combo.currentIndexChanged.connect(self._schedule_bb_preview)
            otsu_form.addRow("Class:", self.bb_otsu_class_combo)
            self.bb_params_stack.addWidget(connected)
            self.bb_params_stack.addWidget(log_page)
            self.bb_params_stack.addWidget(otsu_page)
            form.addRow(self.bb_params_stack)

            self.bb_limit_combo = QComboBox(dialog)
            self.bb_limit_combo.addItem("Whole image", "whole")
            self.bb_limit_combo.addItem("Rectangle", "rect")
            self.bb_limit_combo.addItem("Segmentation layer", "layer")
            self.bb_limit_combo.currentIndexChanged.connect(self._on_bb_limit_mode_changed)
            form.addRow("Limit:", self.bb_limit_combo)
            self.bb_limit_name_combo = QComboBox(dialog)
            self.bb_limit_name_combo.currentTextChanged.connect(self._schedule_bb_preview)
            form.addRow("Limit to:", self.bb_limit_name_combo)
            self.bb_center_label = QLabel("—")
            form.addRow("Center (mm):", self.bb_center_label)
            layout.addLayout(form)
            hint = QLabel(
                "The mask updates as a preview inside the limit. "
                "Apply writes it onto the target layer and places a point named BB at the center. "
                "Connected Component starts from the seed point you pick."
            )
            hint.setWordWrap(True)
            layout.addWidget(hint)
            row = QHBoxLayout()
            apply_btn = QPushButton("Apply")
            apply_btn.clicked.connect(self.run_bb_center_tool)
            close_btn = QPushButton("Close")
            close_btn.clicked.connect(dialog.close)
            row.addWidget(apply_btn)
            row.addStretch(1)
            row.addWidget(close_btn)
            layout.addLayout(row)
            self._bb_preview_timer = QTimer(self)
            self._bb_preview_timer.setSingleShot(True)
            self._bb_preview_timer.setInterval(80)
            self._bb_preview_timer.timeout.connect(self._update_bb_preview)
            dialog.finished.connect(self._clear_bb_preview)
            self.bb_tool_dialog = dialog
        self._fill_combo(self.bb_target_combo, self.layer_names(), self.active_layer_name)
        self._refresh_bb_seed_choices()
        self._refresh_limit_choices(self.bb_limit_combo, self.bb_limit_name_combo, prefer_current=True)
        dialog.show()
        dialog.raise_()
        self._update_bb_preview()

    def _on_bb_algorithm_changed(self, index):
        stack = getattr(self, "bb_params_stack", None)
        if stack is not None and 0 <= index < stack.count():
            stack.setCurrentIndex(index)
        self._schedule_bb_preview()

    def _on_bb_limit_mode_changed(self, *_args):
        self._refresh_limit_choices(self.bb_limit_combo, self.bb_limit_name_combo, prefer_current=False)
        self._schedule_bb_preview()

    def _schedule_bb_preview(self, *_args):
        timer = getattr(self, "_bb_preview_timer", None)
        if timer is not None:
            timer.start()

    def _bb_algorithm_params(self):
        algorithm = self.bb_algorithm_combo.currentData()
        if algorithm == "LoG":
            return algorithm, {
                "sigma": float(self.bb_log_sigma.value()),
                "erode": int(self.bb_log_erode.value()),
                "fraction": float(self.bb_log_fraction.value()),
            }
        if algorithm == "OtsuThreshold":
            return algorithm, {"otsu_class": self.bb_otsu_class_combo.currentData()}
        params = {
            "multiplier": float(self.bb_cc_multiplier.value()),
            "radius": int(self.bb_cc_radius.value()),
            "iterations": int(self.bb_cc_iterations.value()),
            "refinements": int(self.bb_cc_refinements.value()),
        }
        seed = self._bb_seed_world()
        if seed is not None:
            params["seed"] = seed
        return algorithm, params

    def _point_manager(self):
        viewer = getattr(self, "vtk_viewer", None)
        main_window = getattr(viewer, "main_window", None)
        return getattr(main_window, "point_list_manager", None)

    def _refresh_bb_seed_choices(self):
        combo = getattr(self, "bb_seed_combo", None)
        if combo is None:
            return
        points = self._point_manager()
        names = list(points.points) if points is not None else []
        preferred = getattr(points, "active_point_name", None) if points is not None else None
        if combo.currentText() in names:
            preferred = combo.currentText()
        self._fill_combo(combo, names, preferred)

    def _bb_seed_world(self):
        combo = getattr(self, "bb_seed_combo", None)
        points = self._point_manager()
        if combo is None or points is None:
            return None
        point = points.points.get(combo.currentText()) if hasattr(points, "points") else None
        if point is None:
            return None
        coordinates = list(point.coordinates)
        return (float(coordinates[0]), float(coordinates[1]))

    def _set_bb_center_label(self, center):
        label = getattr(self, "bb_center_label", None)
        if label is None:
            return
        if isinstance(center, str):
            label.setText(center)
            return
        if center is None:
            label.setText("not found")
            return
        label.setText(f"{center[0]:.2f}, {center[1]:.2f}")

    def _detect_bb(self, base, region):
        from bb_center import detect_bb_vtk

        algorithm, params = self._bb_algorithm_params()
        return detect_bb_vtk(base, algorithm, region=region, **params)

    def _update_bb_preview(self, *_args):
        dialog = getattr(self, "bb_tool_dialog", None)
        if dialog is None or not dialog.isVisible():
            return
        base = self.get_base_vtk_image()
        name = self.bb_target_combo.currentText() if hasattr(self, "bb_target_combo") else ""
        layer = self.segmentation_layers.get(name)
        if base is None or layer is None:
            self._clear_bb_preview()
            self._set_bb_center_label(None)
            return
        self._refresh_bb_seed_choices()
        self._refresh_limit_choices(self.bb_limit_combo, self.bb_limit_name_combo, prefer_current=True)
        if self.bb_algorithm_combo.currentData() == "ConnectedComponent" and self._bb_seed_world() is None:
            self._clear_bb_preview()
            self._set_bb_center_label("pick a seed point")
            return
        region = self._region_mask_from_combos(base, self.bb_limit_combo, self.bb_limit_name_combo)
        if region is False:
            self._clear_bb_preview()
            self._set_bb_center_label(None)
            return
        mask, center = self._detect_bb(base, region)
        self._set_bb_center_label(center)
        self._ensure_bb_preview(layer)
        self._hide_bb_target(layer)
        self._write_preview_mask(self._bb_preview_image, mask, region)
        self._refresh_bb_preview_actor()
        self.render()

    def _write_preview_mask(self, image, mask, region):
        from vtk.util import numpy_support
        import numpy as np

        scalars = image.GetPointData().GetScalars()
        view = numpy_support.vtk_to_numpy(scalars)
        incoming = np.asarray(mask, dtype=bool).reshape(view.shape)
        if region is None:
            view[:] = incoming.astype(view.dtype, copy=False)
        else:
            limit = np.asarray(region, dtype=bool).reshape(view.shape)
            view[limit] = incoming[limit].astype(view.dtype, copy=False)
        scalars.Modified()
        image.Modified()

    def _ensure_bb_preview(self, layer):
        color = tuple(int(c) for c in list(layer.color)[:3])
        key = (id(self.get_base_vtk_image()), layer, color)
        if getattr(self, "_bb_preview_key", None) == key and getattr(self, "_bb_preview_actor", None) is not None:
            return
        self._remove_bb_preview_actors()
        image = self.create_empty_segmentation()
        color_vtk = [c / 255.0 for c in color]
        actor = self.create_segmentation_actor(image, color=color_vtk, alpha=0.45)
        self.vtk_renderer.AddActor(actor)
        boundary = getattr(actor, "_boundary_actor", None)
        if boundary is not None:
            self.vtk_renderer.AddActor(boundary)
        self._bb_preview_image = image
        self._bb_preview_actor = actor
        self._bb_preview_key = key

    def _refresh_bb_preview_actor(self):
        image = getattr(self, "_bb_preview_image", None)
        actor = getattr(self, "_bb_preview_actor", None)
        if image is None or actor is None:
            return
        image.Modified()
        contour = getattr(actor, "_boundary_contour", None)
        if contour is not None:
            contour.Update()
        mapper = getattr(actor, "_label_mapper", None)
        if mapper is not None:
            mapper.Update()

    def _hide_bb_target(self, layer):
        if getattr(self, "_bb_hidden_layer", None) is layer:
            return
        self._restore_bb_target()
        actor = getattr(layer, "actor", None)
        if actor is None:
            return
        boundary = getattr(actor, "_boundary_actor", None)
        self._bb_hidden_layer = layer
        self._bb_target_was_visible = bool(actor.GetVisibility())
        self._bb_boundary_was_visible = bool(boundary.GetVisibility()) if boundary is not None else False
        actor.SetVisibility(False)
        if boundary is not None:
            boundary.SetVisibility(False)

    def _restore_bb_target(self):
        layer = getattr(self, "_bb_hidden_layer", None)
        self._bb_hidden_layer = None
        if layer is None:
            return
        actor = getattr(layer, "actor", None)
        if actor is None:
            return
        visible = bool(getattr(self, "_bb_target_was_visible", True))
        actor.SetVisibility(visible)
        boundary = getattr(actor, "_boundary_actor", None)
        if boundary is not None:
            boundary.SetVisibility(bool(getattr(self, "_bb_boundary_was_visible", visible)))

    def _remove_bb_preview_actors(self):
        actor = getattr(self, "_bb_preview_actor", None)
        renderer = getattr(self, "vtk_renderer", None)
        if actor is not None and renderer is not None:
            renderer.RemoveActor(actor)
            boundary = getattr(actor, "_boundary_actor", None)
            if boundary is not None:
                renderer.RemoveActor(boundary)
        self._bb_preview_actor = None
        self._bb_preview_image = None
        self._bb_preview_key = None

    def _clear_bb_preview(self, *_args):
        timer = getattr(self, "_bb_preview_timer", None)
        if timer is not None:
            timer.stop()
        self._remove_bb_preview_actors()
        self._restore_bb_target()
        if getattr(self, "vtk_renderer", None) is not None:
            self.render()

    def _place_bb_point(self, center):
        viewer = getattr(self, "vtk_viewer", None)
        main_window = getattr(viewer, "main_window", None)
        points = getattr(main_window, "point_list_manager", None)
        if points is None or center is None:
            return
        if hasattr(main_window, "show_manager"):
            main_window.show_manager(points)
        dock = getattr(points, "dock_widget", None)
        if dock is not None:
            dock.raise_()
        origin_z = 0.0
        image = self.get_base_vtk_image()
        if image is not None:
            origin_z = float(image.GetOrigin()[2])
        coordinates = [float(center[0]), float(center[1]), origin_z + 0.1]
        existing = points.points.get("BB") if hasattr(points, "points") else None
        if existing is not None:
            existing.coordinates = coordinates
            existing.representation.SetWorldPosition(coordinates)
            existing.modified = True
            points.on_point_changed("BB")
            return
        color = [0, 220, 0]
        rotator = getattr(points, "color_rotator", None)
        if rotator is not None:
            color = list(rotator.next())
        points.add_point(coordinates=coordinates, color=color, visible=True, name="BB")

    def run_bb_center_tool(self):
        name = self.bb_target_combo.currentText()
        layer = self.segmentation_layers.get(name)
        base = self.get_base_vtk_image()
        if layer is None or base is None:
            self._warn("BB Center Detection", "Select a target layer and open an image.")
            return
        if self.bb_algorithm_combo.currentData() == "ConnectedComponent" and self._bb_seed_world() is None:
            self._warn("BB Center Detection", "Choose a seed point from the Points list.")
            return
        region = self._region_mask_from_combos(base, self.bb_limit_combo, self.bb_limit_name_combo)
        if region is False:
            mode = self.bb_limit_combo.currentData()
            what = "rectangle" if mode == "rect" else "segmentation layer"
            self._warn("BB Center Detection", f"Select a {what} to limit the search.")
            return
        mask, center = self._detect_bb(base, region)
        self._set_bb_center_label(center)
        if center is None:
            self._warn("BB Center Detection", "No BB was found inside the limit.")
            return
        self._write_preview_mask(layer.segmentation, mask, region)
        self._clear_bb_preview()
        self._refresh_layer(layer)
        self._place_bb_point(center)
        algorithm = self.bb_algorithm_combo.currentText()
        count = int(np.count_nonzero(mask))
        if region is None:
            where = ""
        else:
            where = f" inside '{self.bb_limit_name_combo.currentText()}'"
        self.print_status(
            f"{algorithm} BB at {center[0]:.2f}, {center[1]:.2f} mm{where} ({count} pixels)"
        )

    def show_boolean_tool_clicked(self):
        if not self._require_image("Boolean Tool"):
            return
        dialog = getattr(self, "boolean_tool_dialog", None)
        if dialog is None:
            from PyQt5.QtWidgets import QComboBox, QFormLayout, QPushButton, QVBoxLayout

            dialog = self._tool_dialog("Boolean Tool", "tool_boolean")
            dialog.resize(320, 220)
            layout = QVBoxLayout(dialog)
            form = QFormLayout()
            self.boolean_a_combo = QComboBox(dialog)
            self.boolean_op_combo = QComboBox(dialog)
            self.boolean_b_combo = QComboBox(dialog)
            self.boolean_target_combo = QComboBox(dialog)
            for label, code in (("A ∩ B", "AND"), ("A ∪ B", "OR"), ("A - B", "SUB")):
                self.boolean_op_combo.addItem(label, code)
            form.addRow("Image A:", self.boolean_a_combo)
            form.addRow("Operation:", self.boolean_op_combo)
            form.addRow("Image B:", self.boolean_b_combo)
            form.addRow("Target Layer:", self.boolean_target_combo)
            layout.addLayout(form)
            run_btn = QPushButton("Run")
            run_btn.clicked.connect(self.run_boolean_tool)
            layout.addWidget(run_btn)
            self.boolean_tool_dialog = dialog
        names = self.layer_names()
        for combo in (self.boolean_a_combo, self.boolean_b_combo, self.boolean_target_combo):
            self._fill_combo(combo, names, self.active_layer_name)
        dialog.show()
        dialog.raise_()

    def run_boolean_tool(self):
        from label_ops import boolean_mask, write_mask
        name_a = self.boolean_a_combo.currentText()
        name_b = self.boolean_b_combo.currentText()
        target_name = self.boolean_target_combo.currentText()
        if not name_a or not name_b or name_a == name_b:
            self.print_status("Choose two different layers.")
            return
        layer_a = self.segmentation_layers.get(name_a)
        layer_b = self.segmentation_layers.get(name_b)
        target = self.segmentation_layers.get(target_name)
        if layer_a is None or layer_b is None or target is None:
            return
        mask = boolean_mask(layer_a.segmentation, layer_b.segmentation, self.boolean_op_combo.currentData())
        count = write_mask(target.segmentation, mask)
        self._refresh_layer(target)
        self.print_status(f"Boolean applied to '{target_name}' ({count} pixels)")

    def show_extract_largest_tool_clicked(self):
        if not self._require_image("Extract Largest Component"):
            return
        dialog = getattr(self, "extract_largest_tool_dialog", None)
        if dialog is None:
            from PyQt5.QtWidgets import QComboBox, QFormLayout, QHBoxLayout, QPushButton, QSpinBox, QVBoxLayout

            dialog = self._tool_dialog("Extract Largest Component", "tool_extract_largest")
            dialog.resize(420, 180)
            layout = QVBoxLayout(dialog)
            form = QFormLayout()
            self.extract_target_combo = QComboBox(dialog)
            self.extract_count_spin = QSpinBox(dialog)
            self.extract_count_spin.setMinimum(1)
            self.extract_count_spin.setMaximum(999)
            self.extract_count_spin.setValue(1)
            form.addRow("Target Layer:", self.extract_target_combo)
            form.addRow("Components to keep:", self.extract_count_spin)
            layout.addLayout(form)
            row = QHBoxLayout()
            run_btn = QPushButton("Run")
            run_btn.clicked.connect(self.run_extract_largest)
            close_btn = QPushButton("Close")
            close_btn.clicked.connect(dialog.close)
            row.addWidget(run_btn)
            row.addStretch(1)
            row.addWidget(close_btn)
            layout.addLayout(row)
            self.extract_largest_tool_dialog = dialog
        skip = (self.scribble_fg_layer_name, self.scribble_bg_layer_name)
        self._fill_combo(self.extract_target_combo, self.layer_names(skip), self.active_layer_name)
        dialog.show()
        dialog.raise_()

    def run_extract_largest(self):
        from label_ops import largest_component_mask, write_mask
        layer = self.segmentation_layers.get(self.extract_target_combo.currentText())
        if layer is None:
            self._warn("Extract Largest Component", "Select a target layer.")
            return
        mask = largest_component_mask(layer.segmentation, int(self.extract_count_spin.value()))
        if mask is None:
            self._warn("Extract Largest Component", "The target layer has no labeled pixels.")
            return
        count = write_mask(layer.segmentation, mask)
        self._refresh_layer(layer)
        self.print_status(f"Kept largest component(s) in '{self.extract_target_combo.currentText()}' ({count} pixels)")

    def show_binary_morph_tool_clicked(self):
        if not self._require_image("Binary Morphology Tool"):
            return
        dialog = getattr(self, "binary_morph_tool_dialog", None)
        if dialog is None:
            from PyQt5.QtWidgets import QComboBox, QFormLayout, QHBoxLayout, QPushButton, QSpinBox, QVBoxLayout

            dialog = self._tool_dialog("Binary Morphology Tool", "tool_binary_morph")
            dialog.resize(420, 180)
            layout = QVBoxLayout(dialog)
            form = QFormLayout()
            self.morph_target_combo = QComboBox(dialog)
            self.morph_target_combo.currentTextChanged.connect(lambda _n: setattr(self, "_binary_morph_baseline", None))
            self.morph_radius_spin = QSpinBox(dialog)
            self.morph_radius_spin.setMinimum(1)
            self.morph_radius_spin.setMaximum(100)
            self.morph_radius_spin.setValue(1)
            form.addRow("Target Layer:", self.morph_target_combo)
            form.addRow("Radius (pixels):", self.morph_radius_spin)
            layout.addLayout(form)
            row = QHBoxLayout()
            for label, op in (("Dilate", "dilate"), ("Erode", "erode"), ("Open", "open"), ("Close", "close")):
                button = QPushButton(label)
                button.clicked.connect(lambda _checked=False, operation=op: self.run_binary_morph(operation))
                row.addWidget(button)
            reset_btn = QPushButton("Reset")
            reset_btn.clicked.connect(self.reset_binary_morph)
            close_btn = QPushButton("Close")
            close_btn.clicked.connect(dialog.close)
            row.addWidget(reset_btn)
            row.addWidget(close_btn)
            layout.addLayout(row)
            self.binary_morph_tool_dialog = dialog
        self._fill_combo(self.morph_target_combo, self.layer_names(), self.active_layer_name)
        self._binary_morph_baseline = None
        dialog.show()
        dialog.raise_()

    def run_binary_morph(self, operation):
        from label_ops import binary_morphology
        layer = self.segmentation_layers.get(self.morph_target_combo.currentText())
        if layer is None:
            return
        from vtk.util import numpy_support
        image = layer.segmentation
        scalars = image.GetPointData().GetScalars()
        current = numpy_support.vtk_to_numpy(scalars).copy()
        if self._binary_morph_baseline is None:
            self._binary_morph_baseline = current.copy()
        result = binary_morphology(image, operation, int(self.morph_radius_spin.value()))
        volume = numpy_support.vtk_to_numpy(scalars).reshape(result.shape)
        volume[:] = result.astype(volume.dtype, copy=False)
        scalars.Modified()
        self._refresh_layer(layer)
        self.print_status(f"Binary {operation} applied to '{self.morph_target_combo.currentText()}'")

    def reset_binary_morph(self):
        from vtk.util import numpy_support
        layer = self.segmentation_layers.get(self.morph_target_combo.currentText())
        baseline = self._binary_morph_baseline
        if layer is None or baseline is None:
            self.print_status("Nothing to reset.")
            return
        scalars = layer.segmentation.GetPointData().GetScalars()
        view = numpy_support.vtk_to_numpy(scalars)
        view[:] = baseline.reshape(view.shape)
        scalars.Modified()
        self._refresh_layer(layer)
        self.print_status(f"Reset '{self.morph_target_combo.currentText()}'")

    def show_nnunet_prediction_tool_clicked(self):
        if not self._require_image("nnUNet Prediction Tool"):
            return
        dialog = getattr(self, "nnunet_prediction_tool_dialog", None)
        if dialog is not None:
            dialog.show()
            dialog.raise_()
            return
        from nnunet_prediction_tool_dialog import NnUNetPredictionToolDialog
        dialog = NnUNetPredictionToolDialog(
            segmentation_list_manager=self,
            get_context_fn=self.get_nnunet_prediction_context,
            parent=self.dock_widget,
        )
        self.nnunet_prediction_tool_dialog = dialog
        dialog.finished.connect(lambda: setattr(self, "nnunet_prediction_tool_dialog", None))
        dialog.show()

    def toggle_scribble_tool(self, checked):
        if self.scribble_active == checked:
            return
        self.scribble_active = checked
        if checked:
            if not self._require_image("Scribble Tool"):
                self.scribble_active = False
                self.scribble_action.blockSignals(True)
                self.scribble_action.setChecked(False)
                self.scribble_action.blockSignals(False)
                return
            self._ensure_scribble_layers()
            self._show_scribble_dialog()
            self._sync_brush_enabled()
            self.print_status("Scribble tool activated")
        else:
            self._close_dialog("scribble_tool_dialog")
            self._sync_brush_enabled()
            self.print_status("Scribble tool deactivated")

    def _ensure_scribble_layers(self):
        if self.get_base_vtk_image() is None:
            return
        specs = (
            (self.scribble_fg_layer_name, (0, 255, 0), 0.35),
            (self.scribble_bg_layer_name, (255, 0, 0), 0.35),
        )
        for name, color, alpha in specs:
            if name in self.segmentation_layers:
                continue
            self.add_layer(
                segmentation=self.create_empty_segmentation(),
                layer_name=name,
                color_vtk=[c / 255.0 for c in color],
                alpha=alpha,
            )

    def _show_scribble_dialog(self):
        dialog = getattr(self, "scribble_tool_dialog", None)
        if dialog is None:
            from PyQt5.QtWidgets import (
                QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QPushButton, QSpinBox, QVBoxLayout,
            )

            dialog = self._tool_dialog("Scribble Tool", "tool_scribble")
            dialog.resize(420, 320)
            layout = QVBoxLayout(dialog)
            form = QFormLayout()
            self.scribble_target_combo = QComboBox(dialog)
            self.scribble_limit_combo = QComboBox(dialog)
            self.scribble_limit_combo.addItem("Whole image", "whole")
            self.scribble_limit_combo.addItem("Rectangle", "rect")
            self.scribble_limit_combo.addItem("Segmentation layer", "layer")
            self.scribble_limit_combo.currentIndexChanged.connect(self._on_scribble_limit_mode_changed)
            self.scribble_limit_name_combo = QComboBox(dialog)
            self.scribble_mode_combo = QComboBox(dialog)
            self.scribble_mode_combo.addItem("Foreground", "foreground")
            self.scribble_mode_combo.addItem("Background", "background")
            self.scribble_mode_combo.currentIndexChanged.connect(
                lambda _i: setattr(self, "scribble_mode", self.scribble_mode_combo.currentData())
            )
            self.scribble_lambda_spin = QDoubleSpinBox(dialog)
            self.scribble_lambda_spin.setRange(0.01, 100.0)
            self.scribble_lambda_spin.setValue(self.scribble_lamda)
            self.scribble_sigma_spin = QDoubleSpinBox(dialog)
            self.scribble_sigma_spin.setRange(0.01, 10.0)
            self.scribble_sigma_spin.setValue(self.scribble_sigma)
            self.scribble_bins_spin = QSpinBox(dialog)
            self.scribble_bins_spin.setRange(8, 256)
            self.scribble_bins_spin.setValue(self.scribble_num_bins)
            self.scribble_brush_spin = QSpinBox(dialog)
            self.scribble_brush_spin.setRange(3, 100)
            self.scribble_brush_spin.setValue(int(self.brush_size_slider.value()))
            self.scribble_brush_spin.valueChanged.connect(self.brush_size_slider.setValue)
            form.addRow("Target Layer:", self.scribble_target_combo)
            form.addRow("Brush Size:", self.scribble_brush_spin)
            form.addRow("Draw:", self.scribble_mode_combo)
            form.addRow("Lambda:", self.scribble_lambda_spin)
            form.addRow("Sigma:", self.scribble_sigma_spin)
            form.addRow("Bins:", self.scribble_bins_spin)
            form.addRow("Limit:", self.scribble_limit_combo)
            form.addRow("Limit to:", self.scribble_limit_name_combo)
            layout.addLayout(form)
            row = QHBoxLayout()
            run_btn = QPushButton("Run")
            run_btn.clicked.connect(self.run_scribble_graphcut)
            close_btn = QPushButton("Close")
            close_btn.clicked.connect(dialog.close)
            row.addWidget(run_btn)
            row.addStretch(1)
            row.addWidget(close_btn)
            layout.addLayout(row)
            dialog.finished.connect(lambda: self.scribble_action.setChecked(False))
            self.scribble_tool_dialog = dialog
        skip = (self.scribble_fg_layer_name, self.scribble_bg_layer_name)
        self._fill_combo(self.scribble_target_combo, self.layer_names(skip), self.active_layer_name)
        self._refresh_limit_choices(
            self.scribble_limit_combo,
            self.scribble_limit_name_combo,
            prefer_current=True,
        )
        dialog.show()
        dialog.raise_()

    def _on_scribble_limit_mode_changed(self, *_args):
        self._refresh_limit_choices(
            self.scribble_limit_combo,
            self.scribble_limit_name_combo,
            prefer_current=False,
        )

    def run_scribble_graphcut(self):
        import qt_tools
        from graphcut_histogram import vtk_arrays_histogram_graphcut
        from vtk.util import numpy_support

        self._ensure_scribble_layers()
        fg = self.segmentation_layers.get(self.scribble_fg_layer_name)
        bg = self.segmentation_layers.get(self.scribble_bg_layer_name)
        target = self.segmentation_layers.get(self.scribble_target_combo.currentText())
        base = self.get_base_vtk_image()
        if fg is None or bg is None or target is None or base is None:
            self._warn("Scribble Tool", "Need an image, scribbles, and a target layer.")
            return
        self.scribble_lamda = float(self.scribble_lambda_spin.value())
        self.scribble_sigma = float(self.scribble_sigma_spin.value())
        self.scribble_num_bins = int(self.scribble_bins_spin.value())
        region = self._region_mask_from_combos(
            base,
            self.scribble_limit_combo,
            self.scribble_limit_name_combo,
        )
        if region is False:
            mode = self.scribble_limit_combo.currentData()
            what = "rectangle" if mode == "rect" else "segmentation layer"
            self._warn("Scribble Tool", f"Select a {what} to limit the scribble.")
            return
        with qt_tools.busy_progress(self.dock_widget, title="Scribble Tool", label="Running GraphCut..."):
            result = vtk_arrays_histogram_graphcut(
                base,
                fg.segmentation,
                bg.segmentation,
                num_bins=self.scribble_num_bins,
                lamda=self.scribble_lamda,
                sigma=self.scribble_sigma,
            )
        src = result.GetPointData().GetScalars()
        dst = target.segmentation.GetPointData().GetScalars()
        view = numpy_support.vtk_to_numpy(dst)
        incoming = numpy_support.vtk_to_numpy(src).reshape(view.shape)
        target_name = self.scribble_target_combo.currentText()
        if region is None:
            view[:] = incoming.astype(view.dtype, copy=False)
            self.print_status(f"Scribble GraphCut updated '{target_name}'")
        else:
            import numpy as np

            mask = np.asarray(region, dtype=bool).reshape(view.shape)
            view[mask] = incoming[mask].astype(view.dtype, copy=False)
            limit = self.scribble_limit_name_combo.currentText()
            self.print_status(f"Scribble GraphCut updated '{target_name}' inside '{limit}'")
        dst.Modified()
        self._refresh_layer(target)
